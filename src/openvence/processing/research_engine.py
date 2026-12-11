"""Bounded orchestration for independent, claim-directed web search.

This engine coordinates existing providers. It does not treat provider count,
publisher count, ranking, or duplicate removal as evidence of independence.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit

from openvence.processing.claims import Claim
from openvence.processing.provenance import normalize_source_url
from openvence.processing.query_planner import ClaimQueries, plan_claim_searches
from openvence.providers.search.tavily import SearchResult


class SearchProvider(Protocol):
    """Common search contract consumed by the research orchestrator."""

    async def search(
        self,
        query: str,
        max_results: int = 5,
        search_depth: str = "basic",
    ) -> list[SearchResult]:
        """Return normalized candidate sources for one query."""
        ...


@dataclass(frozen=True)
class SearchTrace:
    """One bounded query direction and the provider leads it returned."""

    claim_text: str
    direction: str
    query: str
    sources: tuple[SearchResult, ...] = ()


@dataclass(frozen=True)
class SearchBudget:
    """Hard upper bounds for one research run."""

    max_provider_calls: int = 24
    max_results_per_provider_call: int = 5


@dataclass(frozen=True)
class SearchExecution:
    """Search output plus operational trace; no truth or independence score."""

    traces: tuple[SearchTrace, ...]
    sources: tuple[SearchResult, ...]
    provider_calls: int
    failed_calls: int
    budget_exhausted: bool


async def run_independent_search(
    *,
    claims: tuple[Claim, ...],
    source_text: str,
    providers: tuple[SearchProvider, ...],
    search_depth: str = "basic",
    budget: SearchBudget = SearchBudget(),
    plans: tuple[ClaimQueries, ...] | None = None,
) -> SearchExecution:
    """Run neutral and counter-searches across providers within a fixed budget."""
    if budget.max_provider_calls < 1 or budget.max_results_per_provider_call < 1:
        raise ValueError("search budget limits must be positive")

    search_plans = plans if plans is not None else plan_claim_searches(claims)
    tasks: list[tuple[str, str, str]] = []
    for plan in search_plans:
        tasks.extend(
            (
                (plan.claim.text, "neutral", plan.neutral),
                (plan.claim.text, "counter", plan.counter),
            )
        )
    if not tasks:
        tasks.append(("", "general", source_text[:500]))

    traces: list[SearchTrace] = []
    unique_sources: list[SearchResult] = []
    seen_urls: set[str] = set()
    calls = 0
    failures = 0
    exhausted = False

    for claim_text, direction, query in tasks:
        query_sources: list[SearchResult] = []
        for provider in providers:
            if calls >= budget.max_provider_calls:
                exhausted = True
                break
            calls += 1
            try:
                found = await provider.search(
                    query,
                    max_results=budget.max_results_per_provider_call,
                    search_depth=search_depth,
                )
            except Exception:
                failures += 1
                continue
            for result in found:
                if not _is_http_url(result.url):
                    continue
                query_sources.append(result)
                key = _normalized_url_key(result.url)
                if key not in seen_urls:
                    seen_urls.add(key)
                    unique_sources.append(result)
        traces.append(
            SearchTrace(
                claim_text=claim_text,
                direction=direction,
                query=query,
                sources=tuple(query_sources),
            )
        )
        if exhausted:
            break

    return SearchExecution(
        traces=tuple(traces),
        sources=tuple(unique_sources),
        provider_calls=calls,
        failed_calls=failures,
        budget_exhausted=exhausted,
    )


def _is_http_url(value: str) -> bool:
    parsed = urlsplit(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname)


def _normalized_url_key(value: str) -> str:
    return normalize_source_url(value) or value
