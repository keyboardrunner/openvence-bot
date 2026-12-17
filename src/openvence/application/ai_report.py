"""Canonical compact Telegram rendering for Openvence evidence reports."""

from __future__ import annotations

from html import escape
from urllib.parse import urlsplit

from openvence.application.custom_emojis import supported_marker, unverified_marker
from openvence.application.research import ResearchReport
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


def _header(
    verdict_marker: str,
    verdict_label: str,
    freshness: str,
    as_of: str | None,
) -> list[str]:
    date_label = f" · на {escape(as_of)}" if as_of else ""
    verdict = (
        f"{verdict_marker} <b>{escape(verdict_label)}</b>"
        if verdict_label
        else verdict_marker
    )
    return [
        "<b>Openvence</b>",
        "",
        f"{verdict} · ⚪ <b>{escape(freshness + date_label)}</b>",
    ]


def render_check_error(message: str) -> str:
    """Render intake-level failures using the same canonical report structure."""
    lines = _header(unverified_marker(), "Нельзя проверить", "Актуальность не установлена", None)
    lines.extend(["", "<b>Проверка утверждений</b>", f"⚪ {escape(message)}"])
    return "\n".join(lines)


def _render_unavailable_report(report: ResearchReport, message: str) -> str:
    """Render every non-synthesis outcome in the same compact Telegram format."""
    as_of = report.checked_at.date().isoformat() if report.checked_at else None
    lines = _header(unverified_marker(), "Нельзя проверить", "Актуальность не установлена", as_of)
    lines.extend(["", "<b>Проверка утверждений</b>"])

    if report.claims:
        for claim in report.claims:
            kind = getattr(claim.kind, "value", str(claim.kind))
            if kind == "prediction":
                explanation = "будущий исход пока нельзя проверить"
            elif kind == "opinion":
                explanation = "оценочное суждение нельзя подтвердить как факт"
            elif kind == "ambiguous":
                explanation = "недостаточно контекста для проверки"
            else:
                explanation = "доказательный вывод не сформирован"
            text = claim.text.strip()
            if len(text) > 180:
                text = text[:177].rstrip() + "…"
            lines.append(f"{unverified_marker()} {escape(text)} — {explanation}.")
    else:
        lines.append(f"{unverified_marker()} Проверяемые утверждения не выделены.")

    lines.extend(["", escape(message)])
    return "\n".join(lines)


async def format_ai_report(
    report: ResearchReport,
    fact_checker: PolzaFactChecker | None,
) -> str:
    """Always return the canonical compact report; never expose research diagnostics."""
    if report.status != "sources_found":
        messages = {
            "search_unavailable": (
                "Поиск источников сейчас недоступен. Итоговый вердикт не вынесен."
            ),
            "search_failed": "Не удалось выполнить поиск источников. Попробуй позже.",
            "no_results": (
                "Подходящие источники не найдены. Это не доказывает ложность утверждения."
            ),
            "url_fetch_unavailable": "Не удалось прочитать ссылку: обработка страниц недоступна.",
            "url_fetch_failed": "Не удалось получить содержимое страницы.",
            "url_no_text": "На странице не удалось извлечь текст для проверки.",
        }
        return _render_unavailable_report(
            report,
            messages.get(
                report.status, "Проверку не удалось завершить. Итоговый вердикт не вынесен."
            ),
        )
    if not any(claim.checkable for claim in report.claims):
        return _render_unavailable_report(
            report,
            "В сообщении нет утверждений, которые можно подтвердить как уже свершившиеся факты.",
        )
    if fact_checker is None:
        return _render_unavailable_report(
            report,
            "AI-проверка доказательств сейчас недоступна. Итоговый вердикт не вынесен.",
        )
    if not report.candidate_passages:
        return _render_unavailable_report(
            report,
            "Не удалось получить подходящие доказательства для оценки.",
        )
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
        return _render_unavailable_report(
            report,
            "Не удалось завершить анализ доказательств из-за временной технической ошибки.",
        )
    if not synthesis.findings:
        return _render_unavailable_report(
            report,
            "Не удалось сформировать доказательный вывод. Итоговый вердикт не вынесен.",
        )
    return render_fact_check_synthesis(synthesis)


def _overall_verdict(findings: tuple[ClaimFinding, ...]) -> tuple[str, str]:
    verdicts = {finding.verdict for finding in findings}
    if verdicts and verdicts <= SUPPORTING_VERDICTS:
        if FactCheckVerdict.MOSTLY_SUPPORTED in verdicts:
            return supported_marker(), "Частично"
        return supported_marker(), ""
    if len(verdicts) == 1:
        verdict = next(iter(verdicts))
        if verdict is FactCheckVerdict.UNVERIFIED:
            return unverified_marker(), ""
        if verdict is FactCheckVerdict.NOT_VERIFIABLE:
            return unverified_marker(), "Нельзя проверить"
        if verdict in {
            FactCheckVerdict.MISLEADING,
            FactCheckVerdict.MOSTLY_FALSE,
            FactCheckVerdict.FALSE,
        }:
            return unverified_marker(), VERDICT_LABELS[verdict]
        return "⚪", VERDICT_LABELS[verdict]
    has_support = any(item in SUPPORTING_VERDICTS for item in verdicts)
    has_other = any(item not in SUPPORTING_VERDICTS for item in verdicts)
    if has_support and has_other:
        return f"{supported_marker()} {unverified_marker()}", "Смешанный результат"
    return unverified_marker(), "Смешанный результат"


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
        lines = _header(\n            unverified_marker(), "Нельзя проверить", "Актуальность не установлена", synthesis.as_of\n        )
        lines.extend(
            [
                "",
                "<b>Проверка утверждений</b>",
                f"{unverified_marker()} Не удалось сформировать доказательный вывод.",
            ]
        )
        return "\n".join(lines)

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
        (
            f"{verdict_icon} <b>{escape(verdict_label)}</b>"
            if verdict_label
            else verdict_icon
        )
        + f" · ⚪ <b>{escape(freshness_label + freshness_date)}</b>",
    ]

    supported = [item for item in findings if item.verdict in SUPPORTING_VERDICTS]
    other = [item for item in findings if item.verdict not in SUPPORTING_VERDICTS]

    if supported:
        lines.extend(["", f"<b>{supported_marker()}</b>"])
        for finding in supported:
            text = finding.claim_text.strip()
            if len(text) > 180:
                text = text[:177].rstrip() + "…"
            lines.append(f"{supported_marker()} {escape(text)}")

    if other:
        lines.extend(["", f"<b>{unverified_marker()}</b>"])
        for finding in other:
            text = finding.claim_text.strip()
            if len(text) > 180:
                text = text[:177].rstrip() + "…"
            label = VERDICT_LABELS[finding.verdict]
            suffix = ""
            if finding.verdict is FactCheckVerdict.NOT_VERIFIABLE:
                suffix = " — нельзя проверить"
            elif finding.verdict is not FactCheckVerdict.UNVERIFIED:
                suffix = f" — {label.lower()}"
            lines.append(f"{unverified_marker()} {escape(text)}{escape(suffix)}")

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
