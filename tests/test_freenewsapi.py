"""Tests for the FreeNewsApi.io secondary search adapter."""

import httpx
import pytest
from pydantic import SecretStr

from openvence.providers.search.freenewsapi import FreeNewsApiSearch, _title_query


def test_title_query_selects_up_to_five_meaningful_unique_tokens() -> None:
    assert _title_query("The new climate policy affects Europe and energy markets") == (
        "new climate policy affects europe"
    )


@pytest.mark.asyncio
async def test_search_resolves_original_publisher_urls() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/news"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "uuid": "ee1cab5b-77fe-44f5-952f-3c16e0786b7a",
                            "title": "Headline",
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "data": {
                    "title": "Headline",
                    "original_url": "https://publisher.example/article",
                    "publisher": "Example News",
                    "published_at": "2026-12-10T10:00:00Z",
                }
            },
        )

    search = FreeNewsApiSearch(
        api_key=SecretStr("test-key"),
        request_interval=0,
        transport=httpx.MockTransport(handler),
    )
    results = await search.search("A factual statement about climate policy")

    assert len(results) == 1
    assert results[0].url == "https://publisher.example/article"
    assert results[0].provider == "FreeNewsAPI"
    assert results[0].publisher == "Example News"
    assert requests[0].headers["x-api-key"] == "test-key"
    assert requests[0].url.params["in_title"] == "factual statement about climate policy"


@pytest.mark.asyncio
async def test_search_returns_empty_when_no_searchable_words() -> None:
    search = FreeNewsApiSearch(api_key=SecretStr("test-key"))
    assert await search.search("a to be") == []


@pytest.mark.asyncio
async def test_search_raises_clear_error_for_http_failure() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429)

    search = FreeNewsApiSearch(
        api_key=SecretStr("test-key"),
        request_interval=0,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(RuntimeError, match="HTTP 429"):
        await search.search("climate policy Europe")
