"""Security and behavior tests for safe public-page retrieval."""

import httpx
import pytest

from openvence.providers.web.page_fetcher import (
    PageFetchError,
    SafePageFetcher,
    UnsafeURL,
    _validate_url,
)


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "javascript:alert(1)",
        "http://localhost/admin",
        "http://127.0.0.1/",
        "http://10.0.0.1/",
        "http://169.254.169.254/latest/",
        "http://[::1]/",
        "http://user:pass@example.org/",
        "http://example.org:99999/",
    ],
)
def test_rejects_unsafe_urls(url: str) -> None:
    with pytest.raises(UnsafeURL):
        _validate_url(url)


def test_accepts_public_https_url() -> None:
    assert _validate_url("https://example.org/article")[0] == "example.org"


@pytest.mark.asyncio
async def test_extracts_text_and_title_and_ignores_scripts() -> None:
    async def resolver(host: str) -> list[str]:
        assert host == "example.org"
        return ["93.184.216.34"]

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            text=(\n                "<html><title>Example headline</title><script>ignore me</script>"\n                "<p>Useful evidence</p></html>"\n            ),
        )

    fetcher = SafePageFetcher(resolver=resolver, transport=httpx.MockTransport(handler))
    page = await fetcher.fetch("https://example.org/story")

    assert page.title == "Example headline"
    assert "Useful evidence" in page.text
    assert "ignore me" not in page.text
    assert page.status_code == 200


@pytest.mark.asyncio
async def test_revalidates_redirect_destination() -> None:
    checked: list[str] = []

    async def resolver(host: str) -> list[str]:
        checked.append(host)
        if host == "private.example":
            raise UnsafeURL("blocked")
        return ["93.184.216.34"]

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://private.example/internal"})

    fetcher = SafePageFetcher(resolver=resolver, transport=httpx.MockTransport(handler))
    with pytest.raises(UnsafeURL):
        await fetcher.fetch("https://example.org/start")
    assert checked == ["example.org", "private.example"]


@pytest.mark.asyncio
async def test_enforces_response_byte_limit() -> None:
    async def resolver(_: str) -> list[str]:
        return ["93.184.216.34"]

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/plain"}, content=b"x" * 20)

    fetcher = SafePageFetcher(
        max_bytes=10, resolver=resolver, transport=httpx.MockTransport(handler)
    )
    with pytest.raises(PageFetchError, match="size limit"):
        await fetcher.fetch("https://example.org/large")


@pytest.mark.asyncio
async def test_rejects_non_html_content_type() -> None:
    async def resolver(_: str) -> list[str]:
        return ["93.184.216.34"]

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF")

    fetcher = SafePageFetcher(resolver=resolver, transport=httpx.MockTransport(handler))
    with pytest.raises(PageFetchError, match="content type"):
        await fetcher.fetch("https://example.org/file.pdf")
