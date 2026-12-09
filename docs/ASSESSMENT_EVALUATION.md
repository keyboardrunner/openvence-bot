# Passage assessment — evaluation notes

## Purpose

This document records a small adversarial regression set for the deterministic passage assessor. It is intended to catch known unsafe shortcuts, not to estimate real-world accuracy.

## Current guardrails

- High lexical overlap is necessary but not sufficient for Supports/Contradicts.
- Explicit negation is compared only when the negator directly precedes a term shared with the claim.
- Conflicting numeric values cause abstention; if a relevant passage omits a number from the claim, it can only be Context or Inconclusive, never Supports.
- Conflicting detected proper names cause abstention.
- Attribution, hedging, and selected double/limiting-negation constructions cause abstention.
- The system never turns these passage labels into an overall truth verdict.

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

This corpus is hand-authored and deliberately small. It does not measure precision/recall on naturally occurring claims, does not cover all inflections or aliases, and is not evidence that the heuristic is reliable in production. In particular:

- Proper-name detection is capitalization-based and will miss aliases, transliterations, and names at sentence starts.
- Numeric token matching is intentionally strict and may abstain when a source adds an unrelated number or expresses the same quantity in a different format.
- Negation handling is local and shallow; complex syntax, scope, sarcasm, and double negatives remain unresolved.
- Attribution and hedging detection is keyword-based and language coverage is incomplete.
- Context selection is sentence-based; adjacent sentences can change meaning.

Before using passage labels to generate verdicts, Openvence needs a larger manually labeled corpus, human review of disagreements, and measured error rates by language and claim type.
