"""Conservative source-origin signals; never infer independence from domain count.

This module only emits observable relationships: canonical/final URL identity,
lexical near-duplicates, and shared publisher metadata. Missing relationships
are reported as unknown, not as evidence that sources are independent.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import parse_qsl, urlencode, urlsplit

from openvence.providers.search.tavily import SearchResult
from openvence.providers.web.page_fetcher import PageDocument

MAX_PROVENANCE_SOURCES = 120
MIN_DUPLICATE_TOKENS = 40
SHINGLE_SIZE = 5
_TRACKING_KEYS = {
    "utm",
    "fbclid",
    "gclid",
    "dclid",
    "msclkid",
    "ref_src",
    "ref_url",
    "igshid",
}
_WORDS = re.compile(r"\w+", re.UNICODE)


@dataclass(frozen=True)
class ProvenanceLink:
    """An observable relationship between two retrieved publications."""

    left_url: str
    right_url: str
    relation: str
    explanation: str
    direction: str | None = None
    direction_basis: str | None = None


@dataclass(frozen=True)
class ProvenanceReport:
    """Pairwise origin signals and sources with no detected relationship."""

    links: tuple[ProvenanceLink, ...]
    source_count: int
    linked_source_urls: tuple[str, ...]
    unlinked_source_urls: tuple[str, ...]
    truncated: bool = False


@dataclass(frozen=True)
class _SourceRecord:
    url: str
    aliases: frozenset[str]
    publisher_key: str | None
    text: str
    shingles: frozenset[tuple[str, ...]]
    token_count: int
    cited_urls: frozenset[str]
    published_at: datetime | None


def normalize_source_url(value: str) -> str | None:
    """Normalize URL identity while preserving meaningful query parameters."""
    try:
        parsed = urlsplit(value.strip())
        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            return None
        host = parsed.hostname.rstrip(".").lower().removeprefix("www.")
        port = parsed.port
        is_default_port = port == (80 if parsed.scheme.lower() == "http" else 443)
        if port and not is_default_port:
            host = f"{host}:{port}"
        path = parsed.path or "/"
        if path != "/":
            path = path.rstrip("/")
        query = [
            (key, val)
            for key, val in parse_qsl(parsed.query, keep_blank_values=True)
            if not _is_tracking_parameter(key)
        ]
        query.sort()
        normalized = f"{host}{path}"
        encoded_query = urlencode(query, doseq=True)
        return f"{normalized}?{encoded_query}" if encoded_query else normalized
    except ValueError:
        return None


def analyze_source_provenance(
    sources: tuple[SearchResult, ...] | list[SearchResult],
    pages: tuple[PageDocument, ...] | list[PageDocument],
) -> ProvenanceReport:
    """Find strong URL/content relationships and weak same-publisher signals.

    Publisher metadata alone is deliberately labelled as a weak relationship.
    Near-duplicate detection is lexical and cannot detect translated copies or
    establish who copied whom.
    """
    records = _build_records(sources, pages)
    truncated = len(records) > MAX_PROVENANCE_SOURCES
    records = records[:MAX_PROVENANCE_SOURCES]
    links: list[ProvenanceLink] = []
    linked: set[str] = set()

    for index, left in enumerate(records):
        for right in records[index + 1 :]:
            relation = _relationship(left, right)
            if relation is None:
                continue
            direction = _direction_hint(left, right, relation[0], relation[1])
            links.append(
                ProvenanceLink(
                    left_url=left.url,
                    right_url=right.url,
                    relation=relation[0],
                    explanation=direction[2],
                    direction=direction[0],
                    direction_basis=direction[1],
                )
            )
            linked.update((left.url, right.url))

    return ProvenanceReport(
        links=tuple(links),
        source_count=len(records),
        linked_source_urls=tuple(record.url for record in records if record.url in linked),
        unlinked_source_urls=tuple(record.url for record in records if record.url not in linked),
        truncated=truncated,
    )


def _build_records(
    sources: tuple[SearchResult, ...] | list[SearchResult],
    pages: tuple[PageDocument, ...] | list[PageDocument],
) -> list[_SourceRecord]:
    page_aliases: list[tuple[frozenset[str], PageDocument]] = []
    for page_document in pages:
        page_keys = frozenset(
            key
            for value in (
                page_document.requested_url,
                page_document.final_url,
                page_document.canonical_url or "",
            )
            if (key := normalize_source_url(value)) is not None
        )
        page_aliases.append((page_keys, page_document))

    records: list[_SourceRecord] = []
    seen: set[str] = set()
    for source in sources:
        key = normalize_source_url(source.url)
        if key is None or key in seen:
            continue
        seen.add(key)
        matched_page = next(
            (candidate for page_keys, candidate in page_aliases if key in page_keys),
            None,
        )
        source_aliases = {key}
        if matched_page is not None:
            source_aliases.update(
                normalized
                for value in (
                    matched_page.requested_url,
                    matched_page.final_url,
                    matched_page.canonical_url or "",
                )
                if (normalized := normalize_source_url(value)) is not None
            )
        publisher = (
            matched_page.publisher if matched_page and matched_page.publisher else source.publisher
        )
        publisher_key = _normalize_publisher(publisher)
        text = matched_page.text if matched_page else ""
        tokens = _WORDS.findall(text.casefold())
        shingles = frozenset(
            tuple(tokens[offset : offset + SHINGLE_SIZE])
            for offset in range(max(0, len(tokens) - SHINGLE_SIZE + 1))
        )
        records.append(
            _SourceRecord(
                url=source.url,
                aliases=frozenset(source_aliases),
                publisher_key=publisher_key,
                text=text,
                shingles=shingles,
                token_count=len(tokens),
                published_at=_parse_published_at(
                    matched_page.published_at if matched_page else None
                ),
                cited_urls=frozenset(
                    normalized
                    for citation in (matched_page.citations if matched_page else ())
                    if (normalized := normalize_source_url(citation.url)) is not None
                ),
            )
        )
    return records


def _relationship(
    left: _SourceRecord,
    right: _SourceRecord,
) -> tuple[str, str] | None:
    if left.aliases & right.aliases:
        return (
            "same_url_or_canonical",
            "URL, redirect target или canonical URL совпадает после нормализации.",
        )
    if _near_duplicate(left, right):
        return (
            "near_duplicate_content",
            "Тексты содержат очень похожие последовательности слов; возможна перепечатка "
            "или общий текстовый источник.",
        )
    if left.cited_urls & right.aliases or right.cited_urls & left.aliases:
        return (
            "cites_retrieved_source",
            "Одна публикация содержит ссылку на другую найденную страницу. Это фиксирует "
            "связь, но не доказывает, что процитированная страница — первоисточник.",
        )
    if left.cited_urls & right.cited_urls:
        return (
            "shared_cited_url",
            "Обе публикации ссылаются на один URL. Это общий указанный материал, "
            "но не доказательство его первичности или независимости авторов.",
        )
    if left.publisher_key and right.publisher_key and left.publisher_key == right.publisher_key:
        return (
            "same_publisher",
            "В метаданных указан один издатель. Это не доказывает перепечатку и не "
            "подтверждает независимость редакций.",
        )
    return None


def _near_duplicate(left: _SourceRecord, right: _SourceRecord) -> bool:
    if min(left.token_count, right.token_count) < MIN_DUPLICATE_TOKENS:
        return False
    if not left.shingles or not right.shingles:
        return False
    shared = len(left.shingles & right.shingles)
    smaller = min(len(left.shingles), len(right.shingles))
    union = len(left.shingles | right.shingles)
    containment = shared / smaller if smaller else 0.0
    jaccard = shared / union if union else 0.0
    return containment >= 0.92 and jaccard >= 0.70


def _direction_hint(
    left: _SourceRecord,
    right: _SourceRecord,
    relation: str,
    explanation: str,
) -> tuple[str | None, str | None, str]:
    """Return a structured, deliberately cautious direction hint."""
    if relation == "cites_retrieved_source":
        if left.cited_urls & right.aliases:
            return (
                "left_to_right",
                "explicit_citation",
                explanation
                + " Направление ссылки установлено явно: левая публикация ссылается "
                "на правую; это не доказывает, что правая является первоисточником.",
            )
        if right.cited_urls & left.aliases:
            return (
                "right_to_left",
                "explicit_citation",
                explanation
                + " Направление ссылки установлено явно: правая публикация ссылается "
                "на левую; это не доказывает, что левая является первоисточником.",
            )
        return (None, None, explanation + " Направление ссылки не удалось установить.")

    if relation != "near_duplicate_content":
        return (None, None, explanation)

    if left.published_at is None or right.published_at is None:
        return (
            None,
            None,
            explanation + " Направление перепечатки не установлено: нет сопоставимых дат.",
        )
    if left.published_at == right.published_at:
        return (
            None,
            None,
            explanation + " Направление перепечатки не установлено: даты совпадают.",
        )

    earlier, later = (left, right) if left.published_at < right.published_at else (right, left)
    if not earlier.shingles or not later.shingles:
        return (None, None, explanation + " Направление перепечатки не установлено.")
    earlier_text_coverage = len(earlier.shingles & later.shingles) / len(earlier.shingles)
    if earlier_text_coverage < 0.92:
        return (
            None,
            None,
            explanation
            + " Более ранняя дата сама по себе не устанавливает направление заимствования.",
        )
    direction = "left_to_right" if earlier is left else "right_to_left"
    direction_text = "слева направо" if earlier is left else "справа налево"
    return (
        direction,
        "temporal_textual_candidate",
        explanation
        + f" Направление-кандидат: {direction_text} — более ранняя публикация по времени "
        "предшествует более поздней, а её текст почти полностью присутствует в поздней. "
        "Это временно-текстовый сигнал, не доказательство копирования или первичности.",
    )

def _parse_published_at(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed


def _normalize_publisher(value: str | None) -> str | None:
    if not value:
        return None
    normalized = " ".join(_WORDS.findall(value.casefold()))
    return normalized or None


def _is_tracking_parameter(key: str) -> bool:
    normalized = key.casefold()
    return normalized.startswith("utm_") or normalized in _TRACKING_KEYS
