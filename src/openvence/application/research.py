"""Search-first research use case with bounded source-page retrieval."""

from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit

import httpx

from openvence.providers.search.freenewsapi import FreeNewsAPIError
from openvence.providers.search.google_news import GoogleNewsError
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
class ResearchReport:
    """Search leads and successfully retrieved page documents."""

    submitted_text: str
    status: str
    sources: tuple[SearchResult, ...] = ()
    pages: tuple[PageDocument, ...] = ()
    pages_failed: int = 0
    query_was_truncated: bool = False


class ResearchService:
    """Run primary and optional secondary search without issuing a verdict."""

    def __init__(
        self,
        search: WebSearch | None,
        max_results: int = 5,
        search_depth: str = "basic",
        page_fetcher: SafePageFetcher | None = None,
        secondary_search: WebSearch | None = None,
        tertiary_search: WebSearch | None = None,
    ) -> None:
        self._search = search
        self._secondary_search = secondary_search
        self._tertiary_search = tertiary_search
        self._max_results = max_results
        self._search_depth = search_depth
        self._page_fetcher = page_fetcher

    async def check(self, submitted_text: str) -> ResearchReport:
        """Search a statement and retrieve a bounded set of candidate pages."""
        text = submitted_text.strip()
        if not text:
            raise ValueError("submitted text must not be empty")
        if len(text) > MAX_INPUT_CHARS:
            raise ValueError(f"submitted text must be at most {MAX_INPUT_CHARS} characters")
        if all(
            provider is None
            for provider in (self._search, self._secondary_search, self._tertiary_search)
        ):
            return ResearchReport(submitted_text=text, status="search_unavailable")

        query = text[:MAX_QUERY_CHARS]
        results: list[SearchResult] = []
        search_failed = False
        for provider in (self._search, self._secondary_search, self._tertiary_search):
            if provider is None:
                continue
            try:
                results.extend(
                    await provider.search(
                        query,
                        max_results=self._max_results,
                        search_depth=self._search_depth,
                    )
                )
            except (TavilyAPIError, FreeNewsAPIError, GoogleNewsError, httpx.HTTPError):
                search_failed = True

        safe_results = _deduplicate_sources(
            [result for result in results if _is_public_http_url(result.url)]
        )
        if not safe_results:
            status = "search_failed" if search_failed else "no_results"
            return ResearchReport(
                submitted_text=text,
                status=status,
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

        return ResearchReport(
            submitted_text=text,
            status="sources_found",
            sources=tuple(safe_results),
            pages=tuple(pages),
            pages_failed=pages_failed,
            query_was_truncated=len(text) > MAX_QUERY_CHARS,
        )


def format_report(report: ResearchReport) -> str:
    """Render a concise report without claiming evidence evaluation or a verdict."""
    if report.status == "search_unavailable":
        return (
            "Openvence пока не может выполнить веб-поиск: не настроен ни один "
            "поисковый API key.\n\n"
            "Текст получен, но никаких выводов о его достоверности не сделано."
        )
    if report.status == "search_failed":
        return (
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
        return message

    lines = [
        f"Поиск завершён: найдено источников-кандидатов — {len(report.sources)}.",
        f"Страниц успешно загружено: {len(report.pages)}; "
        f"не удалось загрузить: {report.pages_failed}.",
        "",
        "Важно: загрузка страницы ещё не означает подтверждение утверждения. "
        "Openvence пока не оценивает доказательства и не выносит вердикт.",
    ]
    if report.query_was_truncated:
        lines.append("Поисковый запрос ограничен первыми 500 символами сообщения.")
    page_by_url = {page.requested_url: page for page in report.pages}
    for index, source in enumerate(report.sources, start=1):
        title = _one_line(source.title, 120) or "Без заголовка"
        publisher = f" — {source.publisher}" if source.publisher else ""
        lines.extend(
            [
                "",
                f"{index}. [{source.provider}] {title}{_one_line(publisher, 100)}",
                _one_line(source.url, 400),
            ]
        )
        page = page_by_url.get(source.url)
        if page is not None:
            if page.title:
                lines.append(f"Заголовок страницы: {_one_line(page.title, 120)}")
            excerpt = _one_line(page.text, 500)
            if excerpt:
                lines.append(f"Извлечённый текст: {excerpt}")
        else:
            snippet = _one_line(source.content, 220)
            if snippet:
                lines.append(f"Сниппет поиска (не проверен): {snippet}")
    lines.extend(
        [
            "",
            "Следующий этап: выделить проверяемые тезисы и сопоставить "
            "подтверждающие и опровергающие данные.",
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
