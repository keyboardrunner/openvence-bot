"""Tests for the keyless Google News RSS adapter."""

import httpx
import pytest

from openvence.providers.search.google_news import GoogleNewsError, GoogleNewsSearch

RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <item>
    <title>Example climate headline</title>
    <link>https://news.google.com/rss/articles/opaque-token</link>
    <description><![CDATA[<a href="https://publisher.example">Publisher</a>
    reports new data.]]></description>
    <pubDate>Tue, 10 Dec 2026 10:00:00 GMT</pubDate>
    <source>Example Publisher</source>
  </item>
  <item>
    <title>Ignore non-Google URL</title>
    <link>https://attacker.example/article</link>
    <source>Attacker</source>
  </item>
  <item>
    <title>Second headline</title>
    <link>https://news.google.com/rss/articles/second-token</link>
    <source>Second Publisher</source>
  </item>
</channel></rss>"""


@pytest.mark.asyncio
async def test_search_parses_rss_and_preserves_publisher_metadata() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, content=RSS)

    search = GoogleNewsSearch(
        language="ru-RU",
        country="RU",
        transport=httpx.MockTransport(handler),
    )
    results = await search.search("климатическая политика", max_results=1)

    assert len(results) == 1
    assert results[0].title == "Example climate headline"
    assert results[0].url == "https://news.google.com/rss/articles/opaque-token"
    assert results[0].publisher == "Example Publisher"
    assert results[0].provider == "Google News"
    assert "Publisher reports new data." in results[0].content
    assert results[0].published_date == "Tue, 10 Dec 2026 10:00:00 GMT"
    assert requests[0].url.params["q"] == "климатическая политика"
    assert requests[0].url.params["hl"] == "ru-RU"
    assert requests[0].url.params["gl"] == "RU"
    assert requests[0].url.params["ceid"] == "RU:ru"


@pytest.mark.asyncio
async def test_search_filters_non_google_urls_and_respects_result_limit() -> None:
    search = GoogleNewsSearch(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, content=RSS))
    )
    results = await search.search("climate", max_results=1)
    assert len(results) == 1
    assert results[0].publisher == "Example Publisher"


@pytest.mark.asyncio
async def test_search_rejects_doctype_payload() -> None:
    payload = b'<!DOCTYPE rss [<!ENTITY x "boom">]><rss><channel/></rss>'
    search = GoogleNewsSearch(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, content=payload))
    )
    with pytest.raises(GoogleNewsError, match="forbidden XML"):
        await search.search("climate")


@pytest.mark.asyncio
async def test_search_wraps_http_errors_without_exposing_request_details() -> None:
    search = GoogleNewsSearch(transport=httpx.MockTransport(lambda _: httpx.Response(503)))
    with pytest.raises(GoogleNewsError, match="request failed"):
        await search.search("climate")


@pytest.mark.asyncio
async def test_search_validates_query_and_result_limit() -> None:
    search = GoogleNewsSearch()
    with pytest.raises(ValueError, match="query must not be empty"):
        await search.search(" ")
    with pytest.raises(ValueError, match="max_results"):
        await search.search("climate", max_results=11)


@pytest.mark.asyncio
async def test_search_stops_reading_oversized_feed() -> None:
    from openvence.providers.search.google_news import MAX_FEED_BYTES

    search = GoogleNewsSearch(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, content=b"x" * (MAX_FEED_BYTES + 1))
        )
    )
    with pytest.raises(GoogleNewsError, match="size limit"):
        await search.search("climate")
