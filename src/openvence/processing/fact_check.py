"""Claim-level synthesis contract for source-grounded fact-checking."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from difflib import SequenceMatcher
from enum import StrEnum
from html import unescape

from openvence.processing.claims import Claim
from openvence.processing.evidence import CandidatePassage

MAX_SYNTHESIS_CLAIMS = 8
MAX_SYNTHESIS_PASSAGES = 12
MAX_SYNTHESIS_RATIONALE_CHARS = 900
MAX_SYNTHESIS_LIMITATION_CHARS = 240
_TEMPORAL_ANCHOR = re.compile(r"\b(?:19|20)\d{2}\b|\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b")


class FactCheckVerdict(StrEnum):
    SUPPORTED = "supported"
    MOSTLY_SUPPORTED = "mostly_supported"
    MISLEADING = "misleading"
    MOSTLY_FALSE = "mostly_false"
    FALSE = "false"
    UNVERIFIED = "unverified"
    NOT_VERIFIABLE = "not_verifiable"


class EvidenceStance(StrEnum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    CONTEXT = "context"


class FreshnessStatus(StrEnum):
    CURRENT = "current"
    OUTDATED = "outdated"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"


class FactCheckSynthesisError(RuntimeError):
    """The model output could not be tied safely to retrieved source material."""


@dataclass(frozen=True)
class CitedEvidence:
    """A model interpretation tied to an exact quote from one retrieved passage."""

    passage: CandidatePassage
    stance: EvidenceStance
    quote: str


@dataclass(frozen=True)
class SourceAttribution:
    """A named origin explicitly attributed by a retrieved publication."""

    source_name: str
    passage: CandidatePassage
    quote: str


@dataclass(frozen=True)
class ClaimFinding:
    """A cautious claim-level synthesis, not a source of new factual evidence."""

    claim_text: str
    verdict: FactCheckVerdict
    confidence: str
    rationale: str
    limitations: tuple[str, ...]
    evidence: tuple[CitedEvidence, ...]
    freshness_status: FreshnessStatus = FreshnessStatus.UNKNOWN
    freshness_rationale: str = "Отдельная оценка актуальности не предоставлена."
    freshness_evidence: tuple[CitedEvidence, ...] = ()
    source_attributions: tuple[SourceAttribution, ...] = ()


@dataclass(frozen=True)
class FactCheckSynthesis:
    """Validated findings for the submitted checkable claims."""

    findings: tuple[ClaimFinding, ...]
    model: str
    as_of: str | None = None


def select_synthesis_passages(
    claims: tuple[Claim, ...],
    passages: tuple[CandidatePassage, ...],
) -> tuple[tuple[str, CandidatePassage], ...]:
    """Select the best-matching and newest dated passage per claim, within a hard cap."""
    selected: list[tuple[str, CandidatePassage]] = []
    checkable = [claim for claim in claims if claim.checkable][:MAX_SYNTHESIS_CLAIMS]
    candidates_by_claim: list[list[CandidatePassage]] = []
    for claim in checkable:
        candidates = [item for item in passages if item.claim_text == claim.text]
        if not candidates:
            candidates_by_claim.append([])
            continue
        best_match = max(candidates, key=lambda item: item.relevance_score)
        dated_candidates = [item for item in candidates if _publication_timestamp(item) > 0]
        latest_match = (
            max(dated_candidates, key=_publication_timestamp) if dated_candidates else None
        )
        claim_candidates = [best_match]
        if (
            latest_match is not None
            and latest_match is not best_match
            and _publication_timestamp(latest_match) > _publication_timestamp(best_match)
        ):
            claim_candidates.append(latest_match)
        else:
            next_relevant = max(
                (item for item in candidates if item is not best_match),
                key=lambda item: item.relevance_score,
                default=None,
            )
            if next_relevant is not None:
                claim_candidates.append(next_relevant)
        candidates_by_claim.append(claim_candidates)
    # First give every claim one evidence slot, then spend remaining slots on
    # a second passage so early claims cannot consume the whole budget.
    for pass_index in range(2):
        for candidates in candidates_by_claim:
            if len(candidates) <= pass_index:
                continue
            if len(selected) >= MAX_SYNTHESIS_PASSAGES:
                return tuple(selected)
            selected.append((f"E{len(selected) + 1}", candidates[pass_index]))
    return tuple(selected)


def _publication_timestamp(passage: CandidatePassage) -> float:
    """Parse publisher-supplied publication dates for freshness-oriented selection."""
    if not passage.published_at:
        return 0.0
    candidate = passage.published_at.strip().replace("Z", "+00:00")
    try:
        published = datetime.fromisoformat(candidate)
    except ValueError:
        try:
            published = datetime.fromisoformat(candidate[:10])
        except ValueError:
            return 0.0
    if published.tzinfo is None:
        published = published.replace(tzinfo=UTC)
    return published.timestamp()


def parse_fact_check_synthesis(
    payload: str,
    claims: tuple[Claim, ...],
    evidence: tuple[tuple[str, CandidatePassage], ...],
    model: str,
    finish_reason: str | None = None,
    as_of: str | None = None,
) -> FactCheckSynthesis:
    """Validate every claim, evidence ID, and exact quote before rendering."""
    if finish_reason == "length":
        raise FactCheckSynthesisError("fact-check response was truncated at the output token limit")
    candidate = payload.strip()
    if candidate.startswith("```"):
        lines = candidate.splitlines()
        if len(lines) >= 3 and lines[-1].strip() == "```":
            language = lines[0].strip().lower()
            if language in {"```", "```json"}:
                candidate = "\n".join(lines[1:-1]).strip()
    try:
        decoded = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise FactCheckSynthesisError(
            f"fact-check response was not valid JSON (length {len(payload)}, "
            f"parse offset {exc.pos})"
        ) from exc
    if not isinstance(decoded, dict) or not isinstance(decoded.get("assessments"), list):
        raise FactCheckSynthesisError("fact-check response has an invalid top-level schema")

    expected_claims = {
        claim.text for claim in [item for item in claims if item.checkable][:MAX_SYNTHESIS_CLAIMS]
    }
    passage_by_id = dict(evidence)
    seen_claims: set[str] = set()
    findings: list[ClaimFinding] = []

    for item in decoded["assessments"]:
        if not isinstance(item, dict):
            raise FactCheckSynthesisError("fact-check assessment must be an object")
        claim_text = item.get("claim")
        if (
            not isinstance(claim_text, str)
            or claim_text not in expected_claims
            or claim_text in seen_claims
        ):
            raise FactCheckSynthesisError(
                "fact-check response referenced an unknown or duplicate claim"
            )
        try:
            verdict = FactCheckVerdict(item["verdict"])
        except (KeyError, ValueError, TypeError) as exc:
            raise FactCheckSynthesisError("fact-check response has an invalid verdict") from exc

        confidence = item.get("confidence")
        rationale = item.get("rationale")
        limitations = item.get("limitations")
        raw_evidence = item.get("evidence")
        raw_attributions = item.get("source_attributions", [])
        if (
            not isinstance(confidence, str)
            or confidence not in {"low", "medium", "high"}
            or not isinstance(rationale, str)
            or not rationale.strip()
            or len(rationale) > MAX_SYNTHESIS_RATIONALE_CHARS
            or not isinstance(limitations, list)
            or len(limitations) > 5
            or not all(
                isinstance(value, str)
                and value.strip()
                and len(value) <= MAX_SYNTHESIS_LIMITATION_CHARS
                for value in limitations
            )
            or not isinstance(raw_evidence, list)
            or len(raw_evidence) > 6
            or not isinstance(raw_attributions, list)
            or len(raw_attributions) > 3
        ):
            raise FactCheckSynthesisError("fact-check response does not match the expected schema")

        cited: list[CitedEvidence] = []
        seen_evidence: set[str] = set()
        invalid_evidence_quote = False
        for citation in raw_evidence:
            if not isinstance(citation, dict):
                raise FactCheckSynthesisError("evidence citation must be an object")
            evidence_id = citation.get("evidence_id")
            quote = citation.get("quote")
            stance_value = citation.get("stance")
            if not isinstance(evidence_id, str) or not evidence_id:
                raise FactCheckSynthesisError("evidence citation has an invalid evidence ID")
            if not isinstance(stance_value, str):
                raise FactCheckSynthesisError("evidence citation has an invalid stance")
            try:
                stance = EvidenceStance(stance_value)
            except ValueError as exc:
                raise FactCheckSynthesisError("evidence citation has an invalid stance") from exc
            passage = passage_by_id.get(evidence_id)
            matched_quote = (
                _match_retrieved_quote(quote, passage.text)
                if isinstance(quote, str) and passage is not None
                else None
            )
            if (
                passage is None
                or passage.claim_text != claim_text
                or evidence_id in seen_evidence
                or matched_quote is None
            ):
                invalid_evidence_quote = True
                break
            seen_evidence.add(evidence_id)
            cited.append(CitedEvidence(passage=passage, stance=stance, quote=matched_quote))

        source_attributions: list[SourceAttribution] = []
        for attribution in raw_attributions:
            if not isinstance(attribution, dict):
                continue
            source_name = attribution.get("source_name")
            evidence_id = attribution.get("evidence_id")
            quote = attribution.get("quote")
            passage = passage_by_id.get(evidence_id) if isinstance(evidence_id, str) else None
            matched_quote = (
                _match_retrieved_quote(quote, passage.text)
                if isinstance(quote, str) and passage is not None
                else None
            )
            if (
                not isinstance(source_name, str)
                or not source_name.strip()
                or len(source_name) > 120
                or passage is None
                or passage.claim_text != claim_text
                or matched_quote is None
                or source_name.casefold() not in matched_quote.casefold()
            ):
                continue
            source_attributions.append(
                SourceAttribution(
                    source_name=source_name.strip(),
                    passage=passage,
                    quote=matched_quote,
                )
            )

        substantive_verdict = verdict in {
            FactCheckVerdict.SUPPORTED,
            FactCheckVerdict.MOSTLY_SUPPORTED,
            FactCheckVerdict.MISLEADING,
            FactCheckVerdict.MOSTLY_FALSE,
            FactCheckVerdict.FALSE,
        }
        # Parse freshness independently before deciding whether truth citations
        # are valid. A bad truth quote must not erase a separately validated
        # temporal assessment for the same claim.
        try:
            freshness_status, freshness_rationale, freshness_cited = _parse_freshness(
                item.get("freshness"),
                claim_text,
                passage_by_id,
            )
        except FactCheckSynthesisError:
            freshness_status = FreshnessStatus.UNKNOWN
            freshness_rationale = (
                "Временная цитата не прошла проверку; актуальность не установлена."
            )
            freshness_cited = ()

        if invalid_evidence_quote or (substantive_verdict and not cited):
            # A bad citation invalidates the truth assessment only.
            seen_claims.add(claim_text)
            findings.append(
                ClaimFinding(
                    claim_text=claim_text,
                    verdict=FactCheckVerdict.UNVERIFIED,
                    confidence="low",
                    rationale=(
                        "Оценка не принята: модель не смогла подтвердить дословность "
                        "приведённой цитаты. Для вывода недостаточно проверенных доказательств."
                    ),
                    limitations=(
                        "Цитата не прошла проверку на точное совпадение с найденным текстом.",
                    ),
                    evidence=(),
                    freshness_status=freshness_status,
                    freshness_rationale=freshness_rationale,
                    freshness_evidence=freshness_cited,
                    source_attributions=(),
                )
            )
            continue

        seen_claims.add(claim_text)
        findings.append(
            ClaimFinding(
                claim_text=claim_text,
                verdict=verdict,
                confidence=confidence,
                rationale=rationale.strip(),
                limitations=tuple(value.strip() for value in limitations),
                evidence=tuple(cited),
                freshness_status=freshness_status,
                freshness_rationale=freshness_rationale,
                freshness_evidence=freshness_cited,
                source_attributions=tuple(source_attributions),
            )
        )

    if seen_claims != expected_claims:
        raise FactCheckSynthesisError("fact-check response omitted one or more checkable claims")
    return FactCheckSynthesis(findings=tuple(findings), model=model, as_of=as_of)


def _quote_tokens(value: str) -> list[tuple[str, int, int]]:
    """Normalize lexical tokens while retaining offsets into the original string."""
    tokens: list[tuple[str, int, int]] = []
    pattern = r"&(?:#\d+|#x[0-9a-f]+|[a-z]+);|[\w]+"
    for match in re.finditer(pattern, value, flags=re.IGNORECASE | re.UNICODE):
        decoded = unicodedata.normalize("NFKC", unescape(match.group())).casefold()
        for token in re.findall(r"\w+", decoded, flags=re.UNICODE):
            tokens.append((token, match.start(), match.end()))
    return tokens


def _verbatim_source_span(
    passage_text: str,
    source_tokens: list[tuple[str, int, int]],
    start: int,
    end: int,
) -> str:
    """Return matched source words with adjacent closing punctuation."""
    start_offset = source_tokens[start][1]
    end_offset = source_tokens[end - 1][2]
    while end_offset < len(passage_text) and passage_text[end_offset] in ".,;:!?)]}»”’'\"":
        end_offset += 1
    return passage_text[start_offset:end_offset]


def _match_retrieved_quote(candidate: str, passage_text: str) -> str | None:
    """Return the verbatim source span for an exact or very close model quotation.

    Fuzzy matching is deliberately narrow: punctuation/HTML/Unicode/whitespace
    differences normalize away, while a near match must preserve at least 92%
    of the quote's words in the same order and within a compact source span.
    """
    if not candidate.strip():
        return None

    # First handle harmless serialization and typography differences.
    normalized_candidate = " ".join(token[0] for token in _quote_tokens(candidate))
    source_tokens = _quote_tokens(passage_text)
    normalized_source = " ".join(token[0] for token in source_tokens)
    if not normalized_candidate or not source_tokens:
        return None

    if normalized_candidate in normalized_source:
        candidate_tokens = normalized_candidate.split()
        for start in range(len(source_tokens) - len(candidate_tokens) + 1):
            if [
                token[0] for token in source_tokens[start : start + len(candidate_tokens)]
            ] == candidate_tokens:
                return _verbatim_source_span(
                    passage_text, source_tokens, start, start + len(candidate_tokens)
                )

    fuzzy_candidate_tokens = _quote_tokens(candidate)
    # Very short quotations are too easy to match accidentally; require exact
    # normalized equality for fewer than five lexical tokens.
    if len(fuzzy_candidate_tokens) < 5 or len(candidate.strip()) < 30:
        return None

    matcher = SequenceMatcher(
        None,
        [token[0] for token in fuzzy_candidate_tokens],
        [token[0] for token in source_tokens],
        autojunk=False,
    )
    blocks = [block for block in matcher.get_matching_blocks() if block.size]
    matched_words = sum(block.size for block in blocks)
    if matched_words / len(fuzzy_candidate_tokens) < 0.92:
        return None

    source_start = min(block.b for block in blocks)
    source_end = max(block.b + block.size for block in blocks)
    if (source_end - source_start) / len(fuzzy_candidate_tokens) > 1.12:
        return None

    return _verbatim_source_span(passage_text, source_tokens, source_start, source_end)


def _parse_freshness(
    raw: object,
    claim_text: str,
    passage_by_id: dict[str, CandidatePassage],
) -> tuple[FreshnessStatus, str, tuple[CitedEvidence, ...]]:
    """Validate a separate temporal assessment and its exact retrieved quotes."""
    if raw is None:
        return (
            FreshnessStatus.UNKNOWN,
            "Модель не предоставила отдельную оценку временной актуальности.",
            (),
        )
    if not isinstance(raw, dict):
        raise FactCheckSynthesisError("freshness assessment must be an object")

    status_value = raw.get("status")
    if not isinstance(status_value, str):
        raise FactCheckSynthesisError("freshness assessment has an invalid status")
    try:
        status = FreshnessStatus(status_value)
    except ValueError as exc:
        raise FactCheckSynthesisError("freshness assessment has an invalid status") from exc

    rationale = raw.get("rationale")
    citations = raw.get("evidence")
    if (
        not isinstance(rationale, str)
        or not rationale.strip()
        or len(rationale) > 500
        or not isinstance(citations, list)
        or len(citations) > 6
    ):
        raise FactCheckSynthesisError("freshness assessment does not match the expected schema")

    cited: list[CitedEvidence] = []
    seen_ids: set[str] = set()
    for citation in citations:
        if not isinstance(citation, dict):
            raise FactCheckSynthesisError("freshness citation must be an object")
        evidence_id = citation.get("evidence_id")
        quote = citation.get("quote")
        if not isinstance(evidence_id, str) or not evidence_id:
            raise FactCheckSynthesisError("freshness citation has an invalid evidence ID")
        passage = passage_by_id.get(evidence_id)
        if (
            passage is None
            or passage.claim_text != claim_text
            or evidence_id in seen_ids
            or not isinstance(quote, str)
            or _match_retrieved_quote(quote, passage.text) is None
        ):
            raise FactCheckSynthesisError(
                "freshness citation is not a sufficiently close quote from a passage for this claim"
            )
        seen_ids.add(evidence_id)
        matched_quote = _match_retrieved_quote(quote, passage.text)
        assert matched_quote is not None
        cited.append(
            CitedEvidence(
                passage=passage,
                stance=EvidenceStance.CONTEXT,
                quote=matched_quote,
            )
        )

    if status in {FreshnessStatus.CURRENT, FreshnessStatus.OUTDATED} and (
        not cited
        or not any(
            item.passage.published_at or _TEMPORAL_ANCHOR.search(item.quote) for item in cited
        )
    ):
        raise FactCheckSynthesisError(
            "current or outdated freshness status requires dated retrieved evidence"
        )
    return status, rationale.strip(), tuple(cited)
