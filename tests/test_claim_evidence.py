from openvence.processing.assessment import AssessmentLabel, PassageAssessment
from openvence.processing.claim_evidence import summarize_claim_evidence
from openvence.processing.claim_source_fit import ClaimSourceFit
from openvence.processing.claims import Claim, ClaimKind
from openvence.processing.evidence import CandidatePassage
from openvence.processing.provenance import ProvenanceLink
from openvence.processing.semantic_assessment import SemanticLabel, SemanticPassageAssessment


def _claim() -> Claim:
    return Claim("The city approved the plan.", ClaimKind.FACTUAL, True, "test")


def _passage(url: str, text: str, start: int = 0) -> CandidatePassage:
    return CandidatePassage(
        claim_text=_claim().text,
        text=text,
        requested_url=url,
        final_url=url,
        page_title="Test article",
        publisher="Test publisher",
        authors=(),
        published_at=None,
        start_offset=start,
        end_offset=start + len(text),
        relevance_score=0.8,
    )


def _assessment(passage: CandidatePassage, label: AssessmentLabel) -> PassageAssessment:
    return PassageAssessment(
        claim_text=passage.claim_text,
        passage=passage,
        label=label,
        rationale="heuristic rationale",
        lexical_coverage=0.8,
    )


def test_counts_unique_urls_not_multiple_passages() -> None:
    first = _passage("https://news.example/story", "The city approved the plan.")
    second = _passage("https://news.example/story", "The city approved it.")
    other = _passage("https://other.example/story", "The city approved the plan.")
    summaries = summarize_claim_evidence(
        (_claim(),),
        (
            _assessment(first, AssessmentLabel.SUPPORTS),
            _assessment(second, AssessmentLabel.SUPPORTS),
            _assessment(other, AssessmentLabel.SUPPORTS),
        ),
    )
    summary = summaries[0]
    assert summary.distinct_sources == 2
    assert summary.supports == 2
    assert summary.contradicts == 0


def test_conflicting_passages_from_same_url_collapse_to_inconclusive() -> None:
    first = _passage("https://news.example/story", "The city approved the plan.")
    second = _passage("https://news.example/story", "The city did not approve the plan.")
    summary = summarize_claim_evidence(
        (_claim(),),
        (
            _assessment(first, AssessmentLabel.SUPPORTS),
            _assessment(second, AssessmentLabel.CONTRADICTS),
        ),
    )[0]
    assert summary.distinct_sources == 1
    assert summary.supports == 0
    assert summary.contradicts == 0
    assert summary.inconclusive == 1
    assert summary.same_source_conflicts == 1


def test_semantic_assessment_replaces_heuristic_for_same_passage() -> None:
    passage = _passage("https://news.example/story", "The city approved the plan.")
    semantic = SemanticPassageAssessment(
        claim_text=_claim().text,
        passage=passage,
        label=SemanticLabel.CONTEXT,
        quote=passage.text,
        quote_start=0,
        quote_end=len(passage.text),
        rationale="The passage only describes a proposal.",
        confidence="medium",
    )
    summary = summarize_claim_evidence(
        (_claim(),),
        (_assessment(passage, AssessmentLabel.SUPPORTS),),
        (semantic,),
    )[0]
    assert summary.context == 1
    assert summary.supports == 0


def test_non_checkable_claims_are_not_summarized() -> None:
    claim = Claim("I love this city.", ClaimKind.OPINION, False, "opinion")
    assert summarize_claim_evidence((claim,), ()) == ()


def test_near_duplicate_urls_collapse_to_one_origin_group() -> None:
    first_url = "https://wire.example/story"
    second_url = "https://paper.example/reprint"
    first = _passage(first_url, "The city approved the plan.")
    second = _passage(second_url, "The city approved the plan.")
    link = ProvenanceLink(
        left_url=first_url,
        right_url=second_url,
        relation="near_duplicate_content",
        explanation="Near-duplicate text.",
    )

    summary = summarize_claim_evidence(
        (_claim(),),
        (
            _assessment(first, AssessmentLabel.SUPPORTS),
            _assessment(second, AssessmentLabel.SUPPORTS),
        ),
        provenance_links=(link,),
    )[0]

    assert summary.distinct_sources == 2
    assert summary.supports == 2
    assert summary.distinct_origin_groups == 1
    assert summary.origin_group_supports == 1
    assert summary.origin_groups[0].source_urls == tuple(sorted((first_url, second_url)))


def test_conflicting_signals_inside_shared_origin_group_become_inconclusive() -> None:
    first_url = "https://wire.example/story"
    second_url = "https://paper.example/reprint"
    first = _passage(first_url, "The city approved the plan.")
    second = _passage(second_url, "The city did not approve the plan.")
    link = ProvenanceLink(
        left_url=first_url,
        right_url=second_url,
        relation="near_duplicate_content",
        explanation="Near-duplicate text.",
    )

    summary = summarize_claim_evidence(
        (_claim(),),
        (
            _assessment(first, AssessmentLabel.SUPPORTS),
            _assessment(second, AssessmentLabel.CONTRADICTS),
        ),
        provenance_links=(link,),
    )[0]

    assert summary.supports == 1
    assert summary.contradicts == 1
    assert summary.origin_group_supports == 0
    assert summary.origin_group_contradicts == 0
    assert summary.origin_group_inconclusive == 1
    assert summary.origin_groups[0].conflict is True


def test_weak_provenance_relationships_do_not_merge_origin_groups() -> None:
    first_url = "https://one.example/story"
    second_url = "https://two.example/story"
    first = _passage(first_url, "The city approved the plan.")
    second = _passage(second_url, "The city approved the plan.")
    link = ProvenanceLink(
        left_url=first_url,
        right_url=second_url,
        relation="shared_cited_url",
        explanation="Both cite the same URL.",
    )

    summary = summarize_claim_evidence(
        (_claim(),),
        (
            _assessment(first, AssessmentLabel.SUPPORTS),
            _assessment(second, AssessmentLabel.SUPPORTS),
        ),
        provenance_links=(link,),
    )[0]

    assert summary.distinct_sources == 2
    assert summary.distinct_origin_groups == 2
    assert summary.origin_group_supports == 2


def test_flags_conflict_between_unlinked_groups_without_claiming_independence() -> None:
    support_url = "https://one.example/story"
    contradiction_url = "https://two.example/story"
    support = _passage(support_url, "The city approved the plan.")
    contradiction = _passage(contradiction_url, "The city did not approve the plan.")

    summary = summarize_claim_evidence(
        (_claim(),),
        (
            _assessment(support, AssessmentLabel.SUPPORTS),
            _assessment(contradiction, AssessmentLabel.CONTRADICTS),
        ),
    )[0]

    assert summary.has_cross_group_conflict is True
    assert summary.origin_group_supports == 1
    assert summary.origin_group_contradicts == 1


def test_same_origin_conflict_is_not_reported_as_cross_group_conflict() -> None:
    support_url = "https://wire.example/story"
    contradiction_url = "https://paper.example/reprint"
    support = _passage(support_url, "The city approved the plan.")
    contradiction = _passage(contradiction_url, "The city did not approve the plan.")
    link = ProvenanceLink(
        left_url=support_url,
        right_url=contradiction_url,
        relation="near_duplicate_content",
        explanation="Shared material candidate.",
    )

    summary = summarize_claim_evidence(
        (_claim(),),
        (
            _assessment(support, AssessmentLabel.SUPPORTS),
            _assessment(contradiction, AssessmentLabel.CONTRADICTS),
        ),
        provenance_links=(link,),
    )[0]

    assert summary.has_cross_group_conflict is False
    assert summary.origin_group_inconclusive == 1


def test_cross_group_conflict_describes_observed_scope_mismatch() -> None:
    support_url = "https://one.example/story"
    contradiction_url = "https://two.example/story"
    support = _passage(support_url, "The city approved the plan.")
    contradiction = _passage(contradiction_url, "The city did not approve the plan.")
    fits = (
        ClaimSourceFit(
            claim_text=_claim().text,
            source_url=support_url,
            source_category="official_document_candidate",
            role="potential_primary_record",
            lexical_coverage=0.8,
            numeric_details_match=True,
            temporal_scope_match=True,
            population_scope_match=None,
            methodology_signals=(),
            author_metadata_present=True,
            publication_date_present=True,
            explanation="Scope matches.",
        ),
        ClaimSourceFit(
            claim_text=_claim().text,
            source_url=contradiction_url,
            source_category="research_publication_candidate",
            role="research_evidence_candidate",
            lexical_coverage=0.8,
            numeric_details_match=True,
            temporal_scope_match=False,
            population_scope_match=None,
            geographic_scope_match=False,
            study_design_match=False,
            sample_size_match=False,
            data_collection_method_match=False,
            methodology_signals=("survey",),
            author_metadata_present=True,
            publication_date_present=True,
            explanation="Different period.",
        ),
    )

    summary = summarize_claim_evidence(
        (_claim(),),
        (
            _assessment(support, AssessmentLabel.SUPPORTS),
            _assessment(contradiction, AssessmentLabel.CONTRADICTS),
        ),
        claim_source_fits=fits,
    )[0]

    assert len(summary.conflicts) == 1
    assert summary.conflicts[0].mismatch_dimensions == (
        "период",
        "география",
        "дизайн исследования",
        "размер выборки",
        "метод сбора данных",
        "роль источника",
    )
    assert "а не его разрешение" in summary.conflicts[0].explanation


def test_cross_group_conflict_does_not_invent_scope_mismatch_when_unknown() -> None:
    support_url = "https://one.example/story"
    contradiction_url = "https://two.example/story"
    summary = summarize_claim_evidence(
        (_claim(),),
        (
            _assessment(
                _passage(support_url, "The city approved the plan."), AssessmentLabel.SUPPORTS
            ),
            _assessment(
                _passage(contradiction_url, "The city did not approve the plan."),
                AssessmentLabel.CONTRADICTS,
            ),
        ),
    )[0]

    assert len(summary.conflicts) == 1
    assert summary.conflicts[0].mismatch_dimensions == ()
    assert "Причина противоречия не установлена" in summary.conflicts[0].explanation
