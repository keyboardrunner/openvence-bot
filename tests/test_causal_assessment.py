"""Tests for cautious causal assessment and Polza integration."""

import json
from types import SimpleNamespace

import pytest

from openvence.processing.causal_assessment import (
    CausalAssessmentError,
    CausalFinding,
    ConfoundingAssessment,
    IdentificationStrategy,
    StudyDesign,
    TemporalOrder,
    parse_causal_assessment,
)
from openvence.processing.evidence import CandidatePassage
from openvence.providers.llm.causal_assessor import PolzaCausalAssessor


def _passage(text: str) -> CandidatePassage:
    return CandidatePassage(
        claim_text="The policy reduced mortality.",
        text=text,
        requested_url="https://example.org/study",
        final_url="https://example.org/study",
        page_title="Study report",
        publisher="Example Research",
        authors=("Research team",),
        published_at=None,
        start_offset=40,
        end_offset=40 + len(text),
        relevance_score=0.9,
    )


def _payload(**overrides: object) -> str:
    value: dict[str, object] = {
        "finding": "causal_evidence",
        "study_design": "randomized_experiment",
        "identification_strategy": "randomized_assignment",
        "temporal_order": "established",
        "confounding": "addressed",
        "quote": "The randomized trial found lower mortality in the intervention group.",
        "rationale": "Random assignment and temporal ordering are described.",
        "confidence": "medium",
    }
    value.update(overrides)
    return json.dumps(value)


def test_accepts_causal_evidence_with_randomized_design_and_exact_quote() -> None:
    quote = "The randomized trial found lower mortality in the intervention group."
    passage = _passage(quote)
    result = parse_causal_assessment(
        _payload(quote=quote),
        "The policy reduced mortality.",
        passage,
    )
    assert result.finding is CausalFinding.CAUSAL_EVIDENCE
    assert result.quote_start == passage.start_offset
    assert result.quote_end == passage.start_offset + len(quote)


def test_observational_study_with_controls_is_downgraded_to_association() -> None:
    quote = "The observational study found lower mortality after the policy."
    passage = _passage(quote)
    result = parse_causal_assessment(
        _payload(
            study_design="observational",
            identification_strategy="statistical_controls_only",
            quote=quote,
        ),
        "The policy reduced mortality.",
        passage,
    )
    assert result.finding is CausalFinding.ASSOCIATION_ONLY
    assert result.confidence == "low"
    assert "стратегия причинной идентификации" in result.rationale


@pytest.mark.parametrize(
    ("temporal_order", "confounding"),
    [
        ("unknown", "addressed"),
        ("established", "unknown"),
        ("not_established", "partially_addressed"),
    ],
)
def test_missing_temporal_or_confounder_support_blocks_causal_finding(
    temporal_order: str, confounding: str
) -> None:
    quote = "The randomized trial found lower mortality in the intervention group."
    passage = _passage(quote)
    result = parse_causal_assessment(
        _payload(quote=quote, temporal_order=temporal_order, confounding=confounding),
        "The policy reduced mortality.",
        passage,
    )
    assert result.finding is CausalFinding.ASSOCIATION_ONLY
    assert result.confidence == "low"


def test_accepts_quasi_experimental_identification_when_scope_is_explicit() -> None:
    quote = "A difference-in-differences design compared treated and untreated regions."
    passage = _passage(quote)
    result = parse_causal_assessment(
        _payload(
            study_design="quasi_experimental",
            identification_strategy="difference_in_differences",
            quote=quote,
        ),
        "The policy reduced mortality.",
        passage,
    )
    assert result.finding is CausalFinding.CAUSAL_EVIDENCE


def test_rejects_invented_causal_quote() -> None:
    passage = _passage("The study found an association between policy exposure and mortality.")
    with pytest.raises(CausalAssessmentError, match="exact source substring"):
        parse_causal_assessment(
            _payload(quote="The policy caused mortality to decline."),
            "The policy reduced mortality.",
            passage,
        )


def test_inconclusive_may_have_no_quote() -> None:
    passage = _passage("The report discusses the policy background.")
    result = parse_causal_assessment(
        _payload(
            finding="inconclusive",
            quote="",
            rationale="The passage does not describe an outcome or study design.",
            confidence="low",
            study_design="unknown",
            identification_strategy="none_reported",
            temporal_order="unknown",
            confounding="unknown",
        ),
        "The policy reduced mortality.",
        passage,
    )
    assert result.finding is CausalFinding.INCONCLUSIVE
    assert result.quote_start == -1


@pytest.mark.asyncio
async def test_polza_adapter_uses_configured_model_and_validates_response() -> None:
    quote = "A difference-in-differences design compared treated and untreated regions."
    passage = _passage(quote)

    class FakePolza:
        model: str | None = None
        messages: list[dict[str, str]] | None = None

        async def chat_completion(
            self, model: str, messages: list[dict[str, str]], max_tokens: int
        ) -> SimpleNamespace:
            self.model = model
            self.messages = messages
            assert max_tokens > 0
            return SimpleNamespace(
                content=_payload(
                    study_design="quasi_experimental",
                    identification_strategy="difference_in_differences",
                    quote=quote,
                )
            )

    client = FakePolza()
    assessor = PolzaCausalAssessor(client, "anthropic/claude-sonnet-5.5")  # type: ignore[arg-type]
    result = await assessor.assess("The policy reduced mortality.", passage)

    assert client.model == "anthropic/claude-sonnet-5.5"
    assert client.messages is not None
    assert "Do not use outside knowledge" in client.messages[0]["content"]
    assert result.finding is CausalFinding.CAUSAL_EVIDENCE
