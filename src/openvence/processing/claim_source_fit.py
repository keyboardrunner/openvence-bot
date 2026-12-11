"""Claim-scoped source relevance and cautious primary-record candidacy.

A document type is not enough to establish that a source is primary for a
specific claim. This module checks observable scope markers in the best
matching retrieved passage. These deterministic signals are triage hints,
not validation of source quality, methodology, truth, or independence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from openvence.processing.assessment import PassageAssessment
from openvence.processing.claims import Claim, ClaimKind
from openvence.processing.ranking import tokenize
from openvence.processing.source_types import classify_source
from openvence.providers.web.page_fetcher import PageDocument

_PRIMARY_TYPES = frozenset(
    {
        "dataset_candidate",
        "official_document_candidate",
        "research_publication_candidate",
    }
)
_NUMBER = re.compile(r"(?<!\w)\d+(?:[.,]\d+)?%?(?!\w)")
_YEAR = re.compile(r"\b(?:19|20|21)\d{2}\b")
_POPULATION_MARKERS = {
    "children": re.compile(
        r"\b(?:child(?:ren)?|kids?|minors?|under[- ]?18)\b|дет(?:и|ей|ям|ьми)|"
        r"несовершеннолетн(?:ие|их|им|ими)",
        re.IGNORECASE,
    ),
    "adults": re.compile(r"\b(?:adults?|over[- ]?18)\b|взросл(?:ые|ых|ым|ыми)", re.I),
    "women": re.compile(r"\b(?:women|woman|females?)\b|женщин(?:ы|а|у|ой|ам)", re.I),
    "men": re.compile(r"\b(?:men|man|males?)\b|мужчин(?:ы|а|у|ой|ам)", re.I),
    "patients": re.compile(r"\bpatients?\b|пациент(?:ы|ов|ам|ами)", re.I),
    "residents": re.compile(r"\b(?:residents?|inhabitants?)\b|жител(?:и|ей|ям)", re.I),
    "workers": re.compile(r"\bworkers?\b|работник(?:и|ов|ам)", re.I),
    "voters": re.compile(r"\bvoters?\b|избирател(?:и|ей|ям)", re.I),
    "students": re.compile(r"\bstudents?\b|студент(?:ы|ов|ам)", re.I),
    "households": re.compile(r"\bhouseholds?\b|домохозяйств(?:о|а|)", re.I),
}
_METHODOLOGY_MARKERS = {
    "randomized_or_controlled": re.compile(
        r"\b(?:randomi[sz]ed|random allocation|control group|controlled trial)\b|"
        r"рандомизир|контрольн(?:ая|ой) групп",
        re.I,
    ),
    "sample_size": re.compile(
        r"\b(?:sample size|participants?\s*\(?n\s*=|n\s*=\s*\d+)\b|"
        r"размер выборки|участник(?:ов|а)\s*[:=]",
        re.I,
    ),
    "confidence_interval": re.compile(
        r"\bconfidence interval\b|\b95\s*%\s*CI\b|доверительн(?:ый|ого) интервал",
        re.I,
    ),
    "systematic_review": re.compile(
        r"\bsystematic review\b|\bmeta[- ]analysis\b|систематическ(?:ий|ого) обзор|метаанализ",
        re.I,
    ),
    "survey": re.compile(r"\bsurvey(?:ed)?\b|опрос(?:а|ов|е)?", re.I),
    "methodology": re.compile(r"\bmethodolog(?:y|ical)\b|методолог(?:ия|ии|ию)", re.I),
}


@dataclass(frozen=True)
class ClaimSourceFit:
    """A claim-specific source-role candidate with transparent signals."""

    claim_text: str
    source_url: str
    source_category: str
    role: str
    lexical_coverage: float
    numeric_details_match: bool | None
    temporal_scope_match: bool | None
    population_scope_match: bool | None
    methodology_signals: tuple[str, ...]
    author_metadata_present: bool
    publication_date_present: bool
    explanation: str


def assess_claim_source_fit(
    claims: tuple[Claim, ...] | list[Claim],
    pages: tuple[PageDocument, ...] | list[PageDocument],
    passage_assessments: tuple[PassageAssessment, ...] | list[PassageAssessment],
) -> tuple[ClaimSourceFit, ...]:
    """Estimate each retrieved page's role separately for every checkable claim.

    A potential primary-record candidate requires a document-like source type,
    a high-overlap passage, and no explicit numeric, period, or population
    mismatch. Missing scope information remains unknown, not a mismatch.
    Causal claims are routed to research-evidence candidates. Methodology and
    author/date fields are reported as observable signals only.
    """
    if not claims or not pages:
        return ()

    output: list[ClaimSourceFit] = []
    for claim in claims:
        if not claim.checkable:
            continue
        for page in pages:
            category = classify_source(
                url=page.final_url,
                title=page.title or "",
                publisher=page.publisher,
                text=page.text,
            ).category
            matching_assessments = [
                item
                for item in passage_assessments
                if item.claim_text == claim.text
                and (
                    item.passage.final_url == page.final_url
                    or item.passage.requested_url == page.requested_url
                )
            ]
            best_assessment = max(
                matching_assessments,
                key=lambda item: item.lexical_coverage,
                default=None,
            )
            evidence_text = best_assessment.passage.text if best_assessment else page.text
            coverage = (
                best_assessment.lexical_coverage
                if best_assessment
                else _text_coverage(claim.text, evidence_text)
            )
            numeric_match = _compare_numeric_details(claim.text, evidence_text)
            temporal_match = _compare_year_scope(claim.text, evidence_text)
            population_match = _compare_population_scope(claim.text, evidence_text)
            methodology_signals = tuple(
                marker
                for marker, pattern in _METHODOLOGY_MARKERS.items()
                if pattern.search(evidence_text)
            )
            mismatches = [
                label
                for label, matched in (
                    ("числа/единицы", numeric_match),
                    ("период", temporal_match),
                    ("популяция", population_match),
                )
                if matched is False
            ]

            if coverage >= 0.45 and mismatches:
                role = "critical_detail_mismatch"
                explanation = (
                    "В наиболее подходящем фрагменте есть явное несовпадение "
                    f"критических деталей: {', '.join(mismatches)}. "
                    "Это сигнал не переносить вывод на данный тезис."
                )
            elif category in _PRIMARY_TYPES and coverage >= 0.62 and claim.kind == ClaimKind.CAUSAL:
                role = "research_evidence_candidate"
                explanation = (
                    "Есть тематически подходящий исследовательский материал, "
                    "но причинность требует оценки дизайна, методологии "
                    "и альтернативных объяснений."
                )
            elif category in _PRIMARY_TYPES and coverage >= 0.62:
                role = "potential_primary_record"
                explanation = (
                    "Тип материала и найденный фрагмент подходят этому тезису; "
                    "первичность, авторство данных и область применимости ещё не проверены."
                )
            elif coverage >= 0.45:
                role = "relevant_source"
                explanation = (
                    "Есть заметное текстовое совпадение, но данных недостаточно, "
                    "чтобы считать страницу первичным документом для этого тезиса."
                )
            elif coverage >= 0.20:
                role = "context_candidate"
                explanation = (
                    "Страница может давать контекст, но прямую связь с тезисом "
                    "не удалось установить."
                )
            else:
                role = "weak_claim_match"
                explanation = (
                    "Слабое совпадение с конкретным тезисом; общая релевантность "
                    "поискового результата не заменяет доказательство."
                )

            output.append(
                ClaimSourceFit(
                    claim_text=claim.text,
                    source_url=page.final_url,
                    source_category=category,
                    role=role,
                    lexical_coverage=coverage,
                    numeric_details_match=numeric_match,
                    temporal_scope_match=temporal_match,
                    population_scope_match=population_match,
                    methodology_signals=methodology_signals,
                    author_metadata_present=bool(page.authors),
                    publication_date_present=bool(page.published_at),
                    explanation=explanation,
                )
            )
    return tuple(output)


def _compare_numeric_details(claim_text: str, evidence_text: str) -> bool | None:
    claim_numbers = set(_NUMBER.findall(claim_text)) - set(_YEAR.findall(claim_text))
    evidence_numbers = set(_NUMBER.findall(evidence_text)) - set(_YEAR.findall(evidence_text))
    if not claim_numbers:
        return True
    if not evidence_numbers:
        return None

    claim_scales = _number_scale_pairs(claim_text)
    evidence_scales = _number_scale_pairs(evidence_text)
    for number, scale in claim_scales:
        conflicting_scales = {
            evidence_scale
            for evidence_number, evidence_scale in evidence_scales
            if evidence_number == number and evidence_scale != scale
        }
        if conflicting_scales:
            return False
    return claim_numbers.issubset(evidence_numbers)


def _number_scale_pairs(value: str) -> set[tuple[str, str]]:
    """Extract explicit number/scale pairs without guessing omitted units."""
    tokens = value.split()
    pairs: set[tuple[str, str]] = set()
    for index, token in enumerate(tokens):
        number_match = _NUMBER.fullmatch(token.strip(".,;:()[]{}"))
        if number_match is None:
            continue
        number = number_match.group()
        nearby = " ".join(tokens[index + 1 : index + 3])
        for scale, pattern in _SCALE_PATTERNS.items():
            if pattern.search(nearby):
                pairs.add((number, scale))
    return pairs


def _compare_year_scope(claim_text: str, evidence_text: str) -> bool | None:
    claim_years = set(_YEAR.findall(claim_text))
    evidence_years = set(_YEAR.findall(evidence_text))
    if not claim_years or not evidence_years:
        return None
    return bool(claim_years & evidence_years)


def _compare_population_scope(claim_text: str, evidence_text: str) -> bool | None:
    claim_groups = {
        group for group, pattern in _POPULATION_MARKERS.items() if pattern.search(claim_text)
    }
    evidence_groups = {
        group for group, pattern in _POPULATION_MARKERS.items() if pattern.search(evidence_text)
    }
    if not claim_groups or not evidence_groups:
        return None
    return claim_groups.issubset(evidence_groups)


def _text_coverage(claim_text: str, page_text: str) -> float:
    claim_terms = set(tokenize(claim_text))
    if not claim_terms:
        return 0.0
    page_terms = set(tokenize(page_text))
    return len(claim_terms & page_terms) / len(claim_terms)
