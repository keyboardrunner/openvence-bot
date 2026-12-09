"""Application settings loaded from environment variables."""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Secrets are never logged."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    telegram_bot_token: SecretStr
    app_env: str = "development"
    log_level: str = "INFO"

    # Provider credentials are optional until research is enabled.
    groq_api_key: SecretStr | None = None
    groq_model: str = "openai/gpt-oss-120b"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_max_output_tokens: int = 2000

    tavily_api_key: SecretStr | None = None
    tavily_search_depth: str = "basic"
    tavily_max_results: int = 5
    tavily_monthly_credit_budget: int = 900


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    # pydantic-settings populates required fields from the environment at runtime.
    return Settings()  # type: ignore[call-arg]
