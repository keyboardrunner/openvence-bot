"""Tests for conservative source-origin relationship detection."""

from openvence.processing.provenance import (
    analyze_source_provenance,
    normalize_source_url,
)
from openvence.providers.search.tavily import SearchResult
from openvence.providers.web.page_fetcher import ArticleCitation, PageDocument


def _source(url: str, publisher: str | None = None) -> SearchResult:
    return SearchResult(title="Story", url=url, content="Search snippet", publisher=publisher)


def _page(
    url: str,
    text: str,
    *,
    canonical: str | None = None,
    publisher: str | None = None,
    citations: tuple[ArticleCitation, ...] = (),
    published_at: str | None = None,
) -> PageDocument:
    return PageDocument(
        requested_url=url,
        final_url=url,
        status_code=200,
        content_type="text/html",
        title="Story",
        text=text,
        canonical_url=canonical,
        publisher=publisher,
        citations=citations,
        published_at=published_at,
    )


def test_normalizes_tracking_parameters_and_fragments_but_keeps_meaningful_query() -> None:
    assert normalize_source_url("https://www.example.org/story/?utm_source=x&ref=home#top") == (
        "example.org/story?ref=home"
    )
    assert normalize_source_url("https://example.org/video?id=42&utm_campaign=x") == (
        "example.org/video?id=42"
    )


def test_detects_same_canonical_url_across_different_domains() -> None:
    left = "https://publisher-a.example/story"
    right = "https://publisher-b.example/reprint"
    report = analyze_source_provenance(
        [_source(left), _source(right)],
        [
            _page(left, "First article text.", canonical="https://wire.example/original"),
            _page(right, "Second article text.", canonical="https://wire.example/original"),
        ],
    )

    assert len(report.links) == 1
    assert report.links[0].relation == "same_url_or_canonical"
    assert report.unlinked_source_urls == ()


def test_detects_near_duplicate_article_but_does_not_infer_direction() -> None:
    article = " ".join(
        f"The agency published detailed findings about public policy item number {index}."
        for index in range(60)
    )
    copied = article + " Additional editorial note."
    report = analyze_source_provenance(
        [_source("https://one.example/a"), _source("https://two.example/b")],
        [
            _page("https://one.example/a", article),
            _page("https://two.example/b", copied),
        ],
    )

    assert report.links[0].relation == "near_duplicate_content"
    assert "возможна перепечатка" in report.links[0].explanation


def test_same_publisher_is_weak_signal_not_syndication() -> None:
    report = analyze_source_provenance(
        [
            _source("https://one.example/a", "Example Media"),
            _source("https://two.example/b", "Example Media"),
        ],
        [],
    )

    assert report.links[0].relation == "same_publisher"
    assert "не доказывает перепечатку" in report.links[0].explanation


def test_different_domains_without_evidence_remain_unknown() -> None:
    report = analyze_source_provenance(
        [_source("https://one.example/a"), _source("https://two.example/b")],
        [],
    )

    assert report.links == ()
    assert len(report.unlinked_source_urls) == 2


def test_duplicate_normalized_source_urls_are_counted_once() -> None:
    report = analyze_source_provenance(
        [
            _source("https://www.example.org/story?utm_source=a"),
            _source("https://example.org/story"),
        ],
        [],
    )

    assert report.source_count == 1


def test_detects_shared_cited_url_without_claiming_primary_source() -> None:
    shared = "https://documents.example/report-2026"
    report = analyze_source_provenance(
        [_source("https://one.example/story"), _source("https://two.example/story")],
        [
            _page(
                "https://one.example/story",
                "First article text.",
                citations=(ArticleCitation(shared, "Official report"),),
            ),
            _page(
                "https://two.example/story",
                "Second article text.",
                citations=(ArticleCitation(shared, "The report"),),
            ),
        ],
    )

    assert report.links[0].relation == "shared_cited_url"
    assert "не доказательство его первичности" in report.links[0].explanation


def test_detects_article_linking_to_another_retrieved_page() -> None:
    article = "https://publisher.example/story"
    cited = "https://agency.example/report"
    report = analyze_source_provenance(
        [_source(article), _source(cited)],
        [
            _page(
                article,
                "The publisher article.",
                citations=(ArticleCitation(cited, "Agency report"),),
            ),
            _page(cited, "The agency report."),
        ],
    )

    assert report.links[0].relation == "cites_retrieved_source"


def test_near_duplicate_direction_is_only_a_temporal_textual_hint() -> None:
    earlier_text = " ".join(
        f"The agency published detailed findings about public policy item number {index}."
        for index in range(60)
    )
    later_text = earlier_text + " Additional editorial note."
    report = analyze_source_provenance(
        [_source("https://one.example/a"), _source("https://two.example/b")],
        [
            _page(
                "https://one.example/a",
                earlier_text,
                published_at="2026-01-01T10:00:00+00:00",
            ),
            _page(
                "https://two.example/b",
                later_text,
                published_at="2026-01-02T10:00:00+00:00",
            ),
        ],
    )

    assert len(report.links) == 1
    assert "Направление-кандидат: слева направо" in report.links[0].explanation
    assert "не доказательство копирования или первичности" in report.links[0].explanation


def test_near_duplicate_without_timezone_aware_dates_has_no_direction_hint() -> None:
    text = " ".join(
        f"The agency published detailed findings about public policy item number {index}."
        for index in range(60)
    )
    report = analyze_source_provenance(
        [_source("https://one.example/a"), _source("https://two.example/b")],
        [
            _page("https://one.example/a", text, published_at="2026-01-01"),
            _page("https://two.example/b", text, published_at="2026-01-02"),
        ],
    )

    assert "Направление перепечатки не установлено" in report.links[0].explanation


def test_explicit_citation_direction_is_not_mistaken_for_copying() -> None:
    article = "https://publisher.example/story"
    cited = "https://agency.example/report"
    report = analyze_source_provenance(
        [_source(article), _source(cited)],
        [
            _page(
                article,
                "The publisher article.",
                citations=(ArticleCitation(cited, "Agency report"),),
            ),
            _page(cited, "The agency report."),
        ],
    )

    assert report.links[0].relation == "cites_retrieved_source"
    assert "первая публикация ссылается на вторую" in report.links[0].explanation
    assert "не доказывает" in report.links[0].explanation


def test_explicit_citation_direction_points_from_citing_page_to_cited_page() -> None:
    article = "https://publisher.example/story"
    cited = "https://agency.example/report"
    report = analyze_source_provenance(
        [_source(article), _source(cited)],
        [
            _page(
                article,
                "The publisher article.",
                citations=(ArticleCitation(cited, "Agency report"),),
            ),
            _page(cited, "The agency report."),
        ],
    )

    link = report.links[0]
    assert link.direction == "left_to_right"
    assert link.direction_basis == "explicit_citation"


def test_explicit_citation_direction_handles_reverse_record_order() -> None:
    citing = "https://publisher.example/story"
    cited = "https://agency.example/report"
    report = analyze_source_provenance(
        [_source(cited), _source(citing)],
        [
            _page(cited, "The agency report."),
            _page(
                citing,
                "The publisher article.",
                citations=(ArticleCitation(cited, "Agency report"),),
            ),
        ],
    )

    link = report.links[0]
    assert link.relation == "cites_retrieved_source"
    assert link.direction == "right_to_left"
    assert link.direction_basis == "explicit_citation"
    assert "правая публикация ссылается на левую" in link.explanation


def test_temporal_textual_direction_is_available_as_structured_candidate() -> None:
    earlier_text = " ".join(
        f"The agency published detailed findings about public policy item number {index}."
        for index in range(60)
    )
    later_text = earlier_text + " Additional editorial note."
    report = analyze_source_provenance(
        [_source("https://one.example/a"), _source("https://two.example/b")],
        [
            _page(
                "https://one.example/a",
                earlier_text,
                published_at="2026-01-01T10:00:00+00:00",
            ),
            _page(
                "https://two.example/b",
                later_text,
                published_at="2026-01-02T10:00:00+00:00",
            ),
        ],
    )

    link = report.links[0]
    assert link.direction == "left_to_right"
    assert link.direction_basis == "temporal_textual_candidate"
