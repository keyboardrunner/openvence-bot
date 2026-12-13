"""Regression tests for independent truth and freshness validation."""

import json

from openvence.processing.claims import Claim, ClaimKind
from openvence.processing.evidence import CandidatePassage
from openvence.processing.fact_check import (
    FactCheckVerdict,
    FreshnessStatus,
    parse_fact_check_synthesis,
)


def _claim() -> Claim:
    return Claim(
        text="В Сербии сегодня погибли 15 человек.",
        kind=ClaimKind.FACTUAL,
        checkable=True,
        note="test",
    )


def _passage() -> CandidatePassage:
    return CandidatePassage(
        claim_text=_claim().text,
        text="На 13 декабря 2026 года власти подтвердили 11 погибших.",
        requested_url="https://example.com/news",
        final_url="https://example.com/news",
        page_title="Updated report",
        publisher="Example",
        authors=(),
        published_at="2026-12-13T09:00:00+00:00",
        start_offset=0,
        end_offset=65,
        relevance_score=1.0,
    )


def test_valid_freshness_survives_invalid_truth_quote() -> None:
    claim = _claim()
    passage = _passage()
    payload = {
        "assessments": [
            {
                "claim": claim.text,
                "verdict": "supported",
                "confidence": "medium",
                "rationale": "The source supports the claim.",
                "limitations": [],
                "evidence": [
                    {
                        "evidence_id": "E1",
                        "stance": "supports",
                        "quote": "This quote is not in the retrieved passage.",
                    }
                ],
                "freshness": {
                    "status": "outdated",
                    "rationale": "A later dated report gives an updated death toll.",
                    "evidence": [
                        {
                            "evidence_id": "E1",
                            "quote": "На 13 декабря 2026 года власти подтвердили 11 погибших."
                        }
                    ],
                },
            }
        ]
    }

    result = parse_fact_check_synthesis(
        json.dumps(payload, ensure_ascii=False),
        (claim,),
        (("E1", passage),),
        "test-model",
        as_of="2026-12-13",
    )

    finding = result.findings[0]
    assert finding.verdict is FactCheckVerdict.UNVERIFIED
    assert finding.freshness_status is FreshnessStatus.OUTDATED
    assert finding.freshness_evidence[0].quote == passage.text


def test_invalid_freshness_still_abstains_independently() -> None:
    claim = _claim()
    passage = _passage()
    payload = {
        "assessments": [
            {
                "claim": claim.text,
                "verdict": "supported",
                "confidence": "medium",
                "rationale": "The source supports the claim.",
                "limitations": [],
                "evidence": [
                    {
                        "evidence_id": "E1",
                        "stance": "supports",
                        "quote": "This quote is not in the retrieved passage.",
                    }
                ],
                "freshness": {
                    "status": "outdated",
                    "rationale": "Unsupported date.",
                    "evidence": [
                        {"evidence_id": "E1", "quote": "A date not in the source."}
                    ],
                },
            }
        ]
    }

    result = parse_fact_check_synthesis(
        json.dumps(payload, ensure_ascii=False),
        (claim,),
        (("E1", passage),),
        "test-model",
        as_of="2026-12-13",
    )

    finding = result.findings[0]
    assert finding.verdict is FactCheckVerdict.UNVERIFIED
    assert finding.freshness_status is FreshnessStatus.UNKNOWN
    assert not finding.freshness_evidence
