"""FreeNewsApi.io adapter for title-only secondary news discovery."""

import asyncio
import re

import httpx
from pydantic import SecretStr

from openvence.providers.search.tavily import SearchResult

BASE_URL = "https://api.freenewsapi.io/v1"
MAX_DETAIL_LOOKUPS = 3
TOKEN_PATTERN = re.compile(r"[^\W_]+", re.UNICODE)
STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "from",
        "that",
        "this",
        "was",
        "were",
        "are",
        "has",
        "have",
        "had",
        "into",
        "about",
        "after",
        "before",
        "over",
        "under",
        "как",
        "что",
        "это",
        "для",
        "при",
        "или",
        "его",
        "её",
        "они",
        "она",
        "был",
        "была",
        "были",
        "есть",
        "так",
        "все",
        "всё",
        "под",
        "над",
        "про",
    }
)


class FreeNewsAPIError(RuntimeError):
    """Raised when FreeNewsApi returns an invalid or unsuccessful response."""


class FreeNewsApiSearch:
    """Discover news by title and resolve original publisher URLs."""

    def __init__(
        self,
        api_key: SecretStr,
        timeout: float = 20.0,
        request_interval: float = 0.55,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key.get_secret_value()
        self._timeout = timeout
        self._request_interval = request_interval
        self._transport = transport
        self._request_lock = asyncio.Lock()
        self._last_request_at: float | None = None

    async def search(
        self,
        query: str,
        max_results: int = 5,
        search_depth: str = "basic",
    ) -> list[SearchResult]:
        """Search up to three matching titles and resolve their publisher URLs."""
        del search_depth
        title_query = _title_query(query)
        if not title_query:
            return []
        if not 1 <= max_results <= 10:
            raise ValueError("max_results must be between 1 and 10")

        headers = {"x-api-key": self._api_key}
        async with httpx.AsyncClient(
            timeout=self._timeout,
            transport=self._transport,
            headers=headers,
        ) as client:
            await self._wait_for_request_slot()
            response = await client.get(
                f"{BASE_URL}/news",
                params={"in_title": title_query, "order_by": "recent"},
            )
            _raise_for_api_error(response, "news search")
            try:
                items = response.json()["data"]
                if not isinstance(items, list):
                    raise TypeError("data must be a list")
            except (KeyError, TypeError, ValueError) as exc:
                raise FreeNewsAPIError("FreeNewsApi returned an unexpected news response") from exc

            results: list[SearchResult] = []
            for item in items[: min(max_results, MAX_DETAIL_LOOKUPS)]:
                if not isinstance(item, dict):
                    continue
                article_uuid = item.get("uuid")
                if not isinstance(article_uuid, str) or not re.fullmatch(
                    r"[0-9a-fA-F-]{36}", article_uuid
                ):
                    continue
                await self._wait_for_request_slot()
                details_response = await client.get(
                    f"{BASE_URL}/details",
                    params={"uuid": article_uuid},
                )
                _raise_for_api_error(details_response, "article details")
                try:
                    article = details_response.json()["data"]
                    title = article["title"]
                    url = article["original_url"]
                    publisher = article.get("publisher")
                    published_date = article.get("published_at")
                    if not isinstance(title, str) or not isinstance(url, str):
                        continue
                    results.append(
                        SearchResult(
                            title=title,
                            url=url,
                            content="",
                            published_date=(
                                published_date if isinstance(published_date, str) else None
                            ),
                            provider="FreeNewsAPI",
                            publisher=publisher if isinstance(publisher, str) else None,
                        )
                    )
                except (KeyError, TypeError, ValueError) as exc:
                    raise FreeNewsAPIError(
                        "FreeNewsApi returned unexpected article details"
                    ) from exc
        return results

    async def _wait_for_request_slot(self) -> None:
        """Serialize requests from concurrent checks to respect the provider rate limit."""
        async with self._request_lock:
            loop = asyncio.get_running_loop()
            now = loop.time()
            if self._last_request_at is not None:
                delay = self._request_interval - (now - self._last_request_at)
                if delay > 0:
                    await asyncio.sleep(delay)
            self._last_request_at = loop.time()


def _title_query(query: str) -> str:
    """Select up to five meaningful, non-trivial words for title-only search."""
    tokens = TOKEN_PATTERN.findall(query.casefold())
    unique_tokens = dict.fromkeys(
        token for token in tokens if len(token) > 2 and token not in STOPWORDS
    )
    return " ".join(list(unique_tokens)[:5])


def _raise_for_api_error(response: httpx.Response, operation: str) -> None:
    if response.is_error:
        raise FreeNewsAPIError(f"FreeNewsApi {operation} failed with HTTP {response.status_code}")
