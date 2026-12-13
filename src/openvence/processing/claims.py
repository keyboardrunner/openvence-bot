"""Conservative, deterministic extraction of candidate claims from submitted text.

This module does not use an LLM and does not decide whether a claim is true.
It preserves the submitter's wording and marks uncertain/non-factual segments
so later stages can abstain rather than silently reinterpret them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

MAX_CLAIMS = 8
MAX_CLAIM_CHARS = 500

_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?…])\s+|\n+")
_BULLET_PREFIX = re.compile(r"^\s*(?:[-*•]+|\d+[.)])\s*")
_URL_ONLY = re.compile(r"^https?://\S+$", re.IGNORECASE)
_PAGE_CHROME_EXACT = re.compile(
    r"^(?:thanks for reading|thank you for reading|read more|continue reading|"
    r"subscribe|advertisement|sponsored content|follow us|live updates?|live blog|"
    r"latest updates|all times are local)$",
    re.IGNORECASE,
)
_PAGE_CHROME_PREFIX = re.compile(
    r"^(?:photo|image|caption|image credit|photo credit|credit|byline)\s*[:—-]",
    re.IGNORECASE,
)
_PAGE_CHROME_TIME = re.compile(
    r"^(?:updated\s+)?(?:\d{1,2}:\d{2}(?:\s*(?:a\.?m\.?|p\.?m\.?))?"
    r"(?:\s+(?:utc|gmt))?|\d+\s+(?:seconds?|minutes?|mins?|hours?|days?)\s+ago)$",
    re.IGNORECASE,
)

_OPINION = re.compile(
    r"\b(?:я думаю|мне кажется|по[- ]моему|я считаю|на мой взгляд|"
    r"i think|in my opinion|i believe|in my view)\b|"
    r"\b(?:лучший|худший|красивый|ужасный|прекрасный|best|worst|beautiful|awful)\b",
    re.IGNORECASE,
)
_PREDICTION = re.compile(
    r"\b(?:будет|станет|произойд[её]т|ожидается|вероятно|скорее всего|"
    r"прогнозир|сможет|собирается|will|going to|expected to|likely to|forecast)\b",
    re.IGNORECASE,
)
_CAUSAL = re.compile(
    r"\b(?:потому что|из-за|в результате|вследствие|благодаря|"
    r"прив[её]л[оаи]? к|приводит к|стало причиной|вызвал[оаи]?|"
    r"обусловил[оаи]?|способствовал[оаи]?|повлиял[оаи]? на|"
    r"caused|because|due to|as a result of|led to|resulted in|"
    r"contributed to)\b",
    re.IGNORECASE,
)
_QUESTION_OR_REQUEST = re.compile(
    r"^(?:кто|что|где|когда|почему|зачем|как|может ли|"
    r"who|what|where|when|why|how|can|could)\b",
    re.IGNORECASE,
)


class ClaimKind(StrEnum):
    FACTUAL = "factual"
    CAUSAL = "causal"
    PREDICTION = "prediction"
    OPINION = "opinion"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True)
class Claim:
    """A verbatim candidate claim and a conservative checkability hint."""

    text: str
    kind: ClaimKind
    checkable: bool
    note: str


def is_page_chrome(text: str) -> bool:
    """Identify standalone interface labels and common non-article fragments."""
    normalized = " ".join(text.split()).strip(" .|—-")
    return bool(
        normalized
        and (
            _PAGE_CHROME_EXACT.fullmatch(normalized)
            or _PAGE_CHROME_PREFIX.match(normalized)
            or _PAGE_CHROME_TIME.fullmatch(normalized)
        )
    )


def extract_claims(text: str, limit: int = MAX_CLAIMS) -> tuple[Claim, ...]:
    """Split text into bounded candidate statements without rewriting them."""
    if limit < 1:
        raise ValueError("limit must be at least 1")

    segments: list[str] = []
    for raw in _SENTENCE_BOUNDARY.split(text.strip()):
        segment = _BULLET_PREFIX.sub("", raw).strip(" \t\r\n\"'«»")
        if not segment or _URL_ONLY.fullmatch(segment) or is_page_chrome(segment):
            continue
        if len(segment) > MAX_CLAIM_CHARS:
            segment = segment[:MAX_CLAIM_CHARS].rstrip()
        if segment not in segments:
            segments.append(segment)
        if len(segments) >= limit:
            break

    claims: list[Claim] = []
    for segment in segments:
        claims.append(_classify(segment))
    return tuple(claims)


def _classify(text: str) -> Claim:
    if _OPINION.search(text):
        return Claim(
            text, ClaimKind.OPINION, False, "Оценочное суждение; объективная проверка ограничена."
        )
    if _PREDICTION.search(text):
        return Claim(
            text,
            ClaimKind.PREDICTION,
            False,
            "Прогноз; можно проверять предпосылки, но не будущий исход.",
        )
    if _CAUSAL.search(text):
        return Claim(
            text,
            ClaimKind.CAUSAL,
            True,
            "Причинно-следственная связь требует отдельного доказательства.",
        )
    if _QUESTION_OR_REQUEST.search(text) or len(text.split()) < 3:
        return Claim(
            text,
            ClaimKind.AMBIGUOUS,
            False,
            "Недостаточно контекста для выделения проверяемого утверждения.",
        )
    return Claim(
        text,
        ClaimKind.FACTUAL,
        True,
        "Кандидат на фактическую проверку; формулировка сохранена без изменений.",
    )
