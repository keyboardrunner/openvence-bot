"""Polza.ai adapter using its OpenAI-compatible HTTP API.

The adapter deliberately uses httpx rather than an SDK so the application keeps
a small dependency surface and provider-specific details stay isolated here.
Request and response bodies are never logged or included in raised errors.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any, Literal, TypedDict
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr

DEFAULT_BASE_URL = "https://polza.ai/api/v1"
MAX_EMBEDDING_INPUTS = 64
MAX_EMBEDDING_TEXT_CHARS = 8_000
MAX_CHAT_TOKENS = 8_192


class ChatMessage(TypedDict):
    """A plain-text chat message accepted by the OpenAI-compatible endpoint."""

    role: Literal["system", "developer", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class ChatCompletion:
    """Small normalized result; raw provider payloads are intentionally discarded."""

    content: str
    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    finish_reason: str | None = None


@dataclass(frozen=True)
class EmbeddingResponse:
    """Embedding vectors in the same order as the submitted input strings."""

    model: str
    vectors: tuple[tuple[float, ...], ...]


class PolzaAPIError(RuntimeError):
    """Safe provider error that never exposes request/response bodies or credentials."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class PolzaClient:
    """Bounded async client for Polza chat completions, embeddings, and model listing."""

    def __init__(
        self,
        api_key: SecretStr,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 45.0,
        max_response_bytes: int = 2_000_000,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        parsed = urlsplit(base_url)
        if (
            parsed.scheme != "https"
            or parsed.hostname != "polza.ai"
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in {None, 443}
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Polza base_url must use the official https://polza.ai host")
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        if max_response_bytes < 1:
            raise ValueError("max_response_bytes must be positive")
        self._api_key = api_key.get_secret_value()
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._max_response_bytes = max_response_bytes
        self._transport = transport

    async def list_models(self) -> frozenset[str]:
        """Return model IDs available to this API key."""
        payload = await self._request_json("GET", "/models")
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, list):
            raise PolzaAPIError("Polza returned an unexpected model catalog")
        model_ids = {
            item["id"]
            for item in data
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }
        return frozenset(model_ids)

    async def chat_completion(
        self,
        model: str,
        messages: list[ChatMessage],
        max_tokens: int = 1_024,
    ) -> ChatCompletion:
        """Generate a bounded text response without logging prompts or completions."""
        if not model.strip():
            raise ValueError("model must not be empty")
        if not messages:
            raise ValueError("messages must not be empty")
        if not 1 <= max_tokens <= MAX_CHAT_TOKENS:
            raise ValueError(f"max_tokens must be between 1 and {MAX_CHAT_TOKENS}")
        if any(not message["content"].strip() for message in messages):
            raise ValueError("message content must not be empty")

        payload = await self._request_json(
            "POST",
            "/chat/completions",
            {"model": model, "messages": messages, "max_tokens": max_tokens},
        )
        try:
            choice = payload["choices"][0]
            content = _normalize_chat_content(choice["message"]["content"])
            response_model = payload.get("model", model)
            usage = payload.get("usage", {})
            if not content:
                raise TypeError("completion content must be non-empty text")
            if not isinstance(response_model, str):
                response_model = model
            return ChatCompletion(
                content=content.strip(),
                model=response_model,
                prompt_tokens=_optional_int(usage, "prompt_tokens"),
                completion_tokens=_optional_int(usage, "completion_tokens"),
                finish_reason=(
                    choice.get("finish_reason")
                    if isinstance(choice.get("finish_reason"), str)
                    else None
                ),
            )
        except (KeyError, IndexError, TypeError) as exc:
            raise PolzaAPIError("Polza returned an unexpected chat response") from exc

    async def embeddings(self, model: str, inputs: list[str]) -> EmbeddingResponse:
        """Create embeddings for bounded plain-text inputs."""
        if not model.strip():
            raise ValueError("model must not be empty")
        if not inputs or len(inputs) > MAX_EMBEDDING_INPUTS:
            raise ValueError(f"inputs must contain between 1 and {MAX_EMBEDDING_INPUTS} texts")
        if any(not item.strip() or len(item) > MAX_EMBEDDING_TEXT_CHARS for item in inputs):
            raise ValueError("each embedding input must be non-empty and at most 8000 characters")

        payload = await self._request_json(
            "POST",
            "/embeddings",
            {"model": model, "input": inputs},
        )
        try:
            data = payload["data"]
            if not isinstance(data, list) or len(data) != len(inputs):
                raise TypeError("embedding count does not match input count")
            ordered = sorted(data, key=lambda item: item["index"])
            vectors: list[tuple[float, ...]] = []
            for item in ordered:
                raw_vector = item["embedding"]
                if not isinstance(raw_vector, list) or not raw_vector:
                    raise TypeError("embedding must be a non-empty list")
                vector = tuple(float(value) for value in raw_vector)
                if not all(math.isfinite(value) for value in vector):
                    raise TypeError("embedding contains a non-finite value")
                vectors.append(vector)
            dimensions = {len(vector) for vector in vectors}
            if len(dimensions) != 1:
                raise TypeError("embedding dimensions do not match")
            response_model = payload.get("model", model)
            if not isinstance(response_model, str):
                response_model = model
            return EmbeddingResponse(model=response_model, vectors=tuple(vectors))
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise PolzaAPIError("Polza returned an unexpected embeddings response") from exc

    async def _request_json(
        self,
        method: str,
        path: str,
        payload: dict[str, object] | None = None,
    ) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
        }
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout,
                transport=self._transport,
            ) as client:
                async with client.stream(
                    method,
                    f"{self._base_url}{path}",
                    headers=headers,
                    json=payload,
                ) as response:
                    if response.is_error:
                        raise PolzaAPIError(
                            f"Polza request failed with HTTP {response.status_code}",
                            status_code=response.status_code,
                        )
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > self._max_response_bytes:
                            raise PolzaAPIError("Polza response exceeded the configured size limit")
        except PolzaAPIError:
            raise
        except httpx.HTTPError as exc:
            raise PolzaAPIError("Polza request failed due to a network error") from exc

        try:
            decoded = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise PolzaAPIError("Polza returned invalid JSON") from exc
        if not isinstance(decoded, dict):
            raise PolzaAPIError("Polza returned an unexpected response")
        return decoded


def _optional_int(value: object, key: str) -> int | None:
    if not isinstance(value, dict):
        return None
    item = value.get(key)
    return item if isinstance(item, int) else None


def _normalize_chat_content(value: object) -> str:
    """Normalize plain text and OpenAI-style text content blocks."""
    if isinstance(value, str):
        return value.strip()
    if not isinstance(value, list):
        return ""

    text_parts: list[str] = []
    for item in value:
        if isinstance(item, str):
            if item.strip():
                text_parts.append(item.strip())
            continue
        if not isinstance(item, dict):
            continue
        block_type = item.get("type")
        block_text = item.get("text")
        if block_type in {None, "text", "output_text"} and isinstance(block_text, str):
            if block_text.strip():
                text_parts.append(block_text.strip())
    return "\\n".join(text_parts).strip()
