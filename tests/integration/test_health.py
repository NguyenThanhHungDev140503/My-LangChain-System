"""Integration tests for the orchestrator FastAPI application."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from orchestrator.config import Settings
from orchestrator.main import create_app


@pytest.fixture
def app_client() -> Iterator[TestClient]:
    settings = Settings(enable_model_probe=False)
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


def test_liveness_returns_ok(app_client: TestClient) -> None:
    response = app_client.get("/health/live")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "orchestrator"
    assert payload["enable_model_probe"] is False


def test_readiness_reflects_initialized_config(app_client: TestClient) -> None:
    response = app_client.get("/health/ready")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["environment"] == "development"


def test_readiness_with_probe_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """When enable_model_probe is true and 9router is reachable, readiness is ok."""

    settings = Settings(enable_model_probe=True)

    class _StubResponse:
        status_code = 200

    class _StubAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self) -> _StubAsyncClient:
            return self

        async def __aexit__(self, *args) -> None:
            return None

        async def get(self, *args, **kwargs) -> _StubResponse:
            return _StubResponse()

    monkeypatch.setattr("orchestrator.api.health.httpx.AsyncClient", _StubAsyncClient)

    app = create_app(settings)
    with TestClient(app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["enable_model_probe"] is True


def test_readiness_with_probe_enabled_and_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(enable_model_probe=True)

    class _BoomClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self) -> _BoomClient:
            return self

        async def __aexit__(self, *args) -> None:
            return None

        async def get(self, *args, **kwargs):
            import httpx

            raise httpx.ConnectError("simulated outage")

    monkeypatch.setattr("orchestrator.api.health.httpx.AsyncClient", _BoomClient)

    app = create_app(settings)
    with TestClient(app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json()["status"] == "degraded"


def test_app_factory_attaches_settings() -> None:
    settings = Settings(environment="staging", max_concurrent_requests=3)
    app = create_app(settings)

    assert app.state.settings.environment == "staging"
    assert app.state.settings.max_concurrent_requests == 3
