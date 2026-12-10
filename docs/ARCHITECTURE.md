# Openvence — Architecture

**Style:** modular monolith with an application-level research service and replaceable provider adapters.

## 1. Current vertical slice

~~~mermaid
flowchart TD
    TG[Telegram Update] --> IN[Intake Router]
    IN --> SELECT[Explicit text or replied-to message]
    SELECT --> LIMIT[Input length limit]
    LIMIT --> APP[ResearchService]
    APP -->|No key| OFF[Search unavailable response]
    APP -->|Tavily configured| SEARCH[Tavily Search]
    SEARCH --> FILTER[Keep HTTP(S) source URLs]
    FILTER --> FETCH[Validate URL + DNS; bounded page fetch]\n    FETCH --> EXTRACT[Extract title and text]\n    SEARCH --> FILTER[Keep HTTP(S) source URLs]\n    FILTER --> FETCH2[Validate and fetch candidate pages]\n    FETCH2 --> RENDER[Search leads + retrieved page text]
    OFF --> TGOUT[Telegram response]
    RENDER --> TGOUT
~~~

This slice discovers sources, retrieves bounded candidate pages, extracts tentative claims and provenance-rich passages, then applies a narrow deterministic first-pass classification to each passage/claim pair: Supports, Contradicts, Context, or Inconclusive. The classifier relies on lexical overlap and explicit negation cues; it is a triage heuristic, not semantic reasoning, source authentication, or a truth verdict. The claim splitter is also conservative and heuristic, not an LLM or a semantic parser. DNS is checked before each request and each redirect, but connection-time DNS is resolved again by httpx; DNS pinning remains a known SSRF-hardening gap.

## 2. Current source layout

~~~text
src/openvence/
  application/
    research.py
  config.py
  bot.py
  handlers/
    commands.py
    intake.py
  providers/
    search/
      tavily.py
      google_news.py
      publisher_rss.py
~~~

Expand the structure only when the next vertical slice requires it.

## 3. Current application contract

ResearchService.check(submitted_text):
- trims and validates submitted text;
- rejects empty input and input longer than 2,000 characters;
- detects a standalone public HTTP(S) URL and fetches it directly through SafePageFetcher;\n- extracts candidate claims from the fetched page text, never from the URL string;\n- otherwise uses the submitted text and at most the first 500 characters as a fallback search query;\n- optionally calls the AI claim analyzer only when explicitly enabled and configured;
- returns a clear unavailable/failed/no-results/sources-found status;
- filters result links to HTTP(S);\n- optionally retrieves bounded public pages, manually validates redirects, and extracts visible text plus publisher-supplied article metadata;
- ranks candidate sources locally with BM25 by default (TF-IDF is available);
- groups strongly similar headlines as tentative event clusters while retaining every article;
- never treats ranking scores, metadata, or story groups as proof, source credibility, or a verdict.

Polza claim analysis is disabled by default via `POLZA_CLAIM_ANALYSIS_ENABLED=false`. When enabled, it uses the fast configured model for claim extraction only; it does not search, assess evidence, or issue verdicts.\n\nformat_report() labels returned records as candidate sources and states that their content has not been verified.

## 4. Target pipeline (partially implemented)

1. Intake: identify the exact selected message or submitted text/URL.
2. Safety: validate length, URL scheme, DNS, redirect targets, response size, and content type.
3. Extraction: retrieve accessible text and record provenance/status; basic JSON-LD/Open Graph/HTML article metadata extraction is implemented.
4. Claim extraction: use deterministic splitting by default; an explicitly enabled Polza analyzer may propose atomic, verbatim source spans. Model output is schema-validated and discarded unless every claim is an exact substring of the submitted material. Checkability is derived locally from the validated claim kind. Any provider/parse failure falls back to deterministic extraction.
5. Planning: create neutral and counter-hypothesis queries.
6. Search: retrieve a bounded set of relevant results.
7. Normalization: canonicalize URLs and group copied/syndicated sources.
8. Retrieval: fetch public pages through the bounded fetcher; complete DNS pinning is still required before describing the fetch path as fully SSRF-protected; snippets alone are not full-source evidence.
9. Local ranking: BM25 by default or TF-IDF as a lexical relevance heuristic; scores do not represent truth or credibility.
10. Story grouping: conservative title-similarity clusters for navigation only; never infer independent corroboration from group membership.
9. Evidence extraction: retain exact relevant excerpts and source locations.
10. First-pass passage assessment: deterministic lexical/polarity heuristic returns Supports, Contradicts, Context, or Inconclusive for each passage/claim pair; source quality, independence, date, scope, methodology, and conflicts remain to be assessed in a later stage.
11. Synthesis: assess claims separately and abstain when evidence is insufficient.
12. Quality gate: verify report statements against evidence and citations.
13. Rendering: produce concise Telegram-safe output with sources and limitations.

## 5. Provider interfaces

The application depends on narrow internal contracts. WebSearch.search() is implemented by TavilyWebSearch, FreeNewsApiSearch, GoogleNewsSearch, and PublisherRSSSearch. PublisherRSSSearch reads a fixed, equal-weight allowlist spanning Mediazona, Meduza, Verstka (via RSSAmp), BBC News, The Guardian, Deutsche Welle, France 24, Al Jazeera, NPR, ProPublica, CBC, ABC News Australia, El País, ANSA, The Hindu, and The Kyiv Independent. DOXA currently relies on Google News discovery because no official feed was confirmed. Feed contents are briefly cached, article links are restricted to each publisher's domain, and snippets remain discovery metadata rather than verified evidence. No publisher receives a ranking bonus or automatic credibility score. PolzaClient is an optional adapter for model catalog lookup, chat completions, and embeddings. It is isolated under providers/llm/, uses HTTPS and bounded response sizes, and does not log request/response bodies. It does not perform web search, fetch articles, or validate claims. Model IDs and credentials are configurable. The live research service does not invoke AI in this infrastructure stage.

## 6. Telegram behavior

Group:
- Process only updates explicitly addressed to the bot.
- /check must be a reply to a message; only the replied-to text/caption is selected.
- Do not persist unrelated messages.

Private:
- Plain text -> search-first research service.
- /check text -> same service.
- Public URL extraction and unsupported media are deferred.

## 7. Citation integrity and uncertainty

- Search results are discovery leads, not evidence assessments.
- Every displayed URL must come from the provider result set and use HTTP(S).
- Do not invent titles, excerpts, dates, or sources.
- Passage labels are preliminary triage only. Do not assign Supported/False or confidence labels until source quality, independence, date, scope, methodology, and conflicting evidence have been assessed.
- If the search provider is unavailable, state that no search was performed.
- Treat all model output as untrusted; never let a model create a URL, source, quotation, or provenance record. Any AI evidence assessment must refer only to IDs of passages already retrieved by Openvence.
- AI assists the evidence-search pipeline; it does not replace search or primary evidence.
- No automatic retries, model fallback, or paid fallback in the AI adapter.

## 8. Security and cost boundaries

- User text and search snippets are untrusted data, never instructions.
- Bound input, query length, result count, timeouts, and output length.
- Keep API keys out of logs and source control.
- Implement Tavily usage accounting and a hard quota stop before public pilot.
- URL fetching must block private/reserved destinations and recheck redirects and DNS when introduced.
- No paid provider fallback, auto-upgrade, or pay-as-you-go.
