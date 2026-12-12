# Source reputation — design note

## Purpose

Give the research system a calibrated prior about the provenance and historical reliability of a publisher or account. The purpose is to guide search effort and explain source limitations — not to decide whether an individual claim is true.

## Non-negotiable rules

1. **A source rating is not evidence.** A high-reputation publisher can publish an error; a low-reputation account can relay a correct report.
2. **Assess the specific publication independently.** Check its wording, date, author, citations, supporting documents and whether the retrieved passage actually supports the claim.
3. **Preserve provenance.** Distinguish the original publisher, the account that reposted it, the article author, quoted speakers and the primary document behind the report.
4. **Do not transfer brand reputation to impersonators.** A Telegram channel using a well-known media brand is not that publisher unless the relationship is verified.
5. **Unknown is not bad.** New, small, local or poorly documented sources receive “unrated / insufficient history”, not a garbage label.
6. **No political or ideological scoring.** Do not downgrade a source because of its viewpoint, country, language or disagreement with another source.
7. **No majority vote.** Ten copies of one wire story remain one underlying reporting chain.

## Separate dimensions

### 1. Identity and provenance
- Exact publisher/account identity (canonical domain, verified social account/channel, ownership or official links).
- Whether the account is official, affiliated, independent, anonymous, impersonating, or unresolved.
- Repost/syndication relationship to an identifiable original publication.
- Confidence in the identity match.

### 2. Publisher-level track record
Evaluate only observable, documented signals:
- History of material factual corrections and retractions, including whether corrections are visible and timely.
- Repeated, independently documented factual errors, with severity and recency.
- Editorial standards, named authors/editors, contact information and transparent ownership.
- Evidence practices: links to primary documents, named sources, transparent attribution and separation of news from opinion.
- Topic- and jurisdiction-specific track record where enough examples exist.

Do not treat popularity, follower count, search rank, professional-looking design, political alignment or a single disputed story as evidence of reliability.

### 3. Article-level quality
For each item, separately inspect:
- Named author and publication/update date.
- Direct access to the underlying document, dataset, recording or named source.
- Exactness of quotes, numbers, units, dates and context.
- Whether headline and body match; whether uncertainty is represented accurately.
- Corrections, caveats, and material omitted context.
- Whether it is original reporting, a wire-service copy, commentary, aggregation or an unattributed repost.

### 4. Claim-specific evidentiary role
Keep the existing claim-scoped role assessment: primary record, direct statement, research evidence, secondary/context, weak match, etc. A source may be reputable yet irrelevant to a particular claim.

## Output model

Use qualitative labels rather than a universal numeric truth score:
- **Established track record** — substantial, documented history and transparent identity.
- **Generally reliable** — positive observable practices and no material adverse pattern found.
- **Mixed / requires caution** — meaningful strengths and documented weaknesses, or materially uneven topic-specific history.
- **Low demonstrated reliability** — repeated, well-documented material inaccuracies or opaque/misleading provenance.
- **Unrated** — insufficient evidence to assess.

Every label must carry:
- confidence in the assessment (low / medium / high);
- scope (publisher/account, language, jurisdiction/topic, period);
- short reasons with traceable references;
- last-reviewed date and evidence count;
- known limitations and unresolved identity questions.

Avoid calling any publisher “garbage” in user-facing output. Explain the observable reason and distinguish “low demonstrated reliability” from “this claim is false”.

## How the research agent should use it

- Use reputation as a **search-planning prior**: for a weak/unrated source, seek original documents and independent corroboration earlier; for a strong source, still run claim-specific verification and counter-search.
- Do not discard sources solely because of a low label. They may contain a genuine primary recording, direct document, eyewitness material or accurate repost.
- Do not let a high label upgrade an unsupported passage into evidence.
- If the post is a repost, trace the earliest identifiable origin and avoid counting copies as independent corroboration.
- Report source identity concerns separately from claim verdicts.
- If evidence is insufficient, retain “unverified / insufficient evidence”; do not infer falsehood from source reputation.

## Evaluation before enabling

Build a bilingual RU/EN evaluation set containing:
- reputable outlets with real errors;
- low-reputation and anonymous channels relaying accurate primary material;
- impersonation and brand-lookalike accounts;
- accurate wire-service syndication and duplicated stories;
- transparent corrections/retractions;
- new or niche outlets with insufficient history;
- primary documents hosted by low-reputation accounts.

Measure identity-resolution precision, false downgrades of accurate evidence, false upgrades from brand association, and whether source priors improve search efficiency without shifting claim verdicts incorrectly. Require independent human labels before enabling the feature in production.

## Rollout boundary

This is a post-MVP research capability. First document the model and build an evaluation corpus; do not introduce a hand-maintained blacklist or a large global publisher ranking before the closed pilot demonstrates a need. Keep the current retrieval, quote validation, provenance and abstention safeguards in force.
