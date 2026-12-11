"""Guard causal assessments against explicit claim/source scope mismatches."""

from __future__ import annotations

from dataclasses import replace

from openvence.processing.causal_assessment import (
    CausalFinding,
    CausalPassageAssessment,
)
from openvence.processing.claim_source_fit import ClaimSourceFit

_SCOPE_DIMENSIONS = (
    ("числа и единицы", "numeric_details_match"),
    ("период", "temporal_scope_match"),
    ("популяция", "population_scope_match"),
    ("география", "geographic_scope_match"),
    ("дизайн исследования", "study_design_match"),
    ("размер выборки", "sample_size_match"),
    ("метод сбора данных", "data_collection_method_match"),
)


def apply_causal_scope_guardrail(
    assessment: CausalPassageAssessment,
    source_fit: ClaimSourceFit | None,
) -> CausalPassageAssessment:
    """Downgrade causal interpretation when an explicit scope mismatch is known.

    Missing scope markers remain unknown and do not trigger a downgrade.
    A mismatched study may still be useful context, but it cannot be transferred
    to the submitted claim as causal support or contradiction.
    """
    if source_fit is None:
        return assessment

    mismatches = tuple(
        label
        for label, attribute in _SCOPE_DIMENSIONS
        if getattr(source_fit, attribute) is False
    )
    if not mismatches:
        return assessment

    rationale = (
        "Причинный вывод не переносится на заявленный тезис: обнаружено "
        f"несовпадение области исследования ({', '.join(mismatches)}). "
        "Источник может быть контекстом, но не прямым причинным свидетельством. "
        + assessment.rationale
    )
    return replace(
        assessment,
        finding=CausalFinding.INCONCLUSIVE,
        confidence="low",
        rationale=rationale[:700],
        scope_mismatches=mismatches,
    )
