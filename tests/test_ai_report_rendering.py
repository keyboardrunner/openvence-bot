from types import SimpleNamespace

from openvence.application.ai_report import render_fact_check_synthesis
from openvence.processing.fact_check import (
    FactCheckSynthesis,
    FactCheckVerdict,
    FreshnessStatus,
)


def test_canonical_report_has_verdict_freshness_and_clickable_source() -> None:
    passage = SimpleNamespace(
        final_url="https://example.com/report?a=1&b=2",
        page_title="Evidence <report>",
        publisher="Example News",
    )
    evidence = SimpleNamespace(passage=passage)
    finding = SimpleNamespace(
        verdict=FactCheckVerdict.MOSTLY_SUPPORTED,
        rationale="The main claim is supported.",
        limitations=("This is context, not a binding decision.",),
        evidence=(evidence,),
        freshness_status=FreshnessStatus.UNKNOWN,
        freshness_rationale="The retrieved evidence does not establish a current temporal status.",
        freshness_evidence=(),
    )
    synthesis = FactCheckSynthesis(
        findings=(finding,),
        model="test-model",
        as_of="2026-12-13",
    )

    rendered = render_fact_check_synthesis(synthesis)

    assert "<b>Openvence</b>" in rendered
    assert "✅ <b>В основном подтверждено</b>" in rendered
    assert "⚪ <b>Актуальность не установлена · на 2026-12-13</b>" in rendered
    assert "<b>Актуальность:</b>" in rendered
    assert "The main claim is supported." in rendered
    assert "⚠️ <b>Важный контекст</b>" in rendered
    assert (
        '<a href="https://example.com/report?a=1&amp;b=2">Evidence &lt;report&gt;</a>' in rendered
    )
    assert "OPEN THE EVIDENCE" in rendered


def test_canonical_report_does_not_invent_sources_when_evidence_is_empty() -> None:
    finding = SimpleNamespace(
        verdict=FactCheckVerdict.UNVERIFIED,
        rationale="The available material is insufficient.",
        limitations=(),
        evidence=(),
        freshness_status=FreshnessStatus.UNKNOWN,
        freshness_rationale="No dated material was found.",
        freshness_evidence=(),
    )
    synthesis = FactCheckSynthesis(findings=(finding,), model="test-model")

    rendered = render_fact_check_synthesis(synthesis)

    assert "⚪ <b>Не подтверждено</b>" in rendered
    assert "<b>Источники</b>" not in rendered
