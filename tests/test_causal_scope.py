"""Tests for causal claim/source scope guardrails."""

from openvence.processing.causal_assessment import (
    CausalFinding,
    CausalPassageAssessment,
    ConfoundingAssessment,
    IdentificationStrategy,
    StudyDesign,
    TemporalOrder,
)
from openvence.processing.causal_scope import apply_causal_scope_guardrail
from openvence.processing.claim_source_fit import ClaimSourceFit
from openvence.processing.evidence import CandidatePassage


def _assessment(finding: CausalFinding = CausalFinding.CAUSAL_EVIDENCE) -> CausalPassageAssessment:
    text = "The study reports its findings about the policy and mortality."
    passage = CandidatePassage(
        claim_text="The policy reduced mortality among children.",
        text=text,
        requested_url="https://example.org/study",
        final_url="https://example.org/study",
        page_title="Study report",
        publisher="Example publisher",
        authors=(),
        published_at=None,
        start_offset=0,
        end_offset=len(text),
        relevance_score=0.9,
    )
    return CausalPassageAssessment(
        claim_text=passage.claim_text,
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
        confidence="high",
    )


def _fit(**overrides: bool | None) -> ClaimSourceFit:
    values: dict[str, bool | None] = {
        "numeric_details_match": True,
        "temporal_scope_match": True,
        "population_scope_match": True,
        "geographic_scope_match": True,
        "study_design_match": True,
        "sample_size_match": True,
        "data_collection_method_match": True,
    }
    values.update(overrides)
    return ClaimSourceFit(
        claim_text="The policy reduced mortality among children.",
        source_url="https://example.org/study",
        source_category="research_publication_candidate",
        role="research_evidence_candidate",
        lexical_coverage=0.9,
        numeric_details_match=values["numeric_details_match"],
        temporal_scope_match=values["temporal_scope_match"],
        population_scope_match=values["population_scope_match"],
        methodology_signals=("randomized_or_controlled",),
        author_metadata_present=True,
        publication_date_present=True,
        explanation="Test fit.",
        geographic_scope_match=values["geographic_scope_match"],
        study_design_match=values["study_design_match"],
        sample_size_match=values["sample_size_match"],
        data_collection_method_match=values["data_collection_method_match"],
    )


def test_explicit_population_mismatch_downgrades_causal_support() -> None:
    result = apply_causal_scope_guardrail(
        _assessment(),
        _fit(population_scope_match=False),
    )

    assert result.finding is CausalFinding.INCONCLUSIVE
    assert result.confidence == "low"
    assert result.scope_mismatches == ("популяция",)
    assert "не переносится" in result.rationale


def test_unknown_scope_does_not_trigger_a_downgrade() -> None:
    assessment = _assessment()
    result = apply_causal_scope_guardrail(
        assessment,
        _fit(population_scope_match=None, geographic_scope_match=None),
    )

    assert result == assessment


def test_scope_mismatch_also_blocks_using_source_as_causal_contradiction() -> None:
    result = apply_causal_scope_guardrail(
        _assessment(CausalFinding.CONTRADICTS_CAUSAL_CLAIM),
        _fit(temporal_scope_match=False),
    )

    assert result.finding is CausalFinding.INCONCLUSIVE
    assert result.scope_mismatches == ("период",)


def test_missing_source_fit_keeps_original_assessment() -> None:
    assessment = _assessment()
    assert apply_causal_scope_guardrail(assessment, None) == assessment
