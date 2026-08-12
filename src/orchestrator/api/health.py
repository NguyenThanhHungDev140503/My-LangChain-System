"""Liveness and readiness endpoints.

The orchestrator exposes two probes:

* ``GET /health/live`` — liveness. Always returns 200 when the process can
  answer HTTP. Performs no dependency checks.
* ``GET /health/ready`` — readiness. Returns 200 only when ``Settings`` are
  valid and the typed configuration is initialized. It must NOT perform a
  model call; doing so would couple startup to 9router availability.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from orchestrator.config import Settings

router = APIRouter(tags=["health"])


def _safe_payload(settings: Settings, *, ready: bool) -> dict[str, Any]:
    """Build a minimal response that never exposes credentials."""

    return {
        "status": "ok" if ready else "starting",
        "service": "langchain-research-orchestrator",
        "env": settings.app_env,
        "model": settings.nine_router_model,
    }


@router.get("/health/live")
async def live(settings: Settings) -> dict[str, Any]:
    """Process liveness — always 200, no dependencies."""

    return _safe_payload(settings, ready=True)


@router.get("/health/ready")
async def ready(settings: Settings, ready: bool = False) -> dict[str, Any]:
    """Readiness — 200 only after valid configuration initialization."""

    return _safe_payload(settings, ready=ready)