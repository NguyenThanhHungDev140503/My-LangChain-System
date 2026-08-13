"""Unit tests for ``orchestrator.config.Settings``."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from orchestrator.config import Settings, load_settings


def test_defaults_match_research_contract() -> None:
    settings = Settings()

    assert settings.enable_model_probe is False
    assert settings.app_env == "local"
    assert settings.max_concurrent_requests == 2
    assert settings.request_timeout_seconds == 30
    assert settings.model_timeout_seconds == 20
    assert settings.max_input_chars == 4000
    assert settings.max_output_tokens == 512
    assert str(settings.nine_router_base_url) == "http://9router:8000/v1"
    assert settings.langsmith_tracing is False


def test_enable_model_probe_accepts_true() -> None:
    settings = Settings(enable_model_probe=True)
    assert settings.enable_model_probe is True


def test_enable_model_probe_rejects_non_boolean() -> None:
    with pytest.raises(ValidationError):
        Settings(enable_model_probe="maybe")  # type: ignore[arg-type]


def test_blank_nine_router_credential_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(nine_router_api_key="   ")


def test_blank_langsmith_credential_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(langsmith_api_key="")


def test_retrieval_and_mcp_settings_validation() -> None:
    # Blank retrieval credentials
    with pytest.raises(ValidationError):
        Settings(lightrag_api_key="   ")
    with pytest.raises(ValidationError):
        Settings(cognee_api_key="")

    # URL with credentials
    with pytest.raises(ValidationError):
        Settings(lightrag_base_url="http://user:pass@lightrag:8020")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        Settings(cognee_base_url="http://user:pass@cognee:8000")  # type: ignore[arg-type]

    # Out of range evidence limits
    with pytest.raises(ValidationError):
        Settings(max_evidence_chars_per_source=0)
    with pytest.raises(ValidationError):
        Settings(max_evidence_chars_total=0)

    # Rejected mcp_allowed_origins
    invalid_origins = [
        ("*",),
        ("https://user:pass@admin.orchestrator.test",),
        ("https://admin.orchestrator.test/path",),
        ("https://admin.orchestrator.test?x=1",),
        ("ftp://admin.orchestrator.test",),
        ("not-a-url",),
        ("https://admin.orchestrator.test  ",),
        ("https://admin.orchestrator.test", "https://admin.orchestrator.test"),  # duplicate
    ]
    for orig in invalid_origins:
        with pytest.raises(ValidationError):
            Settings(mcp_allowed_origins=orig)

    # Valid origin passes
    valid_settings = Settings(
        mcp_allowed_origins=("https://admin.orchestrator.test", "http://localhost:3000")
    )
    assert len(valid_settings.mcp_allowed_origins) == 2


def test_url_with_credentials_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(nine_router_base_url="http://user:token@9router:8000/v1")  # type: ignore[arg-type]


def test_concurrency_bounds_enforced() -> None:
    with pytest.raises(ValidationError):
        Settings(max_concurrent_requests=0)
    with pytest.raises(ValidationError):
        Settings(max_concurrent_requests=64)


def test_timeouts_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        Settings(request_timeout_seconds=0)
    with pytest.raises(ValidationError):
        Settings(model_timeout_seconds=-5)


def test_input_and_output_bounds_enforced() -> None:
    with pytest.raises(ValidationError):
        Settings(max_input_chars=0)
    with pytest.raises(ValidationError):
        Settings(max_output_tokens=0)


def test_environment_constrained() -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="qa")  # type: ignore[arg-type]


def test_is_local_helper() -> None:
    assert Settings(app_env="local").is_local is True
    assert Settings(app_env="development").is_local is True
    assert Settings(app_env="production").is_local is False


def test_env_loading_from_uppercase(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENABLE_MODEL_PROBE", "true")
    monkeypatch.setenv("MAX_CONCURRENT_REQUESTS", "4")
    monkeypatch.setenv("NINE_ROUTER_MODEL", "qwen-test")

    settings = load_settings()

    assert settings.enable_model_probe is True
    assert settings.max_concurrent_requests == 4
    assert settings.nine_router_model == "qwen-test"


def test_secret_values_have_explicit_redaction_marker() -> None:
    """Settings stores secrets but they must be masked via the redaction layer."""

    from orchestrator.core.redaction import REDACTED, redact

    settings = Settings(nine_router_api_key="unit-secret", langsmith_api_key="ls-secret")

    masked = redact(settings.model_dump())

    assert masked["nine_router_api_key"] == REDACTED
    assert masked["langsmith_api_key"] == REDACTED
    # Non-secret values still readable.
    assert masked["nine_router_model"] == "orchestrator-test"