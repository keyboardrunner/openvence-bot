"""Canonical compact Telegram rendering for Openvence evidence reports."""

from __future__ import annotations

from html import escape
from urllib.parse import urlsplit

from openvence.application.research import ResearchReport, format_report
from openvence.processing.fact_check import (
    ClaimFinding,
    FactCheckSynthesis,
    FactCheckVerdict,
    FreshnessStatus,
)
from openvence.providers.llm.fact_checker import PolzaFactChecker

VERDICT_LABELS = {
    FactCheckVerdict.SUPPORTED: "Подтверждено",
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
SUPPORTING_VERDICTS = {
    FactCheckVerdict.SUPPORTED,
    FactCheckVerdict.MOSTLY_SUPPORTED,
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


def _overall_verdict(findings: tuple[ClaimFinding, ...]) -> tuple[str, str]:
    verdicts = {finding.verdict for finding in findings}
    if verdicts and verdicts <= SUPPORTING_VERDICTS:
        verdict = (
            FactCheckVerdict.MOSTLY_SUPPORTED
            if FactCheckVerdict.MOSTLY_SUPPORTED in verdicts
            else FactCheckVerdict.SUPPORTED
        )
        return VERDICT_ICONS[verdict], VERDICT_LABELS[verdict]
    if len(verdicts) == 1:
        verdict = next(iter(verdicts))
        return VERDICT_ICONS[verdict], VERDICT_LABELS[verdict]
    has_support = any(item in SUPPORTING_VERDICTS for item in verdicts)
    has_other = any(item not in SUPPORTING_VERDICTS for item in verdicts)
    if has_support and has_other:
        return "⚪", "Подтверждено частично"
    return "⚪", "Смешанный результат"


_NOISY_TITLE_MARKERS = (
    "more options",
    "load more",
    "like comment",
    "share save",
    "clip clip",
    "down chevron",
)


def _source_link_label(passage: object) -> str:
    """Build a compact, readable label without exposing the destination URL."""
    publisher = str(getattr(passage, "publisher", "") or "").strip()
    title = str(getattr(passage, "page_title", "") or "").strip()
    normalized_title = " ".join(title.split())
    lowered_title = normalized_title.casefold()
    if any(marker in lowered_title for marker in _NOISY_TITLE_MARKERS):
        normalized_title = ""
    if not normalized_title or len(normalized_title) < 4:
        normalized_title = "Публикация"
    if len(normalized_title) > 72:
        normalized_title = normalized_title[:69].rstrip(" ,.;:—-") + "…"
    if publisher and normalized_title.casefold() != publisher.casefold():
        label = f"{publisher} — {normalized_title}"
    else:
        label = normalized_title or publisher or "Источник"
    return label


def render_fact_check_synthesis(synthesis: FactCheckSynthesis) -> str:
    """Render one concise summary, claim outcomes, and one deduplicated source list."""
    findings = synthesis.findings
    if not findings:
        return "<b>Openvence</b>"

    verdict_icon, verdict_label = _overall_verdict(findings)
    freshness_statuses = {item.freshness_status for item in findings}
    freshness = (
        next(iter(freshness_statuses)) if len(freshness_statuses) == 1 else FreshnessStatus.UNKNOWN
    )
    freshness_label = FRESHNESS_LABELS[freshness]
    freshness_date = f" · на {synthesis.as_of}" if synthesis.as_of else ""

    lines = [
        "<b>Openvence</b>",
        "",
        f"{verdict_icon} <b>{escape(verdict_label)}</b> · "
        f"⚪ <b>{escape(freshness_label + freshness_date)}</b>",
    ]

    supported = [item for item in findings if item.verdict in SUPPORTING_VERDICTS]
    other = [item for item in findings if item.verdict not in SUPPORTING_VERDICTS]

    if supported:
        lines.extend(["", "<b>Подтверждено</b>"])
        for finding in supported:
            text = finding.claim_text.strip()
            if len(text) > 180:
                text = text[:177].rstrip() + "…"
            lines.append(f"✅ {escape(text)}")

    if other:
        lines.extend(["", "<b>Не подтверждено / требует контекста</b>"])
        for finding in other:
            text = finding.claim_text.strip()
            if len(text) > 180:
                text = text[:177].rstrip() + "…"
            icon = VERDICT_ICONS[finding.verdict]
            label = VERDICT_LABELS[finding.verdict]
            lines.append(f"{icon} {escape(text)} — {escape(label.lower())}")

    attributions: dict[str, str] = {}
    for finding in findings:
        for attribution in finding.source_attributions:
            source_name = attribution.source_name.strip()
            referring_title = (
                attribution.passage.page_title
                or attribution.passage.publisher
                or "найденной публикации"
            )
            if source_name:
                attributions.setdefault(source_name, referring_title)

    if attributions:
        lines.extend(["", "<b>Указанный первоисточник</b>"])
        for source_name, referring_title in attributions.items():
            lines.append(
                f"• «{escape(source_name)}» — назван в публикации "
                f"«{escape(referring_title)}»; первоисточник отдельно не проверен."
            )

    sources: dict[str, str] = {}
    for finding in findings:
        cited_passages = [
            evidence.passage for evidence in (*finding.evidence, *finding.freshness_evidence)
        ]
        cited_passages.extend(item.passage for item in finding.source_attributions)
        for passage in cited_passages:
            url = passage.final_url
            title = _source_link_label(passage)
            if url and url not in sources:
                sources[url] = title

    if sources:
        lines.extend(["", "<b>Источники</b>"])
        for url, title in sources.items():
            parsed = urlsplit(url)
            label = escape(title)
            if parsed.scheme in {"http", "https"} and parsed.hostname:
                lines.append(f'• <a href="{escape(url, quote=True)}">{label}</a>')

    return "\n".join(lines)
