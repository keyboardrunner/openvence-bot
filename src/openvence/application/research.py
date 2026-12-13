"""Search, retrieve, enrich, group, and locally rank candidate sources."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from urllib.parse import urlsplit

import httpx

from openvence.processing.assessment import PassageAssessment, assess_passages
from openvence.processing.causal_assessment import CausalAssessor, CausalPassageAssessment
from openvence.processing.causal_evidence import (
    CausalEvidenceSummary,
    summarize_causal_evidence,
)
from openvence.processing.causal_scope import apply_causal_scope_guardrail
from openvence.processing.claim_evidence import ClaimEvidenceSummary, summarize_claim_evidence
from openvence.processing.claim_source_fit import ClaimSourceFit, assess_claim_source_fit
from openvence.processing.claims import Claim, ClaimKind, extract_claims
from openvence.processing.clustering import StoryGroup, group_related_stories
from openvence.processing.evidence import CandidatePassage, extract_candidate_passages
from openvence.processing.provenance import (
    ProvenanceReport,
    analyze_source_provenance,
    normalize_source_url,
)
from openvence.processing.query_planner import ClaimQueries, plan_claim_searches
from openvence.processing.ranking import RankedSource, rank_sources
from openvence.processing.research_engine import SearchTrace, run_independent_search
from openvence.processing.semantic_assessment import SemanticAssessor, SemanticPassageAssessment
from openvence.processing.source_types import classify_source, select_citation_followups
from openvence.providers.llm.claim_analyzer import ClaimAnalysisError
from openvence.providers.llm.polza import PolzaAPIError
from openvence.providers.llm.search_planner import SearchPlanningError
from openvence.providers.search.tavily import SearchResult
from openvence.providers.web.page_fetcher import PageDocument, PageFetchError

MAX_INPUT_CHARS = 2000
MAX_QUERY_CHARS = 500
MAX_SEMANTIC_ASSESSMENTS_PER_RUN = 6
MAX_CAUSAL_ASSESSMENTS_PER_RUN = 4


class PageFetcher(Protocol):
    """Bounded public-page retrieval contract for the application layer."""

    async def fetch(self, url: str) -> PageDocument:
        """Fetch one public page and return extracted text plus provenance."""


class ClaimAnalyzer(Protocol):
    """Optional AI-assisted claim extraction contract."""

    async def analyze(self, source_text: str) -> tuple[Claim, ...]:
        """Return source-grounded candidate claims."""


class SearchPlanner(Protocol):
    """Optional AI query planner; it proposes queries but never supplies evidence."""

    async def plan(self, claims: tuple[Claim, ...], source_text: str) -> tuple[ClaimQueries, ...]:
        """Return validated neutral and counter-searches for the supplied claims."""


class WebSearch(Protocol):
    """Minimal search-provider contract used by the application layer."""

    async def search(
        self,
        query: str,
        max_results: int = 5,
        search_depth: str = "basic",
    ) -> list[SearchResult]:
        """Return normalized public-web search results."""


@dataclass(frozen=True)
class ResearchReport:
    """Search leads, fetched pages, metadata, event groups, and local relevance ranks."""

    submitted_text: str
    status: str
    claims: tuple[Claim, ...] = ()
    search_traces: tuple[SearchTrace, ...] = ()
    sources: tuple[SearchResult, ...] = ()
    pages: tuple[PageDocument, ...] = ()
    ranked_sources: tuple[RankedSource, ...] = ()
    story_groups: tuple[StoryGroup, ...] = ()
    candidate_passages: tuple[CandidatePassage, ...] = ()
    passage_assessments: tuple[PassageAssessment, ...] = ()
    claim_source_fits: tuple[ClaimSourceFit, ...] = ()
    semantic_assessments: tuple[SemanticPassageAssessment, ...] = ()
    claim_evidence_summaries: tuple[ClaimEvidenceSummary, ...] = ()
    semantic_assessment_failures: int = 0
    causal_assessments: tuple[CausalPassageAssessment, ...] = ()
    causal_evidence_summaries: tuple[CausalEvidenceSummary, ...] = ()
    causal_assessment_failures: int = 0
    provenance: ProvenanceReport | None = None
    pages_failed: int = 0
    query_was_truncated: bool = False
    input_url: str | None = None
    ai_claim_analysis_used: bool = False
    ai_claim_analysis_fallback: bool = False
    ai_claim_analysis_failure: str | None = None
    ai_search_planning_used: bool = False
    ai_search_planning_fallback: bool = False
    ai_search_planning_failure: str | None = None
    checked_at: datetime | None = None
    source_message_at: datetime | None = None
    source_message_date_basis: str | None = None


class ResearchService:
    """Run provider search and deterministic local processing without a verdict."""

    def __init__(
        self,
        search: WebSearch | None,
        max_results: int = 5,
        search_depth: str = "basic",
        page_fetcher: PageFetcher | None = None,
        secondary_search: WebSearch | None = None,
        tertiary_search: WebSearch | None = None,
        quaternary_search: WebSearch | None = None,
        ranking_method: str = "bm25",
        claim_analyzer: ClaimAnalyzer | None = None,
        semantic_assessor: SemanticAssessor | None = None,
        causal_assessor: CausalAssessor | None = None,
        search_planner: SearchPlanner | None = None,
    ) -> None:
        if ranking_method not in {"bm25", "tfidf"}:
            raise ValueError("ranking_method must be 'bm25' or 'tfidf'")
        self._search = search
        self._secondary_search = secondary_search
        self._tertiary_search = tertiary_search
        self._quaternary_search = quaternary_search
        self._max_results = max_results
        self._search_depth = search_depth
        self._page_fetcher = page_fetcher
        self._ranking_method = ranking_method
        self._claim_analyzer = claim_analyzer
        self._semantic_assessor = semantic_assessor
        self._causal_assessor = causal_assessor
        self._search_planner = search_planner

    async def check(
        self,
        submitted_text: str,
        source_message_at: datetime | None = None,
        source_message_date_basis: str | None = None,
    ) -> ResearchReport:
        """Search a statement, fetch bounded pages, then enrich and rank candidates."""
        checked_at = datetime.now(UTC)
        text = submitted_text.strip()
        if not text:
            raise ValueError("submitted text must not be empty")
        if len(text) > MAX_INPUT_CHARS:
            raise ValueError(f"submitted text must be at most {MAX_INPUT_CHARS} characters")
        input_url = _single_http_url(text)
        direct_page: PageDocument | None = None
        analysis_text = text
        if input_url is not None:
            if self._page_fetcher is None:
                return ResearchReport(
                    submitted_text=text,
                    status="url_fetch_unavailable",
                    input_url=input_url,
                )
            try:
                direct_page = await self._page_fetcher.fetch(input_url)
            except (PageFetchError, ValueError, httpx.HTTPError):
                return ResearchReport(
                    submitted_text=text,
                    status="url_fetch_failed",
                    input_url=input_url,
                    pages_failed=1,
                )
            analysis_text = direct_page.text
            if not analysis_text.strip():
                return ResearchReport(
                    submitted_text=text,
                    status="url_no_text",
                    input_url=input_url,
                    pages=(direct_page,),
                )

        claims = extract_claims(analysis_text)
        ai_claim_analysis_used = False
        ai_claim_analysis_fallback = False
        ai_claim_analysis_failure: str | None = None
        ai_search_planning_used = False
        ai_search_planning_fallback = False
        ai_search_planning_failure: str | None = None
        if self._claim_analyzer is not None:
            try:
                ai_claims = await self._claim_analyzer.analyze(analysis_text)
                if ai_claims:
                    claims = ai_claims
                    ai_claim_analysis_used = True
                else:
                    ai_claim_analysis_fallback = True
                    ai_claim_analysis_failure = "EmptyClaims"
            except Exception as exc:
                # Keep the fallback safe while exposing only the exception class.
                ai_claim_analysis_fallback = True
                ai_claim_analysis_failure = _safe_ai_failure_label(exc)
        providers = tuple(
            provider
            for provider in (
                self._search,
                self._secondary_search,
                self._tertiary_search,
                self._quaternary_search,
            )
            if provider is not None
        )
        if not providers and direct_page is None:
            return ResearchReport(
                submitted_text=text,
                status="search_unavailable",
                claims=claims,
                ai_claim_analysis_used=ai_claim_analysis_used,
                ai_claim_analysis_fallback=ai_claim_analysis_fallback,
                ai_claim_analysis_failure=ai_claim_analysis_failure,
                ai_search_planning_failure=ai_search_planning_failure,
            )

        search_plans = None
        if self._search_planner is not None:
            try:
                planning_context = analysis_text
                if source_message_at is not None:
                    planning_context = (
                        "Telegram source-message timestamp (platform metadata; not proof of "
                        "first publication): "
                        f"{source_message_at.isoformat()}\n{analysis_text}"
                    )
                proposed_plans = await self._search_planner.plan(claims, planning_context)
                if proposed_plans:
                    search_plans = proposed_plans
                    ai_search_planning_used = True
                elif any(claim.checkable for claim in claims):
                    ai_search_planning_fallback = True
                    ai_search_planning_failure = "EmptyPlan"
            except Exception as exc:
                # A failed or invalid AI plan never blocks deterministic search.
                ai_search_planning_fallback = True
                ai_search_planning_failure = _safe_ai_failure_label(exc)
        if search_plans is None:
            search_plans = plan_claim_searches(claims)

        execution = await run_independent_search(
            claims=claims,
            source_text=analysis_text,
            providers=providers,
            search_depth=self._search_depth,
            plans=search_plans,
        )
        traces = list(execution.traces)
        results = list(execution.sources)
        search_failed = execution.failed_calls > 0

        if direct_page is not None:
            results.insert(
                0,
                SearchResult(
                    title=direct_page.title or input_url or "Submitted page",
                    url=input_url or direct_page.final_url,
                    content=direct_page.description or direct_page.text[:300],
                    provider="Submitted URL",
                    publisher=direct_page.publisher,
                    published_date=direct_page.published_at,
                ),
            )
        safe_results = _deduplicate_sources(
            [result for result in results if _is_public_http_url(result.url)]
        )
        if not safe_results:
            status = "search_failed" if search_failed else "no_results"
            return ResearchReport(
                submitted_text=text,
                status=status,
                claims=claims,
                search_traces=tuple(traces),
                query_was_truncated=len(analysis_text) > MAX_QUERY_CHARS,
                input_url=input_url,
                ai_claim_analysis_used=ai_claim_analysis_used,
                ai_claim_analysis_fallback=ai_claim_analysis_fallback,
                ai_search_planning_used=ai_search_planning_used,
                ai_search_planning_fallback=ai_search_planning_fallback,
                ai_claim_analysis_failure=ai_claim_analysis_failure,
                ai_search_planning_failure=ai_search_planning_failure,
            )

        pages: list[PageDocument] = [direct_page] if direct_page is not None else []
        pages_failed = 0
        if self._page_fetcher is not None:
            fetched_urls = {page.requested_url for page in pages}
            for source in safe_results:
                if source.url in fetched_urls:
                    continue
                try:
                    pages.append(await self._page_fetcher.fetch(source.url))
                except (PageFetchError, ValueError, httpx.HTTPError):
                    pages_failed += 1

        # One bounded follow-up pass: inspect only explicit, document-like
        # citations. The same safe fetcher applies all URL and redirect checks.
        if self._page_fetcher is not None:
            already_retrieved = {
                value
                for page in pages
                for value in (page.requested_url, page.final_url, page.canonical_url or "")
                if value
            }
            already_retrieved.update(source.url for source in safe_results)
            followups = select_citation_followups(
                pages,
                already_retrieved_urls=already_retrieved,
            )
            for followup in followups:
                try:
                    cited_page = await self._page_fetcher.fetch(followup.url)
                except (PageFetchError, ValueError, httpx.HTTPError):
                    pages_failed += 1
                    continue
                cited_key = normalize_source_url(cited_page.final_url) or cited_page.final_url
                known_keys = {
                    normalize_source_url(value) or value
                    for page in pages
                    for value in (page.requested_url, page.final_url, page.canonical_url or "")
                    if value
                }
                if cited_key in known_keys:
                    continue
                pages.append(cited_page)
                safe_results.append(
                    SearchResult(
                        title=cited_page.title or followup.label or "Cited document",
                        url=followup.url,
                        content=cited_page.description or cited_page.text[:300],
                        provider="Cited source",
                        publisher=cited_page.publisher,
                        published_date=cited_page.published_at,
                    )
                )

        ranked = rank_sources(
            analysis_text,
            safe_results,
            pages,
            method=self._ranking_method,
        )
        groups = group_related_stories(ranked)
        passages = extract_candidate_passages(claims, ranked, pages)
        assessments = assess_passages(claims, passages)
        semantic_assessments: list[SemanticPassageAssessment] = []
        semantic_assessment_failures = 0
        if self._semantic_assessor is not None:
            for passage in passages[:MAX_SEMANTIC_ASSESSMENTS_PER_RUN]:
                try:
                    semantic_result = await self._semantic_assessor.assess(
                        passage.claim_text,
                        passage,
                    )
                    if (
                        semantic_result.claim_text != passage.claim_text
                        or semantic_result.passage != passage
                    ):
                        semantic_assessment_failures += 1
                        continue
                    semantic_assessments.append(semantic_result)
                except Exception:
                    # Keep deterministic assessment and search results available.
                    semantic_assessment_failures += 1
        claim_source_fits = assess_claim_source_fit(claims, pages, assessments)
        causal_assessments: list[CausalPassageAssessment] = []
        causal_assessment_failures = 0
        causal_claim_texts = {claim.text for claim in claims if claim.kind is ClaimKind.CAUSAL}
        if self._causal_assessor is not None and causal_claim_texts:
            for passage in passages:
                if passage.claim_text not in causal_claim_texts:
                    continue
                try:
                    causal_result = await self._causal_assessor.assess(
                        passage.claim_text,
                        passage,
                    )
                    if (
                        causal_result.claim_text != passage.claim_text
                        or causal_result.passage != passage
                    ):
                        causal_assessment_failures += 1
                        continue
                    matching_source_fit = next(
                        (
                            fit
                            for fit in claim_source_fits
                            if fit.claim_text == passage.claim_text
                            and fit.source_url in {passage.final_url, passage.requested_url}
                        ),
                        None,
                    )
                    causal_result = apply_causal_scope_guardrail(
                        causal_result,
                        matching_source_fit,
                    )
                    causal_assessments.append(causal_result)
                except Exception:
                    # Causal analysis is optional; deterministic evidence remains available.
                    causal_assessment_failures += 1
                if (
                    len(causal_assessments) + causal_assessment_failures
                    >= MAX_CAUSAL_ASSESSMENTS_PER_RUN
                ):
                    break
        provenance = analyze_source_provenance(
            tuple(item.source for item in ranked),
            pages,
        )
        claim_evidence_summaries = summarize_claim_evidence(
            claims,
            assessments,
            tuple(semantic_assessments),
            provenance.links,
            claim_source_fits,
        )
        causal_evidence_summaries = summarize_causal_evidence(
            tuple(causal_assessments),
            provenance.links,
        )
        return ResearchReport(
            submitted_text=text,
            status="sources_found",
            claims=claims,
            search_traces=tuple(traces),
            sources=tuple(item.source for item in ranked),
            pages=tuple(pages),
            ranked_sources=tuple(ranked),
            story_groups=tuple(groups),
            candidate_passages=passages,
            passage_assessments=assessments,
            claim_source_fits=claim_source_fits,
            semantic_assessments=tuple(semantic_assessments),
            claim_evidence_summaries=claim_evidence_summaries,
            semantic_assessment_failures=semantic_assessment_failures,
            causal_assessments=tuple(causal_assessments),
            causal_evidence_summaries=causal_evidence_summaries,
            causal_assessment_failures=causal_assessment_failures,
            provenance=provenance,
            pages_failed=pages_failed,
            query_was_truncated=len(analysis_text) > MAX_QUERY_CHARS,
            input_url=input_url,
            ai_claim_analysis_used=ai_claim_analysis_used,
            ai_claim_analysis_fallback=ai_claim_analysis_fallback,
            ai_claim_analysis_failure=ai_claim_analysis_failure,
            ai_search_planning_used=ai_search_planning_used,
            ai_search_planning_fallback=ai_search_planning_fallback,
            ai_search_planning_failure=ai_search_planning_failure,
            checked_at=checked_at,
            source_message_at=source_message_at,
            source_message_date_basis=source_message_date_basis,
        )


def _safe_ai_failure_label(exc: Exception) -> str:
    """Expose only fixed, sanitized adapter/parser messages in diagnostics."""
    if isinstance(exc, (PolzaAPIError, ClaimAnalysisError, SearchPlanningError)):
        status_code = getattr(exc, "status_code", None)
        suffix = f" HTTP_{status_code}" if isinstance(status_code, int) else ""
        return f"{str(exc)}{suffix}"
    return type(exc).__name__


def _claim_analysis_note(report: ResearchReport) -> str:
    if report.ai_claim_analysis_used:
        return (
            "Выделение тезисов: AI-модуль; формулировки проверены на точное "
            "совпадение с исходным текстом. Поиск и оценка доказательств независимы.\n\n"
        )
    if report.ai_claim_analysis_fallback:
        return (
            "AI-разбор тезисов не сработал или не применялся из-за ограничения длины; "
            "использовано детерминированное выделение.\n\n"
        )
    return ""


def _search_planning_note(report: ResearchReport) -> str:
    if report.ai_search_planning_used:
        return (
            "Стратегия поиска: AI-планирование через Polza; запросы сформированы "
            "по тезисам, результаты независимо получены от поисковых провайдеров.\n\n"
        )
    if report.ai_search_planning_fallback:
        return (
            "AI-планирование поиска не сработало; использован стандартный нейтральный "
            "и контрпоиск.\n\n"
        )
    return ""


def format_report(report: ResearchReport) -> str:
    """Render enriched source leads while explicitly withholding truth judgments."""
    if report.status == "search_unavailable":
        return (
            _format_claims(report.claims)
            + _claim_analysis_note(report)
            + _search_planning_note(report)
            + (
                "Openvence пока не может выполнить веб-поиск: не настроен ни один "
                "поисковый API key.\n\n"
                "Текст получен, но никаких выводов о его достоверности не сделано."
            )
        )
    if report.status == "url_fetch_unavailable":
        return (
            "Получена ссылка, но безопасное чтение страниц не настроено. "
            "Пришли текст публикации, чтобы продолжить."
        )
    if report.status == "url_fetch_failed":
        return (
            "Не удалось безопасно получить содержимое страницы. "
            "Я не анализировал её. Пришли текст публикации или другую публичную ссылку."
        )
    if report.status == "url_no_text":
        return (
            "Страница открылась, но извлечь из неё текст не удалось. "
            "Пришли текст публикации или доступную расшифровку видео."
        )
    if report.status == "search_failed":
        return (
            _format_claims(report.claims)
            + _claim_analysis_note(report)
            + (
                "Не удалось выполнить поиск в открытом вебе. Попробуй позже.\n\n"
                "Вердикт не вынесен; источники не проверены."
            )
        )
    if report.status == "no_results":
        message = (
            "Поиск завершён: подходящих результатов не найдено.\n\n"
            "Это не означает, что утверждение ложно. Вердикт: не установлен."
        )
        if report.query_was_truncated:
            message += "\nПоисковый запрос ограничен первыми 500 символами сообщения."
        return _format_claims(report.claims) + _claim_analysis_note(report) + message

    lines = [
        _format_claims(report.claims).rstrip(),
        _claim_analysis_note(report).rstrip(),
        "",
        f"Поиск завершён: найдено источников-кандидатов — {len(report.sources)}.",
        f"Страниц успешно загружено: {len(report.pages)}; "
        f"не удалось загрузить: {report.pages_failed}.",
        (
            f"Среди них получено по явным ссылкам из статей: "
            f"{sum(1 for item in report.sources if item.provider == 'Cited source')}. "
            "Это кандидаты для проверки, а не автоматически подтверждённые первоисточники."
        ),
        "",
        (
            f"Локальное ранжирование: "
            f"{report.ranked_sources[0].method.upper() if report.ranked_sources else 'N/A'}. "
            "Оно оценивает текстовую релевантность, а не достоверность."
        ),
        (
            "Группировка публикаций по заголовкам — эвристика, а не подтверждение "
            "общего первоисточника."
        ),
        "",
        "Важно: автоматическая классификация фрагментов — предварительная эвристика, "
        "а не проверка фактической истинности. Общий вердикт пока не выносится.",
    ]
    if report.query_was_truncated:
        lines.append("Поисковый запрос ограничен первыми 500 символами сообщения.")

    if report.causal_assessments or report.causal_assessment_failures:
        causal_labels = {
            "causal_evidence": "ЕСТЬ ПРИЗНАКИ КАУЗАЛЬНОГО ДИЗАЙНА",
            "association_only": "ТОЛЬКО АССОЦИАЦИЯ",
            "mechanism_only": "ГИПОТЕЗА О МЕХАНИЗМЕ",
            "contradicts_causal_claim": "ПРОТИВОРЕЧИТ ПРИЧИННОМУ ТЕЗИСУ",
            "inconclusive": "НЕДОСТАТОЧНО ДАННЫХ",
        }
        lines.extend(["", "AI-АНАЛИЗ ПРИЧИННО-СЛЕДСТВЕННОЙ СВЯЗИ"])
        lines.append(
            "Предварительный анализ дизайна и ограничений по фрагменту источника; "
            "это не доказательство причинности и не итоговый вердикт."
        )
        for causal_summary in report.causal_evidence_summaries:
            lines.append(
                f"Сводка по тезису: {causal_summary.source_count} URL; "
                f"групп с сильными связями происхождения: {causal_summary.distinct_origin_groups}."
            )
            lines.append(
                "Группы с признаками причинного дизайна: "
                f"{causal_summary.causal_evidence_groups}; только ассоциация: "
                f"{causal_summary.association_only_groups}; противоречат причинному тезису: "
                f"{causal_summary.contradicting_groups}; неопределённые: "
                f"{causal_summary.inconclusive_groups}."
            )
            if causal_summary.has_cross_group_conflict:
                lines.append(
                    "Есть противоположные причинные сигналы между группами без "
                    "обнаруженной сильной связи. Это не доказывает независимость групп "
                    "и не разрешает противоречие."
                )
            elif causal_summary.distinct_origin_groups > 1:
                lines.append(
                    "Отдельные группы не имеют обнаруженной сильной связи; их "
                    "независимость не доказана. Подсчёт групп не является голосованием."
                )
        for causal_item in report.causal_assessments:
            lines.append(
                f"• [{causal_labels[causal_item.finding.value]}] "
                f"{_one_line(causal_item.passage.page_title, 110)} "
                f"(уверенность модели: {causal_item.confidence})"
            )
            lines.append(
                f"  Дизайн: {causal_item.study_design.value}; стратегия идентификации: "
                f"{causal_item.identification_strategy.value}; временной порядок: "
                f"{causal_item.temporal_order.value}; смешивающие факторы: "
                f"{causal_item.confounding.value}."
            )
            if causal_item.scope_mismatches:
                lines.append(
                    "  ⚠️ Несовпадение области исследования: "
                    f"{', '.join(causal_item.scope_mismatches)}. "
                    "Причинный вывод не переносится на заявленный тезис."
                )
            if causal_item.quote:
                lines.append(f"  Дословная цитата: «{_one_line(causal_item.quote, 500)}»")
            lines.append(f"  Обоснование: {_one_line(causal_item.rationale, 450)}")
            lines.append(f"  {_one_line(causal_item.passage.final_url, 300)}")
        if report.causal_assessment_failures:
            lines.append(
                f"AI не смог оценить причинность в {report.causal_assessment_failures} "
                "фрагментах; исходные свидетельства сохранены без причинного вывода."
            )

    if report.search_traces:
        lines.extend(["", "ПОИСК ПО ТЕЗИСАМ"])
        for trace in report.search_traces:
            direction = {
                "neutral": "нейтральный",
                "counter": "поиск возможного опровержения",
                "general": "общий",
            }.get(trace.direction, trace.direction)
            claim_label = (
                f"Тезис: {_one_line(trace.claim_text, 140)}" if trace.claim_text else "Общий запрос"
            )
            lines.append(f"• {claim_label}; {direction}; результатов: {len(trace.sources)}")

    if report.story_groups:
        lines.extend(["", "ВОЗМОЖНО ОДНИ И ТЕ ЖЕ СОБЫТИЯ"])
        for group in report.story_groups:
            if len(group.sources) < 2:
                continue
            lines.append(f"• {_one_line(group.label, 110)}")
            for item in group.sources:
                publisher = f" — {item.source.publisher}" if item.source.publisher else ""
                lines.append(
                    f"  · [{item.source.provider}] {_one_line(item.source.title, 100)}"
                    f"{_one_line(publisher, 70)}"
                )

    if report.provenance is not None:
        lines.extend(["", "СВЯЗИ МЕЖДУ ИСТОЧНИКАМИ"])
        relation_labels = {
            "same_url_or_canonical": "ОДНА СТРАНИЦА / CANONICAL",
            "near_duplicate_content": "ПОХОЖИЙ ТЕКСТ",
            "same_publisher": "ОДИН ИЗДАТЕЛЬ",
            "shared_cited_url": "ОБЩАЯ ССЫЛКА НА МАТЕРИАЛ",
            "cites_retrieved_source": "ССЫЛКА НА НАЙДЕННЫЙ ИСТОЧНИК",
        }
        if report.provenance.links:
            for link in report.provenance.links[:8]:
                label = relation_labels.get(link.relation, link.relation.upper())
                lines.append(
                    f"• [{label}] {_one_line(link.left_url, 150)} ↔ "
                    f"{_one_line(link.right_url, 150)}"
                )
                lines.append(f"  {_one_line(link.explanation, 260)}")
            if len(report.provenance.links) > 8:
                lines.append(f"Показаны 8 из {len(report.provenance.links)} найденных связей.")
        else:
            lines.append("Автоматических связей между публикациями не обнаружено.")
        lines.append(
            f"Без выявленной связи: {len(report.provenance.unlinked_source_urls)} из "
            f"{report.provenance.source_count}. Это неизвестное происхождение, "
            "а не доказательство независимости."
        )
        if report.provenance.truncated:
            lines.append("Анализ происхождения ограничен первыми 120 источниками.")

    if report.passage_assessments:
        labels = {
            "supports": "ПОДДЕРЖИВАЕТ",
            "contradicts": "ПРОТИВОРЕЧИТ",
            "context": "КОНТЕКСТ",
            "inconclusive": "НЕДОСТАТОЧНО ДАННЫХ",
        }
        lines.extend(["", "ОЦЕНКА ФРАГМЕНТОВ ПО ТЕЗИСАМ"])
        for index, assessment in enumerate(report.passage_assessments, start=1):
            passage = assessment.passage
            lines.append(
                f"{index}. [{labels[assessment.label.value]}] "
                f"{_one_line(passage.page_title, 120) or 'Без заголовка'}"
            )
            lines.append(f"Тезис: {_one_line(assessment.claim_text, 180)}")
            if passage.publisher:
                lines.append(f"Издатель: {_one_line(passage.publisher, 100)}")
            if passage.authors:
                lines.append(f"Автор: {_one_line(', '.join(passage.authors), 120)}")
            if passage.published_at:
                lines.append(f"Дата (метаданные): {_one_line(passage.published_at, 80)}")
            lines.append(f"Фрагмент: «{_one_line(passage.text, 700)}»")
            lines.append(
                f"Лексическое покрытие тезиса: {assessment.lexical_coverage:.2f}; "
                f"метод: {assessment.method}"
            )
            lines.append(f"Почему так: {_one_line(assessment.rationale, 500)}")
            lines.append(_one_line(passage.final_url, 400))

    if report.semantic_assessments or report.semantic_assessment_failures:
        semantic_labels = {
            "supports": "ПОДДЕРЖИВАЕТ",
            "contradicts": "ПРОТИВОРЕЧИТ",
            "context": "КОНТЕКСТ",
            "inconclusive": "НЕДОСТАТОЧНО ДАННЫХ",
        }
        lines.extend(["", "AI-ОЦЕНКА СМЫСЛА ФРАГМЕНТОВ"])
        lines.append(
            "Предварительная интерпретация модели; цитаты сверены с текстом страницы. "
            "Это не итоговый вердикт."
        )
        for semantic_item in report.semantic_assessments:
            lines.append(
                f"• [{semantic_labels[semantic_item.label.value]}] "
                f"{_one_line(semantic_item.passage.page_title, 110)} "
                f"(уверенность модели: {semantic_item.confidence})"
            )
            if semantic_item.quote:
                lines.append(f"  Дословная цитата: «{_one_line(semantic_item.quote, 500)}»")
            lines.append(f"  Обоснование модели: {_one_line(semantic_item.rationale, 350)}")
            lines.append(f"  {_one_line(semantic_item.passage.final_url, 300)}")
        if report.semantic_assessment_failures:
            lines.append(
                f"AI не смог оценить фрагментов: {report.semantic_assessment_failures}; "
                "для них сохранена детерминированная эвристическая оценка."
            )

    if report.claim_evidence_summaries:
        evidence_labels = {
            "supports": "поддерживает",
            "contradicts": "противоречит",
            "context": "контекст",
            "inconclusive": "неопределённо",
        }
        lines.extend(["", "СВОДКА ДОКАЗАТЕЛЬСТВ ПО ТЕЗИСАМ"])
        lines.append(
            "Считаются уникальные URL, а не число фрагментов. Это карта сигналов, "
            "не итоговый вердикт и не подтверждение независимости источников."
        )
        for summary in report.claim_evidence_summaries:
            lines.append(f"Тезис: {_one_line(summary.claim_text, 180)}")
            lines.append(
                f"URL с сигналом: {summary.distinct_sources}; "
                f"поддержка: {summary.supports}; противоречие: {summary.contradicts}; "
                f"контекст: {summary.context}; неопределённо: {summary.inconclusive}."
            )
            lines.append(
                f"Группы с обнаруженной общей основой: {summary.distinct_origin_groups}; "
                f"поддержка: {summary.origin_group_supports}; "
                f"противоречие: {summary.origin_group_contradicts}; "
                f"контекст: {summary.origin_group_context}; "
                f"неопределённо: {summary.origin_group_inconclusive}. "
                "Это не число независимых источников."
            )
            if summary.has_cross_group_conflict:
                lines.append(
                    "⚠️ Противоречащие сигналы обнаружены между группами, "
                    "для которых не выявлена сильная общая публикационная основа. "
                    "Это не доказывает независимость источников; требуется разбор контекста."
                )
            for conflict in summary.conflicts[:3]:
                lines.append("  Возможные причины расхождения (не разрешение конфликта):")
                lines.append(f"    {conflict.explanation}")
                lines.append(f"    За: {_one_line(conflict.supporting_url, 220)}")
                lines.append(f"    Против: {_one_line(conflict.contradicting_url, 220)}")
            for origin_group in summary.origin_groups:
                if len(origin_group.source_urls) < 2:
                    continue
                relation_names = ", ".join(origin_group.relation_types)
                state = (
                    "конфликт сигналов внутри группы"
                    if origin_group.conflict
                    else f"единый сигнал: {origin_group.label}"
                )
                lines.append(
                    f"  Общая публикационная основа ({relation_names}): {state}; "
                    f"URL: {len(origin_group.source_urls)}."
                )
            if summary.same_source_conflicts:
                lines.append(
                    f"Внутренне конфликтующие URL: {summary.same_source_conflicts}; "
                    "они консервативно отнесены к неопределённым."
                )
            for signal in summary.signals:
                publisher = f" — {signal.publisher}" if signal.publisher else ""
                lines.append(
                    f"  • [{evidence_labels.get(signal.label, signal.label)}] "
                    f"{_one_line(signal.source_title, 100)}{_one_line(publisher, 70)}"
                )
                lines.append(f"    {_one_line(signal.source_url, 300)}")

    page_by_url = {page.requested_url: page for page in report.pages}
    lines.extend(["", "ИСТОЧНИКИ ПО РЕЛЕВАНТНОСТИ"])
    for index, item in enumerate(report.ranked_sources, start=1):
        source = item.source
        title = _one_line(source.title, 120) or "Без заголовка"
        publisher = f" — {source.publisher}" if source.publisher else ""
        lines.extend(
            [
                "",
                f"{index}. [{source.provider}] {title}{_one_line(publisher, 100)}",
                f"Релевантность ({item.method.upper()}): {item.score:.3f}",
                _one_line(source.url, 400),
            ]
        )
        page = page_by_url.get(source.url)
        if page is not None:
            classification = classify_source(
                url=page.final_url,
                title=page.title or source.title,
                publisher=page.publisher or source.publisher,
                text=page.text,
            )
            category_labels = {
                "dataset_candidate": "кандидат на набор данных / статистический источник",
                "research_publication_candidate": "кандидат на научную публикацию",
                "official_document_candidate": "кандидат на официальный документ",
                "unknown": "тип не определён",
            }
            lines.append(
                "Тип источника (эвристика): "
                + category_labels.get(classification.category, classification.category)
                + (
                    "; возможный первичный материал — требует проверки"
                    if classification.primary_candidate
                    else ""
                )
            )
            if classification.signals:
                lines.append("Сигналы: " + ", ".join(classification.signals))
            source_fits = [
                fit for fit in report.claim_source_fits if fit.source_url == page.final_url
            ]
            if source_fits:
                role_labels = {
                    "potential_primary_record": "ВОЗМОЖНЫЙ ПЕРВИЧНЫЙ ДОКУМЕНТ",
                    "research_evidence_candidate": "КАНДИДАТ НА ИССЛЕДОВАТЕЛЬСКОЕ ДОКАЗАТЕЛЬСТВО",
                    "relevant_source": "РЕЛЕВАНТНЫЙ ВТОРИЧНЫЙ ИСТОЧНИК",
                    "context_candidate": "КОНТЕКСТНЫЙ ИСТОЧНИК",
                    "weak_claim_match": "СЛАБАЯ СВЯЗЬ С ТЕЗИСОМ",
                    "critical_detail_mismatch": "НЕСОВПАДЕНИЕ КРИТИЧЕСКИХ ДЕТАЛЕЙ",
                }
                lines.append("Роль относительно тезисов (эвристика):")
                for fit in source_fits[:5]:
                    lines.append(
                        f"• [{role_labels.get(fit.role, fit.role)}] "
                        f"{_one_line(fit.claim_text, 150)} "
                        f"(покрытие: {fit.lexical_coverage:.2f})"
                    )
                    lines.append(f"  {_one_line(fit.explanation, 260)}")
                    scope_labels = {
                        True: "совпадает",
                        False: "не совпадает",
                        None: "не установлен",
                    }
                    lines.append(
                        "  Область тезиса (эвристика): период — "
                        f"{scope_labels[fit.temporal_scope_match]}; популяция — "
                        f"{scope_labels[fit.population_scope_match]}; числа/единицы — "
                        f"{scope_labels[fit.numeric_details_match]}; география — "
                        f"{scope_labels[fit.geographic_scope_match]}; дизайн исследования — "
                        f"{scope_labels[fit.study_design_match]}; размер выборки — "
                        f"{scope_labels[fit.sample_size_match]}; метод сбора данных — "
                        f"{scope_labels[fit.data_collection_method_match]}."
                    )
                    if fit.methodology_signals:
                        lines.append(
                            "  Маркеры методологии в фрагменте: "
                            + ", ".join(fit.methodology_signals)
                            + " (наличие маркеров не подтверждает качество методологии)."
                        )
                    lines.append(
                        "  Метаданные страницы: автор — "
                        f"{'указан' if fit.author_metadata_present else 'не указан'}; "
                        "дата публикации — "
                        f"{'указана' if fit.publication_date_present else 'не указана'}."
                    )
            if page.title:
                lines.append(f"Заголовок страницы: {_one_line(page.title, 120)}")
            if page.authors:
                lines.append(f"Автор: {_one_line(', '.join(page.authors), 120)}")
            if page.published_at:
                lines.append(f"Дата публикации (метаданные): {_one_line(page.published_at, 80)}")
            if page.publisher:
                lines.append(f"Издатель (метаданные): {_one_line(page.publisher, 100)}")
            if page.canonical_url and page.canonical_url != page.final_url:
                lines.append(f"Canonical URL: {_one_line(page.canonical_url, 300)}")
            if page.language:
                lines.append(f"Язык страницы: {_one_line(page.language, 35)}")
            if page.description:
                lines.append(f"Описание: {_one_line(page.description, 180)}")
            if page.citations:
                lines.append(
                    f"Явных ссылок на документы и материалы в статье: {len(page.citations)}"
                )
                for citation in page.citations[:3]:
                    label = _one_line(citation.label, 80) or "Без подписи"
                    lines.append(f"  · {label}: {_one_line(citation.url, 250)}")
            excerpt = _one_line(page.text, 400)
            if excerpt:
                lines.append(f"Извлечённый текст: {excerpt}")
        else:
            snippet = _one_line(source.content, 220)
            if snippet:
                lines.append(f"Сниппет поиска (не проверен): {snippet}")

    lines.extend(
        [
            "",
            "Классификация фрагментов — узкая эвристика по лексическому совпадению "
            "и явному отрицанию. Она не понимает смысл на уровне человека, не проверяет "
            "источники и не формирует общий вердикт.",
        ]
    )
    return "\n".join(lines)[:3900]


def _single_http_url(value: str) -> str | None:
    """Recognize a standalone HTTP(S) URL."""
    candidate = value.strip().strip("<>")
    parsed = urlsplit(candidate)
    if (
        candidate == value.strip()
        and parsed.scheme in {"http", "https"}
        and parsed.hostname
        and not any(char.isspace() for char in candidate)
    ):
        return candidate
    return None


def _is_public_http_url(value: str) -> bool:
    parsed = urlsplit(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname)


def _deduplicate_sources(results: list[SearchResult]) -> list[SearchResult]:
    """Keep the first provider result for each normalized URL."""
    unique: list[SearchResult] = []
    seen: set[str] = set()
    for result in results:
        key = normalize_source_url(result.url) or result.url
        if key not in seen:
            seen.add(key)
            unique.append(result)
    return unique


def _one_line(value: str, limit: int) -> str:
    normalized = " ".join(value.split())
    return normalized[:limit] + ("…" if len(normalized) > limit else "")


def _format_claims(claims: tuple[Claim, ...]) -> str:
    """Render extracted segments as tentative analysis, never as validated facts."""
    if not claims:
        return "Проверяемые утверждения не выделены автоматически.\n\n"
    lines = [
        "ПРЕДВАРИТЕЛЬНО ВЫДЕЛЕННЫЕ ТЕЗИСЫ",
        "Это черновое разбиение текста, а не подтверждение его содержания.",
    ]
    for index, claim in enumerate(claims, start=1):
        marker = "кандидат на проверку" if claim.checkable else "нужна интерпретация"
        lines.append(f"{index}. [{claim.kind.value}; {marker}] {claim.text}")
        lines.append(f"   {claim.note}")
    return "\n".join(lines) + "\n\n"
