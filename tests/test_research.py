"""Tests for the LLM-free search-first research flow."""

import pytest

from openvence.application.research import ResearchService, format_report
from openvence.providers.search.tavily import SearchResult


class FakeSearch:
    def __init__(self, results: list[SearchResult]) -> None:
        self.results = results
        self.queries: list[str] = []

    async def search(
        self,
        query: str,
        max_results: int = 5,
        search_depth: str = "basic",
    ) -> list[SearchResult]:
        self.queries.append(query)
        return self.results[:max_results]


@pytest.mark.asyncio
async def test_research_returns_search_leads_without_verdict() -> None:
    search = FakeSearch(
        [SearchResult(title="Public data", url="https://example.org/data", content="A result")]
    )
    report = await ResearchService(search).check("A factual statement")

    assert report.status == "sources_found"
    assert len(report.sources) == 1
    rendered = format_report(report)
    assert "не оценивает доказательства" in rendered
    assert "вердикт" in rendered.lower()
    assert "https://example.org/data" in rendered


@pytest.mark.asyncio
async def test_research_filters_non_http_source_urls() -> None:
    search = FakeSearch(
        [SearchResult(title="Unsafe", url="javascript:alert(1)", content="Untrusted content")]
    )
    report = await ResearchService(search).check("A statement")
    assert report.status == "no_results"


@pytest.mark.asyncio
async def test_research_uses_bounded_query() -> None:
    search = FakeSearch([])
    report = await ResearchService(search).check("x" * 700)
    assert len(search.queries[0]) == 500
    assert report.query_was_truncated is True
    assert "ограничен первыми 500 символами" in format_report(report)


@pytest.mark.asyncio
async def test_research_without_provider_does_not_fail() -> None:
    report = await ResearchService(None).check("A statement")
    assert report.status == "search_unavailable"
    assert "поисковый API key" in format_report(report)


@pytest.mark.asyncio
async def test_research_combines_and_deduplicates_secondary_sources() -> None:
    primary = FakeSearch(
        [SearchResult(title="Primary", url="https://example.org/story", content="Lead")]
    )
    secondary = FakeSearch(
        [
            SearchResult(
                title="Duplicate",
                url="https://example.org/story",
                content="Other lead",
                provider="FreeNewsAPI",
            ),
            SearchResult(
                title="Additional",
                url="https://news.example/story",
                content="News lead",
                provider="FreeNewsAPI",
            ),
        ]
    )
    report = await ResearchService(primary, secondary_search=secondary).check("A factual claim")

    assert report.status == "sources_found"
    assert len(report.sources) == 2
    assert report.sources[0].provider == "Tavily"
    assert report.sources[1].provider == "FreeNewsAPI"
    assert "[FreeNewsAPI]" in format_report(report)


@pytest.mark.asyncio
async def test_research_rejects_empty_and_oversized_input() -> None:
    service = ResearchService(None)
    with pytest.raises(ValueError, match="must not be empty"):
        await service.check("  ")
    with pytest.raises(ValueError, match="at most 2000"):
        await service.check("x" * 2001)
