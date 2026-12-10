"""Opt-in Polza API smoke test; never prints keys, prompts, or model output."""

import asyncio
import sys

from openvence.config import get_settings
from openvence.providers.llm.polza import ChatMessage, PolzaAPIError, PolzaClient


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
        model = settings.polza_fast_model
        if model not in models:
            print(f"Polza authentication succeeded, but configured model is unavailable: {model}")
            return 1

        messages: list[ChatMessage] = [
            {"role": "user", "content": "Reply with exactly: OPEN VENCE OK"}
        ]
        result = await client.chat_completion(model, messages, max_tokens=24)
    except PolzaAPIError as exc:
        status = f" (HTTP {exc.status_code})" if exc.status_code is not None else ""
        print(f"Polza smoke test failed{status}: {exc}")
        return 1

    print(f"Polza authentication: OK ({len(models)} models visible).")
    print(f"Chat completion: OK ({result.model}).")
    if result.prompt_tokens is not None and result.completion_tokens is not None:
        print(f"Tokens used: {result.prompt_tokens} input, {result.completion_tokens} output.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
