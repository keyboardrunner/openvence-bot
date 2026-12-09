# Openvence

**OPEN THE EVIDENCE.**

Openvence is a Telegram-first fact-checking and open-source research assistant. It accepts claims, selected chat messages, and public links; investigates them using public sources; and returns a traceable assessment with context, caveats, and citations.

> Claims are easy. Evidence matters.

## Principles
- Evidence over opinions.
- Context matters: dates, definitions, denominators, and omitted qualifiers matter.
- Show your work: factual conclusions must link to inspectable evidence.
- Uncertainty is a valid result. Never force a true/false answer.
- Investigate independently; do not assume the submitter or claim author is right.
- Privacy by default: process only explicitly submitted content.

## Primary use cases
1. In a Telegram group, a user replies to a message and invokes the bot to check that exact message.
2. In a private chat, a user sends text or a public URL for fact-checking and context.
3. Later: video/audio transcription, key-frame analysis, and source tracing.

## Documentation
- Product Brief: docs/PRODUCT_BRIEF.md
- PRD: docs/PRD.md
- Technical Stack: docs/TECH_STACK.md
- Architecture: docs/ARCHITECTURE.md
- Research Methodology: docs/RESEARCH_METHODOLOGY.md
- MVP Plan: docs/MVP_PLAN.md
- Coding-agent instructions: AGENTS.md

## Current implementation status

The first Telegram prototype is in place:
- /start and /help command handlers.
- Private messages are acknowledged.
- In groups, /check only accepts a reply to a specific message.
- Automated CI checks formatting, lint, typing, and tests.
- A manual Telegram smoke test verifies the bot token and Telegram API connection.

The fact-checking and web-research pipeline is not connected yet. The smoke test does **not** keep the bot online; it only makes a short API request. A persistent deployment will be added separately.

## Planned low-cost research stack

- **LLM:** Groq API, initially model openai/gpt-oss-120b. The application will use Groq's API endpoint; it will not call OpenAI services.
- **Web search:** Tavily Search API free tier, with a hard monthly usage budget.
- **HTTP:** httpx for provider calls and carefully validated public-page retrieval.
- **Storage:** no database in the first research prototype; persistence is a later milestone.

Both providers sit behind internal interfaces so either can be replaced without changing the research pipeline. Free tiers have rate/usage limits and can change. Openvence must stop cleanly when a limit is reached; it must never silently switch to a paid provider or upgrade an account.

See docs/TECH_STACK.md for provider choices, limits, and safety requirements.

## Cost and secret policy

The MVP must be usable without OpenAI API credentials. Do not add OPENAI_API_KEY or any OpenAI billing dependency.

Use GitHub Actions Secrets for hosted workflows and environment variables for local development. Never commit real tokens or API keys. Provider keys are optional until the research integration is enabled.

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

## Run the Telegram prototype locally

Requirements: Python 3.12+ and uv.

1. Install dependencies:

   ~~~bash
   uv sync --extra dev
   ~~~

2. Create a local .env file (it is ignored by Git) and add your BotFather token:

   ~~~dotenv
   TELEGRAM_BOT_TOKEN=your_telegram_bot_token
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

This first vertical slice intentionally does not call an LLM or use a database. Private text is acknowledged, and group checks require an explicit reply with /check. The bot does not monitor ordinary group messages.

## License
Not decided. Do not add a license without the maintainer's approval.
