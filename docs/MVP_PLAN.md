# Openvence — MVP Delivery Plan

**Goal:** deliver a reliable text-and-URL fact-checking Telegram bot before adding media forensics.

## Phase 0 — Foundations
- [x] Create Python project configuration and package layout.
- [x] Add typed settings and .env.example.
- [x] Add lint, format, type-check, and test commands.
- [x] Add CI quality checks.
- [ ] Confirm provisional product defaults and open questions with maintainer.
- [ ] Add Docker Compose for local PostgreSQL only when persistence is needed.

Exit: app starts with validated configuration and passing tests.

## Phase 1 — Telegram vertical slice
- [x] Create Telegram bot and configure token.
- [x] Implement private-chat text intake.
- [x] Implement /start and /help.
- [x] Implement group reply-to-message invocation.
- [x] Verify Telegram bot token through the Telegram API.
- [ ] Verify Telegram privacy-mode behavior with a test group.
- [ ] Add length limits, safe formatting, and friendly errors.

Exit: selected text reaches the same application use case in private and group contexts; unrelated group messages are ignored.

## Phase 2 — Free-tier research integration
- [ ] Create Groq account and API key on the Free tier.
- [ ] Create Tavily account and API key on the free Researcher tier.
- [ ] Add GROQ_API_KEY and TAVILY_API_KEY as GitHub Actions/repository deployment secrets; never commit them.
- [ ] Add optional typed settings and configurable model/search limits.
- [ ] Implement provider adapters: GroqResearchModel and TavilyWebSearch.
- [ ] Add mocked provider tests; CI must not require live provider credentials.
- [ ] Add bounded usage accounting and a hard stop at configured quotas.
- [ ] Implement claim extraction schemas.
- [ ] Implement neutral research queries and counter-queries.
- [ ] Retrieve and normalize public search results.
- [ ] Implement evidence classification and claim-by-claim synthesis.
- [ ] Implement citation integrity checks.
- [ ] Render verdict, rationale, context, sources, caveats, and confidence.
- [ ] Add golden evaluation cases and regression tests.

Exit: clear claims are checked end-to-end; no unsupported citation is sent as verified evidence; no paid provider or paid fallback can be invoked.

## Phase 3 — Public URL intake
- [ ] Implement URL validation and SSRF protections.
- [ ] Add safe retrieval with timeouts and byte limits.
- [ ] Extract article text and metadata where accessible.
- [ ] Handle redirects and unsupported/paywalled pages safely.
- [ ] Separate claims in the page from claims made by the user about the page.
- [ ] Test private IPs, redirect chains, malformed URLs, oversized responses, and extraction failures.

Exit: accessible public pages can be checked; inaccessible pages are reported honestly.

## Phase 4 — Reliability and pilot
- [ ] Add PostgreSQL persistence and migrations.
- [ ] Add check lifecycle and idempotency.
- [ ] Add structured redacted logs and basic metrics.
- [ ] Add rate and concurrency limits.
- [ ] Define retention and deletion behavior.
- [ ] Run a small private pilot.
- [ ] Review false positives/negatives, citation failures, and abstention quality.

Exit: safe, observable pilot for a limited tester group.

## Phase 5 — Media research (post-MVP)
- [ ] Define supported platforms and file limits.
- [ ] Add durable asynchronous jobs if required.
- [ ] Add audio extraction and transcription.
- [ ] Add key-frame sampling and OCR/vision analysis.
- [ ] Add lawful source tracing integrations where available.
- [ ] Add media-specific provenance and uncertainty reporting.
- [ ] Test old footage with misleading captions and genuine footage with incorrect location/date claims.

Exit: reports distinguish what is visible/audible from what external evidence verifies.

## First implementation issue

Build the minimal runnable Telegram bot skeleton.

Acceptance:
- Python package and dependency management configured.
- Typed settings load from environment.
- Startup fails clearly if TELEGRAM_BOT_TOKEN is missing.
- /start and /help work in private chat.
- No live LLM or database integration required for CI.
- Unit tests cover settings and command handlers.
- README includes local setup.

Do not begin with a multi-agent framework. First establish a working, testable Telegram vertical slice.
