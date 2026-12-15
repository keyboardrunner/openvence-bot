from types import SimpleNamespace

from openvence.application.ai_report import render_fact_check_synthesis
from openvence.processing.fact_check import (
    FactCheckSynthesis,
    FactCheckVerdict,
    FreshnessStatus,
)


def _finding(
    verdict: FactCheckVerdict,
    claim_text: str,
    *,
    evidence=(),
    freshness_status: FreshnessStatus = FreshnessStatus.UNKNOWN,
):
    return SimpleNamespace(
        claim_text=claim_text,
        verdict=verdict,
        rationale="This long rationale must not be repeated in the compact Telegram response.",
        limitations=("This context must not create another report block.",),
        evidence=evidence,
        freshness_status=freshness_status,
        freshness_rationale=(
            "This freshness explanation is intentionally omitted from the compact response."
        ),
        freshness_evidence=(),
    )


def test_compact_report_has_one_summary_freshness_and_clickable_source() -> None:
    passage = SimpleNamespace(
        final_url="https://example.com/report?a=1&b=2",
        page_title="Evidence <report>",
        publisher="Example News",
    )
    evidence = SimpleNamespace(passage=passage)
    synthesis = FactCheckSynthesis(
        findings=(
            _finding(
                FactCheckVerdict.MOSTLY_SUPPORTED,
                "The first claim is supported.",
                evidence=(evidence,),
            ),
            _finding(FactCheckVerdict.UNVERIFIED, "The quotation is not verified."),
        ),
        model="test-model",
        as_of="2026-12-15",
    )

    rendered = render_fact_check_synthesis(synthesis)

    assert rendered.count("<b>Openvence</b>") == 1
    assert "⚪ <b>Подтверждено частично</b>" in rendered
    assert "⚪ <b>Актуальность не установлена · на 2026-12-15</b>" in rendered
    assert rendered.index("<b>Подтверждено</b>") < rendered.index(
        "<b>Не подтверждено / требует контекста</b>"
    )
    assert "The first claim is supported." in rendered
    assert "The quotation is not verified." in rendered
    assert (
        '<a href="https://example.com/report?a=1&amp;b=2">Evidence &lt;report&gt;</a>' in rendered
    )
    assert "This long rationale" not in rendered
    assert "Важный контекст" not in rendered
    assert "OPEN THE EVIDENCE" not in rendered


def test_compact_report_does_not_invent_sources_when_evidence_is_empty() -> None:
    synthesis = FactCheckSynthesis(
        findings=(_finding(FactCheckVerdict.UNVERIFIED, "The claim is unverified."),),
        model="test-model",
    )

    rendered = render_fact_check_synthesis(synthesis)

    assert "⚪ <b>Не подтверждено</b>" in rendered
    assert "<b>Источники</b>" not in rendered



def test_approximate_total_is_supported_when_verified_components_reconcile() -> None:
    synthesis = FactCheckSynthesis(
        findings=(
            _finding(FactCheckVerdict.SUPPORTED, "В Шереметьево — 210 рейсов"),
            _finding(FactCheckVerdict.SUPPORTED, "Во Внуково — 116 рейсов"),
            _finding(FactCheckVerdict.SUPPORTED, "В Домодедово — 69 рейсов"),
            _finding(
                FactCheckVerdict.UNVERIFIED,
                "Почти 400 рейсов отменили или задержали в аэропортах Москвы",
            ),
        ),
        model="test-model",
        as_of="2026-12-15",
    )

    rendered = render_fact_check_synthesis(synthesis)

    assert "⚪ <b>Подтверждено частично</b>" not in rendered
    assert "Почти 400 рейсов отменили или задержали" in rendered
    assert "Не подтверждено / требует контекста" not in rendered
    assert rendered.count("Почти 400 рейсов") == 1


def test_approximate_total_remains_unverified_when_components_do_not_reconcile() -> None:
    synthesis = FactCheckSynthesis(
        findings=(
            _finding(FactCheckVerdict.SUPPORTED, "At airport A — 110 flights"),
            _finding(FactCheckVerdict.SUPPORTED, "At airport B — 120 flights"),
            _finding(FactCheckVerdict.UNVERIFIED, "Nearly 400 flights were delayed"),
        ),
        model="test-model",
    )

    rendered = render_fact_check_synthesis(synthesis)

    assert "Nearly 400 flights were delayed" in rendered
    assert "Не подтверждено / требует контекста" in rendered


def test_approximate_total_requires_multiple_supported_components_with_same_unit() -> None:
    synthesis = FactCheckSynthesis(
        findings=(
            _finding(FactCheckVerdict.SUPPORTED, "Airport A — 210 flights"),
            _finding(FactCheckVerdict.SUPPORTED, "Airport B — 116 passengers"),
            _finding(FactCheckVerdict.UNVERIFIED, "Nearly 400 flights were delayed"),
        ),
        model="test-model",
    )

    rendered = render_fact_check_synthesis(synthesis)

    assert "Nearly 400 flights were delayed" in rendered
    assert "Не подтверждено / требует контекста" in rendered
