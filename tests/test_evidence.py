"""Tests for provenance-aware candidate passage extraction."""

from openvence.processing.claims import extract_claims
from openvence.processing.evidence import extract_candidate_passages
from openvence.processing.ranking import RankedSource
from openvence.providers.search.tavily import SearchResult
from openvence.providers.web.page_fetcher import PageDocument


def test_extracts_verbatim_passage_with_offsets_and_provenance() -> None:
    text = (
        "The council met on Monday. "
        "The council approved a budget of 12 million euros. "
        "The vote was unanimous. "
        "The next meeting is in June."
    )
    source = SearchResult(
        title="Council approves budget",
        url="https://example.org/budget",
        content="Budget report",
        publisher="Example News",
        published_date="2026-12-10",
    )
    page = PageDocument(
        requested_url=source.url,
        final_url=source.url,
        status_code=200,
        content_type="text/html",
        title="Council budget decision",
        text=text,
        authors=("Jane Doe",),
        published_at="2026-12-10",
        publisher="Example News",
    )
    claim = extract_claims("The council approved a budget of 12 million euros.")[0]

    passages = extract_candidate_passages(
        (claim,),
        (RankedSource(source=source, score=1.0, method="bm25"),),
        (page,),
    )

    assert len(passages) == 1
    passage = passages[0]
    assert passage.text == " ".join(text.split()[:18])
    assert text[passage.start_offset : passage.end_offset] == passage.text
    assert passage.requested_url == source.url
    assert passage.final_url == source.url
    assert passage.page_title == "Council budget decision"
    assert passage.publisher == "Example News"
    assert passage.authors == ("Jane Doe",)
    assert passage.published_at == "2026-12-10"
    assert passage.relevance_score > 0


def test_skips_non_checkable_claims_and_unrelated_pages() -> None:
    claim = extract_claims("I think this is the best film ever.")[0]
    source = SearchResult(
        title="Weather",
        url="https://example.org/weather",
        content="Rain tomorrow",
    )
    page = PageDocument(
        requested_url=source.url,
        final_url=source.url,
        status_code=200,
        content_type="text/html",
        title="Weather",
        text="Rain is expected tomorrow in the northern region.",
    )

    assert (
        extract_candidate_passages(
            (claim,),
            (RankedSource(source=source, score=0.0, method="bm25"),),
            (page,),
        )
        == ()
    )


def test_includes_neighboring_context_around_matching_sentence() -> None:
    text = (
        "The report was published today. "
        "The agency recorded 42 incidents in the region. "
        "Officials said the figures are preliminary."
    )
    source = SearchResult(
        title="Incident report",
        url="https://example.org/report",
        content="Incidents",
    )
    page = PageDocument(
        requested_url=source.url,
        final_url=source.url,
        status_code=200,
        content_type="text/html",
        title="Incident report",
        text=text,
    )
    claim = extract_claims("The agency recorded 42 incidents in the region.")[0]

    passages = extract_candidate_passages(
        (claim,),
        (RankedSource(source=source, score=1.0, method="bm25"),),
        (page,),
    )

    assert len(passages) == 1
    assert passages[0].text == text
