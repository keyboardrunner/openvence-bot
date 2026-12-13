"""Regression tests for bounded fact-check synthesis JSON parsing."""

import json

import pytest

from openvence.processing.claims import Claim, ClaimKind
from openvence.processing.evidence import CandidatePassage
from openvence.processing.fact_check import (
    FactCheckSynthesisError,
    FactCheckVerdict,
    parse_fact_check_synthesis,
)

CLAIM = Claim(
    text="The city has 10 parks.",
    kind=ClaimKind.FACTUAL,
    checkable=True,
    note="test",
)
PASSAGE = CandidatePassage(
    claim_text=CLAIM.text,
    text="The city has 10 parks in the district.",
    requested_url="https://example.com/report",
    final_url="https://example.com/report",
    page_title="City report",
    publisher="Example",
    authors=(),
    published_at=None,
    start_offset=0,
    end_offset=38,
    relevance_score=1.0,
)
EVIDENCE = (("E1", PASSAGE),)


def _payload() -> str:
    return json.dumps(
        {
            "assessments": [
                {
                    "claim": CLAIM.text,
                    "verdict": "supported",
                    "confidence": "high",
                    "rationale": "The retrieved passage states the same figure.",
                    "limitations": [],
                    "evidence": [
                        {
                            "evidence_id": "E1",
                            "stance": "supports",
                            "quote": "The city has 10 parks",
                        }
                    ],
                }
            ]
        }
    )


def test_parser_accepts_valid_json() -> None:
    result = parse_fact_check_synthesis(_payload(), (CLAIM,), EVIDENCE, "test-model")
    assert result.findings[0].verdict is FactCheckVerdict.SUPPORTED


@pytest.mark.parametrize("fence", ["```json\n{}\n```", "```\n{}\n```"])
def test_parser_accepts_json_code_fence(fence: str) -> None:
    payload = _payload()
    fenced = fence.replace("{}", payload)
    result = parse_fact_check_synthesis(fenced, (CLAIM,), EVIDENCE, "test-model")
    assert result.findings[0].claim_text == CLAIM.text


def test_parser_rejects_prose_wrapped_json() -> None:
    with pytest.raises(FactCheckSynthesisError, match="not valid JSON"):
        parse_fact_check_synthesis(
            "Here is the result:\\n" + _payload(), (CLAIM,), EVIDENCE, "test-model"
        )


def test_parser_rejects_truncated_output() -> None:
    with pytest.raises(FactCheckSynthesisError, match="truncated"):
        parse_fact_check_synthesis(
            _payload(), (CLAIM,), EVIDENCE, "test-model", finish_reason="length"
        )


def test_parser_abstains_on_non_verbatim_quotes() -> None:
    payload = json.loads(_payload())
    payload["assessments"][0]["evidence"][0]["quote"] = "The city has 11 parks"
    result = parse_fact_check_synthesis(json.dumps(payload), (CLAIM,), EVIDENCE, "test-model")
    assert result.findings[0].verdict is FactCheckVerdict.UNVERIFIED
    assert result.findings[0].evidence == ()
