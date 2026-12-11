"""Publisher RSS/Atom adapter for direct, source-attributed news discovery."""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

import httpx

from openvence.providers.search.tavily import SearchResult
from openvence.providers.web.page_fetcher import _resolve_public, _validate_url

MAX_FEED_BYTES = 1_000_000
MAX_REDIRECTS = 3
CACHE_TTL_SECONDS = 300
USER_AGENT = "OpenvenceBot/0.1 (+https://github.com/keyboardrunner/openvence-bot)"
TOKEN_PATTERN = re.compile(r"[^\W_]{3,}", re.UNICODE)


@dataclass(frozen=True)
class FeedSource:
    """A configured feed and the publisher domains accepted from its entries."""

    publisher: str
    url: str
    allowed_domains: tuple[str, ...]


DEFAULT_FEEDS = (
    # Existing Russian-language independent publishers.
    FeedSource("Медиазона", "https://zona.media/rss", ("zona.media",)),
    FeedSource("Meduza", "https://meduza.io/rss/all", ("meduza.io",)),
    FeedSource(
        "Вёрстка",
        "https://rssamp.com/verstka-media.rss",
        ("verstka.media",),
    ),
    # UK
    FeedSource("BBC News", "https://feeds.bbci.co.uk/news/world/rss.xml", ("bbc.com", "bbc.co.uk")),
    FeedSource(
        "The Independent (US)", "https://www.independent.co.uk/us/rss", ("independent.co.uk",)
    ),
    FeedSource("The Guardian", "https://www.theguardian.com/world/rss", ("theguardian.com",)),
    # Germany
    FeedSource("Deutsche Welle", "https://rss.dw.com/xml/rss-en-all", ("dw.com",)),
    FeedSource("Frankfurter Allgemeine Zeitung", "https://www.faz.net/rss/aktuell/", ("faz.net",)),
    # France
    FeedSource("France 24", "https://www.france24.com/en/rss", ("france24.com",)),
    # Qatar / pan-Arab international reporting
    FeedSource("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml", ("aljazeera.com",)),
    # United States
    FeedSource("NPR", "https://feeds.npr.org/1001/rss.xml", ("npr.org",)),
    FeedSource(
        "ProPublica", "https://www.propublica.org/feeds/propublica/main", ("propublica.org",)
    ),
    # Canada
    FeedSource("CBC News", "https://www.cbc.ca/webfeed/rss/rss-topstories", ("cbc.ca",)),
    # Australia
    FeedSource(
        "ABC News Australia", "https://www.abc.net.au/news/feed/45910/rss.xml", ("abc.net.au",)
    ),
    # Spain
    FeedSource(
        "El País",
        "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/portada",
        ("elpais.com",),
    ),
    # Italy
    FeedSource("ANSA", "https://www.ansa.it/sito/notizie/topnews/topnews_rss.xml", ("ansa.it",)),
    # India
    FeedSource("The Hindu", "https://www.thehindu.com/feeder/default.rss", ("thehindu.com",)),
    # Ukraine
    FeedSource(
        "The Kyiv Independent",
        "https://kyivindependent.com/news-archive/rss/",
        ("kyivindependent.com",),
    ),
)


class PublisherRSSError(RuntimeError):
    """Raised when every configured publisher feed is unavailable or invalid."""


class _HTMLText(HTMLParser):
    """Strip markup from publisher-supplied feed descriptions."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def text(self) -> str:
        return " ".join(" ".join(self.parts).split())


class PublisherRSSSearch:
    """Search recent items from a small allowlist of publisher RSS/Atom feeds.

    Feeds are cached briefly because the application calls each provider once per
    claim-search query. Feed descriptions remain publisher-supplied snippets,
    not independently verified evidence.
    """

    def __init__(
        self,
        feeds: tuple[FeedSource, ...] = DEFAULT_FEEDS,
        timeout: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
        cache_ttl: float = CACHE_TTL_SECONDS,
    ) -> None:
        self._feeds = feeds
        self._timeout = timeout
        self._transport = transport
        self._cache_ttl = cache_ttl
        self._cached_results: list[SearchResult] = []
        self._cache_expires_at = 0.0
        self._cache_lock = asyncio.Lock()

    async def search(
        self,
        query: str,
        max_results: int = 5,
        search_depth: str = "basic",
    ) -> list[SearchResult]:
        """Return recent publisher items with lexical overlap to the query."""
        del search_depth
        normalized_query = query.strip()
        if not normalized_query:
            raise ValueError("query must not be empty")
        if not 1 <= max_results <= 10:
            raise ValueError("max_results must be between 1 and 10")

        items = await self._load_feeds()
        query_terms = set(TOKEN_PATTERN.findall(normalized_query.casefold()))
        if not query_terms:
            return []

        ranked: list[tuple[int, SearchResult]] = []
        for item in items:
            searchable = f"{item.title} {item.content}".casefold()
            overlap = len(query_terms.intersection(TOKEN_PATTERN.findall(searchable)))
            if overlap:
                ranked.append((overlap, item))
        ranked.sort(key=lambda pair: pair[0], reverse=True)
        return [item for _, item in ranked[:max_results]]

    async def _load_feeds(self) -> list[SearchResult]:
        async with self._cache_lock:
            now = time.monotonic()
            if now < self._cache_expires_at:
                return list(self._cached_results)

            results: list[SearchResult] = []
            failures = 0
            async with httpx.AsyncClient(
                timeout=self._timeout,
                transport=self._transport,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": (
                        "application/rss+xml,application/atom+xml,application/xml,"
                        "text/xml,text/plain"
                    ),
                },
                follow_redirects=False,
            ) as client:

                async def load_feed(feed: FeedSource) -> tuple[list[SearchResult], bool]:
                    try:
                        body = await _safe_get(client, feed.url)
                        return _parse_feed(body, feed), False
                    except (
                        httpx.HTTPError,
                        OSError,
                        TimeoutError,
                        ValueError,
                        RuntimeError,
                        ElementTree.ParseError,
                    ):
                        return [], True

                feed_results = await asyncio.gather(*(load_feed(feed) for feed in self._feeds))
                for items, failed in feed_results:
                    results.extend(items)
                    failures += int(failed)

            if failures == len(self._feeds) or not results and failures:
                raise PublisherRSSError("all configured publisher feeds failed")

            self._cached_results = results
            self._cache_expires_at = time.monotonic() + self._cache_ttl
            return list(results)


async def _safe_get(client: httpx.AsyncClient, url: str) -> bytes:
    """Fetch a bounded public feed, validating every redirect destination."""
    current = url
    initial_host = urlsplit(url).hostname
    for redirect_count in range(MAX_REDIRECTS + 1):
        host, _ = _validate_url(current)
        await asyncio.wait_for(_resolve_public(host), timeout=5.0)
        async with client.stream("GET", current, follow_redirects=False) as response:
            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("location")
                if not location or redirect_count >= MAX_REDIRECTS:
                    raise ValueError("publisher feed redirect limit reached")
                redirected_url = urljoin(current, location)
                redirected_host = urlsplit(redirected_url).hostname
                if not initial_host or redirected_host != initial_host:
                    raise ValueError("publisher feed redirect changed hosts")
                current = redirected_url
                continue
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
            allowed_types = {
                "application/rss+xml",
                "application/atom+xml",
                "application/xml",
                "text/xml",
                "text/plain",
            }
            if content_type and content_type not in allowed_types:
                raise ValueError("publisher feed returned an unsupported content type")
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > MAX_FEED_BYTES:
                    raise ValueError("publisher feed exceeded the size limit")
            return bytes(body)
    raise ValueError("publisher feed redirect limit reached")


def _parse_feed(body: bytes, feed: FeedSource) -> list[SearchResult]:
    upper = body.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise ValueError("publisher feed contains a forbidden XML declaration")
    root = ElementTree.fromstring(body)
    entries = [element for element in root.iter() if _local(element.tag) in {"item", "entry"}]
    results: list[SearchResult] = []
    for entry in entries[:100]:
        title = _child_text(entry, "title")
        url = _entry_link(entry)
        if not title or not _is_allowed_publisher_url(url, feed.allowed_domains):
            continue
        description = (
            _child_text(entry, "description")
            or _child_text(entry, "summary")
            or _child_text(entry, "encoded")
            or _child_text(entry, "content")
        )
        source = _child_text(entry, "source") or feed.publisher
        published = (
            _child_text(entry, "pubDate")
            or _child_text(entry, "published")
            or _child_text(entry, "updated")
            or _child_text(entry, "date")
        )
        results.append(
            SearchResult(
                title=" ".join(title.split())[:300],
                url=url,
                content=_plain_text(description)[:1000],
                published_date=published[:100] or None,
                provider="Publisher RSS",
                publisher=source[:120],
            )
        )
    return results


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].split(":")[-1].casefold()


def _child_text(element: ElementTree.Element, name: str) -> str:
    for child in element:
        if _local(child.tag) == name.casefold():
            return "".join(child.itertext()).strip()
    return ""


def _entry_link(element: ElementTree.Element) -> str:
    for child in element:
        if _local(child.tag) != "link":
            continue
        href = child.attrib.get("href")
        if href and child.attrib.get("rel", "alternate") in {"alternate", ""}:
            return href.strip()
        if child.text:
            return child.text.strip()
    return ""


def _plain_text(value: str) -> str:
    parser = _HTMLText()
    parser.feed(value)
    parser.close()
    return parser.text()


def _is_allowed_publisher_url(value: str, domains: tuple[str, ...]) -> bool:
    parsed = urlsplit(value)
    if parsed.scheme != "https" or not parsed.hostname:
        return False
    hostname = parsed.hostname.casefold()
    return any(hostname == domain or hostname.endswith(f".{domain}") for domain in domains)
