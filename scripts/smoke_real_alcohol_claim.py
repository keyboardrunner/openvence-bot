"""Bounded live research smoke test for the public alcohol-pricing Telegram post.

Uses one public post, up to four AI-extracted claims, one search provider,
up to eight searches, two results per search, and at most three Polza calls.
Retrieved pages—not model knowledge—are the only evidence supplied to synthesis.
"""

from __future__ import annotations

import asyncio
import sys

from openvence.application.research import ResearchService
from openvence.config import get_settings
from openvence.processing.claims import Claim
from openvence.providers.llm.claim_analyzer import PolzaClaimAnalyzer
from openvence.providers.llm.fact_checker import PolzaFactChecker
from openvence.providers.llm.polza import PolzaAPIError, PolzaClient
from openvence.providers.llm.search_planner import PolzaSearchPlanner
from openvence.providers.search.tavily import SearchResult, TavilyWebSearch
from openvence.providers.web.page_fetcher import SafePageFetcher

POST_TEXT = (
    "В Госдуме поддержали повышение минимальных цен на крепкий алкоголь. "
    "Уже с января 2027 года стоимость полулитровой бутылки водки может вырасти "
    "до 439 рублей, бренди — до 639 рублей, коньяка и виски — до 789 рублей. "
    "Депутат Султан Хамзаев выступил за введение заградительных цен на крепкие "
    "напитки, назвав доступность спиртного одной из причин его высокого потребления. "
    "По его словам, в России исторически складывались ситуации, когда алкоголь "
    "стоил дешевле некоторых продуктов питания, в частности молока."
)


class CappedSearch:
    """Keep the real-provider search run to two leads per query."""

    def __init__(self, provider: TavilyWebSearch) -> None:
        self._provider = provider

    async def search(
        self,
        query: str,
        max_results: int = 5,
        search_depth: str = "basic",
    ) -> list[SearchResult]:
        results = await self._provider.search(
            query,
            max_results=min(max_results, 2),
            search_depth=search_depth,
        )
        return results[:2]


class ThreeClaimAnalyzer:
    """Use AI extraction but cap the live case to four independently searchable claims."""

    def __init__(self, analyzer: PolzaClaimAnalyzer) -> None:
        self._analyzer = analyzer

    async def analyze(self, source_text: str) -> tuple[Claim, ...]:
        return (await self._analyzer.analyze(source_text))[:4]


async def run() -> int:
    settings = get_settings()
    if settings.polza_api_key is None or settings.tavily_api_key is None:
        print("FAIL: POLZA_API_KEY and TAVILY_API_KEY must both be configured.")
        return 2

    client = PolzaClient(
        api_key=settings.polza_api_key,
        base_url=settings.polza_base_url,
        timeout=min(settings.polza_timeout_seconds, 25),
    )
    model = settings.polza_analysis_model
    try:
        models = await asyncio.wait_for(client.list_models(), timeout=30)
        if model not in models:
            print("FAIL: configured Claude model is unavailable to this Polza account.")
            return 1

        service = ResearchService(
            search=CappedSearch(TavilyWebSearch(settings.tavily_api_key, timeout=20)),
            max_results=2,
            search_depth="basic",
            page_fetcher=SafePageFetcher(timeout=12),
            claim_analyzer=ThreeClaimAnalyzer(PolzaClaimAnalyzer(client, model)),
            search_planner=PolzaSearchPlanner(client, model),
        )
        report = await asyncio.wait_for(service.check(POST_TEXT), timeout=210)
        if not report.ai_claim_analysis_used:
            raise RuntimeError("AI claim extraction did not run successfully")
        if not report.ai_search_planning_used:
            raise RuntimeError("AI search planning did not run successfully")
        if not report.search_traces:
            raise RuntimeError("the real post produced no search traces")
        if not report.pages:
            raise RuntimeError("search returned no pages that could be safely retrieved")
        if not report.candidate_passages:
            raise RuntimeError("retrieved pages produced no claim-linked evidence passages")

        claims_with_passages = tuple(
            claim
            for claim in report.claims
            if claim.checkable
            and any(passage.claim_text == claim.text for passage in report.candidate_passages)
        )
        synthesis = await asyncio.wait_for(
            PolzaFactChecker(client, model).assess(
                claims_with_passages,
                report.candidate_passages,
            ),
            timeout=60,
        )
        if len(synthesis.findings) != len(claims_with_passages):
            raise RuntimeError("AI synthesis did not assess every claim with retrieved passages")

        print("PASS: real-post research completed with retrieved evidence.")
        print(
            f"      AI claims: {len(report.claims)}; search queries: {len(report.search_traces)}; "
            f"retrieved pages: {len(report.pages)}; passages: {len(report.candidate_passages)}"
        )
        for claim in report.claims:
            label = "checkable" if claim.checkable else claim.kind.value
            print(f"EXTRACTED CLAIM ({label}): {claim.text}")
        for trace in report.search_traces:
            print(f"SEARCH ({trace.direction}): {trace.query}; results: {len(trace.sources)}")
        for finding in synthesis.findings:
            print(f"CLAIM: {finding.claim_text}")
            print(f"ASSESSMENT: {finding.verdict.value} ({finding.confidence})")
            print(f"RATIONALE: {finding.rationale}")
            if finding.limitations:
                print(f"LIMITATIONS: {'; '.join(finding.limitations)}")
            for citation in finding.evidence:
                print(
                    f"EVIDENCE: {citation.stance.value}; {citation.passage.page_title}; "
                    f"{citation.passage.final_url}"
                )
        print("NOTE: claims without retrieved passages are intentionally left unassessed.")
        return 0
    except (TimeoutError, PolzaAPIError) as exc:
        status = (
            f" HTTP {exc.status_code}" if isinstance(exc, PolzaAPIError) and exc.status_code else ""
        )
        print(f"FAIL: live research request failed{status} ({type(exc).__name__}).")
        return 1
    except RuntimeError as exc:
        print(f"FAIL: {exc}")
        return 1
    except Exception as exc:
        print(f"FAIL: live research validation ({type(exc).__name__}).")
        return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
