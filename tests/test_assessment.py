"""Tests and a small adversarial evaluation set for claim-to-passage assessment."""

import pytest

from openvence.processing.assessment import AssessmentLabel, assess_passages
from openvence.processing.claims import extract_claims
from openvence.processing.evidence import CandidatePassage


def _passage(claim: str, text: str) -> CandidatePassage:
    return CandidatePassage(
        claim_text=claim,
        text=text,
        requested_url="https://example.org/source",
        final_url="https://example.org/source",
        page_title="Example source",
        publisher="Example Publisher",
        authors=(),
        published_at=None,
        start_offset=0,
        end_offset=len(text),
        relevance_score=1.0,
    )


def _assess(claim: str, passage: str) -> AssessmentLabel:
    result = assess_passages(extract_claims(claim), (_passage(claim, passage),))
    assert len(result) == 1
    return result[0].label


@pytest.mark.parametrize(
    ("claim", "passage", "expected"),
    [
        (
            "The council approved a budget of 12 million euros.",
            "The council approved a budget of 12 million euros.",
            AssessmentLabel.SUPPORTS,
        ),
        (
            "The council approved a budget of 12 million euros.",
            "The council did not approve a budget of 12 million euros.",
            AssessmentLabel.CONTRADICTS,
        ),
        (
            "The council did not approve a budget of 12 million euros.",
            "The council did not approve a budget of 12 million euros.",
            AssessmentLabel.SUPPORTS,
        ),
        (
            "Совет одобрил бюджет в 12 миллионов евро.",
            "Совет одобрил бюджет в 12 миллионов евро.",
            AssessmentLabel.SUPPORTS,
        ),
        (
            "Совет одобрил бюджет в 12 миллионов евро.",
            "Совет не одобрил бюджет в 12 миллионов евро.",
            AssessmentLabel.CONTRADICTS,
        ),
        (
            "The council approved a budget of 12 million euros.",
            "The council approved a budget of 21 million euros.",
            AssessmentLabel.INCONCLUSIVE,
        ),
        (
            "The mayor of Paris approved the proposal.",
            "The mayor of London approved the proposal.",
            AssessmentLabel.INCONCLUSIVE,
        ),
        (
            "The council approved a budget of 12 million euros.",
            "According to an unverified post, the council approved a budget of 12 million euros.",
            AssessmentLabel.INCONCLUSIVE,
        ),
        (
            "The council approved a budget of 12 million euros.",
            "The council approved a budget of 12 million euros, but the report was not verified.",
            AssessmentLabel.INCONCLUSIVE,
        ),
        (
            "The council approved a budget of 12 million euros.",
            "The council did not only approve a budget of 12 million euros.",
            AssessmentLabel.INCONCLUSIVE,
        ),
        (
            "The council approved a budget of 12 million euros.",
            "The council discussed the annual budget during Monday's meeting.",
            AssessmentLabel.CONTEXT,
        ),
        (
            "The council approved a budget of 12 million euros.",
            "The football team won the national championship.",
            AssessmentLabel.INCONCLUSIVE,
        ),
        (
            "The council approved a budget of 12 million euros.",
            "The municipality adopted a financial plan worth twelve million euros.",
            AssessmentLabel.INCONCLUSIVE,
        ),
    ],
)
def test_adversarial_assessment_cases(
    claim: str, passage: str, expected: AssessmentLabel
) -> None:
    assert _assess(claim, passage) == expected


def test_assessment_is_bound_to_matching_claim_and_skips_non_checkable() -> None:
    opinion = "I think this is the best film ever."
    result = assess_passages(
        extract_claims(opinion),
        (_passage(opinion, "This is the best film ever."),),
    )
    assert result == ()


def test_assessment_reports_method_version() -> None:
    claim = "The council approved a budget of 12 million euros."
    result = assess_passages(
        extract_claims(claim),
        (_passage(claim, claim),),
    )[0]
    assert result.method == "deterministic_heuristic_v2"
