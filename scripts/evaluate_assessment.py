"""Run the manually labeled passage-assessment evaluation corpus.

Usage: uv run python scripts/evaluate_assessment.py
This is an offline, deterministic evaluation; it makes no network/API calls.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from openvence.processing.assessment import AssessmentLabel, assess_passages
from openvence.processing.claims import extract_claims
from openvence.processing.evidence import CandidatePassage

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "tests" / "fixtures" / "assessment_real_world.jsonl"
LABELS = tuple(label.value for label in AssessmentLabel)


def load_cases(path: Path = CORPUS) -> list[dict[str, Any]]:
    """Load and validate the human-labeled JSONL corpus."""
    cases = [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    required = {
        "id",
        "language",
        "claim_type",
        "claim",
        "passage",
        "gold_label",
        "source_title",
        "source_url",
        "annotation_note",
    }
    for case in cases:
        missing = required - case.keys()
        if missing:
            raise ValueError(f"{case.get('id', '<unknown>')}: missing fields {sorted(missing)}")
        if case["gold_label"] not in LABELS:
            raise ValueError(f"{case['id']}: unsupported gold label {case['gold_label']!r}")
    if not cases:
        raise ValueError("Evaluation corpus is empty")
    return cases


def predict(case: dict[str, Any]) -> str:
    """Run the production passage assessor against one annotated example."""
    claims = extract_claims(case["claim"])
    if len(claims) != 1 or not claims[0].checkable:
        return "not_assessed"

    passage_text = case["passage"]
    passage = CandidatePassage(
        claim_text=claims[0].text,
        text=passage_text,
        requested_url=case["source_url"],
        final_url=case["source_url"],
        page_title=case["source_title"],
        publisher=None,
        authors=(),
        published_at=None,
        start_offset=0,
        end_offset=len(passage_text),
        relevance_score=1.0,
    )
    assessments = assess_passages(claims, (passage,))
    return assessments[0].label.value if assessments else "not_assessed"


def metrics(cases: list[dict[str, Any]], predictions: list[str]) -> dict[str, Any]:
    """Calculate one-vs-rest metrics and a gold-row/prediction-column matrix."""
    prediction_labels = (*LABELS, "not_assessed")
    confusion = {
        gold: {pred: 0 for pred in prediction_labels}
        for gold in LABELS
    }
    for case, prediction in zip(cases, predictions, strict=True):
        normalized_prediction = prediction if prediction in LABELS else "not_assessed"
        confusion[case["gold_label"]][normalized_prediction] += 1

    per_label: dict[str, dict[str, float]] = {}
    for label in LABELS:
        true_positive = confusion[label][label]
        false_positive = sum(confusion[gold][label] for gold in LABELS if gold != label)
        false_negative = sum(
            confusion[label][pred] for pred in prediction_labels if pred != label
        )
        precision = (
            true_positive / (true_positive + false_positive)
            if true_positive + false_positive
            else 0.0
        )
        recall = (
            true_positive / (true_positive + false_negative)
            if true_positive + false_negative
            else 0.0
        )
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_label[label] = {
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(f1, 3),
        }

    assessed = sum(prediction in LABELS for prediction in predictions)
    correct = sum(
        case["gold_label"] == prediction
        for case, prediction in zip(cases, predictions, strict=True)
    )
    return {
        "cases": len(cases),
        "assessed": assessed,
        "not_assessed": len(cases) - assessed,
        "accuracy": round(correct / len(cases), 3),
        "macro_precision": round(
            sum(item["precision"] for item in per_label.values()) / len(LABELS), 3
        ),
        "macro_recall": round(sum(item["recall"] for item in per_label.values()) / len(LABELS), 3),
        "macro_f1": round(sum(item["f1"] for item in per_label.values()) / len(LABELS), 3),
        "per_label": per_label,
        "confusion_matrix_rows_gold_columns_prediction": confusion,
    }


def main() -> None:
    cases = load_cases()
    predictions = [predict(case) for case in cases]
    mismatches = [
        {
            "id": case["id"],
            "gold": case["gold_label"],
            "predicted": prediction,
            "language": case["language"],
        }
        for case, prediction in zip(cases, predictions, strict=True)
        if case["gold_label"] != prediction
    ]

    by_language: dict[str, list[int]] = defaultdict(list)
    by_claim_type: dict[str, list[int]] = defaultdict(list)
    for index, case in enumerate(cases):
        by_language[case["language"]].append(index)
        by_claim_type[case["claim_type"]].append(index)

    report = {
        "method": "deterministic_heuristic_v2",
        "warning": (
            "Small manually labeled corpus; descriptive diagnostics only, "
            "not a production accuracy estimate."
        ),
        "overall": metrics(cases, predictions),
        "by_language": {
            language: metrics(
                [cases[index] for index in indices],
                [predictions[index] for index in indices],
            )
            for language, indices in sorted(by_language.items())
        },
        "by_claim_type": {
            claim_type: metrics(
                [cases[index] for index in indices],
                [predictions[index] for index in indices],
            )
            for claim_type, indices in sorted(by_claim_type.items())
        },
        "mismatches": mismatches,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
