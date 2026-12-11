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

    # Search providers are optional; the bot remains usable without credentials.
    tavily_api_key: SecretStr | None = None
    tavily_search_depth: str = "basic"
    tavily_max_results: int = 5
    tavily_monthly_credit_budget: int = 900
    free_news_api_key: SecretStr | None = None
    google_news_enabled: bool = True
    google_news_language: str = "en-US"
    google_news_country: str = "US"
    publisher_rss_enabled: bool = True

    # Polza is optional. No AI request is made unless its secret is configured
    # and an application use case explicitly invokes the provider.
    polza_api_key: SecretStr | None = None
    polza_claim_analysis_enabled: bool = False
    polza_semantic_assessment_enabled: bool = False
    polza_causal_assessment_enabled: bool = False
    polza_fact_check_enabled: bool = False
    polza_search_planning_enabled: bool = False
    polza_base_url: str = "https://polza.ai/api/v1"
    polza_timeout_seconds: float = 45.0
    polza_analysis_model: str = "anthropic/claude-sonnet-5.5"
    polza_fast_model: str = "deepseek/deepseek-v4.1-flash"
    polza_translation_model: str = "tencent/hy-mt2-30b-a3b"
    polza_embedding_query_model: str = "yandex/text-embeddings-v2-query"
    polza_embedding_doc_model: str = "yandex/text-embeddings-v2-doc"


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    # pydantic-settings populates required fields from the environment at runtime.
    return Settings()  # type: ignore[call-arg]
