"""Regression checks for the bilingual causal-assessment challenge fixture."""

import json
from pathlib import Path

import pytest

from openvence.processing.causal_assessment import CausalFinding, parse_causal_assessment
from openvence.processing.evidence import CandidatePassage

FIXTURE = Path(__file__).parent / "fixtures" / "causal_assessment_challenges.jsonl"
CASES = [json.loads(line) for line in FIXTURE.read_text(encoding="utf-8").splitlines() if line]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["case_id"])
def test_causal_challenge_case(case: dict[str, object]) -> None:
    text = str(case["passage"])
    claim = str(case["claim"])
    passage = CandidatePassage(
        claim_text=claim,
        text=text,
        requested_url="https://example.org/synthetic-causal-case",
        final_url="https://example.org/synthetic-causal-case",
        page_title="Synthetic causal challenge",
        publisher="Openvence synthetic fixture",
        authors=(),
        published_at=None,
        start_offset=0,
        end_offset=len(text),
        relevance_score=1.0,
    )
    payload = json.dumps(case["model_output"], ensure_ascii=False)
    result = parse_causal_assessment(payload, claim, passage)
    assert result.finding is CausalFinding(str(case["expected_finding"]))
