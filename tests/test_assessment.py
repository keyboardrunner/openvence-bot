"""Tests for conservative claim-to-passage assessment."""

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


def test_assesses_direct_lexical_match_as_supporting_signal() -> None:
    claim = "The council approved a budget of 12 million euros."
    result = assess_passages(
        extract_claims(claim),
        (_passage(claim, "The council approved a budget of 12 million euros."),),
    )[0]
    assert result.label == AssessmentLabel.SUPPORTS
    assert result.lexical_coverage >= 0.62
    assert "предварительный сигнал" in result.rationale


def test_assesses_explicit_negation_mismatch_as_contradiction_signal() -> None:
    claim = "The council approved a budget of 12 million euros."
    result = assess_passages(
        extract_claims(claim),
        (_passage(claim, "The council did not approve a budget of 12 million euros."),),
    )[0]
    assert result.label == AssessmentLabel.CONTRADICTS


def test_same_negation_polarity_is_not_mislabeled_as_contradiction() -> None:
    claim = "The council did not approve a budget of 12 million euros."
    result = assess_passages(
        extract_claims(claim),
        (_passage(claim, "The council did not approve a budget of 12 million euros."),),
    )[0]
    assert result.label == AssessmentLabel.SUPPORTS


def test_related_but_not_direct_passage_is_context() -> None:
    claim = "The council approved a budget of 12 million euros."
    result = assess_passages(
        extract_claims(claim),
        (_passage(claim, "The council discussed the annual budget during Monday's meeting."),),
    )[0]
    assert result.label == AssessmentLabel.CONTEXT


def test_unrelated_passage_is_inconclusive() -> None:
    claim = "The council approved a budget of 12 million euros."
    result = assess_passages(
        extract_claims(claim),
        (_passage(claim, "The football team won the national championship."),),
    )[0]
    assert result.label == AssessmentLabel.INCONCLUSIVE


def test_assessment_is_bound_to_matching_claim_and_skips_non_checkable() -> None:
    opinion = "I think this is the best film ever."
    result = assess_passages(
        extract_claims(opinion),
        (_passage(opinion, "This is the best film ever."),),
    )
    assert result == ()
