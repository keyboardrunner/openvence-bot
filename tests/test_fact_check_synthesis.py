from __future__ import annotations

import json

import pytest

from openvence.processing.claims import Claim, ClaimKind
from openvence.processing.evidence import CandidatePassage
from openvence.processing.fact_check import (
    FactCheckSynthesisError,
    FactCheckVerdict,
    parse_fact_check_synthesis,
    select_synthesis_passages,
)


def _claim(text: str = "The city population is 2 million.") -> Claim:
    return Claim(text, ClaimKind.FACTUAL, True, "candidate")


def _passage(
    text: str = "The city population is 2 million according to the census.",
) -> CandidatePassage:
    return CandidatePassage(
        claim_text="The city population is 2 million.",
        text=text,
        requested_url="https://example.org/report",
        final_url="https://example.org/report",
        page_title="Census report",
        publisher="Statistics office",
        authors=(),
        published_at="2025-01-01",
        start_offset=0,
        end_offset=len(text),
        relevance_score=0.9,
    )


def test_parse_fact_check_synthesis_accepts_exact_retrieved_quote() -> None:
    claim = _claim()
    passage = _passage()
    payload = {
        "assessments": [
            {
                "claim": claim.text,
                "verdict": "supported",
                "confidence": "high",
                "rationale": "The retrieved report states the same figure.",
                "limitations": ["The report date should be considered."],
                "evidence": [
                    {
                        "evidence_id": "E1",
                        "stance": "supports",
                        "quote": "population is 2 million",
                    }
                ],
            }
        ]
    }
    result = parse_fact_check_synthesis(
        json.dumps(payload),
        (claim,),
        (("E1", passage),),
        "test-model",
    )
    assert result.findings[0].verdict is FactCheckVerdict.SUPPORTED
    assert result.findings[0].evidence[0].quote == "population is 2 million"


def test_parse_fact_check_synthesis_rejects_invented_quote() -> None:
    claim = _claim()
    passage = _passage()
    payload = {
        "assessments": [
            {
                "claim": claim.text,
                "verdict": "supported",
                "confidence": "high",
                "rationale": "Claim matches.",
                "limitations": [],
                "evidence": [
                    {
                        "evidence_id": "E1",
                        "stance": "supports",
                        "quote": "The census proves this claim.",
                    }
                ],
            }
        ]
    }
    with pytest.raises(FactCheckSynthesisError):
        parse_fact_check_synthesis(
            json.dumps(payload),
            (claim,),
            (("E1", passage),),
            "test-model",
        )


def test_parse_fact_check_synthesis_rejects_wrong_claim_evidence_pair() -> None:
    claim = _claim()
    other_claim = Claim("A different claim.", ClaimKind.FACTUAL, True, "candidate")
    passage = _passage()
    payload = {
        "assessments": [
            {
                "claim": other_claim.text,
                "verdict": "supported",
                "confidence": "high",
                "rationale": "Claim matches.",
                "limitations": [],
                "evidence": [
                    {
                        "evidence_id": "E1",
                        "stance": "supports",
                        "quote": "population is 2 million",
                    }
                ],
            },
            {
                "claim": claim.text,
                "verdict": "unverified",
                "confidence": "low",
                "rationale": "No evidence was available.",
                "limitations": [],
                "evidence": [],
            },
        ]
    }
    with pytest.raises(FactCheckSynthesisError):
        parse_fact_check_synthesis(
            json.dumps(payload),
            (claim, other_claim),
            (("E1", passage),),
            "test-model",
        )


def test_select_synthesis_passages_is_bounded_and_claim_scoped() -> None:
    """Reserve one passage per claim before selecting second passages."""
    first = _claim()
    second = Claim("A second measurable claim.", ClaimKind.FACTUAL, True, "candidate")
    first_passages = tuple(
        _passage(f"Passage {index} about the city population.") for index in range(4)
    )
    second_passage = CandidatePassage(
        claim_text=second.text,
        text="A second claim source.",
        requested_url="https://example.org/second",
        final_url="https://example.org/second",
        page_title="Second source",
        publisher=None,
        authors=(),
        published_at=None,
        start_offset=0,
        end_offset=23,
        relevance_score=0.8,
    )
    selected = select_synthesis_passages(
        (first, second),
        first_passages + (second_passage,),
    )
    assert len(selected) == 3
    assert [item[0] for item in selected] == ["E1", "E2", "E3"]
    assert selected[1][1].claim_text == second.text
    assert selected[2][1].claim_text == first.text
