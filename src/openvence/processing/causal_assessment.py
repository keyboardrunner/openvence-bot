"""Cautious, source-grounded causal assessment for one claim/passage pair."""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from openvence.processing.evidence import CandidatePassage

MAX_CAUSAL_CLAIM_CHARS = 500
MAX_CAUSAL_PASSAGE_CHARS = 1_200
MAX_CAUSAL_RATIONALE_CHARS = 700
MAX_CAUSAL_RESPONSE_TOKENS = 900


class CausalAssessmentError(RuntimeError):
    """The causal assessment could not be validated safely."""


class CausalFinding(StrEnum):
    CAUSAL_EVIDENCE = "causal_evidence"
    ASSOCIATION_ONLY = "association_only"
    MECHANISM_ONLY = "mechanism_only"
    CONTRADICTS_CAUSAL_CLAIM = "contradicts_causal_claim"
    INCONCLUSIVE = "inconclusive"


class StudyDesign(StrEnum):
    RANDOMIZED_EXPERIMENT = "randomized_experiment"
    QUASI_EXPERIMENTAL = "quasi_experimental"
    OBSERVATIONAL = "observational"
    DESCRIPTIVE = "descriptive"
    MECHANISTIC = "mechanistic"
    UNKNOWN = "unknown"


class IdentificationStrategy(StrEnum):
    RANDOMIZED_ASSIGNMENT = "randomized_assignment"
    NATURAL_EXPERIMENT = "natural_experiment"
    DIFFERENCE_IN_DIFFERENCES = "difference_in_differences"
    INSTRUMENTAL_VARIABLE = "instrumental_variable"
    REGRESSION_DISCONTINUITY = "regression_discontinuity"
    MATCHING_OR_WEIGHTING = "matching_or_weighting"
    STATISTICAL_CONTROLS_ONLY = "statistical_controls_only"
    NONE_REPORTED = "none_reported"
    UNCLEAR = "unclear"


class TemporalOrder(StrEnum):
    ESTABLISHED = "established"
    NOT_ESTABLISHED = "not_established"
    CONTRADICTED = "contradicted"
    UNKNOWN = "unknown"


class ConfoundingAssessment(StrEnum):
    ADDRESSED = "addressed"
    PARTIALLY_ADDRESSED = "partially_addressed"
    NOT_ADDRESSED = "not_addressed"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class CausalPassageAssessment:
    """Preliminary model interpretation, anchored to one exact retrieved quote."""

    claim_text: str
    passage: CandidatePassage
    finding: CausalFinding
    study_design: StudyDesign
    identification_strategy: IdentificationStrategy
    temporal_order: TemporalOrder
    confounding: ConfoundingAssessment
    quote: str
    quote_start: int
    quote_end: int
    rationale: str
    confidence: str
    method: str = "polza_causal_candidate_v1"
    scope_mismatches: tuple[str, ...] = ()


class CausalAssessor(Protocol):
    """Provider-neutral contract for optional causal passage assessment."""

    async def assess(self, claim_text: str, passage: CandidatePassage) -> CausalPassageAssessment:
        """Assess causal support and study limitations for an exact claim/passage pair."""
        ...


_STRONG_IDENTIFICATION = {
    IdentificationStrategy.RANDOMIZED_ASSIGNMENT,
    IdentificationStrategy.NATURAL_EXPERIMENT,
    IdentificationStrategy.DIFFERENCE_IN_DIFFERENCES,
    IdentificationStrategy.INSTRUMENTAL_VARIABLE,
    IdentificationStrategy.REGRESSION_DISCONTINUITY,
    IdentificationStrategy.MATCHING_OR_WEIGHTING,
}


def parse_causal_assessment(
    payload: str,
    claim_text: str,
    passage: CandidatePassage,
) -> CausalPassageAssessment:
    """Validate model schema and quote provenance; downgrade weak causal designs."""
    try:
        decoded = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise CausalAssessmentError("causal response was not valid JSON") from exc
    if not isinstance(decoded, dict):
        raise CausalAssessmentError("causal response must be a JSON object")

    try:
        finding = CausalFinding(decoded["finding"])
        study_design = StudyDesign(decoded["study_design"])
        identification = IdentificationStrategy(decoded["identification_strategy"])
        temporal_order = TemporalOrder(decoded["temporal_order"])
        confounding = ConfoundingAssessment(decoded["confounding"])
    except (KeyError, ValueError, TypeError) as exc:
        raise CausalAssessmentError("causal response has an invalid classification") from exc

    quote = decoded.get("quote")
    rationale = decoded.get("rationale")
    confidence = decoded.get("confidence")
    if (
        not isinstance(quote, str)
        or not isinstance(rationale, str)
        or not rationale.strip()
        or len(rationale) > MAX_CAUSAL_RATIONALE_CHARS
        or not isinstance(confidence, str)
        or confidence not in {"low", "medium", "high"}
    ):
        raise CausalAssessmentError("causal response does not match the expected schema")
    if finding is CausalFinding.INCONCLUSIVE:
        if quote and quote not in passage.text:
            raise CausalAssessmentError("quoted evidence is not an exact source substring")
    elif not quote or quote not in passage.text:
        raise CausalAssessmentError("quoted evidence is not an exact source substring")

    # A model cannot label ordinary observational association as causal evidence
    # without an explicitly described identification strategy and temporal order.
    if finding is CausalFinding.CAUSAL_EVIDENCE:
        design_has_identification = (
            (
                study_design is StudyDesign.RANDOMIZED_EXPERIMENT
                and identification is IdentificationStrategy.RANDOMIZED_ASSIGNMENT
            )
            or (
                study_design is StudyDesign.QUASI_EXPERIMENTAL
                and identification
                in {
                    IdentificationStrategy.NATURAL_EXPERIMENT,
                    IdentificationStrategy.DIFFERENCE_IN_DIFFERENCES,
                    IdentificationStrategy.INSTRUMENTAL_VARIABLE,
                    IdentificationStrategy.REGRESSION_DISCONTINUITY,
                }
            )
            or (
                study_design in {StudyDesign.OBSERVATIONAL, StudyDesign.DESCRIPTIVE}
                and identification in _STRONG_IDENTIFICATION
            )
        )
        if not design_has_identification:
            finding = CausalFinding.ASSOCIATION_ONLY
            rationale = (
                "В источнике не распознана достаточно сильная стратегия причинной "
                "идентификации; результат понижен до ассоциации. " + rationale.strip()
            )
            confidence = "low"
        if temporal_order is not TemporalOrder.ESTABLISHED:
            finding = CausalFinding.ASSOCIATION_ONLY
            rationale = (
                "Временной порядок причины и эффекта не установлен; "
                "причинный вывод понижен до ассоциации. " + rationale.strip()
            )
            confidence = "low"
        if confounding in {
            ConfoundingAssessment.NOT_ADDRESSED,
            ConfoundingAssessment.UNKNOWN,
        }:
            finding = CausalFinding.ASSOCIATION_ONLY
            rationale = (
                "Контроль смешивающих факторов не подтверждён; "
                "причинный вывод понижен до ассоциации. " + rationale.strip()
            )
            confidence = "low"
        rationale = rationale[:MAX_CAUSAL_RATIONALE_CHARS]

    quote_start = passage.start_offset + passage.text.find(quote) if quote else -1
    quote_end = quote_start + len(quote) if quote else -1
    return CausalPassageAssessment(
        claim_text=claim_text,
        passage=passage,
        finding=finding,
        study_design=study_design,
        identification_strategy=identification,
        temporal_order=temporal_order,
        confounding=confounding,
        quote=quote,
        quote_start=quote_start,
        quote_end=quote_end,
        rationale=rationale.strip(),
        confidence=confidence,
    )
