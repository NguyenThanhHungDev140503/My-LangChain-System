"""Unit tests for ``orchestrator.config.Settings``."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from orchestrator.config import Settings, load_settings


def test_defaults_are_safe() -> None:
    settings = Settings()

    assert settings.enable_model_probe is False
    assert settings.environment == "development"
    assert settings.max_concurrent_requests == 2
    assert settings.request_timeout_seconds == 30.0
    assert settings.nine_router_default_model == "gpt-4o-mini"


def test_enable_model_probe_accepts_true() -> None:
    settings = Settings(enable_model_probe=True)
    assert settings.enable_model_probe is True


def test_enable_model_probe_rejects_non_boolean() -> None:
    with pytest.raises(ValidationError):
        Settings(enable_model_probe="maybe")  # type: ignore[arg-type]


def test_blank_credential_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(nine_router_api_key="   ")


def test_concurrency_bounds_enforced() -> None:
    with pytest.raises(ValidationError):
        Settings(max_concurrent_requests=0)
    with pytest.raises(ValidationError):
        Settings(max_concurrent_requests=64)


def test_environment_is_constrained() -> None:
    with pytest.raises(ValidationError):
        Settings(environment="qa")  # type: ignore[arg-type]


def test_is_development_helper() -> None:
    assert Settings(environment="development").is_development is True
    assert Settings(environment="production").is_development is False


def test_env_prefix_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORCHESTRATOR_ENABLE_MODEL_PROBE", "true")
    monkeypatch.setenv("ORCHESTRATOR_MAX_CONCURRENT_REQUESTS", "4")

    settings = load_settings()

    assert settings.enable_model_probe is True
    assert settings.max_concurrent_requests == 4
