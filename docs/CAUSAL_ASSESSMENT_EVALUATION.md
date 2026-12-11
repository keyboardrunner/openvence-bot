# Causal assessment — challenge set and evaluation protocol

## Purpose

This fixture is a deterministic regression suite for the validator and guardrails around Polza causal assessment. It is not a measurement of Claude's accuracy: model outputs are authored synthetic examples, not live model responses or empirical research findings.

## Challenge coverage

The JSONL fixture contains eight bilingual synthetic cases covering randomized assignment, quasi-experimental difference-in-differences, observational association with statistical controls only, unknown temporal order, unknown confounder handling, mechanism-only laboratory evidence, contradictory evidence, and insufficient evidence/abstention.

Run: `uv run pytest tests/test_causal_assessment.py tests/test_causal_challenge_corpus.py`

## Interpretation limits

Passing these tests shows that structured classifications and deterministic downgrade rules behave as expected for these cases. It does not show that the model reliably recognizes study designs, evaluates identification assumptions, or generalizes to real studies. A label such as difference-in-differences is not sufficient by itself: parallel-trends assumptions and implementation details require source-level evidence and domain review.

## Next evaluation step

Collect diverse real claim–passage pairs in Russian and English. Have at least two independent reviewers label study design, identification strategy, temporal order, confounding, and expected finding, then adjudicate disagreements. Keep model-output evaluation separate from deterministic parser/guardrail tests. Record model ID, prompt version, timestamp, and token usage without storing full user messages or private passages in ordinary logs. Report per-category confusion and abstention; do not collapse everything into one accuracy score.
