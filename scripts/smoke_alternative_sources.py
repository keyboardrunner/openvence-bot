"""Diagnostic probes for publisher feeds, sitemaps and public discovery indexes.

This workflow records source availability and metadata only. It does not crawl
article bodies from third-party mirrors or bypass publisher access controls.
Run: uv run python scripts/smoke_alternative_sources.py
"""

from __future__ import annotations

import asyncio
import json
import os
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urljoin
from xml.etree import ElementTree

import httpx

from openvence.providers.web.page_fetcher import _resolve_public, _validate_url

MAX_BYTES = 1_000_000
MAX_REDIRECTS = 3
USER_AGENT = "OpenvenceBot/0.1 (+https://github.com/keyboardrunner/openvence-bot)"

PUBLISHERS: dict[str, dict[str, Any]] = {
    "Verstka": {
        "domain": "verstka.media",
        "feeds": ["https://verstka.media/feed/"],
    },
    "DOXA": {
        "domain": "doxa.team",
        "feeds": [
            "https://doxa.team/feed/",
            "https://doxa.team/feed",
            "https://doxa.team/rss",
            "https://doxa.team/rss.xml",
            "https://doxa.team/feed.xml",
            "https://doxa.team/atom.xml",
        ],
    },
    "Mediazona": {
        "domain": "zona.media",
        "feeds": ["https://zona.media/rss"],
    },
    "Meduza": {
        "domain": "meduza.io",
        "feeds": ["https://meduza.io/rss/all"],
    },
    "BBC News": {
        "domain": "bbc.co.uk",
        "feeds": ["https://feeds.bbci.co.uk/news/world/rss.xml"],
    },
    "The Guardian": {
        "domain": "theguardian.com",
        "feeds": ["https://www.theguardian.com/world/rss"],
    },
    "Deutsche Welle": {
        "domain": "dw.com",
        "feeds": ["https://rss.dw.com/xml/rss-en-all"],
    },
    "France 24": {
        "domain": "france24.com",
        "feeds": ["https://www.france24.com/en/rss"],
    },
    "Al Jazeera": {
        "domain": "aljazeera.com",
        "feeds": ["https://www.aljazeera.com/xml/rss/all.xml"],
    },
    "NPR": {
        "domain": "npr.org",
        "feeds": ["https://feeds.npr.org/1001/rss.xml"],
    },
    "ProPublica": {
        "domain": "propublica.org",
        "feeds": ["https://www.propublica.org/feeds/propublica/main"],
    },
    "CBC News": {
        "domain": "cbc.ca",
        "feeds": ["https://www.cbc.ca/webfeed/rss/rss-topstories"],
    },
    "ABC News Australia": {
        "domain": "abc.net.au",
        "feeds": ["https://www.abc.net.au/news/feed/45910/rss.xml"],
    },
    "El País": {
        "domain": "elpais.com",
        "feeds": ["https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/portada"],
    },
    "ANSA": {
        "domain": "ansa.it",
        "feeds": ["https://www.ansa.it/sito/notizie/topnews/topnews_rss.xml"],
    },
    "The Hindu": {
        "domain": "thehindu.com",
        "feeds": ["https://www.thehindu.com/feeder/default.rss"],
    },
    "The Kyiv Independent": {
        "domain": "kyivindependent.com",
        "feeds": ["https://kyivindependent.com/news-archive/rss/"],
    },
}


class _HTMLText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def text(self) -> str:
        return " ".join(" ".join(self.parts).split())


async def _safe_get(client: httpx.AsyncClient, url: str) -> tuple[int, str, str, bytes]:
    """Fetch one public URL with bounded redirects, DNS checks and response size."""
    current = url
    for redirect_count in range(MAX_REDIRECTS + 1):
        host, _ = _validate_url(current)
        await asyncio.wait_for(_resolve_public(host), timeout=5.0)
        async with client.stream("GET", current, follow_redirects=False) as response:
            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("location")
                if not location or redirect_count >= MAX_REDIRECTS:
                    raise RuntimeError("redirect limit reached or Location missing")
                current = urljoin(current, location)
                continue
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > MAX_BYTES:
                    raise RuntimeError("response exceeded 1 MB limit")
            content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
            return response.status_code, str(response.url), content_type, bytes(body)
    raise RuntimeError("redirect limit reached")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].split(":")[-1].casefold()


def _child_text(element: ElementTree.Element, name: str) -> str:
    for child in element:
        if _local(child.tag) == name.casefold():
            return "".join(child.itertext()).strip()
    return ""


def _link(element: ElementTree.Element) -> str:
    for child in element:
        if _local(child.tag) == "link":
            href = child.attrib.get("href")
            if href:
                return href.strip()
            return (child.text or "").strip()
    return ""


def _plain_text(value: str) -> str:
    parser = _HTMLText()
    parser.feed(value)
    parser.close()
    return parser.text()


def _parse_feed(body: bytes) -> dict[str, Any]:
    upper = body.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise ValueError("DTD and entity declarations are not accepted")
    root = ElementTree.fromstring(body)
    entries = [element for element in root.iter() if _local(element.tag) in {"item", "entry"}]
    samples: list[dict[str, str]] = []
    description_lengths: list[int] = []
    for entry in entries[:50]:
        title = _child_text(entry, "title")
        link = _link(entry)
        description = _child_text(entry, "description") or _child_text(entry, "summary")
        if not description:
            description = _child_text(entry, "encoded") or _child_text(entry, "content")
        clean_description = _plain_text(description)
        if clean_description:
            description_lengths.append(len(clean_description))
        if len(samples) < 3:
            samples.append(
                {
                    "title": title[:250],
                    "link": link[:1000],
                    "published": (
                        _child_text(entry, "pubDate")
                        or _child_text(entry, "published")
                        or _child_text(entry, "updated")
                    )[:100],
                    "description_chars": str(len(clean_description)),
                    "description_preview": clean_description[:180],
                    "source": _child_text(entry, "source")[:120],
                }
            )
    return {
        "format": _local(root.tag),
        "items_found": len(entries),
        "items_inspected": min(len(entries), 50),
        "description_chars_avg": (
            round(sum(description_lengths) / len(description_lengths), 1)
            if description_lengths
            else 0
        ),
        "samples": samples,
    }


async def _probe_url(client: httpx.AsyncClient, url: str, kind: str) -> dict[str, Any]:
    result: dict[str, Any] = {"kind": kind, "url": url}
    try:
        status, final_url, content_type, body = await _safe_get(client, url)
        result.update(
            {
                "http_status": status,
                "final_url": final_url,
                "content_type": content_type,
                "bytes": len(body),
            }
        )
        if status != 200:
            result["status"] = "unavailable"
            return result
        if kind in {"official_feed", "feed_candidate", "google_news_rss", "rssamp_feed"}:
            try:
                result.update(_parse_feed(body))
                result["status"] = "ok" if result["items_found"] else "empty"
            except (ElementTree.ParseError, ValueError) as exc:
                result["status"] = "not_a_valid_feed"
                result["parse_error"] = str(exc)[:200]
        elif kind == "robots":
            lines = body.decode("utf-8", errors="replace").splitlines()
            result["sitemaps"] = [
                line.split(":", 1)[1].strip()
                for line in lines
                if line.strip().lower().startswith("sitemap:")
            ][:10]
            result["status"] = "ok"
        elif kind == "sitemap":
            try:
                root = ElementTree.fromstring(body)
                urls = [
                    "".join(element.itertext()).strip()
                    for element in root.iter()
                    if _local(element.tag) == "loc"
                ]
                if urls:
                    result["url_count"] = len(urls)
                    result["url_samples"] = urls[:5]
                    result["status"] = "ok"
                else:
                    try:
                        feed = _parse_feed(body)
                    except (ElementTree.ParseError, ValueError):
                        result["url_count"] = 0
                        result["status"] = "empty"
                    else:
                        result.update(feed)
                        result["status"] = "ok" if feed["items_found"] else "empty"
            except ElementTree.ParseError as exc:
                result["status"] = "not_valid_xml"
                result["parse_error"] = str(exc)[:200]
        elif kind == "rssamp_index":
            try:
                payload = json.loads(body)
                result["json_type"] = type(payload).__name__
                if isinstance(payload, dict):
                    result["top_level_keys"] = list(payload)[:30]
                    result["result_count"] = len(payload.get("results", payload.get("items", [])))
                elif isinstance(payload, list):
                    result["result_count"] = len(payload)
                result["preview"] = str(payload)[:500]
                result["status"] = "ok"
            except (json.JSONDecodeError, UnicodeDecodeError):
                result["status"] = "not_json"
        else:
            result["status"] = "ok"
    except (httpx.HTTPError, OSError, TimeoutError, ValueError, RuntimeError) as exc:
        result["status"] = "error"
        result["error"] = f"{type(exc).__name__}: {exc}"[:300]
    return result


async def main() -> None:
    timeout = httpx.Timeout(10.0, connect=5.0)
    async with httpx.AsyncClient(
        timeout=timeout,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": (
                "application/rss+xml,application/atom+xml,application/xml,"
                "text/xml,text/plain,application/json,*/*"
            ),
        },
    ) as client:
        results: list[dict[str, Any]] = []
        for publisher, config in PUBLISHERS.items():
            domain = str(config["domain"])

            async def add_probe(
                url: str, kind: str, publisher_name: str = publisher
            ) -> dict[str, Any]:
                item = await _probe_url(client, url, kind)
                item["publisher"] = publisher_name
                results.append(item)
                return item

            for feed_url in config["feeds"]:
                kind = "official_feed" if len(config["feeds"]) == 1 else "feed_candidate"
                await add_probe(feed_url, kind)

            # The expanded international pool needs only a direct feed-health check.
            # Keep the deeper fallback/index diagnostics for the four original Russian outlets.
            if publisher in {"Verstka", "DOXA", "Mediazona", "Meduza"}:
                robots_url = f"https://{domain}/robots.txt"
                robots_result = await add_probe(robots_url, "robots")
                sitemap_urls = list(robots_result.get("sitemaps", []))
                if not sitemap_urls:
                    sitemap_urls = [
                        f"https://{domain}/sitemap.xml",
                        f"https://{domain}/sitemap_index.xml",
                    ]
                for sitemap_url in sitemap_urls[:2]:
                    await add_probe(sitemap_url, "sitemap")

                google_url = "https://news.google.com/rss/search?" + urlencode(
                    {"q": f"site:{domain}", "hl": "ru", "gl": "RU", "ceid": "RU:ru"}
                )
                await add_probe(google_url, "google_news_rss")

            if publisher == "Verstka":
                rssamp_url = "https://rssamp.com/api/search?" + urlencode({"q": domain})
                await add_probe(rssamp_url, "rssamp_index")
                await add_probe("https://rssamp.com/verstka-media", "rssamp_archive")
                for suffix in ("rss", "atom", "json", "md"):
                    await add_probe(f"https://rssamp.com/verstka-media.{suffix}", "rssamp_feed")

    report = {
        "test": "Openvence alternative publisher source probes",
        "note": (
            "Availability/metadata diagnostics only. RSS and index descriptions are "
            "summarized; this report does not establish truth or independent corroboration."
        ),
        "publishers": list(PUBLISHERS),
        "results": results,
    }
    Path("alternative-source-smoke.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    lines = ["## Alternative publisher source probes", ""]
    for publisher, config in PUBLISHERS.items():
        domain = str(config["domain"])
        publisher_results = [item for item in results if item.get("publisher") == publisher]
        lines.append(f"### {publisher}")
        for item in publisher_results:
            detail = item.get(
                "items_found",
                item.get("url_count", item.get("result_count", item.get("http_status", ""))),
            )
            lines.append(
                f"- {item['kind']}: **{item['status']}**"
                + (f" — {detail}" if detail != "" else "")
                + (f" ({item['error']})" if item.get("error") else "")
            )
        lines.append("")
    Path(os.environ.get("GITHUB_STEP_SUMMARY", "/tmp/alternative-source-summary.md")).write_text(
        "\n".join(lines), encoding="utf-8"
    )


if __name__ == "__main__":
    asyncio.run(main())
