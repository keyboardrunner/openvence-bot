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

## Status
Product definition and MVP preparation. Implementation has not started. Decisions in these documents are the initial working baseline and may be revised by the maintainer.

## Initial stack
Python, aiogram, OpenAI Responses API with web search, PostgreSQL, SQLAlchemy, and Alembic. See docs/TECH_STACK.md.

Do not commit secrets. Use environment variables and a local untracked .env file. See .env.example.

## License
Not decided. Do not add a license without the maintainer's approval.
