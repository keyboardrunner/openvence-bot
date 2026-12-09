"""Integration tests for passage extraction in the research service."""

from openvence.application.research import ResearchService, format_report
from openvence.providers.search.tavily import SearchResult
from openvence.providers.web.page_fetcher import PageDocument


class FakeSearch:
    async def search(
        self,
        query: str,
        max_results: int = 5,
        search_depth: str = "basic",
    ) -> list[SearchResult]:
        return [
            SearchResult(
                title="Council budget",
                url="https://example.org/budget",
                content="The council approved its annual budget.",
                publisher="Example News",
            )
        ]


class FakePageFetcher:
    async def fetch(self, url: str) -> PageDocument:
        return PageDocument(
            requested_url=url,
            final_url=url,
            status_code=200,
            content_type="text/html",
            title="Council budget decision",
            text=(
                "The council met on Monday. "
                "The council approved a budget of 12 million euros. "
                "The vote was unanimous."
            ),
            authors=("Jane Doe",),
            published_at="2026-12-10",
            publisher="Example News",
        )


async def test_research_report_contains_candidate_passages() -> None:
    service = ResearchService(
        FakeSearch(),
        page_fetcher=FakePageFetcher(),  # type: ignore[arg-type]
    )

    report = await service.check("The council approved a budget of 12 million euros.")

    assert report.status == "sources_found"
    assert len(report.candidate_passages) == 1
    passage = report.candidate_passages[0]
    assert "12 million euros" in passage.text
    assert passage.authors == ("Jane Doe",)
    rendered = format_report(report)
    assert "ОЦЕНКА ФРАГМЕНТОВ ПО ТЕЗИСАМ" in rendered
    assert "[ПОДДЕРЖИВАЕТ]" in rendered
    assert "предварительный сигнал" in rendered
