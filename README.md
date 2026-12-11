# Openvence

**OPEN THE EVIDENCE.**

Openvence is a Telegram-first fact-checking and open-source research assistant. It accepts claims and explicitly selected chat messages, searches public sources, and is being built to return traceable assessments with context, caveats, and citations.

> Claims are easy. Evidence matters.

## Principles
- Evidence over opinions.
- Context matters: dates, definitions, denominators, and omitted qualifiers matter.
- Show your work: factual conclusions must link to inspectable evidence.
- Uncertainty is a valid result. Never force a true/false answer.
- Investigate independently; do not assume the submitter or claim author is right.
- Privacy by default: process only explicitly submitted content.
- AI assists research and evidence analysis; it never replaces source discovery or becomes evidence itself.\n- AI claim extraction is opt-in and disabled by default; deterministic extraction remains available without paid model calls.

## Primary use cases
1. In a Telegram group, a user replies to a message and invokes the bot to check that exact message.
2. In a private chat, a user sends text for research.
3. Public article/post URLs are accepted directly when safely retrievable; video links and transcript-first analysis are the next media intake slice.

## Documentation
- Product Brief: docs/PRODUCT_BRIEF.md
- PRD: docs/PRD.md
- Technical Stack: docs/TECH_STACK.md
- Architecture: docs/ARCHITECTURE.md
- Research Methodology: docs/RESEARCH_METHODOLOGY.md
- Passage Assessment Evaluation: docs/ASSESSMENT_EVALUATION.md
- MVP Plan: docs/MVP_PLAN.md
- Coding-agent instructions: AGENTS.md

## Current implementation status

The Telegram prototype has a deliberately limited research path:
- /start and /help explain the current capability.
- Private text and explicit group replies are sent to the same application service.
- Tavily is the primary web search provider when TAVILY_API_KEY is configured.
- FreeNewsAPI.io is an optional secondary provider when FREE_NEWS_API_KEY is configured. Its current API supports title-only search, so Openvence extracts up to five meaningful words from the submitted text and uses them as title keywords. It resolves a small number of matching article records to original publisher URLs.
- Google News RSS is an optional, keyless third discovery provider, enabled by default. It searches the public RSS endpoint with configurable language/country settings; it is best-effort and may return Google News redirect URLs rather than direct publisher URLs.
- Publisher RSS/Atom is an optional, keyless fourth discovery provider, enabled by default. Its equal-weight pool includes Mediazona, Meduza, Verstka (via its public RSSAmp archive), BBC News, The Guardian, The Independent (US), Deutsche Welle, Frankfurter Allgemeine Zeitung (FAZ), France 24, Al Jazeera, NPR, ProPublica, CBC, ABC News Australia, El País, ANSA, The Hindu, and The Kyiv Independent. DOXA has no confirmed official feed in the current probe, so Google News remains its discovery route. Feeds are validated and briefly cached; publisher descriptions are discovery snippets, not verified evidence. No outlet receives an automatic credibility score or ranking bonus.
- A failure or missing key for either provider does not prevent results from the other provider from being used.
- Results are merged and deduplicated by normalized URL. Provider and publisher provenance are retained.
- Search results are explicitly labelled as leads; the bot attempts bounded retrieval of public HTML/XHTML/plain-text pages and extracts text without executing scripts.
- Article metadata is extracted from JSON-LD, Open Graph, and common metadata tags: authors, publication date, publisher, language, description, and canonical URL where available.
- Candidate sources are locally ranked with BM25 by default; TF-IDF is also implemented. These scores indicate lexical relevance only, not credibility or truth.
- Similar headlines are grouped into tentative event clusters using conservative title similarity. Individual articles remain visible; a cluster is not proof of a shared origin or independent corroboration.
- A standalone public HTTP(S) URL is fetched directly through the bounded page fetcher; inaccessible pages are reported without pretending to have inspected them. Retrieved pages remain unassessed material, not verified evidence. No truth verdict is generated.
- Input is limited to 2,000 characters; the search query is limited to the first 500 characters.
- CI checks formatting, lint, typing, and tests. The Telegram smoke test verifies the bot token but does not keep the bot online.

An optional Polza.ai adapter is implemented for model catalog lookup, bounded chat completions, and embeddings. It is not yet invoked by the live research pipeline. Model IDs are configurable; no automatic model or paid fallback is used.

This is not yet a complete fact-checker: claim splitting and passage assessment remain narrow heuristics, not semantic reasoning or source-quality evaluation. It does not issue final verdicts. Video links/transcripts, mixed text-plus-URL intake, and audio/video analysis are not yet implemented. Page retrieval uses URL and DNS checks, manual redirect validation, timeouts, content-type allowlisting, and a response byte limit. DNS is checked before each request, but the HTTP client resolves the hostname again while connecting; DNS pinning is not yet implemented, so this is not a complete SSRF guarantee. Those steps must be implemented before the bot describes a claim as supported or false.

## Current low-cost stack

- **Telegram:** aiogram 3.x.
- **Primary web search:** Tavily Search API, optional and bounded.
- **Secondary news discovery:** FreeNewsAPI.io, optional and title-only in the currently documented API.
- **Additional news discovery:** Google News RSS, keyless and enabled by default; configurable via GOOGLE_NEWS_ENABLED, GOOGLE_NEWS_LANGUAGE, and GOOGLE_NEWS_COUNTRY.
- **Local ranking:** pure-Python BM25 (default) and TF-IDF; no external API or paid service.
- **Event grouping:** deterministic title-similarity heuristic with conservative complete-link clustering.
- **Article metadata:** JSON-LD, Open Graph, and HTML metadata extraction through the existing safe page fetcher.
- **HTTP:** httpx.
- **Schemas/config:** Pydantic v2 and pydantic-settings.
- **LLM:** deliberately deferred. No Gemini, Groq, OpenAI, or other model credentials are required now.
- **Storage:** no database in the current vertical slice.

Tavily and FreeNewsAPI are discovery sources, not fact-checking engines. Their snippets and metadata are not treated as verified evidence. FreeNewsAPI's title-only limitation means it can miss relevant stories whose headlines do not contain the selected keywords. Independent corroboration must be based on distinct publishers and underlying evidence, not raw result counts. Free-tier limits can change; stop when the configured allowance is exhausted. No paid fallback, auto-upgrade, or pay-as-you-go is allowed.

## Cost and secret policy

The current prototype needs only TELEGRAM_BOT_TOKEN to run. Add TAVILY_API_KEY and/or FREE_NEWS_API_KEY to enable search providers, and optionally POLZA_API_KEY to enable future AI-assisted research stages. Never commit real tokens or API keys. Polza is optional; no OpenAI API key or billing dependency is used.

## Optional Polza.ai provider

Add POLZA_API_KEY as a GitHub Actions repository secret. The adapter makes no requests until an application workflow invokes it. Full request/response logging is not enabled. Do not enable unofficial upstream gateways for user-submitted material.

The manual Polza API smoke test checks authentication, model catalog access, and one short chat completion (up to 24 output tokens). It never prints the key, prompt, completion, or full request/response bodies. It may incur a small usage charge.

## Run checks from GitHub on a phone

No local Python installation or terminal is needed for these checks.

### Run the automated checks
1. Open the repository on GitHub.
2. Open the **Actions** tab.
3. Select **CI**.
4. Tap **Run workflow**, choose the default branch, and confirm.
5. Open the new run, then the **Lint, type-check, and test** job to inspect the result.

CI also runs automatically on pushes and pull requests.

### Verify the Telegram bot token
1. In **Actions**, select **Telegram bot smoke test**.
2. Tap **Run workflow**, choose the default branch, and confirm.
3. Open the run and its **Verify bot identity through Telegram API** step.

A successful run prints the bot's public username and numeric ID. It never prints the token. If the run reports that TELEGRAM_BOT_TOKEN is missing, check that it was added under **Settings → Secrets and variables → Actions**.

This workflow calls Telegram's getMe API only. It does not start polling and does not leave the bot running.

### Verify the FreeNewsAPI key

1. In **Actions**, select **FreeNewsAPI smoke test**.
2. Tap **Run workflow** and confirm.
3. A successful run reports that the API is reachable and how many article records it returned. It never prints the API key.

This checks the GitHub secret and the provider endpoint; it does not start the Telegram bot.

## Run the Telegram prototype locally

Requirements: Python 3.12+ and uv.

1. Install dependencies:

   ~~~bash
   uv sync --extra dev
   ~~~

2. Create a local .env file (it is ignored by Git) and add your BotFather token. Add either or both search API keys if web search is enabled:

   ~~~dotenv
   TELEGRAM_BOT_TOKEN=your_telegram_bot_token
   TAVILY_API_KEY=your_tavily_api_key
   FREE_NEWS_API_KEY=your_freenewsapi_key
   GOOGLE_NEWS_ENABLED=true
   GOOGLE_NEWS_LANGUAGE=en-US
   GOOGLE_NEWS_COUNTRY=US
PUBLISHER_RSS_ENABLED=true
   APP_ENV=development
   LOG_LEVEL=INFO
   ~~~

3. Start polling:

   ~~~bash
   uv run python -m openvence.bot
   ~~~

4. In Telegram, open your bot and send /start. In a group, reply to a message with /check.

Run the test suite:

~~~bash
uv run pytest
~~~

## License
Not decided. Do not add a license without the maintainer's approval.
