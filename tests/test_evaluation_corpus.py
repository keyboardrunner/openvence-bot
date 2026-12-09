"""Sanity checks for the manually labeled real-world evaluation corpus."""

import json
from pathlib import Path

from openvence.processing.assessment import AssessmentLabel

CORPUS = Path(__file__).parent / "fixtures" / "assessment_real_world.jsonl"


def test_real_world_corpus_has_valid_and_diverse_annotations() -> None:
    cases = [json.loads(line) for line in CORPUS.read_text(encoding="utf-8").splitlines() if line]
    assert len(cases) >= 6
    assert len({case["id"] for case in cases}) == len(cases)
    assert {case["language"] for case in cases} >= {"en", "ru"}
    assert {case["gold_label"] for case in cases} >= {
        AssessmentLabel.SUPPORTS.value,
        AssessmentLabel.CONTRADICTS.value,
        AssessmentLabel.CONTEXT.value,
        AssessmentLabel.INCONCLUSIVE.value,
    }
    for case in cases:
        assert case["claim"].strip()
        assert case["passage"].strip()
        assert case["source_url"].startswith("https://")
        assert case["annotation_note"].strip()
