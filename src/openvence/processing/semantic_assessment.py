"""Strictly validated semantic assessment contract for one claim/passage pair.

Model output is an interpretation candidate, never a source of evidence. Any
quoted evidence must be an exact substring of the retrieved passage. This
module does not synthesize claim-level verdicts or assess source independence.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from openvence.processing.evidence import CandidatePassage

MAX_CLAIM_CHARS = 500
MAX_PASSAGE_CHARS = 1_200
MAX_RATIONALE_CHARS = 600
MAX_RESPONSE_TOKENS = 700
_NUMBER_RE = re.compile(r"(?<!\w)\d+(?:[.,]\d+)?%?(?!\w)")


class SemanticLabel(StrEnum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    CONTEXT = "context"
    INCONCLUSIVE = "inconclusive"


class SemanticAssessmentError(RuntimeError):
    """The semantic assessment could not be validated safely."""


@dataclass(frozen=True)
class SemanticPassageAssessment:
    """A model interpretation tied to an exact source quote and passage offsets."""

    claim_text: str
    passage: CandidatePassage
    label: SemanticLabel
    quote: str
    quote_start: int
    quote_end: int
    rationale: str
    confidence: str
    method: str = "polza_semantic_candidate_v1"


class SemanticAssessor(Protocol):
    """Provider-neutral contract for optional semantic passage assessment."""

    async def assess(self, claim_text: str, passage: CandidatePassage) -> SemanticPassageAssessment:
        """Interpret one retrieved passage against one exact claim."""


def parse_semantic_assessment(
    payload: str,
    claim_text: str,
    passage: CandidatePassage,
) -> SemanticPassageAssessment:
    """Validate schema, exact quote provenance, and critical numeric details."""
    try:
        decoded = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise SemanticAssessmentError("semantic response was not valid JSON") from exc
    if not isinstance(decoded, dict):
        raise SemanticAssessmentError("semantic response must be a JSON object")
    try:
        label = SemanticLabel(decoded["label"])
    except (KeyError, ValueError, TypeError) as exc:
        raise SemanticAssessmentError("semantic response has an invalid label") from exc

    quote = decoded.get("quote")
    rationale = decoded.get("rationale")
    confidence = decoded.get("confidence")
    if (
        not isinstance(quote, str)
        or not isinstance(rationale, str)
        or not rationale.strip()
        or len(rationale) > MAX_RATIONALE_CHARS
        or not isinstance(confidence, str)
        or confidence not in {"low", "medium", "high"}
    ):
        raise SemanticAssessmentError("semantic response does not match the expected schema")
    if label is SemanticLabel.INCONCLUSIVE:
        if quote and quote not in passage.text:
            raise SemanticAssessmentError("quoted evidence is not an exact source substring")
    elif not quote or quote not in passage.text:
        raise SemanticAssessmentError("quoted evidence is not an exact source substring")

    quote_start = passage.start_offset + passage.text.find(quote) if quote else -1
    quote_end = quote_start + len(quote) if quote else -1
    if quote and _has_numeric_mismatch(claim_text, quote):
        label = SemanticLabel.INCONCLUSIVE
        rationale = (
            "Числовые детали тезиса не подтверждены точной цитатой; "
            "семантическая оценка понижена до неопределённой."
        )
        confidence = "low"

    return SemanticPassageAssessment(
        claim_text=claim_text,
        passage=passage,
        label=label,
        quote=quote,
        quote_start=quote_start,
        quote_end=quote_end,
        rationale=rationale.strip(),
        confidence=confidence,
    )


_SCALE_TERMS = {
    "thousand": "thousand",
    "thousands": "thousand",
    "million": "million",
    "millions": "million",
    "billion": "billion",
    "billions": "billion",
    "trillion": "trillion",
    "trillions": "trillion",
    "тысяча": "thousand",
    "тысячи": "thousand",
    "тысяч": "thousand",
    "миллион": "million",
    "миллиона": "million",
    "миллионов": "million",
    "миллиард": "billion",
    "миллиарда": "billion",
    "миллиардов": "billion",
    "триллион": "trillion",
    "триллиона": "trillion",
    "триллионов": "trillion",
}
_SCALE_RE = re.compile(
    r"(?<!\\w)(" + "|".join(sorted(_SCALE_TERMS, key=len, reverse=True)) + r")(?!\\w)",
    re.IGNORECASE,
)


def _numbers(value: str) -> set[str]:
    return set(_NUMBER_RE.findall(value))


def _scales(value: str) -> set[str]:
    return {_SCALE_TERMS[match.group(0).lower()] for match in _SCALE_RE.finditer(value)}


def _has_numeric_mismatch(claim: str, quote: str) -> bool:
    if not _numbers(quote).issuperset(_numbers(claim)):
        return True
    claim_scales = _scales(claim)
    quote_scales = _scales(quote)
    return bool(claim_scales and claim_scales != quote_scales)
