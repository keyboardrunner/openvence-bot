"""Regression tests for bounded recovery from malformed synthesis output."""

import json
from typing import cast

import pytest

from openvence.processing.claims import Claim, ClaimKind
from openvence.processing.evidence import CandidatePassage
from openvence.processing.fact_check import FactCheckSynthesisError
from openvence.providers.llm.fact_checker import PolzaFactChecker
from openvence.providers.llm.polza import ChatCompletion, ChatMessage, PolzaClient


class SequenceClient:
    def __init__(self, responses: list[ChatCompletion]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, list[ChatMessage], int]] = []

    async def chat_completion(
        self,
        model: str,
        messages: list[ChatMessage],
        max_tokens: int = 1024,
    ) -> ChatCompletion:
        self.calls.append((model, messages, max_tokens))
        response = self.responses.pop(0)
        return response


@pytest.mark.asyncio
async def test_fact_checker_retries_invalid_json_once_without_changing_model() -> None:
    claim = Claim(
        text="The city population is 2 million.",
        kind=ClaimKind.FACTUAL,
        checkable=True,
        note="test",
    )
    passage_text = "The city population is 2 million according to the census."
    passage = CandidatePassage(
        claim_text=claim.text,
        text=passage_text,
        requested_url="https://example.org/report",
        final_url="https://example.org/report",
        page_title="Census report",
        publisher="Statistics office",
        authors=(),
        published_at="2026-12-13",
        start_offset=0,
        end_offset=len(passage_text),
        relevance_score=1.0,
    )
    valid = {
        "assessments": [
            {
                "claim": claim.text,
                "verdict": "supported",
                "confidence": "medium",
                "rationale": "The retrieved source states the same figure.",
                "limitations": [],
                "evidence": [
                    {
                        "evidence_id": "E1",
                        "stance": "supports",
                        "quote": "The city population is 2 million",
                    }
                ],
            }
        ]
    }
    client = SequenceClient(
        [
            ChatCompletion(content="{invalid", model="sonnet"),
            ChatCompletion(content=json.dumps(valid), model="sonnet"),
        ]
    )

    result = await PolzaFactChecker(
        cast(PolzaClient, client), "anthropic/claude-sonnet-5.5"
    ).assess(
        (claim,),
        (passage,),
        as_of="2026-12-13",
    )

    assert len(client.calls) == 2
    assert {call[0] for call in client.calls} == {"anthropic/claude-sonnet-5.5"}
    numeric_guidance = client.calls[0][1][0]["content"]
    assert "ALL quantities" in numeric_guidance
    assert "almost/nearly/roughly/about/approximately" in numeric_guidance
    assert "более/свыше/не менее/как минимум" in numeric_guidance
    assert "Do not invent a universal percentage tolerance" in numeric_guidance
    assert (
        "If verified components sum to 395, wording such as almost 400 is numerically consistent"
        in numeric_guidance
    )
    assert "do not label that numerical formulation unverified" in numeric_guidance
    assert "disclose the single-source attribution separately" in numeric_guidance
    assert "source_attributions" in numeric_guidance
    assert "does NOT verify that outlet" in numeric_guidance
    assert "For statement-attribution claims, assess the right level" in numeric_guidance
    assert "The quote proves only that the statement was made" in numeric_guidance
    assert client.calls[1][1][-1]["role"] == "user"
    assert result.findings[0].verdict.value == "supported"


@pytest.mark.asyncio
async def test_fact_checker_does_not_retry_more_than_once() -> None:
    claim = Claim(
        text="The city population is 2 million.",
        kind=ClaimKind.FACTUAL,
        checkable=True,
        note="test",
    )
    passage_text = "The city population is 2 million."
    passage = CandidatePassage(
        claim_text=claim.text,
        text=passage_text,
        requested_url="https://example.org/report",
        final_url="https://example.org/report",
        page_title="Census report",
        publisher="Statistics office",
        authors=(),
        published_at="2026-12-13",
        start_offset=0,
        end_offset=len(passage_text),
        relevance_score=1.0,
    )
    client = SequenceClient(
        [
            ChatCompletion(content="{invalid", model="sonnet"),
            ChatCompletion(content="{still invalid", model="sonnet"),
        ]
    )

    with pytest.raises(FactCheckSynthesisError, match="failed after one bounded retry"):
        await PolzaFactChecker(cast(PolzaClient, client), "anthropic/claude-sonnet-5.5").assess(
            (claim,),
            (passage,),
            as_of="2026-12-13",
        )

    assert len(client.calls) == 2
