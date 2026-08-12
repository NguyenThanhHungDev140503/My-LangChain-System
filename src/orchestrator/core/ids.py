"""Correlation and run identifier generation with contextvar plumbing.

Phase 1 exposes ``request_id`` and ``research_run_id`` via ``contextvars`` so
log emitters and adapter code can pick them up without threading the IDs
through every function signature. ``proposal_id`` becomes relevant in Phase 4
but the helpers are defined now for forward compatibility.
"""
from __future__ import annotations

import contextvars
import uuid

REQUEST_ID_PREFIX = "req_"
RESEARCH_RUN_ID_PREFIX = "run_"
PROPOSAL_ID_PREFIX = "prop_"

_request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "orchestrator_request_id", default=None
)
_research_run_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "orchestrator_research_run_id", default=None
)
_proposal_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "orchestrator_proposal_id", default=None
)


def new_request_id() -> str:
    """Generate a fresh request correlation ID."""

    return f"{REQUEST_ID_PREFIX}{uuid.uuid4().hex}"


def new_research_run_id() -> str:
    """Generate a fresh research run ID (used from Phase 3 onward)."""

    return f"{RESEARCH_RUN_ID_PREFIX}{uuid.uuid4().hex}"


def new_proposal_id() -> str:
    """Generate a fresh proposal ID (used from Phase 4 onward)."""

    return f"{PROPOSAL_ID_PREFIX}{uuid.uuid4().hex}"


def set_request_context(request_id: str, *, research_run_id: str | None = None) -> contextvars.Token:
    """Bind ``request_id`` (and optional run id) to the current context."""

    token_req = _request_id_var.set(request_id)
    token_run = _research_run_id_var.set(research_run_id)
    return (token_req, token_run)


def clear_request_context(token: contextvars.Token | tuple[contextvars.Token, contextvars.Token]) -> None:
    """Restore prior contextvar bindings."""

    if isinstance(token, tuple):
        token_req, token_run = token
        _research_run_id_var.reset(token_run)
        _request_id_var.reset(token_req)
        return
    _request_id_var.reset(token)


def current_request_id() -> str | None:
    """Return the active request ID, if any."""

    return _request_id_var.get()


def current_research_run_id() -> str | None:
    """Return the active research run ID, if any."""

    return _research_run_id_var.get()


def current_proposal_id() -> str | None:
    """Return the active proposal ID, if any."""

    return _proposal_id_var.get()