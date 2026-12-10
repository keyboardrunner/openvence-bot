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

The manually annotated corpus is stored in `tests/fixtures/assessment_real_world.jsonl`. It contains claim–passage pairs from eight institutional publishers: WHO, the United Nations, NASA, UNHCR, WMO, Eurostat, IMF, and ECB, in English and Russian. Each row preserves the claim, passage excerpt, source URL, human-assigned passage-role label, and annotation note.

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

## Expanded corpus snapshot (heuristic v2)

The corpus now contains **63 manually annotated claim–passage pairs**:

| Dimension | Cases |
| --- | ---: |
| English | 34 |
| Russian | 29 |
| Supports | 30 |
| Contradicts | 18 |
| Context | 10 |
| Inconclusive | 5 |

Publisher distribution:

| Publisher | Cases |
| --- | ---: |
| WHO | 10 |
| United Nations | 18 |
| NASA | 11 |
| UNHCR | 4 |
| WMO | 4 |
| Eurostat | 8 |
| IMF | 4 |
| ECB | 4 |

The original 39 examples came from WHO, the United Nations, and NASA. Twelve subsequent examples added UNHCR (forced displacement), WMO (climate observations), and Eurostat (EU population statistics). This latest expansion adds 12 examples across IMF (institutional/economic facts), ECB (euro and monetary history), and Eurostat (EU demographics and entity/number disambiguation). Six of the latest Russian additions are translations of English source excerpts, explicitly marked as translations in their annotation notes; they are language-processing tests, not independent Russian-language publications. Across the full corpus, publisher and topic diversity has improved, but it remains institution-heavy and is not representative of live news, social-media claims, controversial topics, or causal claims.

The gold labels were assigned in a single manual annotation pass by the assistant; they have not yet been independently reviewed by a second annotator. Treat them as provisional until that review is done. The latest 12 additions also need independent label review before the corpus is treated as a reliable benchmark.

The first CI run on all 39 cases produced:

| Metric | Result |
| --- | ---: |
| Accuracy | 0.615 (24 / 39) |
| Macro precision | 0.648 |
| Macro recall | 0.635 |
| Macro F1 | 0.601 |
| English accuracy | 0.727 (16 / 22) |
| Russian accuracy | 0.471 (8 / 17) |

These figures are diagnostics for this deliberately small, non-random sample. They are not estimates of production accuracy. The English/Russian subsets also differ in composition, so the gap cannot be attributed to language alone.

### What the errors show

- **Russian morphology and lexical variation:** `вступило` vs `вступление`, `ООН` vs `Организация`, and related inflected forms are often not matched.
- **Negation scope:** constructions such as “is not the fourth planet” and “не была основана” place an auxiliary or article between the negator and the shared content word. The current local negation detector misses these and can invert a contradiction into Supports or Context.
- **Numeric strictness:** a passage can contain the correct figure plus other unrelated numbers (for example, a year and a numbered vaccine dose). The current exact-set comparison abstains even when the relevant number matches. Decimal comma vs decimal point is another mismatch.
- **Semantic paraphrase:** “effective against” vs “do not work against” expresses a contradiction without reusing the same predicate. Lexical matching does not understand that relation.
- **Context boundaries:** a passage about the same institution can be merely topical rather than relevant evidence for the specific proposition. The current lexical threshold sometimes calls such passages Context.

Do not tune the algorithm to this still-small corpus or optimize for its headline accuracy. The next engineering step is independent review of the gold labels, followed by targeted examples for the listed failure modes and a comparison of candidate fixes against both this corpus and the existing adversarial regression suite.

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
