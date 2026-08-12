"""FastAPI application factory and entrypoint for the orchestrator service.

Phase 1 keeps the surface intentionally minimal: typed configuration, two
health endpoints, and one Uvicorn worker (see ``docs/dependency-lockfile-workflow.md``
and the deployment plan in Phase 6 for the runbook).

The factory returns a configured ``FastAPI`` instance; ``main`` exists for the
``uvicorn orchestrator.main:app`` invocation pattern.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
import structlog._log_levels as _levels
from fastapi import FastAPI

from orchestrator.api.health import router as health_router
from orchestrator.config import Settings, load_settings

logger = structlog.get_logger(__name__)


_LOG_LEVEL_NAMES = {
    "DEBUG": _levels.DEBUG,
    "INFO": _levels.INFO,
    "WARNING": _levels.WARNING,
    "ERROR": _levels.ERROR,
}


def _configure_logging(settings: Settings) -> None:
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(_LOG_LEVEL_NAMES[settings.log_level]),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    logger.info(
        "orchestrator.startup",
        service=settings.app_name,
        environment=settings.environment,
        enable_model_probe=settings.enable_model_probe,
    )
    try:
        yield
    finally:
        logger.info("orchestrator.shutdown", service=settings.app_name)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construct the FastAPI application with validated settings."""

    resolved = settings or load_settings()
    _configure_logging(resolved)

    app = FastAPI(
        title=resolved.app_name,
        version="0.1.0",
        lifespan=_lifespan,
        docs_url="/docs" if resolved.is_development else None,
        redoc_url=None,
    )
    app.state.settings = resolved

    app.include_router(health_router)
    return app


app = create_app()
