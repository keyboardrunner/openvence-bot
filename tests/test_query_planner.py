"""Tests for neutral and counter-query planning."""

from openvence.processing.claims import Claim, ClaimKind, extract_claims
from openvence.processing.query_planner import (
    MAX_CLAIM_SEARCHES,
    build_claim_queries,
    plan_claim_searches,
)


def test_builds_neutral_and_counter_queries_without_rewriting_claim() -> None:
    claim = extract_claims("The central bank raised interest rates yesterday.")[0]
    plan = build_claim_queries(claim)
    assert plan is not None
    assert plan.claim is claim
    assert plan.neutral == claim.text
    assert "correction" in plan.counter
    assert "опровержение" in plan.counter


def test_skips_opinion_prediction_and_ambiguous_claims() -> None:
    claims = extract_claims(
        "Я думаю, это ужасно. Инфляция будет снижаться. Почему это произошло?"
    )
    assert all(build_claim_queries(claim) is None for claim in claims)


def test_limits_number_of_claim_searches() -> None:
    claims = tuple(
        Claim(f"Factual statement number {i} happened.", ClaimKind.FACTUAL, True, "")
        for i in range(MAX_CLAIM_SEARCHES + 2)
    )
    plans = plan_claim_searches(claims)
    assert len(plans) == MAX_CLAIM_SEARCHES


def test_query_length_is_bounded() -> None:
    claim = Claim("A" * 700, ClaimKind.FACTUAL, True, "")
    plan = build_claim_queries(claim)
    assert plan is not None
    assert len(plan.neutral) <= 500
    assert len(plan.counter) <= 500
