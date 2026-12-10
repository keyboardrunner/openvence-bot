"""Tests for exact-source validation of semantic assessment candidates."""

import json

import pytest

from openvence.processing.evidence import CandidatePassage
from openvence.processing.semantic_assessment import (
    SemanticAssessmentError,
    SemanticLabel,
    parse_semantic_assessment,
)


def _passage(text: str) -> CandidatePassage:
    return CandidatePassage(
        claim_text="The council approved 12 million euros.",
        text=text,
        requested_url="https://example.org/report",
        final_url="https://example.org/report",
        page_title="Council report",
        publisher="Example",
        authors=(),
        published_at=None,
        start_offset=100,
        end_offset=100 + len(text),
        relevance_score=1.0,
    )


def _payload(**overrides: object) -> str:
    value: dict[str, object] = {
        "label": "supports",
        "quote": "The council approved 12 million euros.",
        "rationale": "The passage directly states the same amount and action.",
        "confidence": "high",
    }
    value.update(overrides)
    return json.dumps(value)


def test_accepts_exact_quote_and_maps_absolute_offsets() -> None:
    passage = _passage("Intro. The council approved 12 million euros. Details.")
    result = parse_semantic_assessment(
        _payload(quote="The council approved 12 million euros."),
        "The council approved 12 million euros.",
        passage,
    )
    assert result.label is SemanticLabel.SUPPORTS
    assert result.quote_start == passage.start_offset + passage.text.index(result.quote)
    assert result.quote_end == result.quote_start + len(result.quote)


def test_rejects_paraphrased_or_invented_quote() -> None:
    passage = _passage("The council approved 12 million euros.")
    with pytest.raises(SemanticAssessmentError, match="exact source substring"):
        parse_semantic_assessment(
            _payload(quote="The municipality adopted a 12m budget."),
            "The council approved 12 million euros.",
            passage,
        )


def test_numeric_detail_mismatch_downgrades_to_inconclusive() -> None:
    passage = _passage("The council approved 21 million euros.")
    result = parse_semantic_assessment(
        _payload(quote="The council approved 21 million euros."),
        "The council approved 12 million euros.",
        passage,
    )
    assert result.label is SemanticLabel.INCONCLUSIVE
    assert result.confidence == "low"


@pytest.mark.parametrize(
    ("claim", "passage_text", "quote"),
    [
        (
            "The project cost 5 billion euros.",
            "The project cost 5 million euros.",
            "The project cost 5 million euros.",
        ),
        (
            "Проект стоил 5 миллиардов евро.",
            "Проект стоил 5 миллионов евро.",
            "Проект стоил 5 миллионов евро.",
        ),
    ],
)
def test_quantity_scale_mismatch_downgrades_to_inconclusive(
    claim: str, passage_text: str, quote: str
) -> None:
    passage = _passage(passage_text)
    result = parse_semantic_assessment(
        _payload(quote=quote),
        claim,
        passage,
    )
    assert result.label is SemanticLabel.INCONCLUSIVE
    assert result.confidence == "low"


def test_inconclusive_may_have_no_quote() -> None:
    passage = _passage("The report discusses the annual budget.")
    result = parse_semantic_assessment(
        _payload(
            label="inconclusive",
            quote="",
            rationale="The passage does not address the approval claim.",
            confidence="low",
        ),
        "The council approved 12 million euros.",
        passage,
    )
    assert result.label is SemanticLabel.INCONCLUSIVE
    assert result.quote_start == -1


@pytest.mark.parametrize(
    "payload",
    [
        "not json",
        json.dumps(
            {"label": "probably_true", "quote": "x", "rationale": "x", "confidence": "high"}
        ),
        json.dumps({"label": "supports", "quote": "x", "rationale": "", "confidence": "high"}),
        json.dumps({"label": "supports", "quote": "x", "rationale": "x", "confidence": "certain"}),
    ],
)
def test_rejects_malformed_or_unsupported_output(payload: str) -> None:
    passage = _passage("The council approved 12 million euros.")
    with pytest.raises(SemanticAssessmentError):
        parse_semantic_assessment(
            payload,
            "The council approved 12 million euros.",
            passage,
        )
