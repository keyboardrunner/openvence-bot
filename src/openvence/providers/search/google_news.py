"""Google News RSS adapter for keyless, multilingual news discovery."""

from __future__ import annotations

from html.parser import HTMLParser
from xml.etree import ElementTree

import httpx

from openvence.providers.search.tavily import SearchResult

RSS_URL = "https://news.google.com/rss/search"
MAX_FEED_BYTES = 1_000_000


class GoogleNewsError(RuntimeError):
    """Raised when Google News RSS cannot be fetched or parsed."""


class _TextExtractor(HTMLParser):
    """Convert RSS HTML snippets to plain text without executing markup."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def text(self) -> str:
        return " ".join(" ".join(self.parts).split())


class GoogleNewsSearch:
    """Discover news through Google's public RSS search endpoint."""

    def __init__(
        self,
        language: str = "en-US",
        country: str = "US",
        timeout: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._language = language.strip()
        self._country = country.strip().upper()
        self._timeout = timeout
        self._transport = transport

    async def search(
        self,
        query: str,
        max_results: int = 5,
        search_depth: str = "basic",
    ) -> list[SearchResult]:
        """Return normalized RSS results; search_depth is unused by this provider."""
        del search_depth
        normalized_query = query.strip()
        if not normalized_query:
            raise ValueError("query must not be empty")
        if not 1 <= max_results <= 10:
            raise ValueError("max_results must be between 1 and 10")
        if not self._language or not self._country:
            raise ValueError("Google News language and country must not be empty")

        params = {
            "q": normalized_query[:500],
            "hl": self._language,
            "gl": self._country,
            "ceid": f"{self._country}:{self._language.split('-')[0]}",
        }
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout,
                transport=self._transport,
                follow_redirects=False,
            ) as client:
                async with client.stream("GET", RSS_URL, params=params) as response:
                    response.raise_for_status()
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > MAX_FEED_BYTES:
                            raise GoogleNewsError(
                                "Google News RSS response exceeded the size limit"
                            )
        except httpx.HTTPError as exc:
            raise GoogleNewsError("Google News RSS request failed") from exc

        feed_content = bytes(body)
        if b"<!DOCTYPE" in feed_content.upper() or b"<!ENTITY" in feed_content.upper():
            raise GoogleNewsError("Google News RSS contained a forbidden XML declaration")

        try:
            root = ElementTree.fromstring(feed_content)
        except ElementTree.ParseError as exc:
            raise GoogleNewsError("Google News returned invalid RSS XML") from exc

        results: list[SearchResult] = []
        for item in root.findall(".//item"):
            title = _child_text(item, "title")
            url = _child_text(item, "link")
            if not title or not _is_google_news_url(url):
                continue
            source = _child_text(item, "source") or "Google News"
            description = _plain_text(_child_text(item, "description"))
            published = _child_text(item, "pubDate")
            results.append(
                SearchResult(
                    title=title,
                    url=url,
                    content=description[:1000],
                    published_date=published or None,
                    provider="Google News",
                    publisher=source,
                )
            )
            if len(results) >= max_results:
                break
        return results


def _child_text(element: ElementTree.Element, name: str) -> str:
    child = element.find(name)
    return (child.text or "").strip() if child is not None else ""


def _plain_text(value: str) -> str:
    parser = _TextExtractor()
    parser.feed(value)
    parser.close()
    return parser.text()


def _is_google_news_url(value: str) -> bool:
    from urllib.parse import urlsplit

    parsed = urlsplit(value)
    return (
        parsed.scheme == "https"
        and parsed.hostname is not None
        and parsed.hostname.lower() == "news.google.com"
    )
