# Openvence — Technical Stack

**Status:** selected low-cost MVP baseline. Provider free tiers and model availability must be rechecked before release.

## Principles
- Python-first.
- Modular monolith, not microservices.
- Async I/O for Telegram and external APIs.
- Provider adapters for model, search, fact-check lookup, and extraction.
- Typed contracts between pipeline stages.
- No paid fallback, automatic upgrade, or unbounded provider usage.
- Keep the system useful when an external provider is unavailable: report a partial result or abstain.

## Selected MVP stack

| Layer | Technology | Responsibility |
|---|---|---|
| Runtime | Python 3.12+ | Application runtime |
| Telegram | aiogram 3.x | Telegram Bot API |
| Schemas/config | Pydantic v2, pydantic-settings | Validation and settings |
| LLM inference | Groq API | Claim extraction, query planning, evidence analysis, report synthesis |
| Initial model | qwen/qwen3.8-27b on Groq | Reasoning and structured output |
| Web research | Tavily Search API | Search results and source discovery |
| HTTP | httpx | Async provider calls and safe public-page retrieval |
| Article extraction | trafilatura or evaluated alternative | Main text and metadata |
| Database | Deferred | No database in the first research vertical slice |
| Tests | pytest, pytest-asyncio | Automated tests |
| Quality | Ruff, mypy | Lint, format, types |
| Packaging | uv | Dependencies and environments |

## LLM provider: Groq

Use Groq's API endpoint, not OpenAI's API or billing account. Groq provides an OpenAI-compatible API, so the application can keep a narrow internal interface while using Groq-specific credentials and base URL.

- Base URL: https://api.groq.com/openai/v1
- Initial model ID: qwen/qwen3.8-27b
- Secret: GROQ_API_KEY
- Configurable model: GROQ_MODEL
- Use async HTTP requests or the official Groq Python SDK.
- Prefer structured JSON output validated by Pydantic.
- Set explicit request timeouts and conservative output-token limits.
- Handle HTTP 429 and provider outages as retryable/partial states, with bounded retries.
- Never interpret model confidence as proof.
- Do not use the model's internal knowledge as a source citation.

Groq publishes free-tier rate limits by model. The exact account limits are authoritative in the Groq console and can change. The Groq model catalogue lists Qwen 3.8 27B as an available model. Confirm the exact model ID and account-specific limits in the console before deployment; do not design requests that attempt to use the full context. Start with compact prompts and retrieved excerpts.

The Groq Responses API is documented as beta. For the first integration, use the stable Chat Completions endpoint with explicit application-managed search orchestration rather than depending on beta built-in tools.

Official references:
- https://console.groq.com/docs/quickstart
- https://console.groq.com/docs/openai
- https://console.groq.com/docs/models
- https://console.groq.com/docs/rate-limits
- https://console.groq.com/docs/billing-faqs

## Search provider: Tavily

Use Tavily Search API for web discovery. It is not a fact-checking engine: search results are leads that must be opened, evaluated, and connected to individual claims.

- Secret: TAVILY_API_KEY
- Use basic search by default; reserve advanced search for difficult claims.
- Request a small, bounded number of results per query.
- Search neutral formulations and counter-hypotheses.
- Prefer primary sources, official records, research papers, and independent reporting.
- Deduplicate canonical URLs and syndicated copies.
- Store provider attribution and source metadata.

The current public pricing page advertises 1,000 free API credits per month without a credit card. Credits are shared across API operations and reset monthly; the cost depends on endpoint and request options. When the allowance is exhausted, requests stop until reset or an explicit user-approved plan change. Do not enable pay-as-you-go or paid upgrades.

Official references:
- https://www.tavily.com/pricing
- https://docs.tavily.com/

## Provider abstraction

Application code must depend on internal interfaces, not vendor SDK response objects:

- ResearchModel.extract_claims()
- ResearchModel.plan_queries()
- ResearchModel.evaluate_evidence()
- ResearchModel.synthesize_report()
- WebSearch.search()
- PageExtractor.extract()

Normalize provider responses into internal Pydantic models. Keep provider IDs, raw metadata, and citations only where useful for traceability. Provider adapters must be independently replaceable.

## Research orchestration

Do not delegate the whole fact-check to a single model prompt. Use a staged pipeline:
1. Extract atomic, checkable claims.
2. Generate neutral and counter-hypothesis queries.
3. Search the public web with Tavily.
4. Retrieve accessible source pages safely.
5. Extract claim-relevant passages and metadata.
6. Classify evidence as supporting, contradicting, contextual, or inconclusive.
7. Evaluate source quality, date, independence, scope, and methodology.
8. Synthesize a claim-by-claim assessment.
9. Run citation and consistency checks before sending the report.

## Cost controls — mandatory

- No OpenAI API key, SDK, endpoint, or billing integration in the MVP.
- No paid fallback provider.
- No automatic plan upgrades or pay-as-you-go.
- Set per-check caps for claims, search queries, results, page fetches, and model tokens.
- Set a monthly local usage budget for Tavily and stop when it is reached.
- Track usage locally, with provider-reported usage where available.
- Handle 429, quota exhaustion, and timeouts without infinite retries.
- Do not make a search call for every sentence; batch related claims where possible.
- Add an admin-only kill switch for external API calls before public pilot.

A provider's free tier is a quota, not a guarantee of permanent free availability or production SLA.

## Telegram

- Development: long polling.
- Production: HTTPS webhook via FastAPI.
- Validate webhook secret and Telegram update origin.
- Keep handlers thin and delegate to application use cases.
- Respect Telegram formatting and message-size limits.
- Send an acknowledgement for long-running checks.
- Verify group privacy-mode and reply behavior with a test bot.

## Persistence

PostgreSQL is a later target. Initial entities: checks, claims, sources, evidence_items, research_events, and minimal telegram_context. Use UUIDs, UTC timestamps, explicit status enums, and migrations. Do not store complete unrelated chat histories. Define retention and deletion before public launch.

## Media — later phase

Potential tools: FFmpeg, speech-to-text, vision-capable model for sampled frames/OCR, and lawful reverse-image/source tracing integrations. Processing must be asynchronous, size-limited, sandboxed, and covered by retention/deletion controls. Sampled-frame inspection is not proof of authenticity.

## Configuration and deployment

See .env.example. Use typed settings and fail fast when required secrets are absent. Provider keys remain optional while research features are disabled. Initial deployment target: one Linux VPS using Docker Compose, bot/API, PostgreSQL (or managed PostgreSQL), and HTTPS reverse proxy. Add worker/queue and object storage only when needed.

## Deferred decisions

Hosting provider/region, exact package versions, secondary search provider, durable queue, media storage, observability vendor, license, and public release model.
