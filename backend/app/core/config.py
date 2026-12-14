"""Centralized environment-driven configuration for the LLMOps Platform."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Application settings loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=(str(BASE_DIR / ".env"), ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "LLMOps Platform"
    app_version: str = "0.1.0"
    app_env: str = "development"
    app_debug: bool = False
    api_auth_enabled: bool = False
    api_auth_api_key: str = ""
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: List[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # Database
    database_url: str = "sqlite+aiosqlite:///./llmops.db"
    db_echo: bool = False

    # LLM Gateway Defaults
    default_provider: str = "mock"
    default_model: str = "mock-gpt-4o-mini"
    gateway_timeout_seconds: float = 30.0
    gateway_max_retries: int = 3
    gateway_retry_backoff_base_seconds: float = 0.5
    gateway_retry_backoff_max_seconds: float = 8.0

    # Mock Provider
    mock_provider_enabled: bool = True
    mock_provider_latency_ms: int = 40

    # OpenAI-Compatible Provider
    openai_compatible_enabled: bool = False
    openai_compatible_base_url: str = "https://api.openai.com/v1"
    openai_compatible_api_key: str = ""
    openai_compatible_default_model: str = "gpt-4o-mini"

    # Logging & Redaction
    redact_prompts: bool = False
    redact_responses: bool = False

    # Optional Redis Cache
    redis_enabled: bool = False
    redis_url: str = "redis://localhost:6379/0"
    cache_ttl_seconds: int = 300
    analytics_cache_ttl_seconds: int = 30

    # Observability
    otel_service_name: str = "llmops-platform"
    otel_exporter_otlp_endpoint: str = ""
    otel_console_export: bool = False
    metrics_enabled: bool = True

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> List[str]:
        """Support comma-separated strings or lists for CORS_ORIGINS."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(origin).strip() for origin in value if str(origin).strip()]
        return ["http://localhost:5173"]

    @model_validator(mode="after")
    def require_api_auth_in_production(self) -> "Settings":
        """Prevent accidentally starting a production deployment without API-key protection."""
        if self.app_env.strip().lower() in {"prod", "production"}:
            if not self.api_auth_enabled:
                raise ValueError("API_AUTH_ENABLED must be true when APP_ENV is production.")
            if not self.api_auth_api_key:
                raise ValueError("API_AUTH_API_KEY must be configured when APP_ENV is production.")
        return self

    @property
    def sync_database_url(self) -> str:
        """Return a synchronous SQLAlchemy URL for Alembic migrations."""
        if self.database_url.startswith("sqlite+aiosqlite://"):
            return self.database_url.replace("sqlite+aiosqlite://", "sqlite://", 1)
        return self.database_url


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
