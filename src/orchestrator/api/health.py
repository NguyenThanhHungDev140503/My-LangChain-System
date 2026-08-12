"""Liveness and readiness endpoints.

The orchestrator exposes two probes:

* ``GET /health/live`` — liveness. Always returns 200 when the process can
  answer HTTP. Performs no dependency checks.
* ``GET /health/ready`` — readiness. Returns 200 only when ``Settings`` are
  valid and the typed configuration is initialized. It must NOT perform a
  model call; doing so would couple startup to 9router availability.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from orchestrator.config import Settings

router = APIRouter(tags=["health"])


def _settings_dep(request: Request) -> Settings:
    """Resolve :class:`Settings` from the application's state.

    A bare ``settings: Settings`` parameter on a route would be interpreted
    by FastAPI as a request body, so GET requests would be rejected with a
    422. Resolving through ``Depends`` keeps the routes callable over HTTP
    while still surfacing a clean ``Settings`` instance to handlers.
    """

    settings = getattr(request.app.state, "settings", None)
    if settings is None:  # pragma: no cover - defensive guard for misconfigured startup
        raise RuntimeError("Settings not initialised on application state")
    return settings


SettingsDep = Annotated[Settings, Depends(_settings_dep)]


def _safe_payload(settings: Settings, *, ready: bool) -> dict[str, Any]:
    """Build a minimal response that never exposes credentials."""

    return {
        "status": "ok" if ready else "starting",
        "service": "langchain-research-orchestrator",
        "env": settings.app_env,
        "model": settings.nine_router_model,
    }


@router.get("/health/live")
async def live(settings: SettingsDep, request: Request) -> dict[str, Any]:
    """Process liveness — always 200, no dependencies."""

    return _safe_payload(settings, ready=True)


@router.get("/health/ready")
async def ready(settings: SettingsDep, request: Request) -> dict[str, Any]:
    """Readiness — 200 only after valid configuration initialization."""

    is_ready = bool(getattr(request.app.state, "ready", False))
    return _safe_payload(settings, ready=is_ready)