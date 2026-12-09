# Openvence — Technical Stack

**Status:** proposed MVP baseline. Verify current stable versions and official provider documentation when implementation begins.

## Principles
- Python-first.
- Modular monolith, not microservices.
- Async I/O for Telegram and external APIs.
- Provider adapters for model, search, fact-check lookup, and extraction.
- Typed contracts between pipeline stages.
- Minimal infrastructure until measured needs justify more.

## Proposed stack

| Layer | Technology | Responsibility |
|---|---|---|
| Runtime | Python 3.12+ | Application runtime |
| Telegram | aiogram 3.x | Telegram Bot API |
| HTTP/API | FastAPI | Health endpoint and production webhook |
| Schemas/config | Pydantic v2, pydantic-settings | Validation and settings |
| LLM | Official OpenAI Python SDK, Responses API | Claim extraction and synthesis |
| Web research | Responses API web search tool | Public-web research |
| HTTP fetching | httpx | Safe public-page retrieval |
| Article extraction | trafilatura or evaluated alternative | Main text and metadata |
| Database | PostgreSQL | Checks, claims, sources, evidence |
| ORM/migrations | SQLAlchemy 2.x, Alembic | Persistence |
| Tests | pytest, pytest-asyncio | Automated tests |
| Quality | Ruff, mypy or pyright | Lint, format, types |
| Packaging | uv (preferred) | Dependencies and environments |
| Containers | Docker, Docker Compose | Local development/deployment |

Use a model configured via OPENAI_MODEL. Do not hardcode a model identifier in application logic.

## OpenAI integration
Use the Responses API through the official SDK, behind an internal ResearchModel adapter. Responsibilities include structured claim extraction, query planning, evidence classification, and report synthesis.

Use web search for current public-web research. Verify the current tool schema and citation behavior against official OpenAI documentation during implementation.

- Preserve provider citations and URLs as structured data.
- Validate model output with Pydantic.
- Do not trust model-generated URLs unless present in retrieved results or independently fetched and validated.
- Unsupported model text is not evidence.
- Apply timeouts, token limits, retries, and cost monitoring.
- Version prompts and test them against a fixed evaluation set.

## Search and fact-check providers
Initial web research: OpenAI Responses API web search behind an adapter.
Optional existing-check lookup: Google Fact Check Tools API. Treat matches as prior work and leads; inspect their evidence.
Page retrieval: constrained HTTPX fetcher after SSRF validation. Never bypass access controls.

## Telegram
- Development: long polling.
- Production: HTTPS webhook via FastAPI.
- Validate webhook secret and Telegram update origin.
- Keep handlers thin and delegate to application use cases.
- Respect Telegram formatting and message-size limits.
- Send an acknowledgement for long-running checks.
- Verify group privacy-mode and reply behavior with a test bot.

## Persistence
PostgreSQL is the target from MVP. Initial entities: checks, claims, sources, evidence_items, research_events, and minimal telegram_context. Use UUIDs, UTC timestamps, explicit status enums, and migrations. Use JSONB only for provider-specific metadata that does not merit normalized columns.

Do not store complete unrelated chat histories. Define retention and deletion before public launch.

## Background work
For a small private MVP, a bounded in-process task may be acceptable if failure semantics are clear. Before public launch or substantial media processing, add a durable queue (for example Redis plus Celery or an equivalent). Do not add infrastructure without need.

## Media — later phase
Potential tools: FFmpeg, speech-to-text, vision-capable model for sampled frames/OCR, and lawful reverse-image/source tracing integrations. Processing must be asynchronous, size-limited, sandboxed, and covered by retention/deletion controls. Sampled-frame inspection is not proof of authenticity.

## Configuration and deployment
See .env.example. Use typed settings and fail fast when required secrets are absent. Initial deployment target: one Linux VPS using Docker Compose, bot/API, PostgreSQL (or managed PostgreSQL), and HTTPS reverse proxy. Add worker/queue and object storage only when needed.

## Deferred decisions
Hosting provider/region, exact package versions, secondary search provider, durable queue, media storage, observability vendor, license, and public release model.
