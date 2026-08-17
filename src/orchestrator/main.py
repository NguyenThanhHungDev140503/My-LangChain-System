"""FastAPI application factory and middleware composition.

The factory wires typed settings, JSON logging, correlation ID middleware,
and health endpoints. Composition only — route modules never read
``os.environ`` and never construct external clients.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pathlib import Path

import httpx
from redis.asyncio import Redis
from orchestrator.api.health import router as health_router
from orchestrator.api.auth import router as auth_router
from orchestrator.api.audit import router as audit_router
from orchestrator.api.model_probe import router as model_probe_router
from orchestrator.api.proposals import router as proposals_router
from orchestrator.proposals.executor import ProposalExecutor
from orchestrator.proposals.service import proposal_service
from orchestrator.api.protected import router as protected_router
from orchestrator.api.research import router as research_router
from orchestrator.mcp.research import create_research_mcp_app
from orchestrator.retrieval.lightrag import LightRAGReadAdapter
from orchestrator.retrieval.cognee import CogneeReadAdapter
from orchestrator.core.limits import build_concurrency_limiter
from orchestrator.core.session_store import SessionStore
from orchestrator.research.service import ResearchService
from orchestrator.config import Settings, load_settings
from orchestrator.core.ids import (
    clear_request_context,
    new_request_id,
    set_request_context,
)
from orchestrator.llm.adapter import build_adapter
from orchestrator.observability.logging import configure_logging, log_event
from orchestrator.observability.tracing import TracingManager
from orchestrator.db.session import get_sessionmaker
from orchestrator.services.bootstrap import bootstrap_admin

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
    if not hasattr(app.state, "session_store"):
        app.state.redis = Redis.from_url(settings.redis_url, decode_responses=True)
        app.state.session_store = SessionStore(app.state.redis)

    # Wire HTTP client, retrieval adapters, limiter, and ResearchService
    lightrag_client = httpx.AsyncClient(base_url=str(settings.lightrag_base_url))
    cognee_client = httpx.AsyncClient(base_url=str(settings.cognee_base_url))
    app.state.lightrag_client = lightrag_client
    app.state.cognee_client = cognee_client

    lightrag_adapter = LightRAGReadAdapter(client=lightrag_client, settings=settings)
    cognee_adapter = CogneeReadAdapter(client=cognee_client, settings=settings)
    limiter = build_concurrency_limiter(settings)

    app.state.research_service = ResearchService(
        settings=settings,
        lightrag_adapter=lightrag_adapter,
        cognee_adapter=cognee_adapter,
        limiter=limiter,
        model_adapter=app.state.adapter,
        tracing_manager=app.state.tracing,
    )
    proposal_executor = ProposalExecutor(
        lightrag_adapter=lightrag_adapter,
        cognee_adapter=cognee_adapter,
    )
    proposal_service.executor = proposal_executor
    app.state.proposal_executor = proposal_executor
    app.state.proposal_service = proposal_service

    app.state.ready = True

    # Run admin bootstrapper on empty DB if configured
    try:
        sm = get_sessionmaker(settings)
        async with sm() as db_session:
            await bootstrap_admin(db_session, settings)
    except Exception as exc:
        log_event(
            "bootstrap.error",
            status="failed",
            detail={"error": str(exc)},
        )

    try:
        yield
    finally:
        app.state.ready = False
        for client_name in ("lightrag_client", "cognee_client"):
            client = getattr(app.state, client_name, None)
            if client:
                await client.aclose()
                setattr(app.state, client_name, None)
        if hasattr(app.state, "redis"):
            await app.state.redis.aclose()
            app.state.redis = None
        app.state.session_store = None
        app.state.research_service = None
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
    # Surface typed Settings on app.state from the moment the app is
    # constructed. The lifespan re-asserts it after adapter initialization
    # so non-test callers see the same value regardless of which path runs
    # first; test callers that never enter the lifespan (e.g. ``app_factory``
    # introspection) still observe a valid ``Settings`` instance.
    app.state.settings = resolved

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
        if "X-Request-ID" not in response.headers:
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
    app.include_router(auth_router)
    app.include_router(audit_router)
    app.include_router(model_probe_router)
    app.include_router(protected_router)
    app.include_router(research_router)
    app.include_router(proposals_router)

    static_dist = (Path(__file__).parent / "static" / "dist").resolve()
    static_assets = static_dist / "assets"
    if static_dist.is_dir() and static_assets.is_dir():
        app.mount("/assets", StaticFiles(directory=static_assets), name="dashboard-assets")

        @app.get("/", include_in_schema=False)
        async def dashboard_index() -> FileResponse:
            return FileResponse(static_dist / "index.html")

        @app.get("/{path:path}", include_in_schema=False)
        async def dashboard_fallback(path: str) -> FileResponse:
            requested_path = f"/{path}"
            if requested_path in ("/api", "/health", "/internal") or requested_path.startswith(
                ("/api/", "/health/", "/internal/", "/mcp/")
            ):
                raise HTTPException(status_code=404, detail="Not found")
            requested = (static_dist / path).resolve()
            if requested.is_file() and (requested == static_dist or static_dist in requested.parents):
                return FileResponse(requested)
            return FileResponse(static_dist / "index.html")

    mcp_asgi = create_research_mcp_app(app)
    app.mount("/mcp", mcp_asgi)

    return app


app = create_app()
