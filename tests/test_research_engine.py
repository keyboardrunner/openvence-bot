"""Tests for bounded, claim-directed research orchestration."""

import pytest

from openvence.processing.claims import Claim, ClaimKind
from openvence.processing.research_engine import (
    SearchBudget,
    run_independent_search,
)
from openvence.providers.search.tavily import SearchResult


class FakeProvider:
    def __init__(self, name: str, results: list[SearchResult]) -> None:
        self.name = name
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


class BrokenProvider:
    async def search(
        self,
        query: str,
        max_results: int = 5,
        search_depth: str = "basic",
    ) -> list[SearchResult]:
        raise RuntimeError("provider unavailable")


@pytest.mark.asyncio
async def test_runs_neutral_and_counter_search_across_providers() -> None:
    claim = Claim("The central bank raised rates yesterday.", ClaimKind.FACTUAL, True, "")
    a = FakeProvider(
        "A",
        [SearchResult(title="A", url="https://a.example/story", content="lead")],
    )
    b = FakeProvider(
        "B",
        [SearchResult(title="B", url="https://b.example/story", content="lead")],
    )

    result = await run_independent_search(
        claims=(claim,),
        source_text=claim.text,
        providers=(a, b),
    )

    assert result.provider_calls == 4
    assert result.failed_calls == 0
    assert [trace.direction for trace in result.traces] == ["neutral", "counter"]
    assert len(result.sources) == 2
    assert "correction" in b.queries[1]


@pytest.mark.asyncio
async def test_deduplicates_same_url_but_keeps_provider_trace() -> None:
    claim = Claim("A factual event happened yesterday.", ClaimKind.FACTUAL, True, "")
    a = FakeProvider(
        "A",
        [
            SearchResult(
                title="A",
                url="https://news.example/story?utm=x",
                content="lead",
            )
        ],
    )
    b = FakeProvider(
        "B",
        [
            SearchResult(
                title="B",
                url="https://news.example/story",
                content="lead",
                provider="B",
            )
        ],
    )

    result = await run_independent_search(claims=(claim,), source_text=claim.text, providers=(a, b))

    assert len(result.sources) == 1
    assert len(result.traces[0].sources) == 2
    assert result.sources[0].provider == "Tavily"


@pytest.mark.asyncio
async def test_budget_caps_provider_calls_and_reports_exhaustion() -> None:
    claim = Claim("A factual event happened yesterday.", ClaimKind.FACTUAL, True, "")
    a = FakeProvider("A", [])
    b = FakeProvider("B", [])
    result = await run_independent_search(
        claims=(claim,),
        source_text=claim.text,
        providers=(a, b),
        budget=SearchBudget(max_provider_calls=1, max_results_per_provider_call=2),
    )

    assert result.provider_calls == 1
    assert result.budget_exhausted is True
    assert len(a.queries) + len(b.queries) == 1


@pytest.mark.asyncio
async def test_provider_failure_does_not_stop_other_searches() -> None:
    claim = Claim("A factual event happened yesterday.", ClaimKind.FACTUAL, True, "")
    good = FakeProvider(
        "Good",
        [
            SearchResult(
                title="Good",
                url="https://good.example/",
                content="lead",
            )
        ],
    )
    result = await run_independent_search(
        claims=(claim,),
        source_text=claim.text,
        providers=(BrokenProvider(), good),
    )

    assert result.failed_calls == 2
    assert result.provider_calls == 4
    assert len(result.sources) == 1


@pytest.mark.asyncio
async def test_skips_unsafe_urls_from_provider_results() -> None:
    result = await run_independent_search(
        claims=(),
        source_text="A factual statement happened.",
        providers=(
            FakeProvider(
                "Unsafe",
                [SearchResult(title="bad", url="javascript:alert(1)", content="x")],
            ),
        ),
    )
    assert result.sources == ()



@pytest.mark.asyncio
async def test_uses_supplied_search_plan_instead_of_deterministic_queries() -> None:
    from openvence.processing.query_planner import ClaimQueries

    claim = Claim("The central bank raised rates yesterday.", ClaimKind.FACTUAL, True, "")
    provider = FakeProvider("A", [])
    custom = ClaimQueries(
        claim=claim,
        neutral="central bank official rate decision yesterday",
        counter="central bank rate decision correction yesterday",
    )

    result = await run_independent_search(
        claims=(claim,),
        source_text=claim.text,
        providers=(provider,),
        plans=(custom,),
    )

    assert [trace.query for trace in result.traces] == [custom.neutral, custom.counter]
    assert provider.queries == [custom.neutral, custom.counter]
