"""Tests for the publisher RSS/Atom discovery adapter."""

import httpx
import pytest

import openvence.providers.search.publisher_rss as publisher_rss
from openvence.providers.search.publisher_rss import (
    FeedSource,
    PublisherRSSError,
    PublisherRSSSearch,
)

RSS = b"""<?xml version="1.0"?>
<rss version="2.0"><channel>
  <item>
    <title>Mediazona reports new court decision</title>
    <link>https://zona.media/article/123</link>
    <description><![CDATA[<p>New court decision in Moscow.</p>]]></description>
    <pubDate>Tue, 10 Dec 2026 10:00:00 GMT</pubDate>
  </item>
  <item>
    <title>Unrelated sports headline</title>
    <link>https://zona.media/article/456</link>
    <description>Football championship results.</description>
  </item>
  <item>
    <title>Reject external article URL</title>
    <link>https://attacker.example/article</link>
    <description>court decision Moscow</description>
  </item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>Meduza explains election results</title>
    <link rel="alternate" href="https://meduza.io/feature/123"/>
    <summary>Election commission published results.</summary>
    <updated>2026-12-10T10:00:00Z</updated>
  </entry>
</feed>"""


@pytest.fixture(autouse=True)
def stub_public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    async def resolve(_: str) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(publisher_rss, "_validate_url", lambda url: ("publisher.test", "https"))
    monkeypatch.setattr(publisher_rss, "_resolve_public", resolve)


@pytest.mark.asyncio
async def test_search_parses_rss_filters_domains_and_matches_query() -> None:
    feed = FeedSource("Медиазона", "https://publisher.test/rss", ("zona.media",))
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, content=RSS, headers={"content-type": "application/rss+xml"})

    provider = PublisherRSSSearch(
        feeds=(feed,),
        transport=httpx.MockTransport(handler),
    )
    results = await provider.search("court decision Moscow")

    assert len(results) == 1
    assert results[0].title == "Mediazona reports new court decision"
    assert results[0].url == "https://zona.media/article/123"
    assert results[0].publisher == "Медиазона"
    assert results[0].provider == "Publisher RSS"
    assert "New court decision in Moscow." in results[0].content
    assert results[0].published_date == "Tue, 10 Dec 2026 10:00:00 GMT"
    assert len(requests) == 1


@pytest.mark.asyncio
async def test_search_parses_atom_and_uses_publisher_metadata() -> None:
    feed = FeedSource("Meduza", "https://publisher.test/atom", ("meduza.io",))
    provider = PublisherRSSSearch(
        feeds=(feed,),
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                content=ATOM,
                headers={"content-type": "application/atom+xml"},
            )
        ),
    )
    results = await provider.search("election results")

    assert len(results) == 1
    assert results[0].url == "https://meduza.io/feature/123"
    assert results[0].publisher == "Meduza"
    assert results[0].published_date == "2026-12-10T10:00:00Z"


@pytest.mark.asyncio
async def test_feed_is_cached_across_claim_queries() -> None:
    feed = FeedSource("Медиазона", "https://publisher.test/rss", ("zona.media",))
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, content=RSS)

    provider = PublisherRSSSearch(
        feeds=(feed,),
        transport=httpx.MockTransport(handler),
        cache_ttl=60,
    )
    await provider.search("court")
    await provider.search("Moscow")
    assert calls == 1


@pytest.mark.asyncio
async def test_doctype_is_rejected_and_all_failed_feeds_raise() -> None:
    feed = FeedSource("Медиазона", "https://publisher.test/rss", ("zona.media",))
    payload = b'<!DOCTYPE rss [<!ENTITY x "boom">]><rss><channel/></rss>'
    provider = PublisherRSSSearch(
        feeds=(feed,),
        transport=httpx.MockTransport(lambda _: httpx.Response(200, content=payload)),
    )
    with pytest.raises(PublisherRSSError, match="all configured"):
        await provider.search("court")


@pytest.mark.asyncio
async def test_unsupported_content_type_is_rejected() -> None:
    feed = FeedSource("Медиазона", "https://publisher.test/rss", ("zona.media",))
    provider = PublisherRSSSearch(
        feeds=(feed,),
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                content=RSS,
                headers={"content-type": "text/html"},
            )
        ),
    )
    with pytest.raises(PublisherRSSError, match="all configured"):
        await provider.search("court")


@pytest.mark.asyncio
async def test_empty_query_and_invalid_result_limit_are_rejected() -> None:
    provider = PublisherRSSSearch()
    with pytest.raises(ValueError, match="query must not be empty"):
        await provider.search(" ")
    with pytest.raises(ValueError, match="max_results"):
        await provider.search("climate", max_results=11)


def test_default_feed_pool_covers_multiple_regions_without_duplicate_domains() -> None:
    from openvence.providers.search.publisher_rss import DEFAULT_FEEDS

    publishers = {feed.publisher for feed in DEFAULT_FEEDS}
    assert {
        "Медиазона",
        "Meduza",
        "Вёрстка",
        "BBC News",
        "The Independent (US)",
        "The Guardian",
        "Deutsche Welle",
        "Frankfurter Allgemeine Zeitung",
        "France 24",
        "Al Jazeera",
        "NPR",
        "ProPublica",
        "CBC News",
        "ABC News Australia",
        "El País",
        "ANSA",
        "The Hindu",
        "The Kyiv Independent",
    } <= publishers
    assert len({feed.url for feed in DEFAULT_FEEDS}) == len(DEFAULT_FEEDS)
