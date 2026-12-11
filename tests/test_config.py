"""Configuration tests."""

import pytest
from pydantic import ValidationError

from openvence.config import Settings


def test_settings_require_telegram_token() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_settings_accept_token_without_exposing_it() -> None:
    settings = Settings(_env_file=None, telegram_bot_token="123456:secret")  # type: ignore[call-arg]
    assert settings.telegram_bot_token.get_secret_value() == "123456:secret"
    assert "secret" not in repr(settings.telegram_bot_token)


def test_publisher_rss_is_enabled_by_default() -> None:
    settings = Settings(
        _env_file=None,
        telegram_bot_token="123456:secret",
    )  # type: ignore[call-arg]
    assert settings.publisher_rss_enabled is True


def test_polza_is_optional_and_has_selected_model_defaults() -> None:
    settings = Settings(
        _env_file=None,
        telegram_bot_token="123456:secret",
    )  # type: ignore[call-arg]
    assert settings.polza_api_key is None
    assert settings.polza_claim_analysis_enabled is False
    assert settings.polza_semantic_assessment_enabled is False
    assert settings.polza_causal_assessment_enabled is False
    assert settings.polza_base_url == "https://polza.ai/api/v1"


def test_causal_assessment_can_be_explicitly_enabled() -> None:
    settings = Settings(
        _env_file=None,
        telegram_bot_token="123456:secret",
        polza_causal_assessment_enabled=True,
    )  # type: ignore[call-arg]
    assert settings.polza_causal_assessment_enabled is True
    assert settings.polza_analysis_model == "anthropic/claude-sonnet-5.5"
    assert settings.polza_fast_model == "deepseek/deepseek-v4.1-flash"
    assert settings.polza_translation_model == "tencent/hy-mt2-30b-a3b"
    assert settings.polza_embedding_query_model == "yandex/text-embeddings-v2-query"
    assert settings.polza_embedding_doc_model == "yandex/text-embeddings-v2-doc"
