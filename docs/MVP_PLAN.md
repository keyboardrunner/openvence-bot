# Openvence — MVP Delivery Plan

**Goal:** deliver a reliable Telegram fact-checking bot for chat claims, standalone public article/post URLs, and supported video links with accessible transcripts. AI assists claim analysis and research; it does not replace search or evidence.

## Phase 0 — Foundations
- [x] Create Python project configuration and package layout.
- [x] Add typed settings and .env.example.
- [x] Add lint, format, type-check, and test commands.
- [x] Add CI quality checks.

Exit: app starts with validated configuration and passing tests.

## Phase 1 — Telegram vertical slice
- [x] Create Telegram bot and configure token.
- [x] Implement private-chat text intake.
- [x] Implement /start and /help.
- [x] Implement group reply-to-message invocation.
- [x] Verify Telegram bot token through the Telegram API.
- [ ] Verify Telegram privacy-mode behavior with a test group.
- [ ] Add length limits, safe formatting, and friendly errors.

## Phase 2 — Search-first research (no LLM)
- [x] Implement optional typed Tavily settings.
- [x] Implement Tavily adapter with mocked tests.
- [x] Implement a provider-neutral application research service.
- [x] Connect private text and explicit group replies to the same service.
- [x] Return bounded candidate sources and explicit limitations.
- [x] Continue gracefully when Tavily is not configured or unavailable.
- [ ] Add local Tavily usage accounting and a hard monthly quota stop.
- [ ] Add integration smoke test for Tavily without exposing its key.

Exit: submitted text reaches Tavily when configured; results are labelled as leads, never as verified evidence; no verdict is fabricated.

## Phase 3 — Safe source retrieval and URL intake
- [ ] Implement URL validation and SSRF protections.
- [ ] Add safe retrieval with timeouts, DNS/redirect checks, and byte limits.
- [ ] Extract article text and metadata where accessible.
- [x] Handle redirects and unsupported/paywalled pages safely.
- [ ] Separate claims in the page from claims made by the user about the page.
- [ ] Test private IPs, redirect chains, malformed URLs, oversized responses, and extraction failures.

Exit: accessible public pages can be inspected safely; inaccessible pages are reported honestly.

## Phase 4 — Claim and evidence workflow
- [x] Select Polza.ai as the optional first LLM provider; keep its key in Actions secrets.
- [x] Implement a provider adapter for model listing, chat completions, and embeddings.
- [x] Add a manual, bounded Polza API smoke test; do not log full request/response bodies.
- [ ] Implement provider-neutral structured claim extraction.
- [ ] Generate neutral queries and counter-queries.
- [ ] Extract evidence excerpts from retrieved pages with source locations.
- [ ] Evaluate source quality, independence, date, scope, and methodology.
- [ ] Implement claim-by-claim verdicts and abstention.
- [ ] Implement citation integrity checks and golden regression cases.

Exit: clear claims are assessed end-to-end; no unsupported citation is sent as verified evidence; no paid provider or paid fallback can be invoked.

## Phase 5 — Reliability and pilot
- [ ] Add PostgreSQL persistence and migrations.
- [ ] Add check lifecycle and idempotency.
- [ ] Add structured redacted logs and basic metrics.
- [ ] Add rate and concurrency limits.
- [ ] Define retention and deletion behavior.
- [ ] Run a small private pilot.
- [ ] Review false positives/negatives, citation failures, and abstention quality.

## Phase 6 — Video links and transcript-first analysis\n- [ ] Define supported public video platforms and permitted transcript access methods.\n- [ ] Retrieve captions/transcripts with timestamps and language metadata where available.\n- [ ] Extract checkable spoken claims and route them through the existing evidence workflow.\n- [ ] Clearly disclose when transcript coverage is partial or unavailable.\n- [ ] Add mocked tests for captions, missing tracks, language variants, and provider failures.\n\n## Phase 8 — Visual media research (post-MVP)
- [ ] Define supported platforms and file limits.
- [ ] Add durable asynchronous jobs if required.
- [ ] Add audio extraction and transcription.
- [ ] Add key-frame sampling and OCR/vision analysis.
- [ ] Add lawful source tracing integrations where available.
- [ ] Add media-specific provenance and uncertainty reporting.

## Immediate next step
Implement safe retrieval of selected Tavily result pages, with strict SSRF protections, timeouts, redirect validation, content-type allowlists, and response-size limits. Until retrieval and evidence evaluation exist, the bot must continue to label results as search leads only.
