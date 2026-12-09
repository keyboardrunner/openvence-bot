# Openvence — Technical Stack

**Status:** staged MVP baseline. The current slice intentionally works without an LLM.

## Principles
- Python-first modular monolith.
- Async I/O for Telegram and external APIs.
- Typed contracts between application and provider layers.
- Optional external services; clear partial results when unavailable.
- No paid fallback, automatic upgrade, or unbounded provider usage.

## Current stack

| Layer | Technology | Responsibility |
|---|---|---|
| Runtime | Python 3.12+ | Application runtime |
| Telegram | aiogram 3.x | Telegram Bot API |
| Schemas/config | Pydantic v2, pydantic-settings | Validation and settings |
| Web search | Tavily Search API | Bounded source discovery |
| HTTP | httpx | Async provider calls and bounded public-page retrieval |
| Tests | pytest, pytest-asyncio | Automated tests |
| Quality | Ruff, mypy | Lint, format, types |
| Packaging | uv | Dependencies and environments |
| LLM | Deferred | No model account or API key needed for the current phase |
| Database | Deferred | No database in the current research slice |

## Search provider: Tavily

Tavily is used only to discover candidate sources. It is not a fact-checking engine and its snippets are not treated as verified evidence.

- Secret: TAVILY_API_KEY (optional).
- Search depth: basic by default.
- Maximum results: configured, default 5.
- Monthly local budget setting: 900 credits; usage accounting and a hard stop must be implemented before public pilot.
- If the key is absent or the API is unavailable, the bot reports that search could not be performed.
- No paid plan, pay-as-you-go, or paid fallback may be enabled automatically.

Official references:
- https://www.tavily.com/pricing
- https://docs.tavily.com/

## Current research behavior

The first research slice sends the submitted text to Tavily as one bounded query (first 500 characters). It accepts up to the configured number of results, filters non-HTTP(S) URLs, and renders title, URL, and a short snippet. The entire input is limited to 2,000 characters.

The report must say that these are search leads, not verified evidence. It must not issue Supported/False or any other factual verdict. Search snippets may be incomplete, misleading, stale, or adversarial. The page fetcher retrieves only HTTP(S) pages whose host resolves to globally routable addresses, manually validates every redirect, limits redirects/time/bytes, and accepts only HTML/XHTML/plain text. It extracts text and title without executing scripts. DNS is validated before each request, but httpx performs its own connection-time resolution; DNS pinning remains an explicit security gap. Do not treat this as fully SSRF-proof.\n\nThe next stages are provenance capture, claim extraction, neutral and counter-query planning, evidence evaluation, and citation checks.

## LLM integration — deferred

No LLM provider is selected. Do not add Gemini, Groq, OpenAI, model SDKs, API credentials, or billing dependencies until the maintainer explicitly chooses a provider and can access it. Keep application contracts provider-neutral so a model can be added later without changing Telegram handlers.

When reconsidered, evaluate account availability, regional access, free-tier limits, data retention/training terms, rate limits, structured-output support, and whether a hard no-paid-fallback policy can be enforced.

## Cost and safety controls

- No OpenAI API key, SDK, endpoint, or billing integration.
- No paid fallback or automatic plan upgrades.
- Bound input length, query length, result count, request timeout, and response size.
- Track Tavily usage and stop before the configured monthly cap before public pilot.
- Handle 429, quota exhaustion, and network failures without infinite retries.
- Do not treat search snippets as proof.
- Never log message bodies, credentials, private URLs, or provider keys.

A provider's free tier is a quota, not a guarantee of permanent free availability or production SLA.

## Telegram and deployment

- Development: long polling.
- Production: HTTPS webhook via FastAPI.
- Keep handlers thin and delegate to application use cases.
- Process only private messages explicitly sent to the bot or group messages explicitly selected by reply/command.
- Respect Telegram formatting and message-size limits.
- Verify group privacy-mode and reply behavior with a test bot.

## Deferred decisions

LLM provider, safe public-page extraction, persistence, hosting provider/region, secondary search provider, durable queue, media storage, observability vendor, license, and public release model.
