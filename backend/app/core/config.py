"""Environment-driven application configuration using pydantic-settings."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or backend/.env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "SoulConnect API"
    app_env: str = "development"
    app_version: str = "0.1.0"
    debug: bool = False
    log_level: str = "INFO"

    # Authenticated session lifetime (days)
    auth_session_ttl_days: int = Field(default=7, ge=1, le=90)

    # Google OAuth Web Client ID (public client ID only; NO client secret needed)
    google_client_id: str = ""

    # CORS (comma-separated origins)
    cors_origins: str = "http://localhost:5173"

    # Database (PostgreSQL SQLAlchemy URL, e.g. postgresql+psycopg://...)
    database_url: str = Field(default="", repr=False)

    # AI Provider selection: "mock" (default for local dev/testing) or "gemini"
    ai_provider: str = "mock"

    # Gemini API (model ID is configurable, never hardcoded)
    gemini_api_key: str = Field(default="", repr=False)
    gemini_model: str = ""
    gemini_timeout_seconds: float = Field(default=30.0, gt=0, le=120.0)

    # Authentication (Firebase Admin SDK - future milestone)
    firebase_project_id: str = ""
    firebase_credentials_path: str = Field(default="", repr=False)

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins and strip trailing slashes."""
        return [
            origin.strip().rstrip("/")
            for origin in self.cors_origins.split(",")
            if origin.strip().rstrip("/")
        ]

    @property
    def database_configured(self) -> bool:
        """Return True when a database connection URL is present."""
        return bool(self.database_url.strip())

    @property
    def gemini_configured(self) -> bool:
        """Return True when both Gemini API key and model ID are configured."""
        return bool(self.gemini_api_key.strip() and self.gemini_model.strip())

    @property
    def google_auth_configured(self) -> bool:
        """Return True when a Google OAuth Web Client ID is configured."""
        return bool(self.google_client_id.strip())


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
