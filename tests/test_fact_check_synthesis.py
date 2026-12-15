from __future__ import annotations

import json
from dataclasses import replace

from openvence.processing.claims import Claim, ClaimKind
from openvence.processing.evidence import CandidatePassage
from openvence.processing.fact_check import (
    FactCheckVerdict,
    FreshnessStatus,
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


def test_parse_fact_check_synthesis_abstains_on_invented_quote() -> None:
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

    result = parse_fact_check_synthesis(
        json.dumps(payload),
        (claim,),
        (("E1", passage),),
        "test-model",
    )

    finding = result.findings[0]
    assert finding.verdict is FactCheckVerdict.UNVERIFIED
    assert finding.confidence == "low"
    assert finding.evidence == ()
    assert "дословность" in finding.rationale
    assert finding.freshness_status is FreshnessStatus.UNKNOWN


def test_invalid_quote_for_one_claim_does_not_discard_other_valid_findings() -> None:
    first = _claim()
    second = Claim("A second measurable claim.", ClaimKind.FACTUAL, True, "candidate")
    first_passage = _passage()
    second_text = "The second claim is independently confirmed."
    second_passage = replace(
        _passage(second_text),
        claim_text=second.text,
        requested_url="https://example.org/second",
        final_url="https://example.org/second",
    )
    payload = {
        "assessments": [
            {
                "claim": first.text,
                "verdict": "false",
                "confidence": "high",
                "rationale": "The source contradicts the claim.",
                "limitations": [],
                "evidence": [
                    {
                        "evidence_id": "E1",
                        "stance": "contradicts",
                        "quote": "This fabricated quote is not in the source.",
                    }
                ],
            },
            {
                "claim": second.text,
                "verdict": "supported",
                "confidence": "high",
                "rationale": "The second source states the claim.",
                "limitations": [],
                "evidence": [
                    {
                        "evidence_id": "E2",
                        "stance": "supports",
                        "quote": second_text,
                    }
                ],
            },
        ]
    }

    result = parse_fact_check_synthesis(
        json.dumps(payload),
        (first, second),
        (("E1", first_passage), ("E2", second_passage)),
        "test-model",
    )

    assert [finding.verdict for finding in result.findings] == [
        FactCheckVerdict.UNVERIFIED,
        FactCheckVerdict.SUPPORTED,
    ]
    assert result.findings[0].evidence == ()
    assert result.findings[1].evidence[0].quote == second_text


def test_parse_fact_check_synthesis_abstains_on_wrong_claim_evidence_pair() -> None:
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
    result = parse_fact_check_synthesis(
        json.dumps(payload),
        (claim, other_claim),
        (("E1", passage),),
        "test-model",
    )
    assert [finding.verdict for finding in result.findings] == [
        FactCheckVerdict.UNVERIFIED,
        FactCheckVerdict.UNVERIFIED,
    ]
    assert all(not finding.evidence for finding in result.findings)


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


def test_freshness_is_independent_and_requires_exact_temporal_evidence() -> None:
    claim = _claim()
    passage = replace(
        _passage("As of 2026-12-13, the city population is 2 million."),
        published_at="2026-12-13",
    )
    payload = {
        "assessments": [
            {
                "claim": claim.text,
                "verdict": "unverified",
                "confidence": "low",
                "rationale": "The source does not establish the submitted claim.",
                "limitations": [],
                "evidence": [],
                "freshness": {
                    "status": "current",
                    "rationale": "A dated source describes the status as of the assessment date.",
                    "evidence": [
                        {
                            "evidence_id": "E1",
                            "quote": "As of 2026-12-13, the city population is 2 million.",
                        }
                    ],
                },
            }
        ]
    }

    result = parse_fact_check_synthesis(
        json.dumps(payload),
        (claim,),
        (("E1", passage),),
        "test-model",
        as_of="2026-12-13",
    )

    finding = result.findings[0]
    assert finding.verdict is FactCheckVerdict.UNVERIFIED
    assert finding.freshness_status is FreshnessStatus.CURRENT
    assert finding.freshness_evidence[0].quote.startswith("As of 2026-12-13")
    assert result.as_of == "2026-12-13"


def test_current_or_outdated_freshness_requires_cited_evidence() -> None:
    claim = _claim()
    payload = {
        "assessments": [
            {
                "claim": claim.text,
                "verdict": "unverified",
                "confidence": "low",
                "rationale": "There is not enough evidence.",
                "limitations": [],
                "evidence": [],
                "freshness": {
                    "status": "outdated",
                    "rationale": "A later event superseded this information.",
                    "evidence": [],
                },
            }
        ]
    }

    result = parse_fact_check_synthesis(
        json.dumps(payload),
        (claim,),
        (("E1", _passage()),),
        "test-model",
    )
    assert result.findings[0].freshness_status is FreshnessStatus.UNKNOWN
    assert result.findings[0].freshness_evidence == ()


def test_select_synthesis_passages_includes_newest_dated_material() -> None:
    claim = _claim()
    older = replace(
        _passage("The city population was 2 million in the 2022 census."),
        published_at="2022-05-01",
        relevance_score=0.95,
    )
    newer = replace(
        _passage("The latest 2026 estimate reports a population of 2.1 million."),
        published_at="2026-11-20",
        relevance_score=0.55,
    )

    selected = select_synthesis_passages((claim,), (older, newer))

    assert selected[0][1] == older
    assert selected[1][1] == newer


def test_freshness_rejects_quotes_without_a_temporal_anchor() -> None:
    claim = _claim()
    passage = replace(
        _passage("The city population is 2 million according to the census."),
        published_at=None,
    )
    payload = {
        "assessments": [
            {
                "claim": claim.text,
                "verdict": "unverified",
                "confidence": "low",
                "rationale": "The claim remains unresolved.",
                "limitations": [],
                "evidence": [],
                "freshness": {
                    "status": "current",
                    "rationale": "The status is current.",
                    "evidence": [
                        {
                            "evidence_id": "E1",
                            "quote": "The city population is 2 million",
                        }
                    ],
                },
            }
        ]
    }

    result = parse_fact_check_synthesis(
        json.dumps(payload),
        (claim,),
        (("E1", passage),),
        "test-model",
    )
    assert result.findings[0].freshness_status is FreshnessStatus.UNKNOWN
    assert result.findings[0].freshness_evidence == ()


def test_near_verbatim_quote_accepts_small_word_level_drift_and_returns_source_text() -> None:
    claim = _claim()
    source_quote = (
        "The independent census report confirms the city population reached "
        "2 million residents in January."
    )
    passage = _passage(f"According to officials, {source_quote} The report is public.")
    model_quote = (
        "The independent census report confirmed the city population reached "
        "2 million residents in January."
    )
    payload = {
        "assessments": [
            {
                "claim": claim.text,
                "verdict": "supported",
                "confidence": "medium",
                "rationale": "The retrieved passage supports the population figure.",
                "limitations": [],
                "evidence": [{"evidence_id": "E1", "stance": "supports", "quote": model_quote}],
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
    assert result.findings[0].evidence[0].quote == source_quote


def test_quote_match_normalizes_html_entities_and_typographic_punctuation() -> None:
    from openvence.processing.fact_check import _match_retrieved_quote

    source = "The minister said it wasn’t a “final decision” &amp; would be reviewed."
    candidate = 'The minister said it wasn’t a "final decision" & would be reviewed.'

    assert _match_retrieved_quote(candidate, source) == source


def test_near_quote_tolerance_rejects_paraphrases_and_unrelated_text() -> None:
    from openvence.processing.fact_check import _match_retrieved_quote

    source = (
        "The independent census report confirms the city population reached "
        "2 million residents in January."
    )
    paraphrase = (
        "An official demographic study says the urban area now has roughly two million inhabitants."
    )

    assert _match_retrieved_quote(paraphrase, source) is None


def test_parses_named_source_attribution_only_when_exact_quote_contains_name() -> None:
    claim = _claim()
    passage_text = "Такие данные приводит по итогам подсчёта «Осторожно, Москва»."
    passage = _passage(passage_text)
    payload = {
        "assessments": [
            {
                "claim": claim.text,
                "verdict": "supported",
                "confidence": "medium",
                "rationale": "The figure is supported by the retrieved report.",
                "limitations": [],
                "evidence": [
                    {
                        "evidence_id": "E1",
                        "stance": "supports",
                        "quote": passage_text,
                    }
                ],
                "source_attributions": [
                    {
                        "source_name": "Осторожно, Москва",
                        "evidence_id": "E1",
                        "quote": passage_text,
                    },
                    {
                        "source_name": "Другой источник",
                        "evidence_id": "E1",
                        "quote": passage_text,
                    },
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

    assert [item.source_name for item in result.findings[0].source_attributions] == [
        "Осторожно, Москва"
    ]
    assert result.findings[0].source_attributions[0].quote == passage_text
