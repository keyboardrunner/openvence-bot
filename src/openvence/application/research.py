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
from openvence.providers.web.page_fetcher import PageDocument, PageFetchError, SafePageFetcher

MAX_INPUT_CHARS = 2000
MAX_QUERY_CHARS = 500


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


class ResearchService:
    """Run provider search and deterministic local processing without a verdict."""

    def __init__(
        self,
        search: WebSearch | None,
        max_results: int = 5,
        search_depth: str = "basic",
        page_fetcher: SafePageFetcher | None = None,
        secondary_search: WebSearch | None = None,
        tertiary_search: WebSearch | None = None,
        quaternary_search: WebSearch | None = None,
        ranking_method: str = "bm25",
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

    async def check(self, submitted_text: str) -> ResearchReport:
        """Search a statement, fetch bounded pages, then enrich and rank candidates."""
        text = submitted_text.strip()
        if not text:
            raise ValueError("submitted text must not be empty")
        if len(text) > MAX_INPUT_CHARS:
            raise ValueError(f"submitted text must be at most {MAX_INPUT_CHARS} characters")
        claims = extract_claims(text)
        if all(
            provider is None
            for provider in (
                self._search,
                self._secondary_search,
                self._tertiary_search,
                self._quaternary_search,
            )
        ):
            return ResearchReport(submitted_text=text, status="search_unavailable", claims=claims)

        plans = plan_claim_searches(claims)
        query_jobs: list[tuple[str, str, str]] = []
        for plan in plans:
            query_jobs.append((plan.claim.text, "neutral", plan.neutral))
            query_jobs.append((plan.claim.text, "counter", plan.counter))
        if not query_jobs:
            query_jobs.append(("", "general", text[:MAX_QUERY_CHARS]))

        results: list[SearchResult] = []
        traces: list[ClaimSearchTrace] = []
        search_failed = False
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
                query_was_truncated=len(text) > MAX_QUERY_CHARS,
            )

        pages: list[PageDocument] = []
        pages_failed = 0
        if self._page_fetcher is not None:
            for source in safe_results:
                try:
                    pages.append(await self._page_fetcher.fetch(source.url))
                except (PageFetchError, ValueError, httpx.HTTPError):
                    pages_failed += 1

        ranked = rank_sources(
            text,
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
            query_was_truncated=len(text) > MAX_QUERY_CHARS,
        )


def format_report(report: ResearchReport) -> str:
    """Render enriched source leads while explicitly withholding truth judgments."""
    if report.status == "search_unavailable":
        return _format_claims(report.claims) + (
            "Openvence пока не может выполнить веб-поиск: не настроен ни один "
            "поисковый API key.\n\n"
            "Текст получен, но никаких выводов о его достоверности не сделано."
        )
    if report.status == "search_failed":
        return _format_claims(report.claims) + (
            "Не удалось выполнить поиск в открытом вебе. Попробуй позже.\n\n"
            "Вердикт не вынесен; источники не проверены."
        )
    if report.status == "no_results":
        message = (
            "Поиск завершён: подходящих результатов не найдено.\n\n"
            "Это не означает, что утверждение ложно. Вердикт: не установлен."
        )
        if report.query_was_truncated:
            message += "\nПоисковый запрос ограничен первыми 500 символами сообщения."
        return _format_claims(report.claims) + message

    lines = [
        _format_claims(report.claims).rstrip(),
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
