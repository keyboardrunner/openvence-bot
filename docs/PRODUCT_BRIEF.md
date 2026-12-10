# Openvence — Product Brief

**Tagline:** OPEN THE EVIDENCE.  
**Category:** AI-assisted fact-checking and open-source research  
**Primary interface:** Telegram bot  
**Status:** Initial product definition

## Vision
Openvence helps people investigate claims encountered in conversations and online media. A user selects a Telegram message or sends text/a public link. Openvence extracts checkable claims, researches supporting and contradicting evidence, evaluates source quality, and returns a concise assessment with context and citations.

Openvence is not an oracle. Its value is making evidence and reasoning inspectable.

## Problem
Checking claims is time-consuming. Search results can repeat one another, claims often combine several facts, and short posts/videos may omit important context. Users need an understandable assessment, not an unfiltered list of links.

## Target user and jobs
A curious person who wants to verify something encountered in a private conversation, group chat, social post, article, or video.

- Check the exact message someone posted in a group.
- Understand what an article or post claims and what can be verified.
- Understand what context a short video or caption leaves out.
- Inspect sources and assess the conclusion independently.

## Core use cases

### Group message
A user replies to a specific message and invokes the bot, or explicitly mentions the bot with a check request. Openvence checks only the selected message and replies in the thread. It must not monitor unrelated group conversation.

### Private chat: text or URL
A user sends a claim or public URL. Openvence extracts accessible content, identifies claims, researches them, and returns a structured report. If the page cannot be accessed, it says so and asks for pasted text or an upload; it must not pretend to have read it.

### Video links — staged MVP extension
The first video slice accepts supported public video links only when a lawful, accessible transcript or caption track can be obtained. Openvence checks spoken claims as text and clearly states that it has not verified visual content. Unsupported platforms, unavailable captions, and inaccessible videos must produce an honest limitation rather than a guessed summary. Frame sampling, OCR, audio/visual forensics, and deepfake analysis remain later phases.

## Product principles
1. Evidence over opinions.
2. Context matters.
3. Show your work.
4. Uncertainty is a valid result.
5. Independent investigation without ideological preference.
6. Prefer primary evidence and independent corroboration.
7. Privacy by default.

## Positioning and tone
Openvence is an evidence-first research assistant, not a truth-rating authority. Tone: calm, direct, transparent, intellectually honest. Critique claims and evidence, not the person who shared them.

Brand:
- Name: Openvence
- Tagline: OPEN THE EVIDENCE.
- Supporting line: Claims are easy. Evidence matters.

## MVP scope
Included:
- Private Telegram chat and explicitly invoked group checks.
- Plain-text claims.
- Standalone public article/post URLs where safely and legally accessible.\n- Supported video URLs when an accessible transcript/caption track is available; transcript-only analysis is clearly labelled.
- Claim extraction and decomposition.
- Multilingual web research, including counter-evidence searches.
- Evidence-backed assessment, context, caveats, and citations.
- Russian-first responses; research may use other languages.
- Basic persistence, rate limits, and safe error handling.

Deferred:
- Video/image forensics, frame sampling, OCR, and deepfake analysis.
- Broad social-platform scraping.
- User profiles, reputation scores, and public leaderboards.
- Persistent preference learning.
- Browser extension or standalone web app.
- Large custom source database.
- Complex autonomous multi-agent orchestration.

## Success criteria
- Citation validity: each cited URL exists and supports the nearby statement.
- Claim coverage: all material checkable parts are addressed.
- Calibration: abstain when evidence is weak or conflicting.
- Source quality: primary and independent sources are preferred.
- Context quality: dates, definitions, scope, and omitted qualifiers are surfaced.
- Usability: a group check takes minimal effort.
- Reliability: graceful handling of inaccessible URLs, timeouts, rate limits, and provider failures.

Do not optimize for the number of claims labeled false or for speed at the expense of evidence quality.

## Working defaults
These are provisional, reversible assumptions:
- Verification philosophy: independent investigator.
- Research language: multilingual, not limited to input language.
- Default depth: balanced, with a deeper check available.
- UX: Telegram-first, no mandatory account.
- Initial response language: Russian; architecture should support localization.

## Key risks
LLM hallucination, citation mismatch, search ranking bias, conflicting datasets, prompt injection, SSRF, copyright/platform terms, group privacy misunderstandings, and overreliance on automated verdicts.
