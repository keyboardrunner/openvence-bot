"""Deterministic, transparent query planning for candidate claims."""

from dataclasses import dataclass

from openvence.processing.claims import Claim, ClaimKind

MAX_CLAIM_SEARCHES = 3
MAX_QUERY_CHARS = 500


@dataclass(frozen=True)
class ClaimQueries:
    """Neutral and disconfirmation-oriented queries for one candidate claim."""

    claim: Claim
    neutral: str
    counter: str
    jurisdiction_country: str | None = None


def build_claim_queries(claim: Claim) -> ClaimQueries | None:
    """Build bounded query variants without changing the claim's wording."""
    if not claim.checkable or claim.kind not in {ClaimKind.FACTUAL, ClaimKind.CAUSAL}:
        return None

    text = " ".join(claim.text.split())[:MAX_QUERY_CHARS]
    if not text:
        return None

    # These are discovery prompts, not assumptions that a debunking exists.
    counter_terms = (
        '"опровержение" OR "оспаривается" OR "ошибка" OR '
        '"correction" OR "disputed" OR "false claim"'
    )
    suffix = f"({counter_terms})"
    counter_text = text[: MAX_QUERY_CHARS - len(suffix) - 1].rstrip()
    counter = f"{counter_text} {suffix}"
    return ClaimQueries(claim=claim, neutral=text, counter=counter)


def plan_claim_searches(claims: tuple[Claim, ...]) -> tuple[ClaimQueries, ...]:
    """Plan searches for the first few checkable claims, preserving input order."""
    plans: list[ClaimQueries] = []
    for claim in claims:
        plan = build_claim_queries(claim)
        if plan is not None:
            plans.append(plan)
        if len(plans) >= MAX_CLAIM_SEARCHES:
            break
    return tuple(plans)
