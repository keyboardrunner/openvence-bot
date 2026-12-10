from openvence.processing.claim_source_fit import assess_claim_source_fit
from openvence.processing.claims import Claim, ClaimKind
from openvence.providers.web.page_fetcher import PageDocument


def _page(url: str, title: str, text: str) -> PageDocument:
    return PageDocument(
        requested_url=url,
        final_url=url,
        status_code=200,
        content_type="text/html",
        title=title,
        text=text,
    )


def test_primary_record_candidate_is_scoped_to_matching_claim() -> None:
    claim = Claim(
        "The city recorded 120 cases in March.",
        ClaimKind.FACTUAL,
        True,
        "test",
    )
    page = _page(
        "https://data.example.gov/dataset/cases",
        "Monthly cases dataset",
        "The city recorded 120 cases in March. Dataset observations by month.",
    )

    fit = assess_claim_source_fit((claim,), (page,), ())[0]

    assert fit.role == "potential_primary_record"
    assert fit.source_category == "dataset_candidate"
    assert fit.numeric_details_match is True


def test_numeric_mismatch_blocks_primary_candidate() -> None:
    claim = Claim(
        "The city recorded 120 cases in March.",
        ClaimKind.FACTUAL,
        True,
        "test",
    )
    page = _page(
        "https://data.example.gov/dataset/cases",
        "Monthly cases dataset",
        "The city recorded 80 cases in March. Dataset observations by month.",
    )

    fit = assess_claim_source_fit((claim,), (page,), ())[0]

    assert fit.role == "critical_detail_mismatch"
    assert fit.numeric_details_match is False


def test_causal_claim_routes_research_to_evidence_candidate_not_primary_record() -> None:
    claim = Claim(
        "The intervention reduced hospital admissions by 20 percent.",
        ClaimKind.CAUSAL,
        True,
        "test",
    )
    page = _page(
        "https://doi.org/10.1000/example",
        "Research study on intervention outcomes",
        "The intervention reduced hospital admissions by 20 percent. "
        "This research study reports the measured outcomes.",
    )

    fit = assess_claim_source_fit((claim,), (page,), ())[0]

    assert fit.role == "research_evidence_candidate"


def test_relevant_news_article_is_not_promoted_to_primary_record() -> None:
    claim = Claim(
        "The city recorded 120 cases in March.",
        ClaimKind.FACTUAL,
        True,
        "test",
    )
    page = _page(
        "https://news.example/story",
        "City records 120 cases in March",
        "The city recorded 120 cases in March, according to officials.",
    )

    fit = assess_claim_source_fit((claim,), (page,), ())[0]

    assert fit.role == "relevant_source"
    assert fit.source_category == "unknown"


def test_non_checkable_claims_are_skipped() -> None:
    claim = Claim("This is the best policy.", ClaimKind.OPINION, False, "test")
    page = _page(
        "https://data.example.gov/dataset/cases",
        "Cases dataset",
        "This dataset contains case totals.",
    )

    assert assess_claim_source_fit((claim,), (page,), ()) == ()


def test_all_claim_numbers_must_be_present_in_source() -> None:
    claim = Claim(
        "The city recorded 120 cases in March 2025.",
        ClaimKind.FACTUAL,
        True,
        "test",
    )
    page = _page(
        "https://data.example.gov/dataset/cases",
        "Monthly cases dataset",
        "The city recorded 120 cases in March 2024. Dataset observations by month.",
    )

    fit = assess_claim_source_fit((claim,), (page,), ())[0]

    assert fit.role == "critical_detail_mismatch"
