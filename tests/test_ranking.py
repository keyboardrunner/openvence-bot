"""Tests for local lexical ranking and conservative story grouping."""

from openvence.processing.clustering import group_related_stories
from openvence.processing.ranking import rank_sources
from openvence.providers.search.tavily import SearchResult


def _source(title: str, content: str = "") -> SearchResult:
    return SearchResult(title=title, url=f"https://example.org/{len(title)}", content=content)


def test_bm25_ranks_query_relevant_article_first() -> None:
    sources = [
        _source("Local sports results", "A football match ended yesterday."),
        _source(
            "Central bank raises interest rates", "The central bank announced a rate increase."
        ),
        _source("Weather forecast for tomorrow", "Rain and wind expected."),
    ]
    ranked = rank_sources("central bank interest rate", sources)
    assert ranked[0].source.title == "Central bank raises interest rates"
    assert all(item.method == "bm25" for item in ranked)


def test_tfidf_is_available_and_returns_deterministic_scores() -> None:
    sources = [
        _source("Election results announced", "The election commission published results."),
        _source("New film release", "A cinema release date was announced."),
    ]
    first = rank_sources("election commission results", sources, method="tfidf")
    second = rank_sources("election commission results", sources, method="tfidf")
    assert first[0].source.title == "Election results announced"
    assert [item.score for item in first] == [item.score for item in second]


def test_ranker_uses_retrieved_page_text() -> None:
    from openvence.providers.web.page_fetcher import PageDocument

    sources = [
        _source("General update"),
        _source("Other topic"),
    ]
    pages = (
        PageDocument(
            requested_url=sources[0].url,
            final_url=sources[0].url,
            status_code=200,
            content_type="text/html",
            title="",
            text="The central bank confirmed an interest rate decision.",
        ),
    )
    ranked = rank_sources("central bank interest rate", sources, pages)
    assert ranked[0].source.title == "General update"


def test_groups_similar_headlines_but_keeps_distinct_events_separate() -> None:
    sources = [
        _source("Central bank raises interest rates by 0.5 percent"),
        _source("Central bank raises interest rates by half a percentage point"),
        _source("National team wins the football championship"),
    ]
    ranked = rank_sources("central bank rates", sources)
    groups = group_related_stories(ranked)
    assert sorted(len(group.sources) for group in groups) == [1, 2]
    assert sum(len(group.sources) for group in groups) == len(sources)


def test_grouping_does_not_merge_unrelated_titles() -> None:
    sources = [
        _source("Government announces new transport policy"),
        _source("Scientists discover new species in ocean"),
    ]
    groups = group_related_stories(rank_sources("latest news", sources))
    assert len(groups) == 2


def test_ranker_rejects_unknown_method() -> None:
    import pytest

    with pytest.raises(ValueError, match="method"):
        rank_sources("claim", [_source("headline")], method="semantic")
