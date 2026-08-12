"""FastAPI application factory and middleware composition.

The factory wires typed settings, JSON logging, correlation ID middleware,
and health endpoints. Composition only — route modules never read
``os.environ`` and never construct external clients.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response

from orchestrator.api.health import ready as ready_endpoint
from orchestrator.api.health import router as health_router
from orchestrator.api.model_probe import router as model_probe_router
from orchestrator.config import Settings, load_settings
from orchestrator.core.ids import (
    clear_request_context,
    new_request_id,
    set_request_context,
)
from orchestrator.llm.adapter import build_adapter
from orchestrator.observability.logging import configure_logging, log_event
from orchestrator.observability.tracing import TracingManager

_REQUEST_ID_VALID_CHARS = set(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._:-"
)
_MAX_INBOUND_REQUEST_ID = 128


def _valid_inbound_request_id(value: str) -> str | None:
    if not value or len(value) > _MAX_INBOUND_REQUEST_ID:
        return None
    if any(ch not in _REQUEST_ID_VALID_CHARS for ch in value):
        return None
    return value


@asynccontextmanager
async def _lifespan(app: FastAPI, settings: Settings) -> AsyncIterator[None]:
    configure_logging(settings)
    log_event(
        "startup",
        status="ok",
        detail={"env": settings.app_env, "model": settings.nine_router_model},
    )
    app.state.settings = settings
    app.state.adapter = build_adapter(settings)
    app.state.tracing = TracingManager.from_settings(settings)
    app.state.ready = True
    try:
        yield
    finally:
        app.state.ready = False
        app.state.adapter = None
        app.state.tracing = None
        log_event("shutdown", status="ok", detail={"env": settings.app_env})


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build a configured ``FastAPI`` instance for tests or production."""

    resolved = settings or load_settings()
    app = FastAPI(
        title="LangChain Research Orchestrator",
        version="0.1.0",
        lifespan=lambda _a: _lifespan(app, resolved),
    )

    @app.middleware("http")
    async def _request_id_middleware(request: Request, call_next):
        inbound = request.headers.get("X-Request-ID")
        request_id = _valid_inbound_request_id(inbound or "") or new_request_id()
        token = set_request_context(request_id)
        try:
            log_event(
                "request.start",
                detail={"method": request.method, "path": request.url.path},
            )
            response: Response = await call_next(request)
        except BaseException:
            log_event(
                "request.error",
                detail={"method": request.method, "path": request.url.path},
            )
            raise
        finally:
            clear_request_context(token)
        response.headers["X-Request-ID"] = request_id
        log_event(
            "request.end",
            detail={
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
            },
        )
        return response

    app.include_router(health_router)
    app.include_router(model_probe_router)

    @app.get("/health/ready", include_in_schema=False)
    async def _ready_alias(request: Request):
        return ready_endpoint(
            request.app.state.settings,  # type: ignore[attr-defined]
            ready=bool(getattr(request.app.state, "ready", False)),
        )

    return app


app = create_app()