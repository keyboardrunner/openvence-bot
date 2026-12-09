"""Conservative, explainable first-pass assessment of claim/passages.

This is a deterministic heuristic, not semantic reasoning or a truth detector.
It abstains when numbers, named entities, attribution, or uncertainty cues
make a lexical match unsafe to interpret.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from openvence.processing.claims import Claim
from openvence.processing.evidence import CandidatePassage
from openvence.processing.ranking import tokenize

_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
_NUMBER_RE = re.compile(r"(?<!\w)\d+(?:[.,]\d+)?%?(?!\w)")
_PROPER_NAME_RE = re.compile(r"\b[A-ZА-ЯЁ][a-zа-яё]+|[A-ZА-ЯЁ]{2,}\b")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+|\n+")
_NEGATORS = frozenset({"не", "нет", "ни", "никогда", "not", "no", "never", "without", "без"})
_NON_LITERAL_NEGATION = re.compile(
    r"\b(?:not only|not necessarily|not impossible|not uncommon|"
    r"не только|не обязательно|не невозможно)\b",
    re.IGNORECASE,
)
_ATTRIBUTION_OR_HEDGE = re.compile(
    r"\b(?:according to|reportedly|allegedly|claimed|claims|said|says|"
    r"may|might|could|possibly|perhaps|unverified|not verified|"
    r"по словам|сообщил|сообщила|заявил|заявила|утверждает|якобы|"
    r"возможно|вероятно|не подтвержден[аоы]?)\b",
    re.IGNORECASE,
)
_IGNORED_NAME_TOKENS = frozenset(
    {"the", "a", "an", "this", "that", "these", "those", "и", "в", "на", "при", "это"}
)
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
    method: str = "deterministic_heuristic_v2"


def assess_passages(
    claims: tuple[Claim, ...],
    passages: tuple[CandidatePassage, ...],
) -> tuple[PassageAssessment, ...]:
    """Assess each candidate passage against its exact associated claim.

    Supports/contradicts require strong lexical overlap and compatible critical
    details. Negation is compared only when it directly precedes a shared term.
    All uncertain cases abstain rather than being treated as support.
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

        reason = _critical_mismatch(claim.text, best_sentence)
        if reason is None and _NON_LITERAL_NEGATION.search(claim.text + " " + best_sentence):
            reason = (
                "Обнаружена конструкция с возможным двойным/ограничительным отрицанием; "
                "простая проверка полярности здесь ненадёжна."
            )
        if reason is None and _ATTRIBUTION_OR_HEDGE.search(best_sentence):
            reason = (
                "Фрагмент содержит атрибуцию, оговорку или маркер неопределённости; "
                "он не подтверждает событие напрямую."
            )
        if reason is not None:
            label = AssessmentLabel.INCONCLUSIVE
            rationale = reason
        elif best_coverage >= _DIRECT_COVERAGE:
            claim_negation = _negated_shared_terms(claim.text, claim_terms)
            passage_negation = _negated_shared_terms(best_sentence, claim_terms)
            if claim_negation != passage_negation:
                label = AssessmentLabel.CONTRADICTS
                rationale = (
                    "Высокое лексическое совпадение; явное отрицание непосредственно "
                    "относится к общему слову действия/содержания. Это предварительный "
                    "сигнал, а не окончательное опровержение."
                )
            else:
                label = AssessmentLabel.SUPPORTS
                rationale = (
                    "Высокое лексическое совпадение и совпадающие простые маркеры "
                    "отрицания. Это предварительный сигнал, а не подтверждение истинности."
                )
        elif best_coverage >= _CONTEXT_COVERAGE:
            label = AssessmentLabel.CONTEXT
            rationale = (
                "Фрагмент тематически связан с тезисом, но прямого соответствия "
                "недостаточно для поддержки или противоречия."
            )
        else:
            label = AssessmentLabel.INCONCLUSIVE
            rationale = "Недостаточно лексической связи с тезисом, чтобы определить роль фрагмента."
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


def _critical_mismatch(claim: str, sentence: str) -> str | None:
    claim_numbers = set(_NUMBER_RE.findall(claim))
    passage_numbers = set(_NUMBER_RE.findall(sentence))
    if claim_numbers != passage_numbers and (claim_numbers or passage_numbers):
        return (
            "Числа или числовые значения в тезисе и фрагменте различаются "
            "либо представлены не полностью; автоматическая оценка воздерживается."
        )

    claim_names = _proper_names(claim)
    passage_names = _proper_names(sentence)
    if claim_names and passage_names and not claim_names.intersection(passage_names):
        return (
            "Имена собственные в тезисе и фрагменте не совпадают; возможна подмена "
            "субъекта или места."
        )
    return None


def _proper_names(value: str) -> set[str]:
    names: set[str] = set()
    for match in _PROPER_NAME_RE.finditer(value):
        prefix = value[: match.start()]
        if not prefix or prefix.rstrip().endswith((".", "!", "?", "…")):
            continue
        name = match.group().casefold()
        if name not in _IGNORED_NAME_TOKENS:
            names.add(name)
    return names


def _negated_shared_terms(value: str, shared_terms: set[str]) -> set[str]:
    tokens = [token.casefold() for token in _TOKEN_RE.findall(value)]
    return {
        tokens[index + 1]
        for index, token in enumerate(tokens[:-1])
        if token in _NEGATORS and tokens[index + 1] in shared_terms
    }
