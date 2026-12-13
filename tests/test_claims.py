"""Tests for conservative claim extraction."""

import pytest

from openvence.processing.claims import ClaimKind, extract_claims


def test_extracts_multiple_verbatim_claims() -> None:
    claims = extract_claims(
        "Москва — столица России. Население города превышает 13 миллионов человек."
    )
    assert len(claims) == 2
    assert claims[0].text == "Москва — столица России."
    assert claims[0].kind == ClaimKind.FACTUAL
    assert claims[1].checkable is True


def test_classifies_opinion_prediction_and_causality() -> None:
    claims = extract_claims(
        "Я думаю, этот закон ужасный. Инфляция будет снижаться. "
        "Цены выросли из-за повышения налогов."
    )
    assert [claim.kind for claim in claims] == [
        ClaimKind.OPINION,
        ClaimKind.PREDICTION,
        ClaimKind.CAUSAL,
    ]
    assert [claim.checkable for claim in claims] == [False, False, True]


def test_splits_bullets_and_deduplicates() -> None:
    claims = extract_claims(
        "- Первый факт подтверждён документами.\n"
        "- Второй факт опубликован вчера.\n"
        "- Первый факт подтверждён документами."
    )
    assert len(claims) == 2


def test_limits_number_and_length_of_claims() -> None:
    claims = extract_claims(" ".join(f"Утверждение номер {i} подтверждено." for i in range(12)))
    assert len(claims) == 8
    long_claim = extract_claims("Это достаточно длинное утверждение " + "слово " * 200)
    assert len(long_claim[0].text) == 500


def test_ambiguous_short_or_question_segment_is_not_checkable() -> None:
    claims = extract_claims("Почему это произошло? Да.")
    assert claims[0].kind == ClaimKind.AMBIGUOUS
    assert claims[0].checkable is False
    assert claims[1].checkable is False


def test_invalid_limit_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        extract_claims("A factual statement.", limit=0)


@pytest.mark.parametrize(
    "text",
    [
        "The policy caused mortality to decline.",
        "The decline happened because the policy changed.",
        "The reform contributed to lower unemployment.",
        "Реформа обусловила снижение безработицы.",
        "Новая программа способствовала росту занятости.",
        "Снижение смертности произошло благодаря вакцинации.",
    ],
)
def test_detects_common_causal_claim_phrasings(text: str) -> None:
    claim = extract_claims(text)[0]
    assert claim.kind is ClaimKind.CAUSAL
    assert claim.checkable is True


@pytest.mark.parametrize(
    "chrome",
    [
        "Thanks for reading",
        "12:34",
        "Updated 2 hours ago",
        "Photo: A crowd outside the building",
        "Subscribe",
        "Read more",
    ],
)
def test_skips_standalone_page_chrome_and_keeps_following_claim(chrome: str) -> None:
    claims = extract_claims(
        f"{chrome}\\nThe government approved the emergency funding package."
    )
    assert [claim.text for claim in claims] == [
        "The government approved the emergency funding package."
    ]
