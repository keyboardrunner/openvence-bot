# Openvence — Research Methodology

This is the investigation method, not a whitelist of infallible sources or a guarantee of truth.

## 1. Start with the exact claim
Record the submitted claim. Identify subject, action/event, place, date/period, population/sample, denominator, quantities/units, comparison baseline, and important qualifiers such as “all”, “most”, “first”, or “official”. Do not silently strengthen, weaken, or narrow it.

## 2. Decompose compound claims
Split statements into atomic claims when parts can be true or false independently. Assess each part separately before writing an overall summary.

Example: “Country X banned all private cars last year because air pollution doubled.”
Potential claims: a ban was introduced; it applies to all private cars; it took effect last year; pollution doubled; the ban was caused by the pollution increase. These require different evidence.

## 3. First-pass claim extraction — implemented, heuristic

Openvence currently splits submitted text into at most eight sentence/list segments, preserves the original wording, and labels each segment as factual candidate, causal, prediction, opinion, or ambiguous. It uses simple Russian/English phrase patterns and sentence boundaries; it does not understand context, resolve pronouns, detect every compound proposition, or reliably interpret sarcasm and nuance. A `checkable` flag is only a routing hint. It is not a truth judgment and must not suppress a potentially important claim without review. Long segments are bounded to 500 characters. This stage uses no model API and introduces no paid dependency.

## 4. Classify checkability
- Factual: potentially verifiable with evidence.
- Opinion/value judgment: not objectively true or false.
- Prediction: assess assumptions; do not present as an observed fact.
- Causal claim: requires causal evidence, not just correlation.
- Satire/joke: do not interpret literally without context.
- Ambiguous: clarify or state the interpretation used.

## 4. Search strategy — first query planner implemented

For up to three checkable factual/causal candidate claims per message, Openvence currently runs two deterministic query variants through each configured provider:
- Neutral: the claim wording as submitted.
- Counter-oriented: the same wording with terms such as “опровержение”, “оспаривается”, “ошибка”, “correction”, “disputed”, and “false claim”.

Opinion, prediction, and ambiguous segments are not automatically searched. If no checkable claim is extracted, the service falls back to one bounded general query. The query planner does not assert that a claim has been debunked; counter-oriented terms are only a retrieval tactic. Search results remain leads, not supporting/contradicting evidence. All configured search providers, including publisher RSS feeds, participate in the same retrieval pool; no publisher receives a ranking bonus or automatic credibility verdict. Publisher identity is provenance, not proof: evaluate each article's sourcing, methodology, independence, accountability, and temporal fit using the criteria below. This first version is language-agnostic but uses a mixed Russian/English counter-term set; multilingual query expansion and claim-specific search strategies remain future work.

For each factual claim:
1. Create neutral queries that do not presuppose truth.
2. Create counter-queries designed to find disconfirming evidence.
3. Search in the claim language and other relevant languages where useful.
4. Seek original documents, datasets, recordings, statements, or studies.
5. Seek independent reporting and expert analysis.
6. Search existing fact-checks as leads, then inspect their evidence.
7. Look for corrections, retractions, updates, and later developments.

Do not stop at the first plausible result. Scale research depth to impact, ambiguity, and source conflict.

## 5. Source evaluation
Assess these dimensions separately:

**Proximity:** primary record/data, original recording, direct witness, secondary reporting, commentary/repost.

**Methodology:** disclosed definitions, representative sample, compatible units/denominators/time periods, reproducible calculation.

**Independence:** original reporting versus copied/syndicated content; identify common upstream sources.

**Accountability:** identifiable publisher, authorship, sourcing, correction policy, version history.

**Temporal fit:** publication date, event/data period, and whether newer evidence supersedes it.

No category is automatically correct. Official sources can be incomplete or self-interested; journalism can be mistaken; studies can have limitations.

## 6. Evidence classification
For each claim classify each item as:
- Supports — directly supports the claim as phrased.
- Contradicts — directly conflicts with the claim.
- Context — clarifies scope, definitions, or interpretation.
- Inconclusive — relevant but does not resolve the claim.

Capture a short relevant excerpt when appropriate, plus URL and location within the source. Prefer concise paraphrase over long quotation.

## 7. Common analytical traps
Check for:
- Correlation presented as causation.
- Absolute numbers confused with rates or percentages.
- Percent change confused with percentage-point change.
- Different time periods, baselines, or definitions.
- Subgroup statistic generalized to an entire population.
- Single incident presented as a trend.
- Forecast presented as an observed fact.
- Proposal presented as enacted law.
- Adoption date confused with effective date.
- Real media paired with false date, location, or caption.
- Translation drift, selective quotation, or omitted context.
- Old data presented as current.
- Multiple articles that trace back to one source.

## 8. Verdict policy
Use the PRD verdict set: Supported, Mostly supported, Misleading, Mostly false, False, Unverified, Not verifiable.

Apply the narrowest justified verdict. “False” requires strong evidence that the central claim is wrong, not merely an absence of search results. “Unverified” means research does not settle it. “Not verifiable” is for claims not objectively checkable as phrased.

## 9. Confidence calibration
Qualitative labels only:
- High: multiple strong, directly relevant sources, preferably including primary evidence, with no material unresolved conflict.
- Medium: credible evidence exists, but scope, methodology, or source limitations remain.
- Low: evidence is sparse, indirect, conflicting, or difficult to authenticate.

Confidence describes evidence strength, not the probability that a proposition is true. Do not output unsupported numeric probabilities.

## 10. Context and fairness
Represent the strongest relevant evidence on each side. Do not create false balance: unsupported claims do not deserve equal weight with well-established evidence. Explain credible disagreement. Do not infer a speaker's intent or accuse them of lying without evidence. Separate facts from interpretations. State what could change the assessment.

## 11. Automated retrieval aids — implemented, non-evidentiary

- Article metadata may be extracted from JSON-LD, Open Graph, and common HTML metadata. Treat author, date, publisher, language, description, and canonical URL as publisher-supplied claims, not authenticated facts. Record missing or conflicting metadata rather than guessing.
- Candidate pages are ranked with local BM25 by default; TF-IDF is available as an alternative. Scores indicate lexical relevance to the submitted text only. They are not confidence, truth probabilities, or source-quality scores.
- Similar headlines may be grouped into tentative event clusters using title token overlap and string similarity. This is a navigation aid only. Similar headlines can describe different events; distinct headlines can describe the same event.
- For each checkable candidate claim, Openvence searches fetched page text for lexically overlapping sentences and returns up to three candidate passages across retrieved pages. Each passage retains the exact excerpt, offsets, requested/final URL, title, and available publisher-supplied author/date metadata.
- A deterministic assessment pass compares each passage with its associated claim and returns Supports, Contradicts, Context, or Inconclusive. Supports/Contradicts require high lexical overlap. Explicit negation is compared only when it directly precedes a shared term. The current version abstains when numeric values conflict; a passage omitting a claim's number can only be Context/Inconclusive, detected proper names conflict, or the passage contains attribution/hedging or ambiguous negation patterns. The result includes a rationale, lexical coverage, and method version.
- A small adversarial regression set covers direct matches, Russian/English negation, number and place substitutions, attribution, uncertainty, double negation, context, unrelated text, and paraphrase. These are controlled software tests, not a representative real-world accuracy benchmark.
- This remains a narrow heuristic, not semantic understanding or a truth detector. It can miss paraphrases, aliases, complex grammar, entity ambiguity, units, dates, and contextual qualifications. A matching sentence can still be false, outdated, quoted, or unsupported. The labels are triage hints only; no overall verdict or calibrated confidence is produced. All source text remains untrusted.
- Preserve each article as a separate record. Never count cluster members as independent corroboration, and never assume they share an upstream source without inspecting their sourcing.
- Ranking and clustering must not suppress contradictory evidence or replace deliberate counter-searches.

## 12. Media methodology — future phase
- Preserve original URL/file metadata where available.
- Separate media content from captions, narration, and repost text.
- Transcribe speech with language and uncertainty.
- Disclose frame sampling; do not imply every frame was inspected.
- Search distinctive frames, visible text, landmarks, and original uploads where lawful and available.
- Corroborate date and location independently.
- Treat metadata as a clue, not definitive proof.
- Do not claim deepfake detection or forensic authentication without a validated method.
- State when source media could not be retrieved.

## 13. Minimum report standard
A report identifies the exact claim, verdict and meaning, key supporting and contradicting evidence, source links/dates, context/caveats, confidence, and unresolved limitations. If these conditions cannot be met, return a partial report or abstain.
