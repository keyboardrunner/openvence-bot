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
