"""Provider adapter tests use mocked HTTP transports and never call live APIs."""

import httpx
import pytest
from pydantic import SecretStr

from openvence.providers.llm.groq import GroqResearchModel
from openvence.providers.search.tavily import TavilyWebSearch


@pytest.mark.asyncio
async def test_groq_adapter_sends_chat_request_and_returns_text() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/openai/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer groq-test-key"
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "  Claims extracted.  "}}]},
        )

    provider = GroqResearchModel(
        api_key=SecretStr("groq-test-key"),
        transport=httpx.MockTransport(handler),
    )
    result = await provider.complete([{"role": "user", "content": "Extract claims"}])

    assert result == "Claims extracted."


@pytest.mark.asyncio
async def test_tavily_adapter_returns_normalized_search_results() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = __import__("json").loads(request.content)
        assert payload["api_key"] == "tavily-test-key"
        assert payload["query"] == "Bologna population"
        assert payload["max_results"] == 3
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "Official statistics",
                        "url": "https://example.org/statistics",
                        "content": "Population data",
                        "score": 0.98,
                    }
                ]
            },
        )

    provider = TavilyWebSearch(
        api_key=SecretStr("tavily-test-key"),
        transport=httpx.MockTransport(handler),
    )
    results = await provider.search(" Bologna population ", max_results=3)

    assert len(results) == 1
    assert results[0].title == "Official statistics"
    assert results[0].url == "https://example.org/statistics"


@pytest.mark.asyncio
async def test_provider_rejects_empty_search_query() -> None:
    provider = TavilyWebSearch(
        api_key=SecretStr("tavily-test-key"),
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"results": []})),
    )
    with pytest.raises(ValueError, match="query must not be empty"):
        await provider.search("   ")
