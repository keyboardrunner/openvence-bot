from openvence.processing.assessment import AssessmentLabel, PassageAssessment
from openvence.processing.claim_evidence import summarize_claim_evidence
from openvence.processing.claims import Claim, ClaimKind
from openvence.processing.evidence import CandidatePassage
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
