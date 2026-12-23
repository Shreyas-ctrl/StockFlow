"""Application settings loaded from environment variables (and an optional `.env`)."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application configuration.

    Values are read from environment variables (case-insensitive). A local ``.env``
    file is loaded if present, but is never committed.
    """

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "StockFlow"
    environment: str = "development"
    log_level: str = "INFO"

    # Comma-separated string; use `cors_origin_list` for the parsed form.
    cors_origins: str = "http://localhost:5173"

    database_url: str = Field(
        default="postgresql+psycopg://stockflow:stockflow@localhost:5432/stockflow"
    )
    test_database_url: str = Field(
        default="postgresql+psycopg://stockflow:stockflow@localhost:5432/stockflow_test"
    )

    secret_key: str = "dev-only-change-me"
    access_token_expire_minutes: int = 60

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    @field_validator("log_level")
    @classmethod
    def _valid_log_level(cls, value: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = value.upper()
        if upper not in allowed:
            raise ValueError(f"log_level must be one of {sorted(allowed)}")
        return upper

    @field_validator("secret_key")
    @classmethod
    def _no_default_secret_in_production(cls, value: str, info) -> str:
        environment = (info.data or {}).get("environment", "development")
        if str(environment).lower() == "production" and value.startswith("dev-only"):
            raise ValueError("SECRET_KEY must be set to a strong value in production")
        return value


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
