"""Opt-in Polza API smoke test; never prints keys, prompts, model output, or vectors."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Awaitable, Callable

from openvence.config import get_settings
from openvence.processing.evidence import CandidatePassage
from openvence.providers.llm.polza import ChatMessage, PolzaAPIError, PolzaClient
from openvence.providers.llm.semantic_assessor import PolzaSemanticAssessor


async def _check(name: str, operation: Callable[[], Awaitable[str]]) -> bool:
    """Run one provider check independently so a failure cannot hide later checks."""
    try:
        detail = await asyncio.wait_for(operation(), timeout=25)
    except TimeoutError:
        print(f"{name}: TIMEOUT")
        return False
    except PolzaAPIError as exc:
        status = f" (HTTP {exc.status_code})" if exc.status_code is not None else ""
        print(f"{name}: FAILED{status}")
        return False
    except Exception as exc:
        # Do not print exception text: provider libraries may include response details.
        print(f"{name}: FAILED ({type(exc).__name__})")
        return False
    print(f"{name}: OK{detail}")
    return True


async def run() -> int:
    settings = get_settings()
    if settings.polza_api_key is None:
        print("POLZA_API_KEY is not configured.")
        return 2

    client = PolzaClient(
        api_key=settings.polza_api_key,
        base_url=settings.polza_base_url,
        timeout=min(settings.polza_timeout_seconds, 20),
    )
    try:
        models = await asyncio.wait_for(client.list_models(), timeout=25)
    except Exception as exc:
        status = (
            f" (HTTP {exc.status_code})"
            if isinstance(exc, PolzaAPIError) and exc.status_code
            else ""
        )
        print(f"Polza authentication/catalog: FAILED{status} ({type(exc).__name__})")
        return 1

    print(f"Polza authentication/catalog: OK ({len(models)} models visible).")
    results: list[bool] = []

    async def chat(model: str, messages: list[ChatMessage]) -> str:
        if model not in models:
            raise RuntimeError("model not in account catalog")
        result = await client.chat_completion(model, messages, max_tokens=48)
        return f" — {result.model}"

    async def semantic() -> str:
        model = settings.polza_analysis_model
        if model not in models:
            raise RuntimeError("model not in account catalog")
        claim = "The city recorded 120,000 visitors in 2025."
        passage = CandidatePassage(
            claim_text=claim,
            text=(
                "The annual report states that the city recorded 120,000 visitors "
                "in 2025, a 12% increase from 2024."
            ),
            requested_url="https://example.org/report",
            final_url="https://example.org/report",
            page_title="Annual report",
            publisher="Example publisher",
            authors=(),
            published_at="2026-01-15T10:00:00Z",
            start_offset=0,
            end_offset=104,
            relevance_score=1.0,
        )
        result = await PolzaSemanticAssessor(client, model).assess(claim, passage)
        return f" — {model}, {result.label.value}, {result.confidence}"

    async def embedding(model: str) -> str:
        if model not in models:
            raise RuntimeError("model not in account catalog")
        result = await client.embeddings(model, ["city visitor statistics 2025"])
        dimensions = len(result.vectors[0])
        if dimensions == 0:
            raise RuntimeError("empty embedding")
        return f" — {model}, {dimensions} dimensions"

    results.append(
        await _check(
            "DeepSeek V4.1 Flash chat",
            lambda: chat(
                settings.polza_fast_model,
                [{"role": "user", "content": "Reply with exactly: OPEN VENCE OK"}],
            ),
        )
    )
    results.append(await _check("Claude Sonnet 5.5 semantic assessment", semantic))
    results.append(
        await _check(
            "Tencent Hy-MT2 translation",
            lambda: chat(
                settings.polza_translation_model,
                [
                    {
                        "role": "user",
                        "content": (
                            "Translate this Russian sentence into English. "
                            "Return only the translation: Москва — столица России."
                        ),
                    }
                ],
            ),
        )
    )
    results.append(
        await _check(
            "Yandex Text Embeddings v2 Query",
            lambda: embedding(settings.polza_embedding_query_model),
        )
    )
    results.append(
        await _check(
            "Yandex Text Embeddings v2 Doc",
            lambda: embedding(settings.polza_embedding_doc_model),
        )
    )

    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
