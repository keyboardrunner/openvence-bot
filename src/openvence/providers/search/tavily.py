"""Minimal async client for Tavily Search API."""

import httpx
from pydantic import BaseModel, SecretStr


class TavilyAPIError(RuntimeError):
    """Raised when Tavily returns an invalid or unsuccessful response."""


class SearchResult(BaseModel):
    """Normalized search result used by the research pipeline."""

    title: str
    url: str
    content: str
    score: float | None = None
    published_date: str | None = None
    provider: str = "Tavily"
    publisher: str | None = None


class TavilyWebSearch:
    """Search adapter that returns normalized results, not raw provider payloads."""

    def __init__(
        self,
        api_key: SecretStr,
        timeout: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key.get_secret_value()
        self._timeout = timeout
        self._transport = transport

    async def search(
        self,
        query: str,
        max_results: int = 5,
        search_depth: str = "basic",
    ) -> list[SearchResult]:
        """Search the public web with explicit result and depth limits."""
        normalized_query = query.strip()
        if not normalized_query:
            raise ValueError("query must not be empty")
        if not 1 <= max_results <= 10:
            raise ValueError("max_results must be between 1 and 10")
        if search_depth not in {"basic", "advanced"}:
            raise ValueError("search_depth must be 'basic' or 'advanced'")

        payload = {
            "api_key": self._api_key,
            "query": normalized_query,
            "search_depth": search_depth,
            "max_results": max_results,
            "include_answer": False,
            "include_raw_content": False,
        }
        async with httpx.AsyncClient(
            timeout=self._timeout,
            transport=self._transport,
        ) as client:
            response = await client.post(
                "https://api.tavily.com/search",
                json=payload,
            )

        if response.is_error:
            raise TavilyAPIError(f"Tavily request failed with HTTP {response.status_code}")

        try:
            raw_results = response.json()["results"]
            if not isinstance(raw_results, list):
                raise TypeError("results must be a list")
            return [SearchResult.model_validate(item) for item in raw_results]
        except (KeyError, TypeError, ValueError) as exc:
            raise TavilyAPIError("Tavily returned an unexpected response shape") from exc
