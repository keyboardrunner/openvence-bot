from openvence.processing.assessment import AssessmentLabel, PassageAssessment
from openvence.processing.claim_source_fit import assess_claim_source_fit
from openvence.processing.claims import Claim, ClaimKind
from openvence.processing.evidence import CandidatePassage
from openvence.providers.web.page_fetcher import PageDocument


def _page(
    url: str,
    title: str,
    text: str,
    *,
    authors: tuple[str, ...] = (),
    published_at: str | None = None,
) -> PageDocument:
    return PageDocument(
        requested_url=url,
        final_url=url,
        status_code=200,
        content_type="text/html",
        title=title,
        text=text,
        authors=authors,
        published_at=published_at,
    )


def _assessment(
    claim: Claim,
    page: PageDocument,
    text: str,
    coverage: float = 0.8,
) -> PassageAssessment:
    passage = CandidatePassage(
        claim_text=claim.text,
        text=text,
        requested_url=page.requested_url,
        final_url=page.final_url,
        page_title=page.title,
        publisher=page.publisher,
        authors=page.authors,
        published_at=page.published_at,
        start_offset=0,
        end_offset=len(text),
        relevance_score=coverage,
    )
    return PassageAssessment(
        claim_text=claim.text,
        passage=passage,
        label=AssessmentLabel.INCONCLUSIVE,
        rationale="test",
        lexical_coverage=coverage,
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
    assert fit.temporal_scope_match is False


def test_irrelevant_page_numbers_cannot_override_selected_passage_mismatch() -> None:
    claim = Claim(
        "The city recorded 120 cases in March 2025.",
        ClaimKind.FACTUAL,
        True,
        "test",
    )
    page = _page(
        "https://data.example.gov/dataset/cases",
        "Monthly cases dataset",
        "The city recorded 80 cases in March 2024. Dataset identifier: 120. Updated 2025.",
    )
    passage = _assessment(claim, page, "The city recorded 80 cases in March 2024.")

    fit = assess_claim_source_fit((claim,), (page,), (passage,))[0]

    assert fit.role == "critical_detail_mismatch"
    assert fit.numeric_details_match is False
    assert fit.temporal_scope_match is False


def test_population_mismatch_is_reported_as_scope_mismatch() -> None:
    claim = Claim(
        "The study surveyed 500 children in the region.",
        ClaimKind.FACTUAL,
        True,
        "test",
    )
    page = _page(
        "https://data.example.gov/dataset/study",
        "Study dataset",
        "The study surveyed 500 adults in the region. Dataset observations.",
    )
    passage = _assessment(claim, page, page.text)

    fit = assess_claim_source_fit((claim,), (page,), (passage,))[0]

    assert fit.population_scope_match is False
    assert fit.role == "critical_detail_mismatch"


def test_missing_scope_information_remains_unknown_not_mismatch() -> None:
    claim = Claim(
        "The city recorded 120 cases in March 2025 among children.",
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

    assert fit.numeric_details_match is True
    assert fit.temporal_scope_match is None
    assert fit.population_scope_match is None
    assert fit.role == "potential_primary_record"


def test_methodology_and_publisher_metadata_are_reported_as_signals() -> None:
    claim = Claim(
        "The study surveyed 500 adults in 2025.",
        ClaimKind.FACTUAL,
        True,
        "test",
    )
    page = _page(
        "https://data.example.gov/dataset/survey",
        "Survey dataset",
        "The study surveyed 500 adults in 2025. Sample size n=500; "
        "95% confidence interval. Dataset observations.",
        authors=("Research Unit",),
        published_at="2025-10-01T10:00:00Z",
    )

    fit = assess_claim_source_fit((claim,), (page,), ())[0]

    assert "sample_size" in fit.methodology_signals
    assert "confidence_interval" in fit.methodology_signals
    assert fit.author_metadata_present is True
    assert fit.publication_date_present is True


def test_explicit_geography_mismatch_is_reported() -> None:
    claim = Claim("The survey covered residents in Germany.", ClaimKind.FACTUAL, True, "test")
    page = _page(
        "https://data.example.gov/survey",
        "Survey results",
        "The survey covered residents in France. Survey dataset.",
    )

    fit = assess_claim_source_fit((claim,), (page,), ())[0]

    assert fit.geographic_scope_match is False
    assert fit.role == "critical_detail_mismatch"


def test_geography_scope_matches_across_english_and_russian_aliases() -> None:
    claim = Claim("The survey covered residents in Germany.", ClaimKind.FACTUAL, True, "test")
    page = _page(
        "https://data.example.gov/survey",
        "Survey results",
        "Опрос охватывал жителей Германии. Survey dataset.",
    )

    fit = assess_claim_source_fit((claim,), (page,), ())[0]

    assert fit.geographic_scope_match is True


def test_missing_geography_and_design_markers_remain_unknown() -> None:
    claim = Claim(
        "The study in Germany was a randomized controlled trial.",
        ClaimKind.FACTUAL,
        True,
        "test",
    )
    page = _page(
        "https://data.example.gov/study",
        "Study report",
        "The study reported outcomes among participants. Research publication.",
    )

    fit = assess_claim_source_fit((claim,), (page,), ())[0]

    assert fit.geographic_scope_match is None
    assert fit.study_design_match is None


def test_conflicting_explicit_study_designs_are_flagged() -> None:
    claim = Claim(
        "The observational study found an association.",
        ClaimKind.FACTUAL,
        True,
        "test",
    )
    page = _page(
        "https://data.example.gov/study",
        "Study report",
        "The randomized controlled trial found an association. Research publication.",
    )

    fit = assess_claim_source_fit((claim,), (page,), ())[0]

    assert fit.study_design_match is False
    assert fit.role == "critical_detail_mismatch"



def test_explicit_sample_size_mismatch_is_reported() -> None:
    claim = Claim(
        "The survey used a sample of 500 participants.",
        ClaimKind.FACTUAL,
        True,
        "test",
    )
    page = _page(
        "https://data.example.gov/survey",
        "Survey results",
        "The survey used a sample of 1200 participants. Survey dataset.",
    )

    fit = assess_claim_source_fit((claim,), (page,), ())[0]

    assert fit.sample_size_match is False
    assert fit.role == "critical_detail_mismatch"


def test_sample_size_matches_between_english_and_russian_notation() -> None:
    claim = Claim(
        "The study included 500 participants.",
        ClaimKind.FACTUAL,
        True,
        "test",
    )
    page = _page(
        "https://data.example.gov/study",
        "Study report",
        "В исследовании участвовали 500 человек. Размер выборки составил 500.",
    )

    fit = assess_claim_source_fit((claim,), (page,), ())[0]

    assert fit.sample_size_match is True


def test_missing_sample_size_remains_unknown() -> None:
    claim = Claim(
        "The survey used a sample of 500 participants.",
        ClaimKind.FACTUAL,
        True,
        "test",
    )
    page = _page(
        "https://data.example.gov/survey",
        "Survey results",
        "The survey collected responses from adult residents. Survey dataset.",
    )

    fit = assess_claim_source_fit((claim,), (page,), ())[0]

    assert fit.sample_size_match is None


def test_explicit_data_collection_method_mismatch_is_reported() -> None:
    claim = Claim(
        "The study collected data through an online survey.",
        ClaimKind.FACTUAL,
        True,
        "test",
    )
    page = _page(
        "https://data.example.gov/study",
        "Study report",
        "The study collected data through in-depth interviews. Research publication.",
    )

    fit = assess_claim_source_fit((claim,), (page,), ())[0]

    assert fit.data_collection_method_match is False
    assert fit.role == "critical_detail_mismatch"


def test_data_collection_method_matches_across_english_and_russian() -> None:
    claim = Claim(
        "The study collected data through interviews.",
        ClaimKind.FACTUAL,
        True,
        "test",
    )
    page = _page(
        "https://data.example.gov/study",
        "Study report",
        "Данные были собраны методом интервью. Research publication.",
    )

    fit = assess_claim_source_fit((claim,), (page,), ())[0]

    assert fit.data_collection_method_match is True


def test_missing_data_collection_method_remains_unknown() -> None:
    claim = Claim(
        "The study collected data through an online survey.",
        ClaimKind.FACTUAL,
        True,
        "test",
    )
    page = _page(
        "https://data.example.gov/study",
        "Study report",
        "The report summarizes findings from adult participants. Research publication.",
    )

    fit = assess_claim_source_fit((claim,), (page,), ())[0]

    assert fit.data_collection_method_match is None
