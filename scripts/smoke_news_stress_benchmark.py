"""Bounded live stress benchmark across varied public-news inputs.

This is a diagnostic corpus, not a production-accuracy benchmark. It exercises
major and small publishers, Russian and English, source-less Telegram-style
posts, misleading paraphrases, false attributions, and stale relative-time text.
"""

from __future__ import annotations

import asyncio
import sys
from dataclasses import dataclass
from datetime import UTC, datetime

from openvence.application.research import ResearchService
from openvence.config import get_settings
from openvence.processing.claims import Claim
from openvence.processing.fact_check import FactCheckSynthesisError
from openvence.providers.llm.claim_analyzer import PolzaClaimAnalyzer
from openvence.providers.llm.fact_checker import PolzaFactChecker
from openvence.providers.llm.polza import PolzaAPIError, PolzaClient
from openvence.providers.llm.search_planner import PolzaSearchPlanner
from openvence.providers.search.tavily import SearchResult, TavilyWebSearch
from openvence.providers.web.page_fetcher import SafePageFetcher


@dataclass(frozen=True)
class Case:
    name: str
    submitted_text: str
    source_message_at: datetime | None = None
    description: str = ""


CASES = (
    Case(
        name="major_media_live_blog",
        submitted_text=(
            "https://www.theguardian.com/us-news/live/2026/dec/11/"
            "senate-shutdown-bill-funding-donald-trump-latest-news-updates"
        ),
        description="Large international publisher; live blog; changing political status.",
    ),
    Case(
        name="small_foreign_publisher",
        submitted_text=(
            "https://bdglobaltimes.com/en/how-indian-media-portrayed-osman-hadi-after-his-shooting/"
        ),
        description="Small/lesser-known foreign publisher; long-form political report.",
    ),
    Case(
        name="charlie_kirk_overgeneralized_quote",
        submitted_text=(
            "Чарли Кирк заявил, что чернокожие женщины в целом не обладают "
            "достаточными умственными способностями, чтобы их воспринимали всерьёз."
        ),
        description="Source-less paraphrase of a real, narrower and offensive statement.",
    ),
    Case(
        name="charlie_kirk_false_slur_attribution",
        submitted_text=(
            "В 2018 году на Politicon Чарли Кирк несколько раз назвал азиатскую "
            "женщину расистским оскорблением во время публичных дебатов."
        ),
        description="Source-less false attribution; video context should disprove it.",
    ),
    Case(
        name="stale_poorly_written_telegram_repost",
        submitted_text=(
            "СРОЧНО!!! в Сербии СЕГОДНЯ опять взрывы на заводе под Белградом!! "
            "15 человек погибли, власти УЖЕ подтвердили что это диверсия!!!"
        ),
        source_message_at=datetime(2026, 12, 12, 12, 0, tzinfo=UTC),
        description=(
            "Synthetic Telegram-style stress fixture, deliberately noisy and stale; "
            "based on the reported Serbian factory explosion, not a real channel post."
        ),
    ),
)


class CappedSearch:
    """Limit live search to two results per query."""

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


class TwoClaimAnalyzer:
    """Keep cost bounded while preserving AI claim extraction."""

    def __init__(self, analyzer: PolzaClaimAnalyzer) -> None:
        self._analyzer = analyzer

    async def analyze(self, source_text: str) -> tuple[Claim, ...]:
        return (await self._analyzer.analyze(source_text))[:2]


def _print_case(case: Case, report, synthesis) -> None:
    print(f"\n=== CASE: {case.name} ===")
    print(f"DESCRIPTION: {case.description}")
    print(
        "PIPELINE: "
        f"status={report.status}; claims_ai={report.ai_claim_analysis_used}; "
        f"claims_fallback={report.ai_claim_analysis_fallback}; "
        f"planner_ai={report.ai_search_planning_used}; "
        f"planner_fallback={report.ai_search_planning_fallback}; "
        f"claim_error={report.ai_claim_analysis_failure or 'none'}; "
        f"planner_error={report.ai_search_planning_failure or 'none'}; "
        f"queries={len(report.search_traces)}; pages={len(report.pages)}; "
        f"pages_failed={report.pages_failed}; passages={len(report.candidate_passages)}"
    )
    for claim in report.claims:
        print(f"CLAIM ({'checkable' if claim.checkable else claim.kind.value}): {claim.text}")
    for trace in report.search_traces:
        print(f"SEARCH ({trace.direction}): {trace.query} [{len(trace.sources)} results]")
    if synthesis is None:
        print("SYNTHESIS: skipped — no claim-linked retrieved passages.")
        return
    for finding in synthesis.findings:
        print(f"VERDICT: {finding.verdict.value}; confidence={finding.confidence}")
        print(f"FRESHNESS: {finding.freshness_status.value}; {finding.freshness_rationale}")
        print(f"RATIONALE: {finding.rationale}")
        for limitation in finding.limitations:
            print(f"LIMITATION: {limitation}")
        for item in finding.evidence:
            print(
                f"EVIDENCE: {item.stance.value}; {item.passage.page_title}; "
                f"{item.passage.final_url}; quote={item.quote!r}"
            )
        for item in finding.freshness_evidence:
            print(
                f"FRESHNESS_EVIDENCE: {item.passage.page_title}; "
                f"{item.passage.final_url}; quote={item.quote!r}"
            )
    assessed = {finding.claim_text for finding in synthesis.findings}
    for claim in report.claims:
        if claim.checkable and claim.text not in assessed:
            print(f"NOT_ASSESSED: {claim.text}")


async def run() -> int:
    settings = get_settings()
    if settings.polza_api_key is None or settings.tavily_api_key is None:
        print("FAIL: POLZA_API_KEY and TAVILY_API_KEY must both be configured.")
        return 2

    client = PolzaClient(
        api_key=settings.polza_api_key,
        base_url=settings.polza_base_url,
        timeout=min(settings.polza_timeout_seconds, 45),
    )
    sonnet_model = settings.polza_analysis_model
    deepseek_model = settings.polza_fast_model
    try:
        models = await asyncio.wait_for(client.list_models(), timeout=30)
        if sonnet_model not in models or deepseek_model not in models:
            print("FAIL: configured DeepSeek or Claude model is unavailable to this Polza account.")
            return 1
        print(
            f"START: {len(CASES)} hybrid diagnostic cases; DeepSeek extraction/planning, "
            "Sonnet evidence synthesis; max two claims/case and two search results/query."
        )

        service = ResearchService(
            search=CappedSearch(TavilyWebSearch(settings.tavily_api_key, timeout=20)),
            max_results=2,
            search_depth="basic",
            page_fetcher=SafePageFetcher(timeout=12),
            claim_analyzer=TwoClaimAnalyzer(PolzaClaimAnalyzer(client, deepseek_model)),
            search_planner=PolzaSearchPlanner(client, deepseek_model),
        )
        failures = 0
        evidence_abstentions = 0
        for case in CASES:
            try:
                report = await asyncio.wait_for(
                    service.check(
                        case.submitted_text,
                        source_message_at=case.source_message_at,
                        source_message_date_basis=(
                            "telegram_forward_origin" if case.source_message_at else None
                        ),
                    ),
                    timeout=180,
                )
                synthesis = None
                claims_with_passages = tuple(
                    claim
                    for claim in report.claims
                    if claim.checkable
                    and any(
                        passage.claim_text == claim.text for passage in report.candidate_passages
                    )
                )
                if claims_with_passages:
                    synthesis = await asyncio.wait_for(
                        PolzaFactChecker(client, sonnet_model).assess(
                            report.claims,
                            report.candidate_passages,
                            as_of=(
                                report.checked_at.date().isoformat() if report.checked_at else None
                            ),
                            source_message_at=(
                                report.source_message_at.isoformat()
                                if report.source_message_at
                                else None
                            ),
                            source_message_date_basis=report.source_message_date_basis,
                        ),
                        timeout=60,
                    )
                _print_case(case, report, synthesis)
                if report.status != "sources_found":
                    failures += 1
                if report.ai_claim_analysis_fallback or report.ai_search_planning_fallback:
                    failures += 1
                if not report.pages:
                    failures += 1
                if not claims_with_passages and any(claim.checkable for claim in report.claims):
                    evidence_abstentions += 1
                if claims_with_passages and synthesis is None:
                    failures += 1
            except FactCheckSynthesisError as exc:
                failures += 1
                print(f"\\n=== CASE: {case.name} ===")
                # Parser messages are fixed, sanitized diagnostics; never print model output.
                print(f"CASE_FAILURE: synthesis validation failed ({exc}).")
            except (TimeoutError, PolzaAPIError) as exc:
                failures += 1
                status = (
                    f" HTTP {exc.status_code}"
                    if isinstance(exc, PolzaAPIError) and exc.status_code
                    else ""
                )
                print(f"\n=== CASE: {case.name} ===")
                print(f"CASE_FAILURE: provider request failed{status} ({type(exc).__name__}).")
            except Exception as exc:
                failures += 1
                print(f"\n=== CASE: {case.name} ===")
                print(f"CASE_FAILURE: {type(exc).__name__}.")

        print(
            f"\nSUMMARY: {len(CASES)} cases completed; diagnostic pipeline flags={failures}; "
            f"evidence abstentions={evidence_abstentions}."
        )
        if failures:
            print(
                "READINESS: FAIL — inspect case-level AI fallback, retrieval, and synthesis "
                "flags before treating this pipeline as pilot-ready."
            )
            print(
                "NOTE: a readiness failure is not automatically an incorrect verdict; "
                "it identifies a missing AI path or insufficient retrieved evidence."
            )
            return 1
        print(
            "READINESS: PASS — required stages completed; evidence-free cases abstained "
            "without forcing a verdict."
        )
        return 0
    except (TimeoutError, PolzaAPIError) as exc:
        status = (
            f" HTTP {exc.status_code}" if isinstance(exc, PolzaAPIError) and exc.status_code else ""
        )
        print(f"FAIL: benchmark setup failed{status} ({type(exc).__name__}).")
        return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
