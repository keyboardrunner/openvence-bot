"""Telegram-facing rendering for the bounded AI evidence synthesis."""

from openvence.application.research import ResearchReport, format_report
from openvence.processing.fact_check import FactCheckSynthesis
from openvence.providers.llm.fact_checker import PolzaFactChecker

VERDICT_LABELS = {
    "supported": "ПОДТВЕРЖДАЕТСЯ",
    "mostly_supported": "В ОСНОВНОМ ПОДТВЕРЖДАЕТСЯ",
    "misleading": "ВВОДИТ В ЗАБЛУЖДЕНИЕ",
    "mostly_false": "В ОСНОВНОМ ЛОЖНО",
    "false": "НЕ СООТВЕТСТВУЕТ ДОКАЗАТЕЛЬСТВАМ",
    "unverified": "НЕ ПОДТВЕРЖДЕНО",
    "not_verifiable": "НЕ ПОДДАЁТСЯ ПРОВЕРКЕ",
}
STANCE_LABELS = {
    "supports": "поддерживает",
    "contradicts": "противоречит",
    "context": "даёт контекст",
}


async def format_ai_report(
    report: ResearchReport,
    fact_checker: PolzaFactChecker | None,
) -> str:
    """Use AI only after retrieval; preserve the existing report as safe fallback."""
    if fact_checker is None or report.status != "sources_found":
        return format_report(report)
    if not any(claim.checkable for claim in report.claims) or not report.candidate_passages:
        return format_report(report)
    try:
        synthesis = await fact_checker.assess(report.claims, report.candidate_passages)
    except Exception:
        return (
            "AI-синтез доказательств временно не сработал. "
            "Ниже — найденные материалы без итогового AI-вердикта.\n\n"
            + format_report(report)
        )
    return render_fact_check_synthesis(synthesis)


def render_fact_check_synthesis(synthesis: FactCheckSynthesis) -> str:
    """Render only validated claims, exact retrieved quotes, and their source URLs."""
    lines = ["ПРОВЕРКА OPENVENCE", ""]
    for index, finding in enumerate(synthesis.findings, start=1):
        lines.extend(
            [
                f"{index}. {VERDICT_LABELS[finding.verdict.value]}",
                finding.claim_text,
                f"Уверенность: {finding.confidence}.",
                finding.rationale,
            ]
        )
        for evidence in finding.evidence:
            passage = evidence.passage
            publisher = f" — {passage.publisher}" if passage.publisher else ""
            lines.append(
                f"• Источник {STANCE_LABELS[evidence.stance.value]}: "
                f"{passage.page_title or 'Без заголовка'}{publisher}"
            )
            lines.append(f"  «{evidence.quote}»")
            lines.append(f"  {passage.final_url}")
        if finding.limitations:
            lines.append("Ограничения:")
            lines.extend(f"• {limitation}" for limitation in finding.limitations)
        lines.append("")
    lines.append(
        "Вывод основан только на загруженных материалах. Цитаты сверены с их текстом; "
        "это не гарантия полноты поиска или независимости публикаций."
    )
    return "\n".join(lines)[:3900]
