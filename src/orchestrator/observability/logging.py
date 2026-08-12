"""Structured JSON logging with redaction and correlation IDs.

A single sink emits one JSON object per line on stdout. Each event includes
the correlation IDs (``request_id``, ``research_run_id``, ``proposal_id``)
when supplied, the event category, status, latency, and a free-form
``detail`` payload that is run through :func:`orchestrator.core.redaction.redact`
before serialization.
"""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any, Final, Mapping

from orchestrator.core.redaction import redact

VALID_EVENTS: Final[frozenset[str]] = frozenset(
    {
        "request",
        "model",
        "tool",
        "proposal",
        "error",
        "startup",
        "shutdown",
    }
)


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:  # noqa: D401 - stdlib hook
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "event": getattr(record, "event", None),
            "status": getattr(record, "status", None),
            "latency_ms": getattr(record, "latency_ms", None),
            "request_id": getattr(record, "request_id", None),
            "research_run_id": getattr(record, "research_run_id", None),
            "proposal_id": getattr(record, "proposal_id", None),
            "detail": getattr(record, "detail", None),
            "message": record.getMessage(),
        }
        cleaned = {k: v for k, v in payload.items() if v is not None}
        cleaned["detail"] = redact(cleaned.get("detail"))
        return json.dumps(cleaned, default=str, sort_keys=False, ensure_ascii=False)


def _build_logger(name: str = "orchestrator") -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    if not any(isinstance(h, logging.StreamHandler) for h in logger.handlers):
        handler = logging.StreamHandler(stream=sys.stdout)
        handler.setFormatter(_JsonFormatter())
        logger.addHandler(handler)
    logger.propagate = False
    return logger


_LOGGER: logging.Logger = _build_logger()


def configure(level: int = logging.INFO, *, stream: Any = None) -> None:
    """Reconfigure the global logger (used by tests to swap the stream)."""
    global _LOGGER
    for handler in list(_LOGGER.handlers):
        _LOGGER.removeHandler(handler)
    _LOGGER.setLevel(level)
    handler = logging.StreamHandler(stream=stream if stream is not None else sys.stdout)
    handler.setFormatter(_JsonFormatter())
    _LOGGER.addHandler(handler)
    _LOGGER.propagate = False


def log_event(
    event: str,
    *,
    status: str = "ok",
    detail: Mapping[str, Any] | None = None,
    request_id: str | None = None,
    research_run_id: str | None = None,
    proposal_id: str | None = None,
    latency_ms: float | int | None = None,
    level: int = logging.INFO,
) -> None:
    """Emit one structured event.

    Args:
        event: One of ``request``, ``model``, ``tool``, ``proposal``,
            ``error``, ``startup``, ``shutdown``. Unknown values are coerced
            to ``error`` so observability never silently drops a record.
        status: Free-form status string (``ok``, ``degraded``, ``fail``...).
        detail: Mapping of event-specific fields. Values pass through
            :func:`redact` before serialization.
        request_id: Request correlation ID, when known.
        research_run_id: Research run ID, when applicable.
        proposal_id: Proposal ID, when applicable.
        latency_ms: Operation latency in milliseconds.
        level: Stdlib log level (defaults to INFO).
    """
    safe_event = event if event in VALID_EVENTS else "error"
    extra = {
        "event": safe_event,
        "status": status,
        "detail": dict(detail) if detail is not None else None,
        "request_id": request_id,
        "research_run_id": research_run_id,
        "proposal_id": proposal_id,
        "latency_ms": latency_ms,
    }
    _LOGGER.log(level, f"{safe_event}:{status}", extra=extra)


def get_logger() -> logging.Logger:
    """Return the module's underlying logger (useful for tests)."""
    return _LOGGER
