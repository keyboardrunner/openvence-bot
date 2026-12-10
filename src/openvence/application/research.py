"""Search, retrieve, enrich, group, and locally rank candidate sources."""

from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit

import httpx

from openvence.processing.assessment import PassageAssessment, assess_passages
from openvence.processing.claims import Claim, extract_claims
from openvence.processing.clustering import StoryGroup, group_related_stories
from openvence.processing.evidence import CandidatePassage, extract_candidate_passages
from openvence.processing.query_planner import plan_claim_searches
from openvence.processing.ranking import RankedSource, rank_sources
from openvence.providers.search.freenewsapi import FreeNewsAPIError
from openvence.providers.search.google_news import GoogleNewsError
from openvence.providers.search.publisher_rss import PublisherRSSError
from openvence.providers.search.tavily import SearchResult, TavilyAPIError
from openvence.providers.web.page_fetcher import PageDocument, PageFetchError

MAX_INPUT_CHARS = 2000
MAX_QUERY_CHARS = 500


class PageFetcher(Protocol):
    """Bounded public-page retrieval contract for the application layer."""

    async def fetch(self, url: str) -> PageDocument:
        """Fetch one public page and return extracted text plus provenance."""


class ClaimAnalyzer(Protocol):
    """Optional AI-assisted claim extraction contract."""

    async def analyze(self, source_text: str) -> tuple[Claim, ...]:
        """Return source-grounded candidate claims."""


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
class ClaimSearchTrace:
    """Search outcomes for one query direction; results remain unassessed leads."""

    claim_text: str
    direction: str
    query: str
    sources: tuple[SearchResult, ...] = ()


@dataclass(frozen=True)
class ResearchReport:
    """Search leads, fetched pages, metadata, event groups, and local relevance ranks."""

    submitted_text: str
    status: str
    claims: tuple[Claim, ...] = ()
    search_traces: tuple[ClaimSearchTrace, ...] = ()
    sources: tuple[SearchResult, ...] = ()
    pages: tuple[PageDocument, ...] = ()
    ranked_sources: tuple[RankedSource, ...] = ()
    story_groups: tuple[StoryGroup, ...] = ()
    candidate_passages: tuple[CandidatePassage, ...] = ()
    passage_assessments: tuple[PassageAssessment, ...] = ()
    pages_failed: int = 0
    query_was_truncated: bool = False
    input_url: str | None = None
    ai_claim_analysis_used: bool = False
    ai_claim_analysis_fallback: bool = False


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

    async def check(self, submitted_text: str) -> ResearchReport:
        """Search a statement, fetch bounded pages, then enrich and rank candidates."""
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
        if self._claim_analyzer is not None:
            try:
                ai_claims = await self._claim_analyzer.analyze(analysis_text)
                if ai_claims:
                    claims = ai_claims
                    ai_claim_analysis_used = True
                else:
                    ai_claim_analysis_fallback = True
            except Exception:
                # Search and deterministic extraction continue if the optional
                # model provider is unavailable or returns an invalid response.
                ai_claim_analysis_fallback = True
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
            )

        plans = plan_claim_searches(claims)
        query_jobs: list[tuple[str, str, str]] = []
        for plan in plans:
            query_jobs.append((plan.claim.text, "neutral", plan.neutral))
            query_jobs.append((plan.claim.text, "counter", plan.counter))
        if not query_jobs:
            query_jobs.append(("", "general", analysis_text[:MAX_QUERY_CHARS]))

        results: list[SearchResult] = []
        traces: list[ClaimSearchTrace] = []
        search_failed = False
        for claim_text, direction, query in query_jobs:
            query_results: list[SearchResult] = []
            for provider in providers:
                try:
                    query_results.extend(
                        await provider.search(
                            query,
                            max_results=self._max_results,
                            search_depth=self._search_depth,
                        )
                    )
                except (
                    TavilyAPIError,
                    FreeNewsAPIError,
                    GoogleNewsError,
                    PublisherRSSError,
                    httpx.HTTPError,
                ):
                    search_failed = True
            results.extend(query_results)
            traces.append(
                ClaimSearchTrace(
                    claim_text=claim_text,
                    direction=direction,
                    query=query,
                    sources=tuple(item for item in query_results if _is_public_http_url(item.url)),
                )
            )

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

        ranked = rank_sources(
            analysis_text,
            safe_results,
            pages,
            method=self._ranking_method,
        )
        groups = group_related_stories(ranked)
        passages = extract_candidate_passages(claims, ranked, pages)
        assessments = assess_passages(claims, passages)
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
            pages_failed=pages_failed,
            query_was_truncated=len(analysis_text) > MAX_QUERY_CHARS,
            input_url=input_url,
            ai_claim_analysis_used=ai_claim_analysis_used,
            ai_claim_analysis_fallback=ai_claim_analysis_fallback,
        )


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


def format_report(report: ResearchReport) -> str:
    """Render enriched source leads while explicitly withholding truth judgments."""
    if report.status == "search_unavailable":
        return (
            _format_claims(report.claims)
            + _claim_analysis_note(report)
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
        parsed = urlsplit(result.url)
        key = (
            f"{parsed.scheme.lower()}://{(parsed.hostname or '').lower()}{parsed.path.rstrip('/')}"
        )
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
