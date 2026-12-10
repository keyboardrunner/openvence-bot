"""Live smoke test of SafePageFetcher against selected independent publishers.

This is diagnostic only: publisher-side blocks and transient outages are recorded,
not treated as proof that the parser is broken.
Run: uv run python scripts/smoke_live_publishers.py
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any

from openvence.providers.web.page_fetcher import PageFetchError, SafePageFetcher

TARGETS = (
    {
        "publisher": "Verstka",
        "url": "https://verstka.media/minoborony-vpervye-za-18-let-predlozhilo-perenesti-dekabrskie-vyplaty-rossijskim-voennym",
    },
    {
        "publisher": "DOXA",
        "url": "https://doxa.team/news/2026-11-11-krupenko-metsler-novosibirsk-diskreditaciya-pytki",
    },
    {
        "publisher": "Mediazona",
        "url": "https://zona.media/news/2026/11/24/linnik",
    },
    {
        "publisher": "Meduza",
        "url": "https://meduza.io/feature/2026/12/07/da-vam-ne-pokazalos-v-2026-godu-meduza-nachala-gorazdo-bolshe-pisat-o-lyudyah-okazavshihsya-v-emigratsii-rasskazhite-nam-chto-vy-ob-etom-dumaete",
    },
)


def _find_chrome_markers(text: str) -> list[str]:
    """Flag likely navigation/subscription leftovers for human review, not verdicts."""
    import re

    patterns = {
        "navigation": r"(?i)\\b(главная|новости|подписаться|войти|меню|навигация)\\b",
        "cookie_notice": r"(?i)(cookie|куки).{0,50}(соглас|принять|настро)",
        "related_content": r"(?i)(читайте также|похожие материалы|вам может быть интересно)",
        "newsletter": r"(?i)(рассылка|newsletter|получать письма)",
        "social_share": r"(?i)(поделиться|share this|скопировать ссылку)",
    }
    return [name for name, pattern in patterns.items() if re.search(pattern, text)]


async def main() -> None:
    fetcher = SafePageFetcher(timeout=20.0, max_bytes=1_000_000)
    results: list[dict[str, Any]] = []
    for target in TARGETS:
        item: dict[str, Any] = {
            "publisher": target["publisher"],
            "url": target["url"],
            "status": "error",
        }
        try:
            page = await fetcher.fetch(target["url"])
            item.update(
                {
                    "status": "ok" if page.title and len(page.text) >= 300 else "partial",
                    "http_status": page.status_code,
                    "content_type": page.content_type,
                    "title": page.title,
                    "text_chars": len(page.text),
                    "text_preview": page.text[:350],
                    "text_tail": page.text[-250:],
                    "chrome_markers": _find_chrome_markers(page.text),
                    "publisher_metadata": page.publisher,
                    "authors": list(page.authors),
                    "published_at": page.published_at,
                    "language": page.language,
                    "canonical_url": page.canonical_url,
                    "final_url": page.final_url,
                }
            )
        except (PageFetchError, ValueError, OSError) as exc:
            item["error"] = f"{type(exc).__name__}: {exc}"
        results.append(item)
        print(json.dumps(item, ensure_ascii=False))
    output = {"test": "SafePageFetcher live publisher smoke test", "results": results}
    Path("live-site-smoke.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    ok = sum(result["status"] == "ok" for result in results)
    partial = sum(result["status"] == "partial" for result in results)
    failed = len(results) - ok - partial
    summary = (
        f"## Live publisher smoke test\n\n"
        f"- Full extraction: {ok}/4\n- Partial extraction: {partial}/4\n"
        f"- Fetch/parse errors: {failed}/4\n\n"
    )
    for result in results:
        summary += f"- **{result['publisher']}**: {result['status']} — "
        summary += result.get("title") or result.get("error", "incomplete extraction")
        summary += "\n"
    summary_path = Path(os.environ.get("GITHUB_STEP_SUMMARY", "/tmp/live-smoke-summary.md"))
    summary_path.write_text(summary, encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
