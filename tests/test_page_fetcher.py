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
            text=(
                "<html><title>Example headline</title>"
                "<script>ignore me</script><p>Useful evidence</p></html>"
            ),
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


@pytest.mark.asyncio
async def test_extracts_article_metadata_from_json_ld_and_open_graph() -> None:
    async def resolver(_: str) -> list[str]:
        return ["93.184.216.34"]

    html = """<html lang="ru">
      <head>
        <title>Статья о бюджете</title>
        <meta property="og:site_name" content="Example News">
        <meta property="og:description" content="Краткое описание публикации">
        <link rel="canonical" href="https://example.org/canonical-story">
        <script type="application/ld+json">
          {
            "@context": "https://schema.org",
            "@type": "NewsArticle",
            "headline": "Статья о бюджете",
            "datePublished": "2026-12-10T09:30:00+03:00",
            "author": [{"@type": "Person", "name": "Иван Иванов"}],
            "publisher": {"@type": "Organization", "name": "Example News"}
          }
        </script>
      </head>
      <body><p>Текст публикации.</p></body>
    </html>"""

    fetcher = SafePageFetcher(
        resolver=resolver,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                headers={"content-type": "text/html; charset=utf-8"},
                text=html,
            )
        ),
    )
    page = await fetcher.fetch("https://example.org/story")

    assert page.authors == ("Иван Иванов",)
    assert page.published_at == "2026-12-10T09:30:00+03:00"
    assert page.publisher == "Example News"
    assert page.canonical_url == "https://example.org/canonical-story"
    assert page.language == "ru"
    assert page.description == "Краткое описание публикации"
    assert "Текст публикации." in page.text


@pytest.mark.asyncio
async def test_article_metadata_falls_back_to_common_meta_tags() -> None:
    async def resolver(_: str) -> list[str]:
        return ["93.184.216.34"]

    html = """<html><head>
      <meta name="author" content="Jane Doe, John Smith">
      <meta property="article:published_time" content="2026-12-09">
      <meta property="og:url" content="https://example.org/story-canonical">
      <meta property="og:locale" content="en_US">
    </head><body><p>Article body</p></body></html>"""
    fetcher = SafePageFetcher(
        resolver=resolver,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text=html,
            )
        ),
    )
    page = await fetcher.fetch("https://example.org/story")

    assert page.authors == ("Jane Doe", "John Smith")
    assert page.published_at == "2026-12-09"
    assert page.canonical_url == "https://example.org/story-canonical"
    assert page.language == "en_US"


@pytest.mark.asyncio
async def test_excludes_navigation_chrome_but_keeps_article_body() -> None:
    async def resolver(_: str) -> list[str]:
        return ["93.184.216.34"]

    html = """<html><body>
      <header>Site masthead</header>
      <nav>Top navigation</nav>
      <div class="cookie-banner">Accept all cookies</div>
      <main>
        <article>
          <h1>Important headline</h1>
          <p>The article contains the primary evidence and context.</p>
          <div role="navigation">Article breadcrumbs</div>
          <p>A second paragraph remains available.</p>
          <figcaption>Photo: A crowd outside the building</figcaption>
          <div class="liveblog-time">12:34</div>
          <div class="byline">By Example Reporter</div>
        </article>
      </main>
      <aside>Related stories</aside>
      <footer>Copyright and footer links</footer>
    </body></html>"""

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            text=html,
        )

    fetcher = SafePageFetcher(resolver=resolver, transport=httpx.MockTransport(handler))
    page = await fetcher.fetch("https://example.org/story")

    assert "primary evidence and context" in page.text
    assert "second paragraph" in page.text
    for chrome in (
        "Site masthead",
        "Top navigation",
        "Accept all cookies",
        "Article breadcrumbs",
        "Related stories",
        "Copyright",
        "A crowd outside the building",
        "12:34",
        "Example Reporter",
    ):
        assert chrome not in page.text


@pytest.mark.asyncio
async def test_prefers_semantic_article_content_over_page_chrome() -> None:
    async def resolver(_: str) -> list[str]:
        return ["93.184.216.34"]

    article_text = " ".join(
        ["The report documents the central finding and supporting evidence."] * 8
    )
    html = f"""<html><body>
      <nav>Главная Новости Подписаться</nav>
      <main>
        <div>Publisher warning: legal information and site introduction.</div>
        <article><h1>Report headline</h1><p>{article_text}</p></article>
        <aside>Related stories and recommended reading.</aside>
      </main>
      <footer>Contact the newsroom and follow us.</footer>
    </body></html>"""
    fetcher = SafePageFetcher(
        resolver=resolver,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                headers={"content-type": "text/html; charset=utf-8"},
                text=html,
            )
        ),
    )
    page = await fetcher.fetch("https://example.org/story")

    assert "central finding and supporting evidence" in page.text
    assert "Publisher warning" not in page.text
    assert "Related stories" not in page.text
    assert "Contact the newsroom" not in page.text
    assert "Главная Новости" not in page.text


@pytest.mark.asyncio
async def test_prefers_article_body_from_json_ld_over_noisy_dom() -> None:
    async def resolver(_: str) -> list[str]:
        return ["93.184.216.34"]

    article_body = " ".join(
        ["The investigation documents the verified finding and its supporting details."] * 5
    )
    html = f"""<html><head>
      <script type="application/ld+json">
        {{
          "@context": "https://schema.org",
          "@type": "NewsArticle",
          "headline": "Investigation headline",
          "articleBody": "{article_body}"
        }}
      </script>
    </head><body>
      <main>
        <div>Publisher legal warning and site introduction.</div>
        <article><p>Short duplicate or partial article text.</p></article>
        <footer>Contact us and follow our channels.</footer>
      </main>
    </body></html>"""
    fetcher = SafePageFetcher(
        resolver=resolver,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                headers={"content-type": "text/html; charset=utf-8"},
                text=html,
            )
        ),
    )
    page = await fetcher.fetch("https://example.org/story")

    assert page.text == article_body
    assert "Publisher legal warning" not in page.text
    assert "Contact us" not in page.text


@pytest.mark.asyncio
async def test_ignores_short_or_non_article_json_ld_article_body() -> None:
    async def resolver(_: str) -> list[str]:
        return ["93.184.216.34"]

    html = """<html><head>
      <script type="application/ld+json">
        {"@type": "WebPage", "articleBody": "Not an article body"}
      </script>
    </head><body><p>Visible fallback content remains available.</p></body></html>"""
    fetcher = SafePageFetcher(
        resolver=resolver,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                headers={"content-type": "text/html; charset=utf-8"},
                text=html,
            )
        ),
    )
    page = await fetcher.fetch("https://example.org/story")

    assert "Visible fallback content remains available." in page.text


@pytest.mark.asyncio
async def test_extracts_article_citations_and_ignores_navigation_links() -> None:
    async def resolver(_: str) -> list[str]:
        return ["93.184.216.34"]

    html = """<html><body>
      <nav><a href="https://noise.example/menu">Navigation</a></nav>
      <main><article>
        <p>The report cites
          <a href="/reports/primary?utm_source=article">the original report</a>.</p>
        <p>It also links to <a href="https://data.example/dataset">the dataset</a>.</p>
      </article></main>
      <footer><a href="https://noise.example/footer">Footer</a></footer>
    </body></html>"""
    fetcher = SafePageFetcher(
        resolver=resolver,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                headers={"content-type": "text/html; charset=utf-8"},
                text=html,
            )
        ),
    )
    page = await fetcher.fetch("https://publisher.example/article")

    assert [(item.url, item.label) for item in page.citations] == [
        ("https://publisher.example/reports/primary?utm_source=article", "the original report"),
        ("https://data.example/dataset", "the dataset"),
    ]


@pytest.mark.asyncio
async def test_extracts_json_ld_citation_url() -> None:
    async def resolver(_: str) -> list[str]:
        return ["93.184.216.34"]

    html = """<html><head>
      <script type="application/ld+json">
        {
          "@type": "NewsArticle",
          "citation": [
            {"@type": "CreativeWork", "name": "Official report", "url": "/report"},
            "https://data.example/study"
          ]
        }
      </script>
    </head><body><article><p>Article body.</p></article></body></html>"""
    fetcher = SafePageFetcher(
        resolver=resolver,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                headers={"content-type": "text/html; charset=utf-8"},
                text=html,
            )
        ),
    )
    page = await fetcher.fetch("https://publisher.example/article")

    assert [(item.url, item.label) for item in page.citations] == [
        ("https://publisher.example/report", "Official report"),
        ("https://data.example/study", "JSON-LD citation"),
    ]
