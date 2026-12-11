# ADR 0001: AI-first fact-checking MVP

- **Date:** 2026-12-11
- **Status:** Accepted

## Context

The project accumulated many narrow deterministic and optional AI subsystems before a closed Telegram pilot. Continuing to extend them delays the first useful release and makes the runtime difficult to reason about.

## Decision

Openvence will use one bounded AI research flow, powered initially by Claude Sonnet through Polza, as the sole research decision-maker.

The model is responsible for:
1. Understanding and decomposing the submitted claim.
2. Proposing neutral and disconfirming searches.
3. Reviewing retrieved source material and identifying evidence gaps or conflicts.
4. Requesting at most one bounded follow-up search when needed.
5. Producing a cautious verdict or abstaining.

The application remains responsible for:
- Telegram intake and response delivery.
- Search-provider and safe-page-fetch tools.
- Hard limits on calls, pages, tokens, time and spend.
- Validating that every cited URL was actually retrieved and every quote is an exact substring of retrieved content.
- Treating all user and web content as untrusted input.
- Preserving provenance and reporting access failures honestly.

## Explicit non-goals for first release

No multi-agent framework, embeddings/vector database, new provenance graph features, extra source-fit heuristics, video/OCR/deepfake analysis, or broad expansion of source providers.

Existing modules are not deleted merely to make the architecture look smaller. They are frozen unless a concrete release blocker or production bug requires a change.

## Cost and safety

- One primary model and a bounded number of additional calls.
- No autonomous/unbounded loops.
- No paid model calls in CI.
- AI features remain disabled in default developer/test configuration; production enablement is an explicit deployment decision.
- Search results are leads, not proof. No source, URL, quote or factual claim may be fabricated.
- If evidence is insufficient, return Unverified / Not verifiable rather than forcing False.

## Release acceptance

The first release is ready when a private text claim and a standalone public URL both complete the bounded research flow, the report contains verifiable source links and exact quotations, failure states are honest, and a small closed Telegram pilot can operate with documented limits and retention.
