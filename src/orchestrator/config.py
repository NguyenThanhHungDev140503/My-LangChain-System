"""Typed application configuration loaded from environment variables.

The orchestrator is intentionally a thin runtime: it routes all model calls
through 9router and keeps dependency URLs internal. ``Settings`` is the single
source of truth for that configuration and is consumed by FastAPI dependency
providers in ``orchestrator.api`` modules.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, HttpUrl, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Validated application configuration."""

    model_config = SettingsConfigDict(
        env_prefix="ORCHESTRATOR_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = Field(
        default="orchestrator",
        description="Service name used in health responses and structured logs.",
    )
    environment: Literal["development", "staging", "production"] = Field(
        default="development",
        description="Deployment environment; controls log verbosity and probes.",
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(
        default="INFO",
        description="Minimum log level emitted by structlog.",
    )

    nine_router_base_url: HttpUrl = Field(
        default=HttpUrl("http://nine-router:9000/v1"),
        description="OpenAI-compatible endpoint exposed by 9router.",
    )
    nine_router_api_key: str = Field(
        default="dev-placeholder",
        min_length=1,
        description="Credential presented to 9router; never exposed to clients.",
    )
    nine_router_default_model: str = Field(
        default="gpt-4o-mini",
        min_length=1,
        description="Model name passed through 9router when callers omit one.",
    )

    enable_model_probe: bool = Field(
        default=False,
        description="When true, /health/ready probes 9router with a cheap call.",
    )

    max_concurrent_requests: int = Field(
        default=2,
        ge=1,
        le=16,
        description="Upper bound on in-flight research requests; enforced by semaphore.",
    )
    request_timeout_seconds: float = Field(
        default=30.0,
        gt=0,
        le=300,
        description="Hard timeout for any single HTTP request to the orchestrator.",
    )

    @field_validator("nine_router_api_key")
    @classmethod
    def _reject_empty_credential(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("nine_router_api_key must not be blank")
        return stripped

    @property
    def is_development(self) -> bool:
        return self.environment == "development"


def load_settings() -> Settings:
    """Construct a fresh ``Settings`` instance from the current environment."""

    return Settings()
