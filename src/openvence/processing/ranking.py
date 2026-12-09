"""Local BM25 and TF-IDF ranking for retrieved source candidates."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from openvence.providers.search.tavily import SearchResult
from openvence.providers.web.page_fetcher import PageDocument

TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "from",
        "that",
        "this",
        "was",
        "were",
        "are",
        "has",
        "have",
        "had",
        "into",
        "about",
        "after",
        "before",
        "over",
        "under",
        "что",
        "это",
        "для",
        "при",
        "или",
        "его",
        "её",
        "они",
        "она",
        "был",
        "была",
        "были",
        "есть",
        "так",
        "все",
        "всё",
        "под",
        "над",
        "про",
        "как",
        "когда",
        "где",
        "который",
        "которая",
        "которые",
        "этот",
        "эта",
        "эти",
        "их",
        "мы",
        "вы",
    }
)


@dataclass(frozen=True)
class RankedSource:
    """A search result with a locally computed relevance score."""

    source: SearchResult
    score: float
    method: str


def tokenize(value: str) -> list[str]:
    """Normalize Unicode words and remove common English/Russian stopwords."""
    return [
        token
        for token in TOKEN_RE.findall(value.casefold())
        if len(token) > 1 and token not in STOPWORDS
    ]


def rank_sources(
    query: str,
    sources: list[SearchResult],
    pages: tuple[PageDocument, ...] | list[PageDocument] = (),
    method: str = "bm25",
) -> list[RankedSource]:
    """Rank source candidates using only local text; never infer truth or credibility."""
    if method not in {"bm25", "tfidf"}:
        raise ValueError("method must be 'bm25' or 'tfidf'")
    query_terms = tokenize(query)
    if not sources:
        return []
    page_text = {page.requested_url: page.text for page in pages}
    documents = [
        tokenize(
            " ".join(
                (
                    source.title,
                    source.content,
                    source.publisher or "",
                    page_text.get(source.url, ""),
                )
            )
        )
        for source in sources
    ]
    if method == "bm25":
        scores = _bm25(query_terms, documents)
    else:
        scores = _tfidf(query_terms, documents)
    ranked = [
        RankedSource(source=source, score=score, method=method)
        for source, score in zip(sources, scores, strict=True)
    ]
    return sorted(ranked, key=lambda item: item.score, reverse=True)


def _bm25(query: list[str], documents: list[list[str]]) -> list[float]:
    if not query:
        return [0.0] * len(documents)
    frequencies = [Counter(document) for document in documents]
    lengths = [len(document) for document in documents]
    average_length = sum(lengths) / len(lengths) if lengths else 0.0
    document_frequency = Counter(
        term for term in set(query) for document in frequencies if document[term] > 0
    )
    scores: list[float] = []
    k1 = 1.5
    b = 0.75
    count = len(documents)
    for frequency, length in zip(frequencies, lengths, strict=True):
        score = 0.0
        for term in query:
            tf = frequency[term]
            if not tf:
                continue
            df = document_frequency[term]
            inverse_frequency = math.log(1 + (count - df + 0.5) / (df + 0.5))
            denominator = tf + k1 * (1 - b + b * length / average_length if average_length else 1)
            score += inverse_frequency * tf * (k1 + 1) / denominator
        scores.append(score)
    return scores


def _tfidf(query: list[str], documents: list[list[str]]) -> list[float]:
    if not query:
        return [0.0] * len(documents)
    count = len(documents)
    frequencies = [Counter(document) for document in documents]
    document_frequency = Counter(
        term for term in set(query)
        for document in frequencies
        if document[term] > 0
    )
    query_counts = Counter(query)
    query_weights = {
        term: frequency * (math.log((count + 1) / (document_frequency[term] + 1)) + 1)
        for term, frequency in query_counts.items()
    }
    query_norm = math.sqrt(sum(weight * weight for weight in query_weights.values()))
    scores: list[float] = []
    for frequency in frequencies:
        weights = {
            term: amount * (math.log((count + 1) / (document_frequency[term] + 1)) + 1)
            for term, amount in frequency.items()
            if term in query_weights
        }
        dot = sum(weight * query_weights[term] for term, weight in weights.items())
        document_norm = math.sqrt(sum(weight * weight for weight in weights.values()))
        denominator = query_norm * document_norm
        scores.append(dot / denominator if denominator else 0.0)
    return scores
