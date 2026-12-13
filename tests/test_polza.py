"""Tests for the Polza.ai provider adapter."""

import json

import httpx
import pytest
from pydantic import SecretStr

from openvence.providers.llm.polza import PolzaAPIError, PolzaClient


def _client(handler: httpx.MockTransport) -> PolzaClient:
    return PolzaClient(
        api_key=SecretStr("pza-test-secret"),
        transport=handler,
    )


@pytest.mark.asyncio
async def test_list_models_uses_bearer_auth_without_exposing_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/models"
        assert request.headers["Authorization"] == "Bearer pza-test-secret"
        return httpx.Response(200, json={"data": [{"id": "anthropic/claude-sonnet-5.5"}]})

    models = await _client(httpx.MockTransport(handler)).list_models()

    assert models == frozenset({"anthropic/claude-sonnet-5.5"})


@pytest.mark.asyncio
async def test_chat_completion_returns_normalized_text_and_usage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.path == "/api/v1/chat/completions"
        assert body["model"] == "deepseek/deepseek-v4.1-flash"
        assert body["max_tokens"] == 24
        assert body["messages"][0]["content"] == "Reply briefly"
        return httpx.Response(
            200,
            json={
                "model": "deepseek/deepseek-v4.1-flash",
                "choices": [{"message": {"content": "  Ready.  "}}],
                "usage": {"prompt_tokens": 8, "completion_tokens": 2},
            },
        )

    result = await _client(httpx.MockTransport(handler)).chat_completion(
        "deepseek/deepseek-v4.1-flash",
        [{"role": "user", "content": "Reply briefly"}],
        max_tokens=24,
    )

    assert result.content == "Ready."
    assert result.prompt_tokens == 8
    assert result.completion_tokens == 2


@pytest.mark.asyncio
async def test_chat_completion_normalizes_text_content_blocks() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": [
                                {"type": "text", "text": "  First part.  "},
                                {"type": "image", "image_url": {"url": "ignored"}},
                                {"type": "text", "text": "Second part."},
                            ]
                        }
                    }
                ]
            },
        )

    result = await _client(httpx.MockTransport(handler)).chat_completion(
        "model",
        [{"role": "user", "content": "Check"}],
    )

    assert result.content == "First part.\\nSecond part."


@pytest.mark.asyncio
async def test_chat_completion_rejects_content_without_text_blocks() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": [{"type": "image"}]}}]},
        )

    with pytest.raises(PolzaAPIError, match="unexpected chat response"):
        await _client(httpx.MockTransport(handler)).chat_completion(
            "model",
            [{"role": "user", "content": "Check"}],
        )


@pytest.mark.asyncio
async def test_embeddings_preserve_input_order_and_validate_dimensions() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.path == "/api/v1/embeddings"
        assert body["input"] == ["query", "document"]
        return httpx.Response(
            200,
            json={
                "model": "yandex/text-embeddings-v2-query",
                "data": [
                    {"index": 1, "embedding": [3.0, 4.0]},
                    {"index": 0, "embedding": [1.0, 2.0]},
                ],
            },
        )

    result = await _client(httpx.MockTransport(handler)).embeddings(
        "yandex/text-embeddings-v2-query",
        ["query", "document"],
    )

    assert result.vectors == ((1.0, 2.0), (3.0, 4.0))


@pytest.mark.asyncio
async def test_provider_error_does_not_expose_response_body_or_key() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="pza-test-secret provider diagnostic")

    with pytest.raises(PolzaAPIError) as captured:
        await _client(httpx.MockTransport(handler)).list_models()

    assert captured.value.status_code == 401
    assert "pza-test-secret" not in str(captured.value)
    assert "provider diagnostic" not in str(captured.value)


@pytest.mark.asyncio
async def test_response_size_is_bounded() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"id": "model"}]})

    client = PolzaClient(
        api_key=SecretStr("pza-test-secret"),
        max_response_bytes=8,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(PolzaAPIError, match="size limit"):
        await client.list_models()


def test_client_requires_https_base_url() -> None:
    with pytest.raises(ValueError, match="official https"):
        PolzaClient(api_key=SecretStr("pza-test-secret"), base_url="http://polza.ai/api/v1")


@pytest.mark.asyncio
async def test_chat_rejects_unbounded_or_empty_input() -> None:
    client = _client(httpx.MockTransport(lambda _: httpx.Response(200, json={})))
    with pytest.raises(ValueError, match="messages"):
        await client.chat_completion("model", [])
    with pytest.raises(ValueError, match="max_tokens"):
        await client.chat_completion(
            "model",
            [{"role": "user", "content": "hi"}],
            max_tokens=9000,
        )
