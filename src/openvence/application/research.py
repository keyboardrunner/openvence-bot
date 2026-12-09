"""Search-first research use case that does not require an LLM."""

from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit

import httpx

from openvence.providers.search.tavily import SearchResult, TavilyAPIError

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
    """Honest search outcome; search results are leads, not verified evidence."""

    submitted_text: str
    status: str
    sources: tuple[SearchResult, ...] = ()
    query_was_truncated: bool = False


class ResearchService:
    """Run a bounded web search without pretending to perform fact verification."""

    def __init__(
        self,
        search: WebSearch | None,
        max_results: int = 5,
        search_depth: str = "basic",
    ) -> None:
        self._search = search
        self._max_results = max_results
        self._search_depth = search_depth

    async def check(self, submitted_text: str) -> ResearchReport:
        """Search for a submitted statement and return source leads with limitations."""
        text = submitted_text.strip()
        if not text:
            raise ValueError("submitted text must not be empty")
        if len(text) > MAX_INPUT_CHARS:
            raise ValueError(f"submitted text must be at most {MAX_INPUT_CHARS} characters")
        if self._search is None:
            return ResearchReport(submitted_text=text, status="search_unavailable")

        query = text[:MAX_QUERY_CHARS]
        try:
            results = await self._search.search(
                query,
                max_results=self._max_results,
                search_depth=self._search_depth,
            )
        except (TavilyAPIError, httpx.HTTPError):
            return ResearchReport(submitted_text=text, status="search_failed")

        safe_results = tuple(result for result in results if _is_public_http_url(result.url))
        return ResearchReport(
            submitted_text=text,
            status="sources_found" if safe_results else "no_results",
            sources=safe_results,
            query_was_truncated=len(text) > MAX_QUERY_CHARS,
        )


def format_report(report: ResearchReport) -> str:
    """Render a concise Telegram-safe report without issuing a verdict."""
    if report.status == "search_unavailable":
        return (
            "Openvence пока не может выполнить веб-поиск: TAVILY_API_KEY не настроен.\n\n"
            "Текст получен, но никаких выводов о его достоверности не сделано."
        )
    if report.status == "search_failed":
        return (
            "Не удалось выполнить поиск в открытом вебе. Попробуй позже.\n\n"
            "Вердикт не вынесен; источники не проверены."
        )
    if report.status == "no_results":
        truncation_note = (
            "\\nПоисковый запрос ограничен первыми 500 символами сообщения."
            if report.query_was_truncated
            else ""
        )
        return (
            "Поиск завершён: подходящих результатов не найдено.\\n\\n"
            "Это не означает, что утверждение ложно. Вердикт: не установлен."
            + truncation_note
        )

    lines = [
        f"Предварительный поиск: найдено источников-кандидатов — {len(report.sources)}.",
        "",
        "Важно: это результаты поиска, а не подтверждённые доказательства. "
        "Openvence пока не проверяет содержание страниц и не выносит вердикт.",
    ]
    if report.query_was_truncated:
        lines.append("Поисковый запрос ограничен первыми 500 символами сообщения.")
    for index, source in enumerate(report.sources, start=1):
        title = _one_line(source.title, 140) or "Без заголовка"
        snippet = _one_line(source.content, 260)
        lines.extend(["", f"{index}. {title}", _one_line(source.url, 500)])
        if snippet:
            lines.append(snippet)
    lines.extend(
        ["", "Следующий этап: открыть источники, проверить контекст и сопоставить данные."]
    )
    return "\n".join(lines)[:3900]


def _is_public_http_url(value: str) -> bool:
    parsed = urlsplit(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname)


def _one_line(value: str, limit: int) -> str:
    normalized = " ".join(value.split())
    return normalized[:limit] + ("…" if len(normalized) > limit else "")
