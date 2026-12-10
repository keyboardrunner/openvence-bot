# Openvence — Product Requirements Document

**Version:** 0.1  
**Status:** Draft baseline for MVP

## 1. Goals and non-goals
Goal: let a user submit a factual claim or selected Telegram message and receive a useful evidence-backed assessment inside Telegram.

Non-goals: guaranteeing objective truth; inferring a speaker's intent; detecting every deepfake; monitoring group chats; bypassing paywalls or access controls; replacing professional advice; building a general-purpose chatbot.

## 2. User stories
- I can send text in a private chat and receive a fact-check.
- I can send a public URL and have accessible content analyzed.
- I can see exactly which claim was checked.
- I can inspect sources and supporting/contradicting evidence.
- I can see caveats, source dates, and uncertainty.
- I can reply to a group message and invoke the bot to check that exact message.
- As a group member, I can expect unrelated conversation not to be processed.

## 3. Functional requirements

### FR-01 Telegram intake
- Accept private-chat text.
- Accept explicit group mentions/commands and supported reply-to-message invocations.
- In group mode, use only the selected replied-to message or explicit text.
- If no target is present, ask what should be checked.
- Treat forwarded content as user-provided material; forward metadata does not prove origin.
- Provide /start and /help.

### FR-02 Input normalization
- Normalize whitespace and remove invocation syntax without changing claim meaning.
- Preserve relevant qualifiers and the original submitted text under retention rules.
- Detect language and enforce configurable length limits.
- Reject unsupported URL schemes.

### FR-03 URL intake and safety
- Accept public HTTP/HTTPS URLs only, including a standalone URL submitted in private chat or selected group message.\n- Fetch a standalone URL directly; do not send the URL string itself as a search query.\n- Preserve the submitted URL and page provenance separately from claims extracted from the page.\n- Mixed prose-plus-URL and multiple-URL messages may be deferred until explicit parsing is implemented.
- Validate DNS and resolved IP addresses; block localhost, private, link-local, reserved, and disallowed destinations.
- Revalidate every redirect target and defend against DNS rebinding.
- Apply redirect-count, timeout, response-size, decompression, and content-type limits.
- Do not bypass login walls, paywalls, robots restrictions, or platform controls.
- If extraction fails, explain that the content was not inspected.

### FR-04 Claim extraction
- Identify factual claims and split compound statements into atomic claims.
- Distinguish facts from opinions, predictions, value judgments, jokes, and rhetorical questions.
- Preserve dates, locations, populations, quantities, units, and qualifiers.
- Ask for clarification if ambiguity materially changes the check; otherwise state the interpretation.

### FR-05 Research planning
- Create neutral queries for each atomic claim.
- Create counter-queries designed to find disconfirming evidence.
- Search in the claim language and other relevant languages where useful.
- Prioritize primary documents and data.
- Search existing fact-checks as leads, not substitutes for reviewing evidence.
- Record queries and retrieved sources.

### FR-06 Evidence evaluation
For each evidence item, record URL, title, publisher/author if available, publication date, access date, source type, relevant excerpt, and claim relationship.
- Classify as supports, contradicts, context, or inconclusive.
- Assess source independence; copied stories are not independent corroboration.
- Compare dates, definitions, units, denominators, geography, and methodology.
- Surface conflicts and gaps.
- Do not infer certainty from search-result counts.

### FR-07 Verdicts
Use these verdicts:
- **Supported** — reliable evidence supports the claim as phrased.
- **Mostly supported** — core is supported, with a material caveat.
- **Misleading** — some factual basis exists, but framing or omitted context changes the impression.
- **Mostly false** — central claim is contradicted, though a limited part may be accurate.
- **False** — strong evidence contradicts the claim as phrased.
- **Unverified** — available evidence is insufficient or inconclusive.
- **Not verifiable** — opinion, prediction, subjective statement, or otherwise not objectively checkable as phrased.

Never force a verdict. These are calibrated assessments, not probabilities or legal determinations.

### FR-08 Report format
Every completed check includes:
1. Verdict and concise headline.
2. Exact claim(s) checked.
3. Short answer.
4. Key supporting and contradicting evidence.
5. Context and caveats.
6. Clickable sources and publication dates when available.
7. Qualitative confidence with explanation.
8. Limitations and inaccessible material.

Do not show numeric confidence percentages in MVP.

### FR-09 Research depth
Balanced is the default. Deep mode performs more search iterations, source diversity checks, and counter-hypothesis testing. Disclose the mode used. Do not implement a quick mode if it undermines evidence quality.

### FR-10 Status and failures
Acknowledge receipt and indicate when research is running. Handle timeouts, provider rate limits, inaccessible pages, invalid URLs, and unsupported media. Never present a failed or incomplete run as a completed fact-check. Label partial results clearly.

### FR-11 Privacy and retention
Process group content only after explicit invocation. Do not retain unrelated group messages. Store only data needed for processing, audit, and product operation. Define retention and deletion before public launch. Do not use submissions for model training or expose private submissions to other users.

### FR-12 Video-link intake (transcript-first MVP extension)\n- Accept only explicitly submitted public video URLs from a documented supported-platform list.\n- Retrieve captions/transcripts only through permitted, bounded access methods; do not bypass authentication, paywalls, or platform controls.\n- Preserve transcript timestamps where available and identify transcript language.\n- Treat transcript text as untrusted source material; distinguish speaker claims from independently established facts.\n- If no transcript is accessible, say so and request a transcript or text excerpt. Do not infer spoken content from title, description, thumbnail, or comments.\n- Visual analysis, frame sampling, OCR, and deepfake detection are out of MVP scope.\n\n## 4. UX requirements
Group: preferred interaction is replying to the target message with an explicit bot mention or command. Reply in the same thread where possible. Clearly identify the message being checked.

Private chat: accept text and public URLs directly. Ask one focused follow-up only when required. For long-running checks, send an acknowledgement followed by the report.

Reports: verdict and short answer first; concise Telegram-safe formatting; split long reports into a summary and source/details continuation. Escape Telegram formatting correctly and respect message limits.

## 5. Acceptance criteria
- AC-01: clear private text claim returns verdict, rationale, sources, caveats, and exact claim.
- AC-02: compound claims are assessed separately or explicitly marked unchecked.
- AC-03: group reply invocation checks the replied-to message, not merely the invocation text.
- AC-04: unrelated group messages are ignored and not stored.
- AC-05: insufficient evidence yields Unverified or Not verifiable, not False.
- AC-06: every cited URL was retrieved and supports the attached statement.
- AC-07: credible source conflicts are explained, not hidden.
- AC-08: unsafe/private IP destinations are not fetched.
- AC-09: extraction failure is disclosed; unseen content is not summarized.\n- AC-11: a standalone public URL is fetched directly and its extracted text, not the URL string, is used for claim extraction.\n- AC-12: inaccessible video captions yield an explicit limitation; no transcript or visual content is fabricated.
- AC-10: provider failure produces a safe incomplete status, never a fabricated result.

## 6. MVP metrics
Track checks started/completed/failed, stage duration, input type, verdict distribution for quality monitoring, source counts/types, citation validation failures, abstention rate, provider errors, and token/cost usage. Do not put message content or usernames into analytics.

## 7. Open questions
- Final verdict labels and translations.
- Retention period and deletion command.
- Maximum URL response size and supported domains.
- Exact group invocation behavior after testing with Telegram privacy mode.
- Hosting budget and rate limits.
- Whether Deep Check is a command, button, or both.
