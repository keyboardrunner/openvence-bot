# Openvence — Architecture

**Style:** modular monolith with provider adapters and an explicit research pipeline.

## 1. High-level flow

~~~mermaid
flowchart TD
    TG[Telegram Update] --> IN[Intake and Router]
    IN --> N[Normalize Input]
    N --> SAFE[Input and URL Safety]
    SAFE --> EX[Content Extraction]
    EX --> CL[Claim Extraction]
    CL --> PLAN[Research Planner]
    PLAN --> SEARCH[Search Provider]
    SEARCH --> RET[Source Retrieval and Normalization]
    RET --> EV[Evidence Evaluation]
    EV --> SYN[Claim-by-Claim Synthesis]
    SYN --> QA[Citation and Consistency Checks]
    QA --> REPORT[Report Renderer]
    REPORT --> TGOUT[Telegram Response]
    DB[(PostgreSQL)] <--> IN
    DB <--> CL
    DB <--> SEARCH
    DB <--> EV
    DB <--> REPORT
~~~

## 2. Suggested source layout

~~~text
src/openvence/
  main.py
  config.py
  bot/
    router.py
    handlers/
    formatting.py
  api/
    app.py
    health.py
  application/
    check_claim.py
    check_message.py
    check_url.py
  domain/
    models.py
    enums.py
    policies.py
  research/
    pipeline.py
    planner.py
    claim_extractor.py
    evidence_evaluator.py
    synthesizer.py
  providers/
    llm/
    search/
    factcheck/
    extraction/
  security/
    urls.py
    network.py
    limits.py
  persistence/
    models.py
    repositories.py
    migrations/
  observability/
    logging.py
    metrics.py
~~~

This is a target structure, not a requirement to create empty modules immediately. Start with the smallest structure that supports the first vertical slice.

## 3. Pipeline contracts

Use typed, versioned schemas.

**CheckRequest**
- request_id
- input_type: text | telegram_message | url
- submitted_text and normalized_text (retention-controlled)
- source_url (optional)
- language and requested_depth
- minimal requester/chat/message identifiers

**Claim**
- claim_id, original_text, normalized_statement
- claim_type: factual | opinion | prediction | satire | unclear
- entities, dates/period, geography, quantities/units
- ambiguity_notes

**ResearchPlan**
- claim_id, neutral_queries, counter_queries
- relevant_languages, preferred_source_types, questions_to_resolve

**SourceRecord**
- canonical_url, title, publisher, author (optional)
- published_at (optional), accessed_at, source_type, language
- retrieved_content_reference, independence_group (optional)

**EvidenceItem**
- claim_id, source_id, excerpt
- stance: supports | contradicts | context | inconclusive
- relevance_explanation, limitations, source_location

**ClaimAssessment**
- claim_id, verdict, summary
- supporting_evidence, contradicting_evidence
- caveats, confidence_label, unresolved_questions

**CheckReport**
- check_id, status, claims, overall_summary
- sources, research_depth, limitations, completed_at

## 4. Pipeline
1. Intake: identify the exact selected message or submitted text/URL.
2. Safety: validate length, URL scheme, DNS, redirect targets, response size, and content type.
3. Extraction: retrieve accessible text and record provenance/status.
4. Claim extraction: identify atomic claims and preserve qualifiers.
5. Planning: create neutral and counter-hypothesis queries.
6. Search: retrieve diverse relevant sources.
7. Normalization: canonicalize URLs and group copied/syndicated sources.
8. Evidence extraction: capture relevant excerpts and source metadata.
9. Evaluation: assess relevance, source quality, independence, date, scope, methodology, and conflicts.
10. Synthesis: assess claims separately; one resolved claim must not mask another unresolved claim.
11. Quality gate: verify report statements against evidence and citations.
12. Rendering: produce concise Telegram-safe output with sources and limitations.

## 5. Provider interfaces
Keep provider-specific code behind interfaces such as:
- ResearchModel.extract_claims()
- ResearchModel.plan_queries()
- ResearchModel.evaluate_evidence()
- ResearchModel.synthesize_report()
- WebSearch.search()
- FactCheckLookup.find_matches()
- PageExtractor.extract()

Return normalized internal models to the domain layer, not raw provider payloads.

## 6. Telegram behavior
Group:
- Process only updates delivered under Telegram privacy rules or explicit configuration.
- If the invocation is a reply, resolve the replied-to message as the target.
- Without a reply, use explicit text following the bot mention/command.
- If reply and explicit text coexist, define deterministic precedence and show the selected target.
- Reply in the originating thread when possible.
- Do not persist unrelated messages.

Private:
- Text -> claim-check use case.
- HTTP/HTTPS URL -> URL-check use case.
- Unsupported media -> explain current limitation and request text/transcript until media support exists.

## 7. Check lifecycle
Use explicit states:

~~~text
queued -> running -> completed
                   -> partial
                   -> failed
queued -> cancelled
~~~

Persist stage events so partial checks and failures are diagnosable. Make execution idempotent where practical to avoid duplicate work from retried Telegram updates.

## 8. Citation integrity gate
Before sending:
- Every source link must come from a retrieved source record.
- Each material factual statement must map to evidence.
- The cited excerpt must support the associated statement.
- Do not conflate source publication date with event date.
- Search snippets alone are weak evidence when the underlying page is accessible.
- If citation validation fails, remove/qualify the statement or mark the report partial/unverified.

## 9. Security boundaries
Web pages, transcripts, and media are untrusted. Tool permissions are fixed in application code, never granted by model-generated instructions. URL fetching blocks private/reserved destinations and rechecks redirects and DNS. Apply timeouts, byte limits, concurrency limits, and content-type allowlists. Never execute content from pages, attachments, or model output. Redact secrets and personal data from logs.
