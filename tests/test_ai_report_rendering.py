import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

from openvence.application.ai_report import (
    format_ai_report,
    render_check_error,
    render_fact_check_synthesis,
)
from openvence.application.research import ResearchReport
from openvence.processing.claims import Claim, ClaimKind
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
        source_attributions=(),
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
    assert "👍 👎 <b>Смешанный результат</b>" in rendered
    assert "⚪ <b>Актуальность не установлена · на 2026-12-15</b>" in rendered
    assert rendered.index("<b>👍</b>") < rendered.index("<b>👎</b>")\n    assert "Подтверждено" not in rendered\n    assert "Не подтверждено" not in rendered
    assert "The first claim is supported." in rendered
    assert "The quotation is not verified." in rendered
    expected_link = (
        '<a href="https://example.com/report?a=1&amp;b=2">'
        "Example News — Evidence &lt;report&gt;</a>"
    )
    assert expected_link in rendered
    assert "This long rationale" not in rendered
    assert "Важный контекст" not in rendered
    assert "OPEN THE EVIDENCE" not in rendered


def test_compact_report_does_not_invent_sources_when_evidence_is_empty() -> None:
    synthesis = FactCheckSynthesis(
        findings=(_finding(FactCheckVerdict.UNVERIFIED, "The claim is unverified."),),
        model="test-model",
    )

    rendered = render_fact_check_synthesis(synthesis)

    assert "<b>👎</b>" in rendered
    assert "Не подтверждено" not in rendered
    assert "<b>Источники</b>" not in rendered


def test_compact_report_discloses_named_but_unverified_original_source() -> None:
    passage = SimpleNamespace(
        final_url="https://rahmat.example/story",
        page_title="Rahmat",
        publisher="Rahmat",
    )
    attribution = SimpleNamespace(
        source_name="Осторожно, Москва",
        passage=passage,
        quote="Такие данные приводит по итогам подсчёта «Осторожно, Москва».",
    )
    finding = _finding(FactCheckVerdict.SUPPORTED, "Почти 400 рейсов отменили или задержали.")
    finding.source_attributions = (attribution,)
    synthesis = FactCheckSynthesis(findings=(finding,), model="test-model")

    rendered = render_fact_check_synthesis(synthesis)

    assert "<b>Указанный первоисточник</b>" in rendered
    assert "Осторожно, Москва" in rendered
    assert "назван в публикации «Rahmat»" in rendered
    assert "первоисточник отдельно не проверен" in rendered
    assert '<a href="https://rahmat.example/story">Rahmat</a>' in rendered


def test_source_links_use_short_publisher_and_title_instead_of_url() -> None:
    passage = SimpleNamespace(
        final_url="https://example.com/a/very/long/path?utm_source=newsletter&tracking=123",
        page_title="A very long article title " * 8,
        publisher="Example News",
    )
    synthesis = FactCheckSynthesis(
        findings=(
            _finding(
                FactCheckVerdict.SUPPORTED,
                "The claim is supported.",
                evidence=(SimpleNamespace(passage=passage),),
            ),
        ),
        model="test-model",
    )

    rendered = render_fact_check_synthesis(synthesis)

    assert "Example News — A very long article title" in rendered
    assert (
        '<a href="https://example.com/a/very/long/path?utm_source=newsletter&amp;tracking=123">'
        "Example News — A very long article title"
    ) in rendered


def test_social_interface_garbage_is_not_used_as_source_title() -> None:
    passage = SimpleNamespace(
        final_url="https://instagram.com/p/example",
        page_title=(
            "Instagram Instagram Close More options Load more comments "
            "Like Comment Share Save Clip Clip Clip Down chevron icon"
        ),
        publisher="Instagram",
    )
    synthesis = FactCheckSynthesis(
        findings=(
            _finding(
                FactCheckVerdict.SUPPORTED,
                "The claim is supported.",
                evidence=(SimpleNamespace(passage=passage),),
            ),
        ),
        model="test-model",
    )

    rendered = render_fact_check_synthesis(synthesis)

    assert ">Instagram — Публикация</a>" in rendered
    assert "More options" not in rendered
    assert "Load more comments" not in rendered


def test_prediction_fallback_uses_canonical_format_not_research_dump() -> None:
    report = ResearchReport(
        submitted_text="Ледяной дождь обрушится завтра на Москву",
        status="sources_found",
        claims=(
            Claim(
                text="Ледяной дождь обрушится завтра на Москву",
                kind=ClaimKind.PREDICTION,
                checkable=False,
                note="Прогноз; будущий исход нельзя проверить.",
            ),
        ),
        checked_at=datetime(2026, 12, 17, tzinfo=UTC),
        search_traces=(SimpleNamespace(claim_text="forecast", direction="neutral", sources=()),),
    )

    rendered = asyncio.run(format_ai_report(report, None))

    assert rendered.startswith("<b>Openvence</b>")
    assert "<b>Проверка утверждений</b>" in rendered
    assert "будущий исход пока нельзя проверить" in rendered
    assert "BM25" not in rendered
    assert "ПОИСК ПО ТЕЗИСАМ" not in rendered
    assert "СВЯЗИ МЕЖДУ ИСТОЧНИКАМИ" not in rendered
    assert "Ледяной дождь обрушится завтра на Москву" in rendered


def test_check_errors_use_the_same_canonical_report_structure() -> None:
    rendered = render_check_error("Временная техническая ошибка.")

    assert rendered.startswith("<b>Openvence</b>")
    assert "Нельзя проверить" in rendered
    assert "<b>Проверка утверждений</b>" in rendered
    assert "Временная техническая ошибка." in rendered


def test_empty_synthesis_does_not_return_a_bare_header() -> None:
    synthesis = FactCheckSynthesis(findings=(), model="test-model")

    rendered = render_fact_check_synthesis(synthesis)

    assert rendered.startswith("<b>Openvence</b>")
    assert "Нельзя проверить" in rendered
    assert "<b>Проверка утверждений</b>" in rendered


def test_ai_synthesis_failure_does_not_expose_internal_research_report() -> None:
    class BrokenFactChecker:
        async def assess(self, *args, **kwargs):
            raise RuntimeError("provider details must remain internal")

    report = ResearchReport(
        submitted_text="A factual claim happened.",
        status="sources_found",
        claims=(
            Claim(
                text="A factual claim happened.",
                kind=ClaimKind.FACTUAL,
                checkable=True,
                note="Candidate factual claim.",
            ),
        ),
        candidate_passages=(SimpleNamespace(),),
        checked_at=datetime(2026, 12, 17, tzinfo=UTC),
        search_traces=(SimpleNamespace(claim_text="claim", direction="neutral", sources=()),),
    )

    rendered = asyncio.run(format_ai_report(report, BrokenFactChecker()))

    assert rendered.startswith("<b>Openvence</b>")
    assert "<b>Проверка утверждений</b>" in rendered
    assert "временной технической ошибки" in rendered
    assert "ПОИСК ПО ТЕЗИСАМ" not in rendered
    assert "provider details must remain internal" not in rendered
