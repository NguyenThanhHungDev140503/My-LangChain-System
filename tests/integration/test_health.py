"""Integration tests for the orchestrator FastAPI application."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from orchestrator.config import Settings
from orchestrator.main import create_app


@pytest.fixture
def app_client() -> Iterator[TestClient]:
    settings = Settings(
        nine_router_api_key="unit-secret",
        langsmith_api_key="ls-secret",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


def test_liveness_is_dependency_free(app_client: TestClient) -> None:
    response = app_client.get("/health/live")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert "unit-secret" not in response.text
    assert "ls-secret" not in response.text


def test_readiness_reflects_initialized_config(app_client: TestClient) -> None:
    response = app_client.get("/health/ready")

    assert response.status_code == 200
    body = response.text
    assert "unit-secret" not in body
    assert "ls-secret" not in body
    assert "ok" in body


def test_request_id_round_trip(app_client: TestClient) -> None:
    response = app_client.get("/health/live", headers={"X-Request-ID": "req_abcdef123456"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "req_abcdef123456"


def test_invalid_request_id_is_replaced(app_client: TestClient) -> None:
    response = app_client.get("/health/live", headers={"X-Request-ID": "bad value!"})

    assert response.status_code == 200
    new_id = response.headers["X-Request-ID"]
    assert new_id.startswith("req_")
    assert "bad" not in new_id


def test_two_requests_have_isolated_ids(app_client: TestClient) -> None:
    first = app_client.get("/health/live").headers["X-Request-ID"]
    second = app_client.get("/health/live").headers["X-Request-ID"]

    assert first != second


def test_app_factory_attaches_settings() -> None:
    settings = Settings(app_env="production", max_concurrent_requests=3)
    app = create_app(settings)

    assert app.state.settings.app_env == "production"
    assert app.state.settings.max_concurrent_requests == 3