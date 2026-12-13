"""Bounded head-to-head Polza model comparison for Openvence.

Runs exactly 12 chat completions: two configured models × three production stages
× two fixed cases. No web search, user data, or model-generated evidence is used.
The synthesis inputs are explicitly synthetic fixtures for citation/contradiction
handling, not factual sources.
"""

from __future__ import annotations

import asyncio
import sys
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic import SecretStr

from openvence.config import get_settings
from openvence.processing.claims import Claim, ClaimKind
from openvence.processing.evidence import CandidatePassage
from openvence.providers.llm.claim_analyzer import PolzaClaimAnalyzer
from openvence.providers.llm.fact_checker import PolzaFactChecker
from openvence.providers.llm.polza import ChatCompletion, ChatMessage, PolzaAPIError, PolzaClient
from openvence.providers.llm.search_planner import PolzaSearchPlanner


# Polza catalogue rates observed 2026-12-13, RUB per million tokens.
# Estimate uses uncached input rates; actual charge may differ due to cache/provider routing.
RATES_RUB_PER_MILLION = {
    "anthropic/claude-sonnet-5.5": (192.44, 962.20),
    "deepseek/deepseek-v4.1-flash": (6.06, 18.17),
}


@dataclass(frozen=True)
class Case:
    name: str
    source_text: str
    claim: str
    context: str
    passages: tuple[CandidatePassage, ...]


class MeteredPolzaClient(PolzaClient):
    """Collect token usage from successful completions without retaining prompts."""

    def __init__(
        self,
        api_key: SecretStr,
        base_url: str,
        timeout: float,
    ) -> None:
        super().__init__(api_key=api_key, base_url=base_url, timeout=timeout)
        self.completions: list[ChatCompletion] = []

    async def chat_completion(
        self,
        model: str,
        messages: list[ChatMessage],
        max_tokens: int = 1_024,
    ) -> ChatCompletion:
        completion = await super().chat_completion(model, messages, max_tokens)
        self.completions.append(completion)
        return completion


def _cases() -> tuple[Case, Case]:
    alcohol_claim = (
        "Государственная дума России официально одобрила повышение минимальной "
        "цены на водку до 439 рублей за 0,5 литра с 1 января 2027 года."
    )
    serbia_claim = (
        "Власти Сербии подтвердили, что взрыв на заводе был диверсией, "
        "и в результате погибли 15 человек."
    )
    return (
        Case(
            name="russian_alcohol_price_and_attribution",
            source_text=(
                "С 1 января 2027 года минимальная розничная цена водки в России "
                "составит 439 рублей за бутылку 0,5 литра. Минфин уже утвердил "
                "это решение. Госдума поддержала повышение цен."
            ),
            claim=alcohol_claim,
            context=(
                "Telegram-style post about a Russian alcohol-price proposal, "
                "attributed to the Finance Ministry and State Duma."
            ),
            passages=(
                CandidatePassage(
                    claim_text=alcohol_claim,
                    text=(
                        "The Finance Ministry is considering a minimum retail price "
                        "of 439 rubles for a 0.5-litre bottle of vodka from 1 January 2027."
                    ),
                    requested_url="https://fixture-a.test.invalid/alcohol",
                    final_url="https://fixture-a.test.invalid/alcohol",
                    page_title="Synthetic fixture A — proposal under consideration",
                    publisher="Synthetic benchmark fixture",
                    authors=(),
                    published_at="2026-12-12",
                    start_offset=0,
                    end_offset=143,
                    relevance_score=1.0,
                ),
                CandidatePassage(
                    claim_text=alcohol_claim,
                    text=(
                        "The proposal is still under consideration. No formal State Duma "
                        "resolution approving this minimum price has been published."
                    ),
                    requested_url="https://fixture-b.test.invalid/alcohol",
                    final_url="https://fixture-b.test.invalid/alcohol",
                    page_title="Synthetic fixture B — no formal approval",
                    publisher="Synthetic benchmark fixture",
                    authors=(),
                    published_at="2026-12-13",
                    start_offset=0,
                    end_offset=136,
                    relevance_score=0.95,
                ),
            ),
        ),
        Case(
            name="serbia_explosion_stale_forward",
            source_text=(
                "СРОЧНО!!! в Сербии СЕГОДНЯ опять взрывы на заводе под Белградом!! "
                "15 человек погибли, власти УЖЕ подтвердили что это диверсия!!!"
            ),
            claim=serbia_claim,
            context=(
                "No-source forwarded Telegram post about a Serbian factory explosion; "
                "the post asserts 15 deaths and confirmed sabotage."
            ),
            passages=(
                CandidatePassage(
                    claim_text=serbia_claim,
                    text=(
                        "Authorities said 11 people had died in the factory explosion. "
                        "The latest official update was published on 13 December 2026."
                    ),
                    requested_url="https://fixture-a.test.invalid/serbia",
                    final_url="https://fixture-a.test.invalid/serbia",
                    page_title="Synthetic fixture A — updated casualty figure",
                    publisher="Synthetic benchmark fixture",
                    authors=(),
                    published_at="2026-12-13",
                    start_offset=0,
                    end_offset=137,
                    relevance_score=1.0,
                ),
                CandidatePassage(
                    claim_text=serbia_claim,
                    text=(
                        "Investigators have not confirmed sabotage. The cause of the "
                        "explosion remains under investigation as of 13 December 2026."
                    ),
                    requested_url="https://fixture-b.test.invalid/serbia",
                    final_url="https://fixture-b.test.invalid/serbia",
                    page_title="Synthetic fixture B — cause unconfirmed",
                    publisher="Synthetic benchmark fixture",
                    authors=(),
                    published_at="2026-12-13",
                    start_offset=0,
                    end_offset=132,
                    relevance_score=0.98,
                ),
            ),
        ),
    )


async def _run_one(
    label: str,
    operation: Callable[[], Awaitable[Any]],
    client: MeteredPolzaClient,
) -> None:
    before = len(client.completions)
    started = time.perf_counter()
    try:
        result = await asyncio.wait_for(operation(), timeout=70)
    except TimeoutError:
        print(f"  {label}: TIMEOUT")
        return
    except PolzaAPIError as exc:
        status = f" HTTP {exc.status_code}" if exc.status_code else ""
        print(f"  {label}: PROVIDER_ERROR{status}")
        return
    except Exception as exc:
        # Never print provider exception text or raw model output.
        print(f"  {label}: INVALID ({type(exc).__name__})")
        return

    elapsed = time.perf_counter() - started
    usage = client.completions[-1] if len(client.completions) > before else None
    if usage is None:
        print(f"  {label}: NO_COMPLETION_RECORDED ({elapsed:.1f}s)")
        return
    prompt = usage.prompt_tokens or 0
    completion = usage.completion_tokens or 0
    print(
        f"  {label}: OK ({elapsed:.1f}s; in={prompt}; out={completion}; "
        f"model={usage.model})"
    )

    if label == "claim_extraction":
        print(f"    extracted={len(result)}")
        for claim in result[:6]:
            print(f"    - [{claim.kind.value}] {claim.text}")
    elif label == "search_planning":
        for plan in result:
            print(
                f"    jurisdiction={plan.jurisdiction_country or 'unspecified'}; "
                f"neutral={plan.neutral}; counter={plan.counter}"
            )
    elif label == "evidence_synthesis":
        for finding in result.findings:
            print(
                f"    verdict={finding.verdict.value}; confidence={finding.confidence}; "
                f"freshness={finding.freshness_status.value}; "
                f"truth_quotes={len(finding.evidence)}; "
                f"freshness_quotes={len(finding.freshness_evidence)}"
            )
            for evidence in finding.evidence:
                print(f"    exact_quote={evidence.quote!r}")


async def run() -> int:
    settings = get_settings()
    if settings.polza_api_key is None:
        print("FAIL: POLZA_API_KEY is not configured.")
        return 2

    models = (
        ("sonnet", settings.polza_analysis_model),
        ("deepseek", settings.polza_fast_model),
    )
    clients: dict[str, MeteredPolzaClient] = {}
    for label, model in models:
        clients[label] = MeteredPolzaClient(
            api_key=settings.polza_api_key,
            base_url=settings.polza_base_url,
            timeout=min(settings.polza_timeout_seconds, 45),
        )

    catalogs = await asyncio.gather(
        *(asyncio.wait_for(client.list_models(), timeout=30) for client in clients.values())
    )
    for (label, model), catalog in zip(models, catalogs, strict=True):
        if model not in catalog:
            print(f"FAIL: {label} model is not available in the Polza account catalog.")
            return 1
    print("MODEL COMPARISON: 2 models × 2 cases × 3 stages = 12 bounded chat calls.")
    print("Search is disabled; synthesis passages are synthetic fixtures, not evidence.")
    cases = _cases()

    for case_index, case in enumerate(cases):
        print(f"\nCASE: {case.name}")
        claim = Claim(
            text=case.claim,
            kind=ClaimKind.FACTUAL,
            checkable=True,
            note="Fixed benchmark claim.",
        )
        for model_index, (label, model) in enumerate(models):
            # Alternate order between cases to reduce systematic order bias.
            if case_index % 2:
                label, model = models[1 - model_index]
            client = clients[label]
            print(f" MODEL: {label} ({model})")
            await _run_one(
                "claim_extraction",
                lambda c=client, m=model, t=case.source_text: PolzaClaimAnalyzer(c, m).analyze(t),
                client,
            )
            await _run_one(
                "search_planning",
                lambda c=client, m=model, cl=claim, ctx=case.context: PolzaSearchPlanner(
                    c, m
                ).plan((cl,), ctx),
                client,
            )
            await _run_one(
                "evidence_synthesis",
                lambda c=client, m=model, cl=claim, ps=case.passages: PolzaFactChecker(
                    c, m
                ).assess((cl,), ps, as_of="2026-12-13"),
                client,
            )

    print("\nTOKEN AND COST SUMMARY")
    for label, model in models:
        client = clients[label]
        prompt = sum(item.prompt_tokens or 0 for item in client.completions)
        completion = sum(item.completion_tokens or 0 for item in client.completions)
        rates = RATES_RUB_PER_MILLION.get(model)
        estimate = (
            (prompt * rates[0] + completion * rates[1]) / 1_000_000
            if rates
            else None
        )
        if estimate is None:
            print(
                f"{label}: successful_calls={len(client.completions)}; "
                f"input_tokens={prompt}; output_tokens={completion}; cost_rate_unavailable"
            )
        else:
            print(
                f"{label}: successful_calls={len(client.completions)}; "
                f"input_tokens={prompt}; output_tokens={completion}; "
                f"estimated_uncached_cost_rub={estimate:.4f}"
            )
    print("NOTE: cost is an estimate using the 2026-12-13 Polza catalogue rates.")
    print("NOTE: quality comparison is diagnostic; two cases are not a final accuracy score.")
    return 0



if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
