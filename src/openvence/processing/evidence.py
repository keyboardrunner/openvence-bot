"""Extract provenance-rich candidate passages from fetched pages.

Passages are retrieval candidates only. Lexical overlap cannot determine whether
a passage supports, contradicts, or merely contextualizes a claim.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from openvence.processing.claims import Claim
from openvence.processing.ranking import tokenize
from openvence.processing.ranking import RankedSource
from openvence.providers.web.page_fetcher import PageDocument

MAX_PASSAGES_PER_CLAIM = 3
MAX_PASSAGE_CHARS = 1200
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+|\n+")


@dataclass(frozen=True)
class CandidatePassage:
    """A verbatim passage with offsets and publisher-supplied provenance."""

    claim_text: str
    text: str
    requested_url: str
    final_url: str
    page_title: str
    publisher: str | None
    authors: tuple[str, ...]
    published_at: str | None
    start_offset: int
    end_offset: int
    relevance_score: float


@dataclass(frozen=True)
class _Sentence:
    text: str
    start: int
    end: int


def extract_candidate_passages(
    claims: tuple[Claim, ...],
    ranked_sources: tuple[RankedSource, ...] | list[RankedSource],
    pages: tuple[PageDocument, ...] | list[PageDocument],
    limit_per_claim: int = MAX_PASSAGES_PER_CLAIM,
) -> tuple[CandidatePassage, ...]:
    """Find high-overlap sentence windows for each checkable claim.

    The selected sentence is returned with one neighboring sentence on either
    side where available, to reduce quote-mining. Offsets refer to PageDocument.text.
    """
    if limit_per_claim < 1:
        raise ValueError("limit_per_claim must be at least 1")
    pages_by_url = {page.requested_url: page for page in pages}
    sources_by_url = {item.source.url: item for item in ranked_sources}
    output: list[CandidatePassage] = []

    for claim in claims:
        if not claim.checkable:
            continue
        claim_terms = set(tokenize(claim.text))
        if not claim_terms:
            continue
        candidates: list[CandidatePassage] = []
        for url, page in pages_by_url.items():
            ranked = sources_by_url.get(url)
            sentences = _sentences(page.text)
            if not sentences:
                continue
            scored: list[tuple[float, int]] = []
            for index, sentence in enumerate(sentences):
                terms = tokenize(sentence.text)
                if not terms:
                    continue
                term_set = set(terms)
                overlap = claim_terms & term_set
                if not overlap:
                    continue
                coverage = len(overlap) / len(claim_terms)
                density = len(overlap) / max(len(term_set), 1)
                phrase_bonus = 0.15 if _contains_phrase(sentence.text, claim.text) else 0.0
                score = (0.7 * coverage) + (0.3 * density) + phrase_bonus
                scored.append((score, index))

            scored.sort(key=lambda item: item[0], reverse=True)
            selected: list[tuple[int, int, float]] = []
            for score, index in scored:
                start_index = max(0, index - 1)
                end_index = min(len(sentences) - 1, index + 1)
                start = sentences[start_index].start
                end = sentences[end_index].end
                if end - start > MAX_PASSAGE_CHARS:
                    start = sentences[index].start
                    end = sentences[index].end
                if any(start < old_end and end > old_start for old_start, old_end, _ in selected):
                    continue
                selected.append((start, end, score))
                if len(selected) >= limit_per_claim:
                    break

            for start, end, score in selected:
                candidates.append(
                    CandidatePassage(
                        claim_text=claim.text,
                        text=page.text[start:end].strip(),
                        requested_url=page.requested_url,
                        final_url=page.final_url,
                        page_title=page.title or (ranked.source.title if ranked else ""),
                        publisher=page.publisher or (ranked.source.publisher if ranked else None),
                        authors=page.authors,
                        published_at=page.published_at
                        or (ranked.source.published_date if ranked else None),
                        start_offset=start,
                        end_offset=end,
                        relevance_score=score,
                    )
                )

        candidates.sort(key=lambda item: item.relevance_score, reverse=True)
        output.extend(candidates[:limit_per_claim])

    return tuple(output)


def _sentences(text: str) -> list[_Sentence]:
    sentences: list[_Sentence] = []
    cursor = 0
    for match in _SENTENCE_SPLIT.finditer(text):
        _append_sentence(sentences, text, cursor, match.start())
        cursor = match.end()
    _append_sentence(sentences, text, cursor, len(text))
    return sentences


def _append_sentence(
    output: list[_Sentence],
    text: str,
    start: int,
    end: int,
) -> None:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    if end > start:
        output.append(_Sentence(text=text[start:end], start=start, end=end))


def _contains_phrase(sentence: str, claim: str) -> bool:
    normalized_sentence = " ".join(sentence.casefold().split())
    normalized_claim = " ".join(claim.casefold().split())
    return len(normalized_claim) >= 12 and normalized_claim in normalized_sentence
