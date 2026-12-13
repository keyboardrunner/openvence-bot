"""Tests for bounded Polza search-query planning."""

from typing import cast

import pytest

from openvence.processing.claims import Claim, ClaimKind
from openvence.processing.query_planner import ClaimQueries
from openvence.providers.llm.polza import ChatCompletion, ChatMessage, PolzaClient
from openvence.providers.llm.search_planner import (
    PolzaSearchPlanner,
    SearchPlanningError,
    parse_search_plan,
)


def _claim(text: str = "The city raised its transit fares in 2025.") -> Claim:
    return Claim(text, ClaimKind.FACTUAL, True, "")


def test_parses_exact_neutral_and_counter_queries() -> None:
    claim = _claim()
    result = parse_search_plan(
        '{"plans":[{"claim":"The city raised its transit fares in 2025.",'
        '"neutral":"city transit fare schedule 2025",'
        '"counter":"city transit fare schedule correction 2025"}]}',
        (claim,),
    )
    assert result == (
        ClaimQueries(
            claim=claim,
            neutral="city transit fare schedule 2025",
            counter="city transit fare schedule correction 2025",
        ),
    )


@pytest.mark.parametrize(
    "payload",
    [
        '{"plans":[]}',
        '{"plans":[{"claim":"unknown","neutral":"query one","counter":"query two"}]}',
        '{"plans":[{"claim":"The city raised its transit fares in 2025.",'
        '"neutral":"same","counter":"same"}]}',
        '{"plans":[{"claim":"The city raised its transit fares in 2025.",'
        '"neutral":"x","counter":"a valid counter query"}]}',
    ],
)
def test_rejects_incomplete_or_invalid_plans(payload: str) -> None:
    with pytest.raises(SearchPlanningError):
        parse_search_plan(payload, (_claim(),))


def test_parses_a_complete_json_code_fence() -> None:
    claim = _claim()
    payload = (
        "```json\n"
        '{"plans":[{"claim":"The city raised its transit fares in 2025.",'
        '"neutral":"city transit fare schedule 2025",'
        '"counter":"city transit fare schedule correction 2025"}]}'
        "\n```"
    )

    assert parse_search_plan(payload, (claim,))[0].claim == claim


def test_rejects_queries_over_provider_limit() -> None:
    claim = _claim()
    too_long = "x" * 501
    payload = (
        '{"plans":[{"claim":"The city raised its transit fares in 2025.",'
        f'"neutral":"{too_long}","counter":"a distinct counter query"}}]}}'
    )
    with pytest.raises(SearchPlanningError):
        parse_search_plan(payload, (claim,))


class FakePolzaClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[ChatMessage], int]] = []

    async def chat_completion(
        self, model: str, messages: list[ChatMessage], max_tokens: int
    ) -> ChatCompletion:
        self.calls.append((model, messages, max_tokens))
        return ChatCompletion(
            content=(
                '{"plans":[{"claim":"The city raised its transit fares in 2025.",'
                '"jurisdiction_country":"United States",'
                '"neutral":"city transit fares official 2025",'
                '"counter":"city transit fares unchanged 2025"}]}'
            ),
            model=model,
        )


@pytest.mark.asyncio
async def test_planner_uses_polza_once_with_bounded_context() -> None:
    client = FakePolzaClient()
    planner = PolzaSearchPlanner(cast(PolzaClient, client), "anthropic/claude-sonnet-5.5")
    result = await planner.plan((_claim(),), "Context " * 300)

    assert len(client.calls) == 1
    model, messages, max_tokens = client.calls[0]
    assert model == "anthropic/claude-sonnet-5.5"
    assert max_tokens == 1_400
    assert len(messages[1]["content"]) < 2_000
    assert result[0].neutral == "city transit fares official 2025 United States"
    assert result[0].counter == "city transit fares unchanged 2025 United States"
    assert result[0].jurisdiction_country == "United States"
    prompt = messages[0]["content"]
    assert "jurisdiction" in prompt
    assert "primary sources" in prompt
    prompt = messages[0]["content"]
    assert "direct statements" in prompt
    assert "formal institutional" in prompt
    assert "originating order" in prompt
    assert "subsequent developments" in prompt
    assert "corrections" in prompt


@pytest.mark.asyncio
async def test_planner_skips_llm_when_no_claim_is_checkable() -> None:
    client = FakePolzaClient()
    planner = PolzaSearchPlanner(cast(PolzaClient, client), "model")
    opinion = Claim("This is beautiful.", ClaimKind.OPINION, False, "")

    assert await planner.plan((opinion,), "This is beautiful.") == ()
    assert client.calls == []


class RetryPlannerClient:
    def __init__(self) -> None:
        self.calls = 0

    async def chat_completion(
        self, model: str, messages: list[ChatMessage], max_tokens: int
    ) -> ChatCompletion:
        self.calls += 1
        if self.calls == 1:
            content = "I will now prepare the search plan."
        else:
            content = (
                '{"plans":[{"claim":"The city raised its transit fares in 2025.",'
                '"neutral":"city transit fare schedule 2025",'
                '"counter":"city transit fare schedule correction 2025"}]}'
            )
        return ChatCompletion(content=content, model=model)


@pytest.mark.asyncio
async def test_planner_retries_once_after_invalid_model_output() -> None:
    client = RetryPlannerClient()
    planner = PolzaSearchPlanner(cast(PolzaClient, client), "deepseek/model")

    result = await planner.plan((_claim(),), "Context")

    assert client.calls == 2
    assert len(result) == 1

