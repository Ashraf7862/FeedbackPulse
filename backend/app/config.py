"""Application configuration loaded exclusively from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """Centralized configuration for Product Manager.

    All secrets (database credentials, JWT signing key, Gemini API key,
    and external platform tokens) must be supplied via environment variables
    or a local `.env` file and never hardcoded.
    """

    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Core application
    app_name: str = "FeedbackPulse"
    app_env: str = "development"
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: str = "http://localhost:8000,http://127.0.0.1:8000"

    # PostgreSQL
    database_url: str = Field(..., min_length=1)

    # Auth / Security
    jwt_secret_key: str = Field(..., min_length=32)
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = Field(default=60, ge=5, le=1440)

    # Rate limiting for public ingest endpoints
    public_rate_limit_requests: int = Field(default=30, ge=1)
    public_rate_limit_window_seconds: int = Field(default=60, ge=1)

    # Gemini AI (Backend only)
    gemini_api_key: Optional[str] = None
    gemini_model: str = "gemini-3.6-flash"
    gemini_timeout_seconds: float = Field(default=25.0, ge=1.0, le=120.0)

    # Local Ollama AI Fallback (Backend only)
    ollama_base_url: Optional[str] = "http://localhost:11434"
    ollama_model: Optional[str] = "qwen2.5:1.5b"
    ollama_timeout_seconds: float = Field(default=60.0, ge=1.0, le=300.0)

    # Background scheduler
    enable_background_scheduler: bool = True
    collection_interval_minutes: int = Field(default=60, ge=1)

    # External Platform API Credentials (Administrator / Backend only)
    reddit_client_id: Optional[str] = None
    reddit_client_secret: Optional[str] = None
    reddit_user_agent: str = "ProductManager/1.0"

    youtube_api_key: Optional[str] = None

    instagram_access_token: Optional[str] = None
    instagram_business_account_id: Optional[str] = None

    facebook_page_access_token: Optional[str] = None
    facebook_page_id: Optional[str] = None

    @field_validator(
        "gemini_api_key",
        "ollama_base_url",
        "ollama_model",
        "reddit_client_id",
        "reddit_client_secret",
        "youtube_api_key",
        "instagram_access_token",
        "instagram_business_account_id",
        "facebook_page_access_token",
        "facebook_page_id",
        mode="before",
    )
    @classmethod
    def _empty_string_to_none(cls, value: Optional[str]) -> Optional[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped or stripped.startswith("your-"):
                return None
            return stripped
        return value

    @property
    def cors_origins_list(self) -> List[str]:
        """Return non-empty CORS origins configured for dashboard endpoints."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()

