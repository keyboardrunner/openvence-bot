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
_GEOGRAPHY_MARKERS = {
    "Russia": re.compile(r"\b(?:Russia|Russian Federation)\b|\bРосс(?:ия|ии|ию|ией)\b", re.I),
    "Ukraine": re.compile(r"\bUkraine\b|\bУкраин(?:а|ы|е|у|ой)\b", re.I),
    "United States": re.compile(r"\b(?:United States|USA|U\.S\.)\b|\bСША\b", re.I),
    "United Kingdom": re.compile(
        r"\b(?:United Kingdom|UK|Britain|British)\b|\bВеликобритани[яи]\b", re.I
    ),
    "France": re.compile(r"\bFrance\b|\bФранци[яи]\b", re.I),
    "Germany": re.compile(r"\bGermany\b|\bГерман(?:ия|ии|ию)\b", re.I),
    "Italy": re.compile(r"\bItaly\b|\bИтали[яи]\b", re.I),
    "China": re.compile(r"\bChina\b|\bКита[йяею]\b", re.I),
    "India": re.compile(r"\bIndia\b|\bИнд(?:ия|ии|ию)\b", re.I),
    "Israel": re.compile(r"\bIsrael\b|\bИзраил(?:ь|я|е)\b", re.I),
    "Palestine": re.compile(r"\bPalestine\b|\bПалестин(?:а|ы|е)\b", re.I),
    "Iran": re.compile(r"\bIran\b|\bИран(?:а|е)?\b", re.I),
    "Japan": re.compile(r"\bJapan\b|\bЯпони[яи]\b", re.I),
    "Canada": re.compile(r"\bCanada\b|\bКанад(?:а|ы|е)\b", re.I),
    "Australia": re.compile(r"\bAustralia\b|\bАвстрали[яи]\b", re.I),
}
_STUDY_DESIGN_MARKERS = {
    "randomized_controlled": re.compile(
        r"\b(?:randomi[sz]ed controlled trial|RCT|random allocation)\b|"
        r"рандомизированн(?:ое|ого) контролируем(?:ое|ого) исследовани[ея]",
        re.I,
    ),
    "observational": re.compile(
        r"\bobservational study\b|\bнаблюдательн(?:ое|ого) исследовани[ея]", re.I
    ),
    "cohort": re.compile(r"\bcohort study\b|\bкогортн(?:ое|ого) исследовани[ея]", re.I),
    "case_control": re.compile(
        r"\bcase[- ]control study\b|\bисследовани[ея] случай[- ]контроль", re.I
    ),
    "cross_sectional": re.compile(
        r"\bcross[- ]sectional study\b|\bпоперечн(?:ое|ого) исследовани[ея]", re.I
    ),
    "systematic_review": re.compile(
        r"\bsystematic review\b|\bmeta[- ]analysis\b|систематическ(?:ий|ого) обзор|метаанализ",
        re.I,
    ),
    "qualitative": re.compile(
        r"\bqualitative study\b|\bкачественн(?:ое|ого) исследовани[ея]", re.I
    ),
}
_SAMPLE_SIZE_PATTERNS = (
    re.compile(r"\b(?:sample size|sample of|n\s*[=:])\s*(?:is\s*)?(\d{1,9})\b", re.I),
    re.compile(r"\b(\d{1,9})\s+participants?\b", re.I),
    re.compile(\n        r"(?:размер выборки|выборк[аи])\s*(?:составлял[аи]?|составил[аи]?|[:=]|из)?\s*(\d{1,9})",\n        re.I,\n    ),
    re.compile(r"\b(\d{1,9})\s+(?:участник(?:ов|а)|человек)\b", re.I),
)
_DATA_COLLECTION_METHODS = {
    "survey": re.compile(
        r"\b(?:survey|questionnaire|poll)\b|опросн(?:ый|ого) метод|анкетировани[ея]", re.I
    ),
    "interview": re.compile(r"\b(?:interviews?|in-depth interviews?)\b|интервью", re.I),
    "focus_group": re.compile(r"\bfocus groups?\b|фокус[- ]групп", re.I),
    "administrative_records": re.compile(
        r"\b(?:administrative records?|registry data|register data)\b|"
        r"административн(?:ые|ых) данн(?:ые|ых)|данн(?:ые|ых) реестр",
        re.I,
    ),
    "census": re.compile(r"\bcensus\b|перепис(?:ь|и населения)", re.I),
    "remote_sensing": re.compile(
        r"\b(?:remote sensing|satellite imagery)\b|"
        r"дистанционн(?:ое|ого) зондировани|спутников(?:ые|ых) снимк",
        re.I,
    ),
    "experiment": re.compile(
        r"\b(?:laboratory experiment|field experiment)\b|"
        r"лабораторн(?:ый|ого) эксперимент|полев(?:ой|ого) эксперимент",
        re.I,
    ),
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
    geographic_scope_match: bool | None = None
    study_design_match: bool | None = None
    sample_size_match: bool | None = None
    data_collection_method_match: bool | None = None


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
            geography_match = _compare_named_scope(claim.text, evidence_text, _GEOGRAPHY_MARKERS)
            study_design_match = _compare_named_scope(
                claim.text, evidence_text, _STUDY_DESIGN_MARKERS
            )
            sample_size_match = _compare_sample_size(claim.text, evidence_text)
            collection_method_match = _compare_named_scope(
                claim.text, evidence_text, _DATA_COLLECTION_METHODS
            )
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
                    ("география", geography_match),
                    ("дизайн исследования", study_design_match),
                    ("размер выборки", sample_size_match),
                    ("метод сбора данных", collection_method_match),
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
                    geographic_scope_match=geography_match,
                    study_design_match=study_design_match,
                    sample_size_match=sample_size_match,
                    data_collection_method_match=collection_method_match,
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
    return claim_numbers.issubset(evidence_numbers)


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


def _extract_sample_sizes(text: str) -> set[int]:
    values: set[int] = set()
    for pattern in _SAMPLE_SIZE_PATTERNS:
        values.update(int(value) for value in pattern.findall(text))
    return values


def _compare_sample_size(claim_text: str, evidence_text: str) -> bool | None:
    claim_sizes = _extract_sample_sizes(claim_text)
    evidence_sizes = _extract_sample_sizes(evidence_text)
    if not claim_sizes or not evidence_sizes:
        return None
    return bool(claim_sizes & evidence_sizes)


def _compare_named_scope(
    claim_text: str, evidence_text: str, markers: dict[str, re.Pattern[str]]
) -> bool | None:
    claim_scopes = {name for name, pattern in markers.items() if pattern.search(claim_text)}
    evidence_scopes = {name for name, pattern in markers.items() if pattern.search(evidence_text)}
    if not claim_scopes or not evidence_scopes:
        return None
    return bool(claim_scopes & evidence_scopes)


def _text_coverage(claim_text: str, page_text: str) -> float:
    claim_terms = set(tokenize(claim_text))
    if not claim_terms:
        return 0.0
    page_terms = set(tokenize(page_text))
    return len(claim_terms & page_terms) / len(claim_terms)
