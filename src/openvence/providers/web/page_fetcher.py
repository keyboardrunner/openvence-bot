"""Bounded public-page retrieval with structured article metadata extraction.

DNS validation is performed immediately before each request, but httpx resolves
the hostname again when connecting. This leaves a DNS-rebinding race; do not
describe this implementation as fully SSRF-proof until connections are pinned
to the validated addresses.
"""

import asyncio
import ipaddress
import json
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import TypedDict
from urllib.parse import urljoin, urlsplit

import httpx

MAX_PAGE_BYTES = 1_000_000
MAX_REDIRECTS = 3
ALLOWED_CONTENT_TYPES = {"text/html", "application/xhtml+xml", "text/plain"}
USER_AGENT = "OpenvenceBot/0.1 (+https://github.com/keyboardrunner/openvence-bot)"


class UnsafeURL(ValueError):
    """Raised when a URL is not safe to retrieve."""


class PageFetchError(RuntimeError):
    """Raised when a page cannot be retrieved or safely processed."""


@dataclass(frozen=True)
class ArticleCitation:
    """An explicit outbound reference found in article markup."""

    url: str
    label: str = ""


class ArticleMetadata(TypedDict):
    authors: tuple[str, ...]
    published_at: str | None
    canonical_url: str | None
    publisher: str | None
    language: str | None
    description: str | None
    citations: tuple[ArticleCitation, ...]


class StructuredArticleMetadata(TypedDict, total=False):
    authors: list[str]
    published_at: str
    publisher: str
    description: str


@dataclass(frozen=True)
class PageDocument:
    """Fetched page text plus metadata extracted from publisher markup."""

    requested_url: str
    final_url: str
    status_code: int
    content_type: str
    title: str
    text: str
    authors: tuple[str, ...] = ()
    published_at: str | None = None
    canonical_url: str | None = None
    publisher: str | None = None
    language: str | None = None
    description: str | None = None
    citations: tuple[ArticleCitation, ...] = ()


class _TextExtractor(HTMLParser):
    """Extract visible text and conservative metadata without executing markup."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.primary_parts: list[str] = []
        self.article_parts: list[str] = []
        self.main_parts: list[str] = []
        self.title_parts: list[str] = []
        self.in_title = False
        self.skip_depth = 0
        self._element_stack: list[tuple[str, bool]] = []
        self.meta: dict[str, str] = {}
        self.canonical_href: str | None = None
        self.language: str | None = None
        self.json_ld_blocks: list[str] = []
        self._in_json_ld = False
        self._json_ld_parts: list[str] = []
        self._anchor_href: str | None = None
        self._anchor_text: list[str] = []
        self.citation_candidates: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attributes = {key.lower(): value for key, value in attrs if value is not None}
        if tag == "html":
            self.language = attributes.get("lang")
        role = attributes.get("role", "").casefold()
        chrome_tokens = {
            "navigation",
            "breadcrumb",
            "breadcrumbs",
            "menu",
            "menubar",
            "toolbar",
            "pagination",
            "advert",
            "advertisement",
            "cookie",
            "cookie-banner",
            "social-share",
            "share-buttons",
            "related-content",
            "recommended",
            "newsletter",
            "subscription-prompt",
            "site-header",
            "site-footer",
            "disclaimer",
            "legal-notice",
            "warning",
            "notice-banner",
            "info-banner",
            "footer",
            "footer-nav",
            "footer-menu",
            "social-links",
            "caption",
            "image-caption",
            "photo-caption",
            "image-credit",
            "photo-credit",
            "byline",
            "timestamp",
            "liveblog-time",
            "liveblog-meta",
            "article-meta",
        }
        class_tokens = set(
            (attributes.get("class", "") + " " + attributes.get("id", ""))
            .casefold()
            .replace("_", "-")
            .split()
        )
        blocked = (
            tag in {"nav", "footer", "aside", "form", "figcaption"}
            or (
                tag == "header"
                and not any(
                    parent_tag in {"article", "main"} for parent_tag, _ in self._element_stack
                )
            )
            or role in {"navigation", "banner", "contentinfo", "complementary", "search"}
            or bool(class_tokens & chrome_tokens)
        )
        void_tags = {
            "area",
            "base",
            "br",
            "col",
            "embed",
            "hr",
            "img",
            "input",
            "link",
            "meta",
            "param",
            "source",
            "track",
            "wbr",
        }
        if (
            tag == "a"
            and not blocked
            and not any(parent_blocked for _, parent_blocked in self._element_stack)
        ):
            if any(parent_tag in {"article", "main"} for parent_tag, _ in self._element_stack):
                self._anchor_href = attributes.get("href")
                self._anchor_text = []
        if tag not in void_tags:
            self._element_stack.append((tag, blocked))
        if tag == "meta":
            key = (
                attributes.get("property")
                or attributes.get("name")
                or attributes.get("itemprop")
                or ""
            ).casefold()
            value = attributes.get("content", "").strip()
            if key and value and len(value) <= 2000:
                self.meta.setdefault(key, value)
        if tag == "link" and "canonical" in attributes.get("rel", "").casefold().split():
            self.canonical_href = attributes.get("href")
        if tag == "title":
            self.in_title = True
        if tag == "script":
            script_type = attributes.get("type", "").split(";", 1)[0].strip().lower()
            self._in_json_ld = script_type == "application/ld+json"
            if self._in_json_ld:
                self._json_ld_parts = []
        if tag in {"script", "style", "noscript", "svg"}:
            self.skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self.in_title = False
        if tag == "a" and self._anchor_href:
            label = " ".join(" ".join(self._anchor_text).split())[:300]
            self.citation_candidates.append((self._anchor_href, label))
            self._anchor_href = None
            self._anchor_text = []
        if tag == "script" and self._in_json_ld:
            block = "".join(self._json_ld_parts).strip()
            if block and len(block) <= 100_000 and len(self.json_ld_blocks) < 10:
                self.json_ld_blocks.append(block)
            self._in_json_ld = False
            self._json_ld_parts = []
        if tag in {"script", "style", "noscript", "svg"} and self.skip_depth:
            self.skip_depth -= 1
        for index in range(len(self._element_stack) - 1, -1, -1):
            if self._element_stack[index][0] == tag:
                del self._element_stack[index:]
                break

    def handle_data(self, data: str) -> None:
        if self._in_json_ld:
            self._json_ld_parts.append(data)
        if self.in_title:
            self.title_parts.append(data)
        if self._anchor_href and not self.skip_depth:
            self._anchor_text.append(data)
        if not self.skip_depth and not any(blocked for _, blocked in self._element_stack):
            self.parts.append(data)
            if any(tag == "article" and not blocked for tag, blocked in self._element_stack):
                self.article_parts.append(data)
            if any(tag == "main" and not blocked for tag, blocked in self._element_stack):
                self.main_parts.append(data)
            if self.article_parts or self.main_parts:
                self.primary_parts.append(data)

    def article_metadata(self, base_url: str) -> ArticleMetadata:
        """Resolve metadata from JSON-LD and common Open Graph/article tags."""
        structured = _json_ld_metadata(self.json_ld_blocks)
        authors = structured.get("authors") or _meta_authors(self.meta)
        published_at = _string_value(structured.get("published_at")) or _first_meta(
            self.meta, "article:published_time", "datepublished", "date"
        )
        publisher = _string_value(structured.get("publisher")) or _first_meta(
            self.meta, "og:site_name", "application-name"
        )
        description = _string_value(structured.get("description")) or _first_meta(
            self.meta, "og:description", "description", "twitter:description"
        )
        canonical_candidate = self.canonical_href or _first_meta(self.meta, "og:url") or base_url
        canonical_url = _safe_absolute_http_url(urljoin(base_url, canonical_candidate))
        language = self.language or _first_meta(self.meta, "og:locale")
        citations = _extract_article_citations(
            self.citation_candidates, self.json_ld_blocks, base_url
        )
        return {
            "authors": tuple(authors[:5]),
            "published_at": published_at[:100] if published_at else None,
            "canonical_url": canonical_url,
            "publisher": publisher[:200] if publisher else None,
            "language": language[:35] if language else None,
            "description": description[:500] if description else None,
            "citations": citations,
        }


def _extract_article_citations(
    candidates: list[tuple[str, str]],
    json_ld_blocks: list[str],
    base_url: str,
) -> tuple[ArticleCitation, ...]:
    """Collect bounded explicit article links; never fetch them automatically."""
    extracted: list[ArticleCitation] = []
    seen: set[str] = set()
    for raw_url, label in candidates[:200]:
        absolute = _safe_absolute_http_url(urljoin(base_url, raw_url))
        if absolute is None:
            continue
        normalized = absolute.split("#", 1)[0]
        if normalized in seen:
            continue
        seen.add(normalized)
        extracted.append(ArticleCitation(url=normalized, label=label))
        if len(extracted) >= 100:
            return tuple(extracted)

    for raw_url, label in _json_ld_citation_values(json_ld_blocks):
        absolute = _safe_absolute_http_url(urljoin(base_url, raw_url))
        if absolute is None:
            continue
        normalized = absolute.split("#", 1)[0]
        if normalized in seen:
            continue
        seen.add(normalized)
        extracted.append(ArticleCitation(url=normalized, label=label))
        if len(extracted) >= 100:
            break
    return tuple(extracted)


def _json_ld_citation_values(blocks: list[str]) -> list[tuple[str, str]]:
    """Read citation URLs from Article-like JSON-LD objects only."""
    values: list[tuple[str, str]] = []
    for block in blocks:
        try:
            payload = json.loads(block)
        except (json.JSONDecodeError, RecursionError):
            continue
        for candidate in _json_ld_candidates(payload):
            raw_types = candidate.get("@type", [])
            types = [raw_types] if isinstance(raw_types, str) else raw_types
            if not isinstance(types, list) or not any(
                isinstance(item, str)
                and item.rsplit("/", 1)[-1].casefold()
                in {"article", "newsarticle", "reportagearticle", "blogposting"}
                for item in types
            ):
                continue
            citation = candidate.get("citation")
            entries = citation if isinstance(citation, list) else [citation]
            for entry in entries:
                if isinstance(entry, str):
                    values.append((entry, "JSON-LD citation"))
                elif isinstance(entry, dict):
                    url = _string_value(entry.get("url") or entry.get("@id"))
                    name = _string_value(entry.get("name")) or "JSON-LD citation"
                    if url:
                        values.append((url, name))
                if len(values) >= 100:
                    return values
    return values


def _string_value(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _first_meta(meta: dict[str, str], *keys: str) -> str | None:
    return next((meta[key] for key in keys if meta.get(key)), None)


def _meta_authors(meta: dict[str, str]) -> list[str]:
    value = _first_meta(meta, "author", "article:author", "parsely-author")
    if not value:
        return []
    return [part.strip() for part in value.split(",") if part.strip()][:5]


def _json_ld_metadata(blocks: list[str]) -> StructuredArticleMetadata:
    """Read Article-like JSON-LD only; malformed or unrelated data is ignored."""
    for block in blocks:
        try:
            payload = json.loads(block)
        except (json.JSONDecodeError, RecursionError):
            continue
        candidates = _json_ld_candidates(payload)
        for candidate in candidates:
            raw_types = candidate.get("@type", [])
            if isinstance(raw_types, str):
                types = [raw_types]
            elif isinstance(raw_types, list):
                types = raw_types
            else:
                continue
            if not any(
                isinstance(item, str)
                and item.rsplit("/", 1)[-1].casefold()
                in {"article", "newsarticle", "reportagearticle", "blogposting"}
                for item in types
            ):
                continue
            authors = _json_ld_names(candidate.get("author"))
            publisher = _json_ld_name(candidate.get("publisher"))
            metadata: StructuredArticleMetadata = {}
            if authors:
                metadata["authors"] = authors
            published_at = _string_value(candidate.get("datePublished"))
            description = _string_value(candidate.get("description"))
            if published_at:
                metadata["published_at"] = published_at
            if publisher:
                metadata["publisher"] = publisher
            if description:
                metadata["description"] = description
            return metadata
    return {}


def _json_ld_article_body(blocks: list[str]) -> str | None:
    """Return bounded articleBody text from a recognized Article JSON-LD object."""
    for block in blocks:
        try:
            payload = json.loads(block)
        except (json.JSONDecodeError, RecursionError):
            continue
        for candidate in _json_ld_candidates(payload):
            raw_types = candidate.get("@type", [])
            types = [raw_types] if isinstance(raw_types, str) else raw_types
            if not isinstance(types, list) or not any(
                isinstance(item, str)
                and item.rsplit("/", 1)[-1].casefold()
                in {"article", "newsarticle", "reportagearticle", "blogposting"}
                for item in types
            ):
                continue
            body = _string_value(candidate.get("articleBody"))
            if body:
                normalized = " ".join(body.split())
                if len(normalized) >= 200:
                    return normalized[:20_000]
    return None


def _json_ld_candidates(payload: object) -> list[dict[str, object]]:
    """Walk JSON-LD graphs iteratively with a hard node cap."""
    pending = [payload]
    candidates: list[dict[str, object]] = []
    visited = 0
    while pending and visited < 1000:
        current = pending.pop()
        visited += 1
        if isinstance(current, list):
            remaining = 1000 - visited - len(pending)
            if remaining > 0:
                pending.extend(reversed(current[:remaining]))
            continue
        if not isinstance(current, dict):
            continue
        graph = current.get("@graph")
        if isinstance(graph, list):
            remaining = 1000 - visited - len(pending)
            if remaining > 0:
                pending.extend(reversed(graph[:remaining]))
        candidates.append(current)
    return candidates


def _json_ld_names(value: object) -> list[str]:
    values = value if isinstance(value, list) else [value]
    names = [_json_ld_name(item) for item in values]
    return [name for name in names if name][:5]


def _json_ld_name(value: object) -> str | None:
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, dict):
        return _string_value(value.get("name"))
    return None


def _safe_absolute_http_url(value: str) -> str | None:
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme in {"http", "https"}
            and parsed.hostname
            and parsed.username is None
            and parsed.password is None
        ):
            return value[:2000]
    except ValueError:
        pass
    return None


def _validate_url(url: str) -> tuple[str, str]:
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise UnsafeURL("Malformed URL") from exc
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise UnsafeURL("Only absolute HTTP(S) URLs are allowed")
    if parsed.username is not None or parsed.password is not None:
        raise UnsafeURL("URL credentials are not allowed")
    if port is not None and not 1 <= port <= 65535:
        raise UnsafeURL("Invalid port")
    host = parsed.hostname.rstrip(".").lower()
    if not host or host == "localhost" or host.endswith(".localhost"):
        raise UnsafeURL("Local destinations are not allowed")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        if not ip.is_global:
            raise UnsafeURL("Non-public IP destinations are not allowed")
    return host, parsed.scheme


async def _resolve_public(host: str) -> list[str]:
    try:
        literal = ipaddress.ip_address(host)
        addresses = [str(literal)]
    except ValueError:
        loop = asyncio.get_running_loop()
        records = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        addresses = list({str(record[4][0]) for record in records})
    if not addresses:
        raise UnsafeURL("Hostname did not resolve")
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError as exc:
            raise UnsafeURL("Invalid DNS response") from exc
        if not ip.is_global:
            raise UnsafeURL("Hostname resolves to a non-public address")
    return addresses


class SafePageFetcher:
    """Fetch small public HTML/plain-text pages without executing active content."""

    def __init__(
        self,
        timeout: float = 10.0,
        max_bytes: int = MAX_PAGE_BYTES,
        resolver: Callable[[str], Awaitable[list[str]]] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._timeout = httpx.Timeout(timeout, connect=min(timeout, 5.0))
        self._max_bytes = max_bytes
        self._resolver = resolver or _resolve_public
        self._transport = transport

    async def fetch(self, url: str) -> PageDocument:
        requested_url = url
        current_url = url
        async with httpx.AsyncClient(
            timeout=self._timeout,
            follow_redirects=False,
            transport=self._transport,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,text/plain",
            },
        ) as client:
            for redirect_count in range(MAX_REDIRECTS + 1):
                host, _ = _validate_url(current_url)
                try:
                    await asyncio.wait_for(self._resolver(host), timeout=5.0)
                except (OSError, TimeoutError) as exc:
                    raise PageFetchError("DNS resolution failed or timed out") from exc
                try:
                    async with client.stream("GET", current_url) as response:
                        if response.status_code in {301, 302, 303, 307, 308}:
                            location = response.headers.get("location")
                            if not location or redirect_count >= MAX_REDIRECTS:
                                raise PageFetchError("Redirect limit reached or Location missing")
                            current_url = urljoin(current_url, location)
                            continue
                        if response.status_code != 200:
                            raise PageFetchError(f"Unexpected HTTP status: {response.status_code}")
                        media_type = (
                            response.headers.get("content-type", "")
                            .split(";", 1)[0]
                            .strip()
                            .lower()
                        )
                        if media_type not in ALLOWED_CONTENT_TYPES:
                            raise PageFetchError("Unsupported content type")
                        body = bytearray()
                        async for chunk in response.aiter_bytes():
                            body.extend(chunk)
                            if len(body) > self._max_bytes:
                                raise PageFetchError("Page exceeds the response size limit")
                        encoding = response.encoding or "utf-8"
                        try:
                            decoded = bytes(body).decode(encoding, errors="replace")
                        except LookupError:
                            decoded = bytes(body).decode("utf-8", errors="replace")
                        if media_type == "text/plain":
                            title = ""
                            text = decoded
                            metadata: ArticleMetadata = {
                                "authors": (),
                                "published_at": None,
                                "canonical_url": None,
                                "publisher": None,
                                "language": None,
                                "description": None,
                                "citations": (),
                            }
                        else:
                            parser = _TextExtractor()
                            parser.feed(decoded)
                            title = " ".join(" ".join(parser.title_parts).split())[:300]
                            article_text = " ".join(" ".join(parser.article_parts).split())
                            main_text = " ".join(" ".join(parser.main_parts).split())
                            fallback_text = " ".join(" ".join(parser.parts).split())
                            # Prefer publisher-provided structured article text when
                            # available, then semantic DOM regions, then visible-page fallback.
                            structured_body = _json_ld_article_body(parser.json_ld_blocks)
                            if structured_body:
                                text = structured_body
                            elif len(article_text) >= 200:
                                text = article_text
                            elif len(main_text) >= 200:
                                text = main_text
                            else:
                                text = fallback_text
                            metadata = parser.article_metadata(str(response.url))
                        return PageDocument(
                            requested_url=requested_url,
                            final_url=str(response.url),
                            status_code=response.status_code,
                            content_type=media_type,
                            title=title,
                            text=text[:20_000],
                            **metadata,
                        )
                except (TimeoutError, httpx.HTTPError, OSError) as exc:
                    raise PageFetchError("Page request failed") from exc
        raise PageFetchError("Redirect limit reached")
