# Passage assessment — evaluation notes

## Purpose

This document records adversarial regression cases and a small manually labeled real-world corpus for the deterministic passage assessor. The corpus is an evaluation aid, not a benchmark of production fact-checking accuracy.

## Current guardrails

- High lexical overlap is necessary but not sufficient for Supports/Contradicts.
- Explicit negation is compared only when the negator directly precedes a term shared with the claim.
- Conflicting numeric values cause abstention; if a relevant passage omits a number from the claim, it can only be Context or Inconclusive, never Supports.
- Conflicting detected proper names cause abstention.
- Attribution, hedging, and selected double/limiting-negation constructions cause abstention.
- The system never turns these passage labels into an overall truth verdict.

## Evaluation corpus

The manually annotated corpus is stored in `tests/fixtures/assessment_real_world.jsonl`. It currently contains seven short passages from public institutional pages (WHO, UN, and NASA), in English and Russian. Each row preserves the claim, passage excerpt, source URL, human-assigned passage-role label, and annotation note.

Gold labels describe the relationship between this specific passage and this specific claim:

- `supports`: the passage directly supports the claim.
- `contradicts`: the passage directly conflicts with the claim.
- `context`: the passage is relevant background but does not establish or refute the claim.
- `inconclusive`: the passage is unrelated or does not provide enough information to determine its role.

The corpus is intentionally small and institution-heavy. It is not representative of news coverage, social-media claims, controversial topics, causal claims, or the full range of Russian and English. Some passages depend on page-level context (for example, a pronoun referring to the page's named agreement); the evaluator supplies the passage alone, so these are also useful tests of a known limitation.

## Run the evaluation

No API keys, network access, paid services, or LLM are needed:

```bash
uv run python scripts/evaluate_assessment.py
```

The report includes accuracy, macro precision/recall/F1, per-label metrics, a confusion matrix, language slices, and individual mismatches. A prediction of `not_assessed` is reported separately and is not silently counted as a correct label.

Metrics from this initial sample are descriptive diagnostics only. Do not use them to claim production accuracy or to calibrate a public confidence score. Expand the corpus and independently review annotations before changing thresholds or using passage labels in user-facing verdicts.

## Initial baseline (heuristic v2)

The first CI evaluation run on the seven-case corpus produced:

| Metric | Result |
| --- | ---: |
| Correct passage labels | 6 / 7 |
| Accuracy | 0.857 |
| Macro precision | 0.875 |
| Macro recall | 0.917 |
| Macro F1 | 0.867 |
| English subset | 5 / 5 |
| Russian subset | 1 / 2 |

The single mismatch is `un-ru-paris-01`: the gold label is `supports`, while the assessor returns `context`. The source uses the noun form `вступление`, while the claim uses the verb form `вступило`; the current lexical matcher does not normalize this morphological relationship. This is a useful diagnostic, not sufficient evidence to add a Russian stemmer or lemmatizer: first expand the Russian evaluation set with more inflection, paraphrase, negation, and entity cases.

The sample is too small and unevenly distributed to interpret the English 5/5 or Russian 1/2 scores as language-level performance.

## Regression dimensions

| Dimension | Expected behavior |
| --- | --- |
| Exact matching statement | Preliminary Supports |
| Same statement with direct negation | Preliminary Contradicts |
| Matching negative statement | Preliminary Supports |
| Russian direct negation | Preliminary Contradicts |
| Different amount | Inconclusive |
| Different named place | Inconclusive |
| Attributed or unverified report | Inconclusive |
| Negation unrelated to the shared action | Inconclusive |
| Double/limiting negation | Inconclusive |
| Related background | Context |
| Unrelated passage | Inconclusive |
| Paraphrase without sufficient lexical overlap | Inconclusive |

## Known limitations

This corpus is hand-authored and deliberately small. It does not measure real-world accuracy at scale, does not cover all inflections or aliases, and is not evidence that the heuristic is reliable in production. In particular:

- Proper-name detection is capitalization-based and will miss aliases, transliterations, and names at sentence starts.
- Numeric token matching is intentionally strict and may abstain when a source adds an unrelated number or expresses the same quantity in a different format.
- Negation handling is local and shallow; complex syntax, scope, sarcasm, and double negatives remain unresolved.
- Attribution and hedging detection is keyword-based and language coverage is incomplete.
- Context selection is sentence-based; adjacent sentences can change meaning.
- A passage may rely on a headline, section heading, preceding sentence, or page-level antecedent that is not present in the extracted excerpt.

Before using passage labels to generate verdicts, Openvence needs a substantially larger manually labeled corpus, human review of disagreements, and measured error rates by language and claim type.
