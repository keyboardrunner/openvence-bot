"""Validate the provisional semantic-assessment challenge corpus."""

import json
from pathlib import Path

LABELS = {"supports", "contradicts", "context", "inconclusive"}
CORPUS = (
    Path(__file__).parent / "fixtures" / "semantic_assessment_challenges.jsonl"
)


def test_semantic_challenge_corpus_has_valid_provenance_and_labels() -> None:
    cases = [
        json.loads(line)
        for line in CORPUS.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(cases) >= 12
    assert len({case["id"] for case in cases}) == len(cases)
    assert {case["language"] for case in cases} == {"en", "ru"}
    assert {case["challenge_type"] for case in cases} >= {
        "attribution",
        "causality",
        "date_conflict",
        "geographic_scope",
        "negation",
        "population_scope",
        "unit_mismatch",
        "unrelated_passage",
    }

    required = {
        "id",
        "language",
        "challenge_type",
        "claim",
        "passage",
        "gold_label",
        "quote",
        "annotation_status",
        "annotation_note",
    }
    for case in cases:
        assert required <= case.keys(), case.get("id")
        assert case["gold_label"] in LABELS, case["id"]
        assert case["annotation_status"] == "provisional_synthetic", case["id"]
        assert case["claim"].strip() and case["passage"].strip(), case["id"]
        if case["quote"]:
            assert case["quote"] in case["passage"], case["id"]
        else:
            assert case["gold_label"] == "inconclusive", case["id"]
