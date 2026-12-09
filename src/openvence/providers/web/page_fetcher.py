"""Bounded public-page retrieval with conservative URL and DNS checks.

DNS validation is performed immediately before each request, but httpx resolves
the hostname again when connecting. This leaves a DNS-rebinding race; do not
describe this implementation as fully SSRF-proof until connections are pinned
to the validated addresses.
"""

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from html.parser import HTMLParser
from collections.abc import Awaitable, Callable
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
class PageDocument:
    requested_url: str
    final_url: str
    status_code: int
    content_type: str
    title: str
    text: str


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title_parts: list[str] = []
        self.in_title = False
        self.skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "title":
            self.in_title = True
        if tag.lower() in {"script", "style", "noscript", "svg"}:
            self.skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self.in_title = False
        if tag.lower() in {"script", "style", "noscript", "svg"} and self.skip_depth:
            self.skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
        if not self.skip_depth:
            self.parts.append(data)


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
        addresses = list({record[4][0] for record in records})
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
                except (OSError, asyncio.TimeoutError) as exc:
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
                        else:
                            parser = _TextExtractor()
                            parser.feed(decoded)
                            title = " ".join(" ".join(parser.title_parts).split())[:300]
                            text = " ".join(" ".join(parser.parts).split())
                        return PageDocument(
                            requested_url=requested_url,
                            final_url=str(response.url),
                            status_code=response.status_code,
                            content_type=media_type,
                            title=title,
                            text=text[:20_000],
                        )
                except (httpx.HTTPError, OSError, asyncio.TimeoutError) as exc:
                    raise PageFetchError("Page request failed") from exc
        raise PageFetchError("Redirect limit reached")
