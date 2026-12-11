"""Tests for provenance-aware causal evidence synthesis."""

from dataclasses import replace

from openvence.processing.causal_assessment import (
    CausalFinding,
    CausalPassageAssessment,
    ConfoundingAssessment,
    IdentificationStrategy,
    StudyDesign,
    TemporalOrder,
)
from openvence.processing.causal_evidence import summarize_causal_evidence
from openvence.processing.evidence import CandidatePassage
from openvence.processing.provenance import ProvenanceLink


def _assessment(
    url: str,
    finding: CausalFinding,
    *,
    claim: str = "The policy reduced mortality.",
) -> CausalPassageAssessment:
    text = "The study reports its findings about the policy and mortality."
    passage = CandidatePassage(
        claim_text=claim,
        text=text,
        requested_url=url,
        final_url=url,
        page_title="Study report",
        publisher="Example publisher",
        authors=(),
        published_at=None,
        start_offset=0,
        end_offset=len(text),
        relevance_score=0.9,
    )
    return CausalPassageAssessment(
        claim_text=claim,
        passage=passage,
        finding=finding,
        study_design=StudyDesign.RANDOMIZED_EXPERIMENT,
        identification_strategy=IdentificationStrategy.RANDOMIZED_ASSIGNMENT,
        temporal_order=TemporalOrder.ESTABLISHED,
        confounding=ConfoundingAssessment.ADDRESSED,
        quote=text,
        quote_start=0,
        quote_end=len(text),
        rationale="The passage describes the study.",
        confidence="medium",
    )


def test_repeated_passages_from_one_url_count_as_one_causal_source() -> None:
    first = _assessment("https://example.org/study?utm_source=feed", CausalFinding.CAUSAL_EVIDENCE)
    second = replace(first, rationale="A second passage from the same source.")

    (summary,) = summarize_causal_evidence((first, second))

    assert summary.source_count == 1
    assert summary.distinct_origin_groups == 1
    assert summary.causal_evidence_groups == 1


def test_conflicting_assessments_from_one_url_collapse_to_inconclusive() -> None:
    first = _assessment("https://example.org/study", CausalFinding.CAUSAL_EVIDENCE)
    second = replace(first, finding=CausalFinding.CONTRADICTS_CAUSAL_CLAIM)

    (summary,) = summarize_causal_evidence((first, second))

    assert summary.source_count == 1
    assert summary.inconclusive_groups == 1
    assert summary.has_cross_group_conflict is False


def test_strong_shared_origin_links_prevent_duplicate_causal_support() -> None:
    first = _assessment("https://example.org/original", CausalFinding.CAUSAL_EVIDENCE)
    second = _assessment("https://example.net/reprint", CausalFinding.CAUSAL_EVIDENCE)
    link = ProvenanceLink(
        left_url=first.passage.requested_url,
        right_url=second.passage.requested_url,
        relation="near_duplicate_content",
        explanation="Near-duplicate text.",
    )

    (summary,) = summarize_causal_evidence((first, second), (link,))

    assert summary.source_count == 2
    assert summary.distinct_origin_groups == 1
    assert summary.causal_evidence_groups == 1
    assert summary.origin_groups[0].relation_types == ("near_duplicate_content",)


def test_opposing_causal_findings_across_unlinked_groups_are_flagged_not_resolved() -> None:
    support = _assessment("https://example.org/study-a", CausalFinding.CAUSAL_EVIDENCE)
    contradiction = _assessment(
        "https://example.net/study-b",
        CausalFinding.CONTRADICTS_CAUSAL_CLAIM,
    )

    (summary,) = summarize_causal_evidence((support, contradiction))

    assert summary.distinct_origin_groups == 2
    assert summary.causal_evidence_groups == 1
    assert summary.contradicting_groups == 1
    assert summary.has_cross_group_conflict is True


def test_weak_same_publisher_relation_does_not_merge_causal_groups() -> None:
    first = _assessment("https://example.org/study-a", CausalFinding.CAUSAL_EVIDENCE)
    second = _assessment("https://example.net/study-b", CausalFinding.CAUSAL_EVIDENCE)
    link = ProvenanceLink(
        left_url=first.passage.requested_url,
        right_url=second.passage.requested_url,
        relation="same_publisher",
        explanation="Same publisher only.",
    )

    (summary,) = summarize_causal_evidence((first, second), (link,))

    assert summary.distinct_origin_groups == 2
    assert summary.causal_evidence_groups == 2
