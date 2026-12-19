"""FakeShield Backend — Application Configuration."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    app_name: str = "FakeShield API"
    app_version: str = "2.0.0"
    debug: bool = False

    # Redis
    redis_url: str = "redis://localhost:6379/0"
    cache_ttl_seconds: int = 86400  # 24 hours

    # NLP
    spacy_model: str = "en_core_web_sm"

    # Optional: Google Fact Check Tools API key (free, from Google Cloud).
    factcheck_api_key: str = ""

    # Image fetching limits
    max_image_bytes: int = 10 * 1024 * 1024  # 10 MB
    image_fetch_timeout_seconds: float = 6.0

    # CORS: Chrome extensions and local development. The extension's
    # service worker is not limited by CORS (it has host permissions),
    # so this only matters for web pages calling the API.
    cors_origin_regex: str = r"^(chrome-extension://[a-p]{32}|https?://(localhost|127\.0\.0\.1)(:\d+)?)$"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
