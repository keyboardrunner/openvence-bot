from openvence.processing.source_types import (
    classify_source,
    select_citation_followups,
)
from openvence.providers.web.page_fetcher import ArticleCitation, PageDocument


def _page(url: str, citations: tuple[ArticleCitation, ...]) -> PageDocument:
    return PageDocument(
        requested_url=url,
        final_url=url,
        status_code=200,
        content_type="text/html",
        title="Article",
        text="Article body with enough context.",
        citations=citations,
    )


def test_classifies_dataset_candidate_without_calling_it_verified_primary() -> None:
    result = classify_source(
        url="https://data.example.gov/dataset/population",
        title="Population dataset",
    )

    assert result.category == "dataset_candidate"
    assert result.primary_candidate is True
    assert "government-or-intergovernmental-domain" in result.signals


def test_classifies_research_repository_candidate() -> None:
    result = classify_source(
        url="https://doi.org/10.1000/example",
        title="A research paper",
    )

    assert result.category == "research_publication_candidate"
    assert result.primary_candidate is True


def test_unknown_source_is_not_promoted_to_primary_candidate() -> None:
    result = classify_source(
        url="https://example.com/news/story",
        title="Breaking news",
        text="A news article describing an event.",
    )

    assert result.category == "unknown"
    assert result.primary_candidate is False


def test_selects_only_document_like_citations_and_deduplicates() -> None:
    page = _page(
        "https://news.example/article",
        (
            ArticleCitation("https://example.com/related", "Related stories"),
            ArticleCitation("https://data.example.gov/dataset/population", "Population dataset"),
            ArticleCitation("https://data.example.gov/dataset/population?utm_source=x", "Dataset"),
            ArticleCitation("https://example.org/report/annual", "Annual report"),
        ),
    )

    selected = select_citation_followups([page])

    assert [item.url for item in selected] == [
        "https://data.example.gov/dataset/population",
        "https://example.org/report/annual",
    ]


def test_select_citation_followups_respects_retrieved_urls_and_limit() -> None:
    page = _page(
        "https://news.example/article",
        (
            ArticleCitation("https://example.org/report/one", "Report one"),
            ArticleCitation("https://example.org/report/two", "Report two"),
        ),
    )

    selected = select_citation_followups(
        [page],
        already_retrieved_urls={"https://example.org/report/one"},
        limit=1,
    )

    assert len(selected) == 1
    assert selected[0].url == "https://example.org/report/two"


def test_zero_followup_budget_selects_nothing() -> None:
    page = _page(
        "https://news.example/article",
        (ArticleCitation("https://example.org/report/one", "Report"),),
    )

    assert select_citation_followups([page], limit=0) == ()
