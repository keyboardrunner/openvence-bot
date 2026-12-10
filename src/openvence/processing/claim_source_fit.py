"""Claim-scoped source relevance and cautious primary-record candidacy.

A document type is not enough to establish that a source is primary for a
specific claim. This module combines the claim's retrieved passage overlap
with observable source-type signals and critical numeric details. It never
asserts truth, source quality, or actual independence.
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


@dataclass(frozen=True)
class ClaimSourceFit:
    """A claim-specific source-role candidate with transparent signals."""

    claim_text: str
    source_url: str
    source_category: str
    role: str
    lexical_coverage: float
    numeric_details_match: bool
    explanation: str


def assess_claim_source_fit(
    claims: tuple[Claim, ...] | list[Claim],
    pages: tuple[PageDocument, ...] | list[PageDocument],
    passage_assessments: tuple[PassageAssessment, ...] | list[PassageAssessment],
) -> tuple[ClaimSourceFit, ...]:
    """Estimate each retrieved page's role separately for every checkable claim.

    A potential primary-record candidate requires both a document-like source
    type and a high-overlap retrieved passage with compatible numeric details.
    Causal claims are routed to research-evidence candidates rather than being
    labelled as primary records by this lexical heuristic.
    """
    if not claims or not pages:
        return ()

    output: list[ClaimSourceFit] = []
    for claim in claims:
        if not claim.checkable:
            continue
        claim_numbers = set(_NUMBER.findall(claim.text))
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
            coverage = max(
                (item.lexical_coverage for item in matching_assessments),
                default=_text_coverage(claim.text, page.text),
            )
            page_numbers = set(_NUMBER.findall(page.text))
            numeric_match = not claim_numbers or claim_numbers.issubset(page_numbers)

            if coverage >= 0.62 and not numeric_match:
                role = "critical_detail_mismatch"
                explanation = (
                    "Текст похож на тезис, но числовые детали не совпадают; "
                    "нельзя считать страницу подходящим первичным кандидатом."
                )
            elif (
                category in _PRIMARY_TYPES
                and coverage >= 0.62
                and numeric_match
                and claim.kind == ClaimKind.CAUSAL
            ):
                role = "research_evidence_candidate"
                explanation = (
                    "Есть тематически подходящий исследовательский материал, "
                    "но причинность требует оценки дизайна, методологии "
                    "и альтернативных объяснений."
                )
            elif category in _PRIMARY_TYPES and coverage >= 0.62 and numeric_match:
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
                    explanation=explanation,
                )
            )
    return tuple(output)


def _text_coverage(claim_text: str, page_text: str) -> float:
    claim_terms = set(tokenize(claim_text))
    if not claim_terms:
        return 0.0
    page_terms = set(tokenize(page_text))
    return len(claim_terms & page_terms) / len(claim_terms)
