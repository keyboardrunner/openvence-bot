"""Conservative classification and selection of cited-source follow-ups.

Signals identify candidates for inspection; they do not prove that a page is
primary, authoritative, independent, or relevant to a particular claim.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from openvence.processing.provenance import normalize_source_url
from openvence.providers.web.page_fetcher import ArticleCitation, PageDocument

MAX_CITATION_FOLLOWUPS = 3

_OFFICIAL_HOST_SUFFIXES = (
    ".gov",
    ".gov.uk",
    ".gov.au",
    ".europa.eu",
    ".un.org",
    ".who.int",
    ".int",
)
_RESEARCH_HOSTS = {
    "doi.org",
    "pubmed.ncbi.nlm.nih.gov",
    "arxiv.org",
    "zenodo.org",
    "osf.io",
}
_DATA_TERMS = re.compile(
    r"\b(dataset|data set|statistics|statistical release|open data|"
    r"download data|data portal)\b",
    re.IGNORECASE,
)
_RESEARCH_TERMS = re.compile(
    r"\b(research paper|working paper|peer.reviewed|journal article|"
    r"scientific study|research study|doi)\b",
    re.IGNORECASE,
)
_DOCUMENT_TERMS = re.compile(
    r"\b(official statement|press release|court decision|court judgment|"
    r"judgment|legislation|regulation|resolution|official report|"
    r"government report|primary document)\b",
    re.IGNORECASE,
)
_CITATION_LABEL_TERMS = re.compile(
    r"\b(report|study|paper|dataset|data|statistics|official|statement|"
    r"court|law|document|research|publication|resolution|decision)\b",
    re.IGNORECASE,
)
_CITATION_PATH_TERMS = re.compile(
    r"/(documents?|publications?|datasets?|data|statistics|press-releases?|"
    r"research|studies|reports|legislation|decisions|judgments?)(/|$)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SourceClassification:
    """A cautious, explainable source-type label."""

    category: str
    primary_candidate: bool
    signals: tuple[str, ...]


@dataclass(frozen=True)
class CitationFollowUp:
    """A citation selected for one bounded retrieval pass."""

    url: str
    label: str
    referring_url: str
    signals: tuple[str, ...]


def classify_source(
    *,
    url: str,
    title: str = "",
    publisher: str | None = None,
    text: str = "",
) -> SourceClassification:
    """Classify visible source-type signals without assigning trust or truth."""
    parsed = urlsplit(url)
    host = (parsed.hostname or "").casefold().removeprefix("www.")
    searchable = " ".join((title, publisher or "", text[:5000], parsed.path))
    signals: list[str] = []

    if host in _RESEARCH_HOSTS or any(host.endswith(f".{item}") for item in _RESEARCH_HOSTS):
        signals.append("research-repository-domain")
    if _RESEARCH_TERMS.search(searchable) or "doi.org/" in url.casefold():
        signals.append("research-publication-terminology")
    if _DATA_TERMS.search(searchable):
        signals.append("dataset-or-statistics-terminology")
    if _DOCUMENT_TERMS.search(searchable):
        signals.append("official-document-terminology")
    is_official_domain = host in {"un.org", "who.int", "europa.eu", "gov.uk"} or host.endswith(
        _OFFICIAL_HOST_SUFFIXES
    )
    if is_official_domain:
        signals.append("government-or-intergovernmental-domain")

    if "dataset-or-statistics-terminology" in signals:
        category = "dataset_candidate"
    elif "research-repository-domain" in signals or "research-publication-terminology" in signals:
        category = "research_publication_candidate"
    elif is_official_domain and "official-document-terminology" in signals:
        category = "official_document_candidate"
    else:
        category = "unknown"

    return SourceClassification(
        category=category,
        primary_candidate=category != "unknown",
        signals=tuple(signals),
    )


def select_citation_followups(
    pages: tuple[PageDocument, ...] | list[PageDocument],
    *,
    already_retrieved_urls: set[str] | frozenset[str] = frozenset(),
    limit: int = MAX_CITATION_FOLLOWUPS,
) -> tuple[CitationFollowUp, ...]:
    """Select only citations with explicit document-like labels or URL paths."""
    if limit < 0:
        raise ValueError("limit must not be negative")
    if limit == 0:
        return ()
    retrieved = {
        normalize_source_url(url) or url
        for url in already_retrieved_urls
    }
    selected: list[CitationFollowUp] = []
    seen = set(retrieved)

    for page in pages:
        for citation in page.citations:
            normalized = normalize_source_url(citation.url)
            if normalized is None or normalized in seen:
                continue
            parsed = urlsplit(citation.url)
            label_match = bool(_CITATION_LABEL_TERMS.search(citation.label))
            path_match = bool(_CITATION_PATH_TERMS.search(parsed.path))
            if not (label_match or path_match):
                continue
            signals = tuple(
                signal
                for signal, matched in (
                    ("document-like-link-label", label_match),
                    ("document-like-url-path", path_match),
                )
                if matched
            )
            selected.append(
                CitationFollowUp(
                    url=citation.url,
                    label=citation.label,
                    referring_url=page.final_url,
                    signals=signals,
                )
            )
            seen.add(normalized)
            if len(selected) >= limit:
                return tuple(selected)
    return tuple(selected)
