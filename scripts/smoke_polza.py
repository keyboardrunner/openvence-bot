"""Opt-in Polza API smoke test; never prints keys, prompts, or model output."""

import asyncio
import sys

from openvence.config import get_settings
from openvence.processing.evidence import CandidatePassage
from openvence.providers.llm.polza import ChatMessage, PolzaAPIError, PolzaClient
from openvence.providers.llm.semantic_assessor import PolzaSemanticAssessor


async def run() -> int:
    settings = get_settings()
    if settings.polza_api_key is None:
        print("POLZA_API_KEY is not configured.")
        return 2

    client = PolzaClient(
        api_key=settings.polza_api_key,
        base_url=settings.polza_base_url,
        timeout=settings.polza_timeout_seconds,
    )
    try:
        models = await client.list_models()
        fast_model = settings.polza_fast_model
        if fast_model not in models:
            print(
                "Polza authentication succeeded, but configured fast model is unavailable: "
                f"{fast_model}"
            )
            return 1

        messages: list[ChatMessage] = [
            {"role": "user", "content": "Reply with exactly: OPEN VENCE OK"}
        ]
        result = await client.chat_completion(fast_model, messages, max_tokens=24)

        analysis_model = settings.polza_analysis_model
        if analysis_model not in models:
            print(
                "Fast model succeeded, but configured analysis model is unavailable: "
                f"{analysis_model}"
            )
            return 1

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
        assessment = await PolzaSemanticAssessor(client, analysis_model).assess(claim, passage)

        translation_model = settings.polza_translation_model
        translation_status = "not tested"
        if translation_model in models:
            try:
                translation = await client.chat_completion(
                    translation_model,
                    [
                        {
                            "role": "user",
                            "content": (
                                "Translate this Russian sentence into English. "
                                "Return only the translation: Москва — столица России."
                            ),
                        }
                    ],
                    max_tokens=48,
                )
                translation_status = "OK" if translation.content.strip() else "empty response"
            except PolzaAPIError as exc:
                translation_status = f"HTTP {exc.status_code}" if exc.status_code else "provider response error"
            except Exception as exc:
                translation_status = f"invalid response ({type(exc).__name__})"
        else:
            translation_status = "not in model catalog"

        embedding_model = settings.polza_embedding_query_model
        embedding_status = "not tested"
        embedding_dimensions = 0
        if embedding_model in models:
            try:
                embedding = await client.embeddings(
                    embedding_model,
                    ["city visitor statistics 2025"],
                )
                embedding_dimensions = len(embedding.vectors[0])
                embedding_status = "OK" if embedding_dimensions else "empty vector"
            except PolzaAPIError as exc:
                embedding_status = f"HTTP {exc.status_code}" if exc.status_code else "provider response error"
            except Exception as exc:
                embedding_status = f"invalid response ({type(exc).__name__})"
        else:
            embedding_status = "not in model catalog"

    except PolzaAPIError as exc:
        status = f" (HTTP {exc.status_code})" if exc.status_code is not None else ""
        print(f"Polza smoke test failed{status}: {exc}")
        return 1
    except Exception as exc:
        # Keep unexpected diagnostics safe: never print provider payloads or prompts.
        print(f"Polza semantic assessment validation failed ({type(exc).__name__}).")
        return 1

    print(f"Polza authentication: OK ({len(models)} models visible).")
    print(f"Fast chat completion: OK ({result.model}).")
    if result.prompt_tokens is not None and result.completion_tokens is not None:
        print(
            "Fast model tokens:",
            result.prompt_tokens,
            "input,",
            result.completion_tokens,
            "output.",
        )
    print(
        "Semantic assessment: OK",
        analysis_model,
        assessment.label.value,
        assessment.confidence,
    )
    return 0 if translation_status == "OK" and embedding_status == "OK" else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
