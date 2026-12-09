"""Minimal async client for Groq chat completions."""

from collections.abc import Mapping, Sequence

import httpx
from pydantic import SecretStr


class GroqAPIError(RuntimeError):
    """Raised when Groq returns an invalid or unsuccessful response."""


class GroqResearchModel:
    """Small provider adapter; domain code should depend on an interface instead."""

    def __init__(
        self,
        api_key: SecretStr,
        model: str = "qwen/qwen3.8-27b",
        base_url: str = "https://api.groq.com/openai/v1",
        timeout: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key.get_secret_value()
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._transport = transport

    async def complete(
        self,
        messages: Sequence[Mapping[str, str]],
        max_output_tokens: int = 2000,
    ) -> str:
        """Return generated text without exposing provider response objects."""
        if max_output_tokens < 1:
            raise ValueError("max_output_tokens must be positive")

        payload = {
            "model": self._model,
            "messages": [dict(message) for message in messages],
            "max_tokens": max_output_tokens,
        }
        async with httpx.AsyncClient(
            timeout=self._timeout,
            transport=self._transport,
        ) as client:
            response = await client.post(
                f"{self._base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json=payload,
            )

        if response.is_error:
            raise GroqAPIError(f"Groq request failed with HTTP {response.status_code}")

        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise GroqAPIError("Groq returned an unexpected response shape") from exc

        if not isinstance(content, str) or not content.strip():
            raise GroqAPIError("Groq returned an empty completion")
        return content.strip()
