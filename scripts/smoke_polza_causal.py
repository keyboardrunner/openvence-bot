"""Manual live Polza smoke test for causal assessment using synthetic text only."""

from __future__ import annotations

import asyncio
import sys

from openvence.config import get_settings
from openvence.processing.evidence import CandidatePassage
from openvence.providers.llm.causal_assessor import PolzaCausalAssessor
from openvence.providers.llm.polza import PolzaAPIError, PolzaClient


async def run() -> int:
    settings = get_settings()
    if settings.polza_api_key is None:
        print("POLZA_API_KEY is not configured.")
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
            print("Causal assessment model is not available in the Polza catalog.")
            return 1
        claim = "The policy reduced hospital admissions."
        text = (
            "Researchers used a difference-in-differences design to compare "
            "municipalities that adopted the policy with matched municipalities "
            "that did not. The policy was introduced before hospital admissions "
            "were measured. The analysis adjusted for baseline differences and "
            "measured confounders between the groups."
        )
        passage = CandidatePassage(
            claim_text=claim,
            text=text,
            requested_url="https://example.org/synthetic-causal-study",
            final_url="https://example.org/synthetic-causal-study",
            page_title="Synthetic causal methods example",
            publisher="Openvence smoke fixture",
            authors=(),
            published_at=None,
            start_offset=0,
            end_offset=len(text),
            relevance_score=1.0,
        )
        result = await asyncio.wait_for(
            PolzaCausalAssessor(client, model).assess(claim, passage),
            timeout=40,
        )
    except TimeoutError:
        print("Polza causal assessment: TIMEOUT")
        return 1
    except PolzaAPIError as exc:
        status = f" (HTTP {exc.status_code})" if exc.status_code else ""
        print(f"Polza causal assessment: FAILED{status}")
        return 1
    except Exception as exc:
        print(f"Polza causal assessment: FAILED ({type(exc).__name__})")
        return 1

    print(
        "Polza causal assessment: OK "
        f"({model}; {result.finding.value}; {result.study_design.value}; "
        f"{result.confidence} confidence; exact quote validated)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
