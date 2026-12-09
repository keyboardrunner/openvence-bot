"""Conservative, explainable first-pass assessment of claim/passages.

This is a deterministic heuristic, not semantic reasoning or a truth detector.
It only makes a narrow polarity comparison when lexical overlap is strong.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from openvence.processing.claims import Claim
from openvence.processing.evidence import CandidatePassage
from openvence.processing.ranking import tokenize

_NEGATION = re.compile(
    r"\b(?:не|нет|ни|без|никогда|отрицает|опровергает|"
    r"not|no|never|neither|denies|denied|didn't|doesn't|wasn't|weren't|isn't|aren't)\b",
    re.IGNORECASE,
)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+|\n+")
_DIRECT_COVERAGE = 0.62
_CONTEXT_COVERAGE = 0.25


class AssessmentLabel(StrEnum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    CONTEXT = "context"
    INCONCLUSIVE = "inconclusive"


@dataclass(frozen=True)
class PassageAssessment:
    """One claim-to-passage assessment with a human-readable rationale."""

    claim_text: str
    passage: CandidatePassage
    label: AssessmentLabel
    rationale: str
    lexical_coverage: float
    method: str = "deterministic_heuristic_v1"


def assess_passages(
    claims: tuple[Claim, ...],
    passages: tuple[CandidatePassage, ...],
) -> tuple[PassageAssessment, ...]:
    """Assess each candidate passage against its exact associated claim.

    Supports/contradicts are emitted only for strong lexical overlap and an
    explicit, detectable polarity match/mismatch. All other cases abstain to
    context or inconclusive. The heuristic cannot resolve paraphrases,
    complex negation, sarcasm, attribution, or factual correctness.
    """
    claims_by_text = {claim.text: claim for claim in claims}
    output: list[PassageAssessment] = []
    for passage in passages:
        claim = claims_by_text.get(passage.claim_text)
        if claim is None or not claim.checkable:
            continue
        claim_terms = set(tokenize(claim.text))
        if not claim_terms:
            output.append(
                PassageAssessment(
                    claim_text=passage.claim_text,
                    passage=passage,
                    label=AssessmentLabel.INCONCLUSIVE,
                    rationale="Не удалось выделить содержательные слова для сравнения.",
                    lexical_coverage=0.0,
                )
            )
            continue

        best_sentence = ""
        best_coverage = 0.0
        for sentence in _SENTENCE_SPLIT.split(passage.text):
            terms = set(tokenize(sentence))
            coverage = len(claim_terms & terms) / len(claim_terms)
            if coverage > best_coverage:
                best_sentence = sentence
                best_coverage = coverage

        claim_negated = bool(_NEGATION.search(claim.text))
        passage_negated = bool(_NEGATION.search(best_sentence))
        if best_coverage >= _DIRECT_COVERAGE and claim_negated != passage_negated:
            label = AssessmentLabel.CONTRADICTS
            rationale = (
                "Высокое лексическое совпадение и различие явной отрицательной полярности. "
                "Это предварительный сигнал; область действия отрицания требует проверки."
            )
        elif best_coverage >= _DIRECT_COVERAGE and claim_negated == passage_negated:
            label = AssessmentLabel.SUPPORTS
            rationale = (
                "Высокое лексическое совпадение и одинаковая явная полярность. "
                "Это предварительный сигнал, а не подтверждение фактической истинности."
            )
        elif best_coverage >= _CONTEXT_COVERAGE:
            label = AssessmentLabel.CONTEXT
            rationale = (
                "Фрагмент тематически связан с тезисом, но прямого соответствия "
                "недостаточно для поддержки или противоречия."
            )
        else:
            label = AssessmentLabel.INCONCLUSIVE
            rationale = (
                "Недостаточно лексической связи с тезисом, чтобы определить роль фрагмента."
            )
        output.append(
            PassageAssessment(
                claim_text=passage.claim_text,
                passage=passage,
                label=label,
                rationale=rationale,
                lexical_coverage=best_coverage,
            )
        )
    return tuple(output)
