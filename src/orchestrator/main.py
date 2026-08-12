"""FastAPI application entry point for the orchestrator.

The application is intentionally minimal in v1: a health router, request
middleware that assigns a ``request_id`` correlation header, and structured
startup/shutdown logging. Authentication, research, and approval routers
are added by later phases.
"""
from __future__ import annotations

import time
import uuid
from typing import Awaitable, Callable

from fastapi import FastAPI, Request, Response

from orchestrator.api.health import router as health_router
from orchestrator.core.ids import new_request_id
from orchestrator.observability.logging import log_event

REQUEST_ID_HEADER = "X-Request-ID"


def create_app() -> FastAPI:
    """Application factory used by Uvicorn and tests."""
    app = FastAPI(
        title="LangChain Research Orchestrator",
        version="0.1.0",
        docs_url="/docs",
        redoc_url=None,
    )
    app.include_router(health_router)

    @app.middleware("http")
    async def _request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get(REQUEST_ID_HEADER) or new_request_id()
        request.state.request_id = request_id
        start = time.perf_counter()
        log_event(
            "request",
            status="received",
            request_id=request_id,
            detail={"method": request.method, "path": request.url.path},
        )
        try:
            response = await call_next(request)
        except Exception as exc:  # noqa: BLE001 - we re-raise after logging
            latency_ms = (time.perf_counter() - start) * 1000.0
            log_event(
                "error",
                status="fail",
                request_id=request_id,
                latency_ms=latency_ms,
                detail={
                    "method": request.method,
                    "path": request.url.path,
                    "error": exc.__class__.__name__,
                },
            )
            raise
        latency_ms = (time.perf_counter() - start) * 1000.0
        response.headers[REQUEST_ID_HEADER] = request_id
        log_event(
            "request",
            status="ok" if response.status_code < 500 else "fail",
            request_id=request_id,
            latency_ms=latency_ms,
            detail={"method": request.method, "path": request.url.path, "status_code": response.status_code},
        )
        return response

    @app.on_event("startup")
    async def _on_startup() -> None:
        log_event("startup", status="ok", detail={"build": uuid.uuid4().hex[:8]})

    @app.on_event("shutdown")
    async def _on_shutdown() -> None:
        log_event("shutdown", status="ok")

    return app


app = create_app()
