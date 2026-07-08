"""FakeShield Backend — Application Configuration."""

from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    app_name: str = "FakeShield API"
    app_version: str = "1.0.0"
    debug: bool = False

    # Redis
    redis_url: str = "redis://localhost:6379/0"
    cache_ttl_seconds: int = 86400  # 24 hours

    # ML / Model paths
    model_path: str = "./models"
    spacy_model: str = "en_core_web_sm"

    # CORS
    allowed_origins: list[str] = [
        "chrome-extension://*",
        "http://localhost:*",
        "https://localhost:*",
    ]

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
