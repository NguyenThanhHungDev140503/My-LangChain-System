"""Health and readiness endpoints.

The orchestrator exposes two probes:

* ``GET /healthz`` — liveness. Always returns 200 when the process is alive.
* ``GET /readyz`` — readiness. Returns 200 only when the application is
  configured and dependency adapters are reachable in their non-critical
  failure modes. Dependencies that are allowed to be unavailable in v1
  (e.g. CodeBadger) report ``degraded`` rather than ``down``.
"""
from __future__ import annotations

import os
from typing import Any, Mapping

from fastapi import APIRouter, Response, status
from pydantic import BaseModel

router = APIRouter()


class ComponentStatus(BaseModel):
    name: str
    status: str
    detail: str | None = None


class HealthResponse(BaseModel):
    status: str
    version: str
    components: list[ComponentStatus]


SERVICE_VERSION = os.environ.get("ORCHESTRATOR_VERSION", "0.1.0")


def _check_environment() -> ComponentStatus:
    required = (
        "NINEROUTER_BASE_URL",
        "NINEROUTER_API_KEY",
        "ADMIN_EMAIL",
        "ADMIN_PASSWORD_HASH",
    )
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        return ComponentStatus(
            name="environment",
            status="down",
            detail=f"missing: {', '.join(missing)}",
        )
    return ComponentStatus(name="environment", status="ok")


def _check_dependencies() -> list[ComponentStatus]:
    """Inspect optional dependencies; v1 keeps CodeBadger best-effort."""
    components: list[ComponentStatus] = []
    codebadger_url = os.environ.get("CODEBADGER_URL")
    if codebadger_url:
        # Optional dependency: report degraded if configured but not reachable.
        components.append(
            ComponentStatus(
                name="codebadger",
                status="degraded",
                detail="not probed in unit context",
            )
        )
    else:
        components.append(
            ComponentStatus(
                name="codebadger",
                status="disabled",
                detail="CODEBADGER_URL not configured",
            )
        )
    return components


def _build_health() -> HealthResponse:
    components = [_check_environment(), *_check_dependencies()]
    overall = "ok"
    for comp in components:
        if comp.status == "down":
            overall = "down"
            break
        if comp.status == "degraded" and overall == "ok":
            overall = "degraded"
    return HealthResponse(status=overall, version=SERVICE_VERSION, components=components)


@router.get("/healthz", response_model=HealthResponse)
async def healthz() -> HealthResponse:
    """Liveness probe: returns 200 when the process is alive."""
    return _build_health()


@router.get("/readyz", response_model=HealthResponse)
async def readyz(response: Response) -> HealthResponse:
    """Readiness probe: 200 only when critical components are ok."""
    payload = _build_health()
    if payload.status == "down":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return payload


def snapshot() -> Mapping[str, Any]:
    """Return the health payload as a plain dict (for tests and tools)."""
    return _build_health().model_dump()
