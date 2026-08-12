"""Correlation and run identifier generation.

Provides deterministic, URL-safe IDs for request, research run, and proposal
context. All IDs use stdlib ``uuid4`` and are stable across processes.
"""
from __future__ import annotations

import uuid
from typing import Final

REQUEST_ID_PREFIX: Final[str] = "req_"
RESEARCH_RUN_ID_PREFIX: Final[str] = "run_"
PROPOSAL_ID_PREFIX: Final[str] = "prop_"
CORRELATION_ID_PREFIX: Final[str] = "cor_"

_HEX_CHARS: Final[frozenset[str]] = frozenset("0123456789abcdef")


def _short_hex(length: int = 12) -> str:
    """Return a lowercase hex token of the given length."""
    if length <= 0:
        raise ValueError("length must be positive")
    return uuid.uuid4().hex[:length]


def new_request_id() -> str:
    """Generate a request correlation ID."""
    return f"{REQUEST_ID_PREFIX}{_short_hex(16)}"


def new_research_run_id() -> str:
    """Generate a research run ID tied to one user query."""
    return f"{RESEARCH_RUN_ID_PREFIX}{_short_hex(16)}"


def new_proposal_id() -> str:
    """Generate a proposal ID for a pending mutation request."""
    return f"{PROPOSAL_ID_PREFIX}{_short_hex(16)}"


def new_correlation_id() -> str:
    """Generate a generic correlation ID for cross-service tracing."""
    return f"{CORRELATION_ID_PREFIX}{_short_hex(16)}"


def is_valid_id(value: object, prefix: str | None = None) -> bool:
    """Return True when ``value`` matches the ID shape produced here.

    Optionally restrict to IDs that start with ``prefix`` (e.g. ``"req_"``).
    """
    if not isinstance(value, str) or not value:
        return False
    if prefix is not None and not value.startswith(prefix):
        return False
    body = value[len(prefix):] if prefix is not None else value
    if "_" in body or not body:
        return False
    if not all(ch in _HEX_CHARS for ch in body.lower()):
        return False
    return len(body) >= 8
