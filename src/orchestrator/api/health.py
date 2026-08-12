"""Liveness and readiness endpoints.

The orchestrator must report process health without depending on any external
service so a sidecar or platform can restart it on crash. Readiness adds one
optional dependency: when ``enable_model_probe`` is true the readiness endpoint
performs a cheap 9router call to confirm the model gateway is reachable.

Both endpoints are dependency-free at the FastAPI routing layer so they remain
responsive during partial startup, before auth or research services are wired
in by later plans.
"""

from __future__ import annotations

from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field

from orchestrator.config import Settings

router = APIRouter(tags=["health"])


class HealthStatus(BaseModel):
    """Response payload shared by liveness and readiness."""

    status: str = Field(description="Overall status: ok | starting | degraded.")
    service: str = Field(description="Configured service name.")
    environment: str = Field(description="Deployment environment label.")
    enable_model_probe: bool = Field(
        description="Whether readiness probes the model gateway."
    )


def _settings_dep(request: Request) -> Settings:
    settings = getattr(request.app.state, "settings", None)
    if settings is None:  # pragma: no cover - defensive guard for misconfigured startup
        raise RuntimeError("Settings not initialised on application state")
    return settings


SettingsDep = Annotated[Settings, Depends(_settings_dep)]


@router.get("/health/live", response_model=HealthStatus, status_code=status.HTTP_200_OK)
async def liveness(settings: SettingsDep) -> HealthStatus:
    """Cheap process-up check used by orchestrators and load balancers."""

    return HealthStatus(
        status="ok",
        service=settings.app_name,
        environment=settings.environment,
        enable_model_probe=settings.enable_model_probe,
    )


@router.get("/health/ready", response_model=HealthStatus)
async def readiness(
    settings: SettingsDep,
    response_model: type[HealthStatus] = HealthStatus,
) -> HealthStatus:
    """Readiness signal — returns 200 only when configuration is initialized."""

    if not settings.enable_model_probe:
        return HealthStatus(
            status="ok",
            service=settings.app_name,
            environment=settings.environment,
            enable_model_probe=False,
        )

    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            await client.get(
                str(settings.nine_router_base_url).rstrip("/") + "/models",
                headers={"Authorization": f"Bearer {settings.nine_router_api_key}"},
            )
    except httpx.HTTPError:
        return HealthStatus(
            status="degraded",
            service=settings.app_name,
            environment=settings.environment,
            enable_model_probe=True,
        )

    return HealthStatus(
        status="ok",
        service=settings.app_name,
        environment=settings.environment,
        enable_model_probe=True,
    )
