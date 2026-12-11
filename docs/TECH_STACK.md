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
| Primary web search | Tavily Search API | Broad source discovery |
| Secondary news discovery | FreeNewsAPI.io | Additional news discovery through title-only search |
| Additional news discovery | Google News RSS | Keyless RSS search with configurable locale |
| HTTP | httpx | Async provider calls and bounded public-page retrieval |
| Article metadata | Python stdlib HTMLParser/json | Extract publisher metadata from already-fetched pages |
| Local ranking | Pure Python BM25 / TF-IDF | Rank candidate pages by lexical relevance without another API |
| Story grouping | Pure Python token overlap / SequenceMatcher | Tentatively group similar headlines while preserving article records |
| Tests | pytest, pytest-asyncio | Automated tests |
| Quality | Ruff, mypy | Lint, format, types |
| Packaging | uv | Dependencies and environments |
| LLM | Optional Polza.ai | Separate opt-in claim extraction, semantic passage assessment, and causal-evidence assessment; all disabled by default |
| Database | Deferred | No database in the current research slice |

## AI provider: Polza.ai

Polza is an optional OpenAI-compatible gateway for bounded interpretation of already retrieved text. It is not a search provider and never supplies source evidence.

- Causal analysis is enabled by default when `POLZA_API_KEY` is configured; set `POLZA_CAUSAL_ASSESSMENT_ENABLED=false` to disable it.
- The causal assessor runs only for claims deterministically or AI-classified as causal and is capped at four passages per research run.
- It uses `POLZA_ANALYSIS_MODEL` (currently configured as Claude Sonnet 5.5).
- Model output must contain a verbatim quote from the retrieved passage; malformed or unsupported output is discarded.
- Ordinary observational associations, missing temporal order, or unaddressed confounding prevent a causal-evidence label.
- Provider errors leave deterministic search/evidence processing available. The feature does not create a final verdict.
- Polza and its downstream model provider receive the submitted claim and selected retrieved passages. Full-body request/response logging must remain disabled.

## Search provider: Tavily

Tavily is the primary source-discovery provider. It is not a fact-checking engine and its snippets are not treated as verified evidence.

- Secret: TAVILY_API_KEY (optional).
- Search depth: basic by default.
- Maximum results: configured, default 5.
- Monthly local budget setting: 900 credits; usage accounting and a hard stop must be implemented before public pilot.
- If the key is absent or the API is unavailable, the secondary provider can still contribute results.
- No paid plan, pay-as-you-go, or paid fallback may be enabled automatically.

Official references:
- https://www.tavily.com/pricing
- https://docs.tavily.com/

## Search provider: FreeNewsAPI.io

FreeNewsAPI.io is an optional secondary source-discovery provider.

- Secret: FREE_NEWS_API_KEY (optional).
- Endpoint: GET https://api.freenewsapi.io/v1/news with in_title and order_by=recent.
- The current API documentation explicitly removes q, in_subtitle, and in_body; only title search is supported.
- Openvence selects up to five distinct words longer than two characters from the submitted claim. It resolves at most three article records per check through /v1/details to obtain the original publisher URL.
- Requests to the details endpoint are spaced to stay below the provider's published 2 requests/second limit within one search operation.
- A provider error is isolated; Tavily results remain usable.
- Publisher name and provider provenance are retained. Results are deduplicated by URL, with Tavily preferred when both providers return the same URL.
- Full article bodies returned by the API are not copied into the report; Openvence fetches the original publisher page through its bounded page fetcher instead.

Official references:
- https://freenewsapi.io/docs/
- https://freenewsapi.io/terms.php

The provider's website advertises 5,000 requests/day and no paid tiers. Quotas, availability, coverage, and API behavior may change without notice. Its terms provide no uptime or completeness guarantees and state that article content remains owned by publishers. Do not republish full articles or use result counts as a measure of independent corroboration.

## Search provider: Google News RSS

Google News RSS is an optional, keyless news-discovery provider enabled by default.

- No API key or paid account is required.
- Configuration: GOOGLE_NEWS_ENABLED (default true), GOOGLE_NEWS_LANGUAGE (default en-US), and GOOGLE_NEWS_COUNTRY (default US).
- Uses the public Google News RSS search endpoint and returns title, publisher, publication date, snippet, and Google News article URL.
- Requests are bounded by timeout, a 1 MB response limit, and a maximum of 10 results. XML DTD/entity declarations are rejected; only HTTPS links hosted on news.google.com are accepted from the feed.
- Google News URLs are discovery leads, not publisher evidence. The existing SafePageFetcher remains responsible for retrieval and redirect validation.
- RSS availability, ranking, locale coverage, and URL resolution are controlled by Google and are not guaranteed. This provider may fail independently without preventing other providers from contributing results.

Reference: https://news.google.com/


## Optional AI provider: Polza.ai

Polza.ai exposes an OpenAI-compatible API. Openvence uses a small httpx adapter rather than coupling application logic to a vendor SDK.

- Secret: POLZA_API_KEY; optional. Without it, current search behavior is unchanged.
- Base URL: https://polza.ai/api/v1.
- Default model roles: analysis anthropic/claude-sonnet-5.5; fast tasks deepseek/deepseek-v4.1-flash; translation tencent/hy-mt2-30b-a3b; query/document embeddings yandex/text-embeddings-v2-query and yandex/text-embeddings-v2-doc.
- Model IDs are independently configurable and must be checked against the live model catalog.
- The adapter supports model listing, bounded chat completions, and bounded embeddings. It normalizes provider responses and never logs or exposes full prompts, completions, response bodies, or credentials in raised errors.
- No automatic retries, model fallback, or paid-provider fallback are implemented.
- A manual GitHub Actions smoke test checks authentication, model availability, and one short completion. It is manual because it makes a billable request.
- AI assists search; it does not perform source discovery or become evidence. URLs, original passages, and provenance must come from the retrieval pipeline.

References: https://polza.ai/docs and https://polza.ai/models

## Current research behavior

The submitted text is limited to 2,000 characters and each provider receives a query bounded to the first 500 characters. Tavily receives the bounded claim text. FreeNewsAPI receives a title-keyword query derived from that text. Results are merged, filtered to HTTP(S) URLs, and deduplicated by normalized URL.

The page fetcher retrieves only HTTP(S) pages whose host resolves to globally routable addresses, manually validates every redirect, limits redirects/time/bytes, and accepts only HTML/XHTML/plain text. It extracts visible text without executing scripts and reads structured article metadata from JSON-LD, Open Graph, and common HTML metadata tags. Metadata is publisher-supplied and may be absent, stale, malformed, or misleading; it is displayed as metadata, not authenticated fact. Canonical URLs are recorded as metadata and are not followed automatically. DNS is validated before each request, but httpx performs its own connection-time resolution; DNS pinning remains an explicit security gap. Do not treat this as fully SSRF-proof.

Each result is ranked locally with BM25 by default; TF-IDF is available as an alternate application setting. Both algorithms use lexical overlap between the submitted text and the title/snippet/retrieved page text. Scores are not probabilities, source-quality ratings, or truth judgments. Event grouping uses conservative headline token overlap/string similarity and complete-link matching. It is only a navigation aid: similar titles may describe separate events, and different titles may describe the same event. Group membership must never be used as evidence that publishers are independent or share a source. Every article record is retained.

The report must say that these are search leads, not verified evidence. It must not issue Supported/False or any other factual verdict. Search snippets may be incomplete, misleading, stale, or adversarial. FreeNewsAPI title-only search can miss relevant material; a missing result is not evidence that a claim is false.

## LLM integration status

Polza.ai has been selected as the optional first provider and its infrastructure adapter is implemented. The live research workflow does not invoke models yet. Before user-facing use, evaluate model quality, account privacy/retention terms, regional availability, quotas, structured-output support, and costs. Keep application contracts provider-neutral.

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

LLM provider, provenance persistence, claim extraction, evidence evaluation, DNS pinning, durable queue, hosting provider/region, primary/secondary search tuning, observability vendor, license, and public release model.
