"""Canonical Telegram rendering for Openvence evidence reports."""

from __future__ import annotations

from html import escape
from urllib.parse import urlsplit

from openvence.application.research import ResearchReport, format_report
from openvence.processing.fact_check import (
    FactCheckSynthesis,
    FactCheckVerdict,
    FreshnessStatus,
)
from openvence.providers.llm.fact_checker import PolzaFactChecker

VERDICT_LABELS = {
    FactCheckVerdict.SUPPORTED: "Подтверждается",
    FactCheckVerdict.MOSTLY_SUPPORTED: "В основном подтверждено",
    FactCheckVerdict.MISLEADING: "Вводит в заблуждение",
    FactCheckVerdict.MOSTLY_FALSE: "В основном ложно",
    FactCheckVerdict.FALSE: "Не соответствует доказательствам",
    FactCheckVerdict.UNVERIFIED: "Не подтверждено",
    FactCheckVerdict.NOT_VERIFIABLE: "Нельзя проверить",
}
VERDICT_ICONS = {
    FactCheckVerdict.SUPPORTED: "✅",
    FactCheckVerdict.MOSTLY_SUPPORTED: "✅",
    FactCheckVerdict.MISLEADING: "⚠️",
    FactCheckVerdict.MOSTLY_FALSE: "⚠️",
    FactCheckVerdict.FALSE: "❌",
    FactCheckVerdict.UNVERIFIED: "⚪",
    FactCheckVerdict.NOT_VERIFIABLE: "⚪",
}
FRESHNESS_LABELS = {
    FreshnessStatus.CURRENT: "Актуально",
    FreshnessStatus.OUTDATED: "Устарело",
    FreshnessStatus.UNKNOWN: "Актуальность не установлена",
    FreshnessStatus.NOT_APPLICABLE: "Не применимо",
}


async def format_ai_report(
    report: ResearchReport,
    fact_checker: PolzaFactChecker | None,
) -> str:
    """Use AI only after retrieval; preserve the existing report as safe fallback."""
    if fact_checker is None or report.status != "sources_found":
        return escape(format_report(report))
    if not any(claim.checkable for claim in report.claims) or not report.candidate_passages:
        return escape(format_report(report))
    try:
        synthesis = await fact_checker.assess(
            report.claims,
            report.candidate_passages,
            as_of=report.checked_at.date().isoformat() if report.checked_at else None,
            source_message_at=(
                report.source_message_at.isoformat() if report.source_message_at else None
            ),
            source_message_date_basis=report.source_message_date_basis,
        )
    except Exception:
        fallback = (
            "AI-синтез доказательств временно не сработал. "
            "Ниже — найденные материалы без итогового AI-вердикта.\n\n" + format_report(report)
        )
        return escape(fallback)
    return render_fact_check_synthesis(synthesis)


def render_fact_check_synthesis(synthesis: FactCheckSynthesis) -> str:
    """Render the canonical report with source links from retrieved evidence only."""
    lines = ["<b>Openvence</b>", ""]
    for index, finding in enumerate(synthesis.findings):
        if index:
            lines.extend(["", "────────────", ""])
        verdict_icon = VERDICT_ICONS[finding.verdict]
        verdict_label = VERDICT_LABELS[finding.verdict]
        freshness_label = FRESHNESS_LABELS[finding.freshness_status]
        freshness_date = f" · на {synthesis.as_of}" if synthesis.as_of else ""
        lines.append(
            f"{verdict_icon} <b>{escape(verdict_label)}</b> · "
            f"⚪ <b>{escape(freshness_label + freshness_date)}</b>"
        )
        lines.append("")
        lines.append(escape(finding.rationale))
        lines.append("")
        lines.append(f"<b>Актуальность:</b> {escape(finding.freshness_rationale)}")

        if finding.limitations:
            lines.extend(["", "⚠️ <b>Важный контекст</b>"])
            lines.extend(f"• {escape(limitation)}" for limitation in finding.limitations)

        sources: dict[str, tuple[str, str]] = {}
        for evidence in (*finding.evidence, *finding.freshness_evidence):
            passage = evidence.passage
            url = passage.final_url
            title = passage.page_title or passage.publisher or "Источник"
            if url and url not in sources:
                sources[url] = (title, passage.publisher or "")

        if sources:
            lines.extend(["", "<b>Источники</b>"])
            for url, (title, publisher) in sources.items():
                parsed = urlsplit(url)
                label = escape(title)
                if parsed.scheme in {"http", "https"} and parsed.hostname:
                    linked_title = f'<a href="{escape(url, quote=True)}">{label}</a>'
                else:
                    linked_title = label
                publisher_label = f" — {escape(publisher)}" if publisher else ""
                lines.append(f"• {linked_title}{publisher_label}")

    lines.extend(["", "<i>OPEN THE EVIDENCE</i>"])
    return "\n".join(lines)
