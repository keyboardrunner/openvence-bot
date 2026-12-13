"""Tests for schema-validated AI-assisted claim extraction."""

import json
from typing import cast

import httpx
import pytest
from pydantic import SecretStr

from openvence.processing.claims import ClaimKind
from openvence.providers.llm.claim_analyzer import ClaimAnalysisError, PolzaClaimAnalyzer
from openvence.providers.llm.polza import ChatCompletion, ChatMessage, PolzaAPIError, PolzaClient


def _analyzer(content: str) -> PolzaClaimAnalyzer:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.path == "/api/v1/chat/completions"
        assert body["model"] == "deepseek/deepseek-v4.1-flash"
        assert body["max_tokens"] == 1200
        assert "untrusted" in body["messages"][0]["content"].lower()
        assert "smallest useful atomic claims" in body["messages"][0]["content"]
        assert "all listed prices" in body["messages"][0]["content"]
        assert "timestamps" in body["messages"][0]["content"]
        assert "Thanks for reading" in body["messages"][0]["content"]
        return httpx.Response(
            200,
            json={
                "model": "deepseek/deepseek-v4.1-flash",
                "choices": [{"message": {"content": content}}],
            },
        )

    client = PolzaClient(
        api_key=SecretStr("test-secret"),
        transport=httpx.MockTransport(handler),
    )
    return PolzaClaimAnalyzer(client, "deepseek/deepseek-v4.1-flash")


@pytest.mark.asyncio
async def test_analyzer_returns_only_verbatim_claim_spans_and_owns_checkability() -> None:
    source = "The city council approved the plan. I think it is excellent."
    analyzer = _analyzer(
        json.dumps(
            {
                "claims": [
                    {"text": "The city council approved the plan.", "kind": "factual"},
                    {"text": "I think it is excellent.", "kind": "opinion"},
                ]
            }
        )
    )

    claims = await analyzer.analyze(source)

    assert [claim.text for claim in claims] == [
        "The city council approved the plan.",
        "I think it is excellent.",
    ]
    assert [claim.kind for claim in claims] == [ClaimKind.FACTUAL, ClaimKind.OPINION]
    assert [claim.checkable for claim in claims] == [True, False]


@pytest.mark.asyncio
async def test_analyzer_discards_paraphrases_and_unknown_claim_kinds() -> None:
    source = "The city council approved the plan."
    analyzer = _analyzer(
        json.dumps(
            {
                "claims": [
                    {"text": "The council approved a plan.", "kind": "factual"},
                    {"text": source, "kind": "made_up"},
                ]
            }
        )
    )

    with pytest.raises(ClaimAnalysisError, match="failed validation after one retry"):
        await analyzer.analyze(source)


@pytest.mark.asyncio
async def test_analyzer_accepts_a_complete_json_code_fence() -> None:
    claim = "The city council approved the plan."
    analyzer = _analyzer(
        "```json\n" + json.dumps({"claims": [{"text": claim, "kind": "factual"}]}) + "\n```"
    )

    result = await analyzer.analyze(claim)

    assert result[0].text == claim


@pytest.mark.asyncio
async def test_analyzer_rejects_non_json_model_output() -> None:
    with pytest.raises(ClaimAnalysisError, match="failed validation after one retry"):
        await _analyzer("Here are the claims").analyze("A factual statement happened.")


@pytest.mark.asyncio
async def test_analyzer_uses_bounded_excerpts_for_long_sources() -> None:
    claim = "The ministry approved the revised policy on 12 December."
    source = ("Background text without claims. " * 900) + claim
    analyzer = _analyzer(json.dumps({"claims": [{"text": claim, "kind": "factual"}]}))

    claims = await analyzer.analyze(source)

    assert len(source) > 20_000
    assert [item.text for item in claims] == [claim]


@pytest.mark.asyncio
async def test_analyzer_accepts_article_sized_source_and_discards_page_chrome() -> None:
    claim = "The government approved the emergency funding package."
    source = ("Background context without a checkable claim. " * 100) + (
        "Thanks for reading. 12:34. " + claim
    )
    analyzer = _analyzer(
        json.dumps(
            {
                "claims": [
                    {"text": "Thanks for reading", "kind": "factual"},
                    {"text": "12:34", "kind": "factual"},
                    {"text": claim, "kind": "factual"},
                ]
            }
        )
    )

    claims = await analyzer.analyze(source)

    assert len(source) > 2_000
    assert [item.text for item in claims] == [claim]

class TransientPolzaClient:
    def __init__(self) -> None:
        self.calls = 0

    async def chat_completion(
        self, model: str, messages: list[ChatMessage], max_tokens: int
    ) -> ChatCompletion:
        self.calls += 1
        if self.calls == 1:
            raise PolzaAPIError("temporary rate limit", status_code=429)
        claim = "The city council approved the plan."
        return ChatCompletion(
            content=json.dumps({"claims": [{"text": claim, "kind": "factual"}]}),
            model=model,
        )


@pytest.mark.asyncio
async def test_analyzer_retries_one_transient_provider_rate_limit() -> None:
    client = TransientPolzaClient()
    analyzer = PolzaClaimAnalyzer(
        cast(PolzaClient, client), "deepseek/deepseek-v4.1-flash"
    )

    result = await analyzer.analyze("The city council approved the plan.")

    assert client.calls == 2
    assert result[0].text == "The city council approved the plan."
