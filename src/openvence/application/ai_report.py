"""Canonical compact Telegram rendering for Openvence evidence reports."""

from __future__ import annotations

import re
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


_APPROXIMATE_TOTAL = re.compile(
    r"\b(?P<qualifier>почти|около|примерно|nearly|almost|about|approximately|roughly)"
    r"\s+(?P<value>\d{1,3}(?:[ \u00a0]\d{3})*|\d+)"
    r"\s*(?P<unit>рейс(?:а|ов)?|flight(?:s)?|человек(?:а|у|ом|ей)?|people|persons?)\b",
    re.IGNORECASE,
)
_COMPONENT_QUANTITY = re.compile(
    r"(?<!\w)(?P<value>\d{1,3}(?:[ \u00a0]\d{3})*|\d+)"
    r"\s*(?P<unit>рейс(?:а|ов)?|flight(?:s)?|человек(?:а|у|ом|ей)?|people|persons?)\b",
    re.IGNORECASE,
)


def _canonical_unit(unit: str) -> str:
    normalized = unit.casefold()
    if normalized.startswith("рейс"):
        return "flight"
    if normalized.startswith("flight"):
        return "flight"
    return "people"


def _derived_aggregate_findings(
    findings: tuple[ClaimFinding, ...],
) -> tuple[ClaimFinding, ...]:
    """Promote approximate totals that exactly reconcile with supported components.

    This is a presentation-level arithmetic inference only: it makes no model or
    search calls and never changes the underlying evidence assessment.
    """
    supported = [item for item in findings if item.verdict in SUPPORTING_VERDICTS]
    quantities: dict[str, list[int]] = {}
    for item in supported:
        for match in _COMPONENT_QUANTITY.finditer(item.claim_text):
            unit = _canonical_unit(match.group("unit"))
            value = int(re.sub(r"[ \u00a0]", "", match.group("value")))
            quantities.setdefault(unit, []).append(value)

    derived: list[ClaimFinding] = []
    for item in findings:
        if item.verdict not in {FactCheckVerdict.UNVERIFIED, FactCheckVerdict.NOT_VERIFIABLE}:
            continue
        aggregate_match = _APPROXIMATE_TOTAL.search(item.claim_text)
        if aggregate_match is None:
            continue
        unit = _canonical_unit(aggregate_match.group("unit"))
        components = quantities.get(unit, [])
        if len(components) < 2:
            continue
        total = sum(components)
        target = int(re.sub(r"[ \u00a0]", "", aggregate_match.group("value")))
        qualifier = aggregate_match.group("qualifier").casefold()
        if qualifier in {"почти", "nearly", "almost"}:
            reconciles = target * 0.9 <= total < target
        else:
            reconciles = abs(total - target) <= max(1, target * 0.05)
        if reconciles:
            derived.append(item)
    return tuple(derived)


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
    has_support = any(item in SUPPORTING_VERDICTS for item in verdicts)
    has_other = any(item not in SUPPORTING_VERDICTS for item in verdicts)
    if has_support and has_other:
        return "⚪", "Подтверждено частично"
    return "⚪", "Смешанный результат"


def render_fact_check_synthesis(synthesis: FactCheckSynthesis) -> str:
    """Render one concise summary, claim outcomes, and one deduplicated source list."""
    findings = synthesis.findings
    if not findings:
        return "<b>Openvence</b>"

    derived = _derived_aggregate_findings(findings)
    derived_texts = {item.claim_text for item in derived}
    effective_findings = tuple(
        ClaimFinding(
            claim_text=item.claim_text,
            verdict=FactCheckVerdict.SUPPORTED,
            confidence=item.confidence,
            rationale=item.rationale,
            limitations=item.limitations,
            evidence=item.evidence,
            freshness_status=item.freshness_status,
            freshness_rationale=item.freshness_rationale,
            freshness_evidence=item.freshness_evidence,
        )
        if item.claim_text in derived_texts
        else item
        for item in findings
    )
    verdict_icon, verdict_label = _overall_verdict(effective_findings)
    freshness_statuses = {item.freshness_status for item in effective_findings}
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

    supported = [item for item in effective_findings if item.verdict in SUPPORTING_VERDICTS]
    other = [item for item in effective_findings if item.verdict not in SUPPORTING_VERDICTS]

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

    sources: dict[str, str] = {}
    for finding in findings:
        for evidence in (*finding.evidence, *finding.freshness_evidence):
            passage = evidence.passage
            url = passage.final_url
            title = passage.page_title or passage.publisher or "Источник"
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
