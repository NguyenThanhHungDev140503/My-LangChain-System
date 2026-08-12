"""Integration tests for ``/internal/model-probe``.

Verifies the contract from the plan brief:

* The route is **always** registered regardless of ``ENABLE_MODEL_PROBE``.
* Disabled mode returns the stable 503 ``model_probe_disabled`` payload
  and never invokes the adapter.
* Enabled mode wraps the probe in ``Settings.request_timeout_seconds``,
  distinct from ``Settings.model_timeout_seconds``.
* Probe expiry cancels the in-flight adapter call (no orphan coroutines).
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient

from orchestrator.api.model_probe import _DISABLED_DETAIL
from orchestrator.config import Settings
from orchestrator.core.errors import RequestTimeoutError
from orchestrator.main import create_app


@dataclass
class _FakeChat:
    """Stand-in for the LangChain ``ChatOpenAI`` async client."""

    delay: float = 0.0
    text: str = "pong"
    raised: Exception | None = None
    started: int = 0
    finished: int = 0

    async def ainvoke(self, _messages: Any) -> Any:
        self.started += 1
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            if self.raised is not None:
                raise self.raised
            return _FakeMessage(self.text)
        finally:
            self.finished += 1


@dataclass
class _FakeMessage:
    content: str


def _install_fake_adapter(app, chat: _FakeChat) -> None:
    """Inject a deterministic adapter into ``app.state`` after lifespan startup."""

    from orchestrator.llm.adapter import ModelAdapter
    from orchestrator.llm.nine_router import build_nine_router_config

    settings: Settings = app.state.settings
    adapter = ModelAdapter(
        chat=chat,  # type: ignore[arg-type]
        config=build_nine_router_config(settings),
    )
    app.state.adapter = adapter


@pytest.fixture
def disabled_app() -> Iterator[TestClient]:
    settings = Settings(enable_model_probe=False)
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


@pytest.fixture
def enabled_app() -> Iterator[tuple[TestClient, _FakeChat]]:
    settings = Settings(enable_model_probe=True, request_timeout_seconds=2, model_timeout_seconds=1)
    app = create_app(settings)
    fake = _FakeChat(text="hello")
    with TestClient(app) as client:
        _install_fake_adapter(app, fake)
        yield client, fake


def test_route_always_registered(disabled_app: TestClient) -> None:
    """Even when the flag is off, the path resolves."""

    response = disabled_app.get("/internal/model-probe")
    # We expect 503 (disabled) — but a 404 would mean the route is missing.
    assert response.status_code != 404


def test_disabled_returns_503_with_stable_detail(disabled_app: TestClient) -> None:
    response = disabled_app.get("/internal/model-probe")

    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "disabled"
    assert payload["detail"] == _DISABLED_DETAIL
    # Must NOT leak the credential.
    assert "replace-with-secret" not in response.text


def test_disabled_never_invokes_adapter(disabled_app: TestClient) -> None:
    """If the adapter is missing entirely, disabled mode must still respond."""

    # The lifespan for this app still builds a real adapter (it's an
    # unconditional wiring step). We override the adapter to a sentinel
    # to prove disabled mode short-circuits before any adapter call.
    class _Sentinel:
        def __getattr__(self, name: str) -> Any:
            raise AssertionError(f"adapter.{name} should not be called in disabled mode")

    disabled_app.app.state.adapter = _Sentinel()  # type: ignore[assignment]

    response = disabled_app.get("/internal/model-probe")

    assert response.status_code == 503
    assert response.json()["detail"] == _DISABLED_DETAIL


def test_enabled_returns_ok_when_adapter_succeeds(enabled_app: tuple[TestClient, _FakeChat]) -> None:
    client, fake = enabled_app
    response = client.get("/internal/model-probe")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["model"] == enabled_app[0].app.state.settings.nine_router_model
    assert payload["tokens"] == len("hello")
    assert fake.started == 1
    assert fake.finished == 1


def test_enabled_maps_adapter_failure_to_error(enabled_app: tuple[TestClient, _FakeChat]) -> None:
    client, fake = enabled_app
    fake.raised = RuntimeError("gateway exploded")

    response = client.get("/internal/model-probe")

    assert response.status_code == 200  # the route normalises failures to a body
    payload = response.json()
    assert payload["status"] == "error"
    assert payload["detail"] == "RuntimeError"


def test_request_timeout_distinct_from_model_timeout() -> None:
    """When request timeout elapses, the route raises RequestTimeoutError.

    The model timeout is enforced inside the adapter; we keep the
    values different so a regression that conflates them is caught.
    """

    settings = Settings(
        enable_model_probe=True,
        request_timeout_seconds=1,  # small but integer
        model_timeout_seconds=5,  # intentionally larger than request budget
    )
    app = create_app(settings)
    fake = _FakeChat(delay=2.5)  # will overrun the 1s request budget
    with TestClient(app) as client:
        _install_fake_adapter(app, fake)
        with pytest.raises(RequestTimeoutError):
            client.get("/internal/model-probe")

    assert fake.started == 1  # adapter was invoked
    # The coroutine may still be cancelled; we give the loop a tick to reap.
    asyncio.run(asyncio.sleep(0))
    assert fake.finished == 1  # cancelled coroutine still ran its finally block


def test_request_timeout_uses_settings_request_timeout_not_model_timeout() -> None:
    """Regression guard: do NOT use model_timeout for the request envelope."""

    settings = Settings(
        enable_model_probe=True,
        request_timeout_seconds=1,  # small but integer
        model_timeout_seconds=30,
    )
    app = create_app(settings)
    # The fake completes well within model_timeout but exceeds request_timeout.
    fake = _FakeChat(delay=2.0)
    with TestClient(app) as client:
        _install_fake_adapter(app, fake)
        with pytest.raises(RequestTimeoutError) as exc_info:
            client.get("/internal/model-probe")
    assert exc_info.value.timeout_seconds == 1


def test_enabled_uses_local_base_url_only() -> None:
    """The probe must only talk to the configured base URL — no alt endpoints."""

    settings = Settings(
        enable_model_probe=True,
        nine_router_base_url="http://mock-9router:9999/v1",
        request_timeout_seconds=2,
        model_timeout_seconds=1,
    )
    app = create_app(settings)
    fake = _FakeChat(text="hi")
    with TestClient(app) as client:
        _install_fake_adapter(app, fake)
        response = client.get("/internal/model-probe")
        assert response.status_code == 200
        assert str(app.state.adapter.config.base_url) == "http://mock-9router:9999/v1"
        assert fake.started == 1