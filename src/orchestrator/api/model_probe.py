"""Internal model probe endpoint.

This endpoint exists so Phase 6 deployment can verify the orchestrator
can reach 9router without exposing the dependency to the public dashboard.
It is **always** registered with the application — the
``ENABLE_MODEL_PROBE`` flag controls behaviour, not registration.

* When ``ENABLE_MODEL_PROBE=false`` (default) the endpoint returns a
  stable 503 with ``detail="model_probe_disabled"`` and never invokes
  the adapter. This is the v1 safe default (FOUND-01).
* When ``ENABLE_MODEL_PROBE=true`` the endpoint issues a single
  cheap adapter call, wrapped in ``asyncio.timeout(request_timeout_seconds)``
  so a slow 9router cannot exhaust the request envelope. The per-call
  model timeout (``Settings.model_timeout_seconds``) is enforced
  inside the adapter itself.

When ``Settings.langsmith_tracing`` is true the handler wraps the probe
in a :class:`TracingManager` run. The returned payload includes a
``trace_id`` only when tracing is actually exporting; in disabled mode
the field is omitted so the response never advertises a fake ID.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from orchestrator.config import Settings
from orchestrator.core.errors import (
    AdapterConstructionError,
    ModelCallTimeoutError,
    ModelProbeDisabledError,
    RequestTimeoutError,
)
from orchestrator.llm.adapter import build_adapter
from orchestrator.observability.logging import log_event
from orchestrator.observability.tracing import TraceRun, TracingManager


router = APIRouter(tags=["internal"])


_DISABLED_DETAIL = "model_probe_disabled"
_DISABLED_STATUS_CODE = 503


async def _invoke_probe_chat(adapter) -> Any:
    """Issue one cheap adapter invocation and normalise the response.

    Pulled into a helper so the route handler can stay focused on
    policy: gate, then bound, then call. ``adapter.chat.ainvoke`` is
    the canonical LangChain OpenAI async call; it carries its own
    ``timeout`` (the per-model budget).
    """

    from langchain_core.messages import HumanMessage

    response = await adapter.chat.ainvoke([HumanMessage(content="ping")])
    content = getattr(response, "content", None)
    if isinstance(content, list):
        text = "".join(str(part) for part in content)
    else:
        text = str(content) if content is not None else ""
    return {"model": adapter.config.model, "tokens": len(text)}


@router.get("/internal/model-probe")
async def model_probe(request: Request) -> dict[str, Any]:
    """Probe the configured 9router adapter.

    Always registered. The ``ENABLE_MODEL_PROBE`` flag short-circuits
    *before* any adapter work, so disabled mode is a pure config read
    with no side effects. When enabled the call is bounded by
    ``Settings.request_timeout_seconds``; the per-model timeout from
    ``Settings.model_timeout_seconds`` is enforced inside the adapter.
    A trace is opened on every call, but the response only echoes a
    ``trace_id`` when ``Settings.langsmith_tracing`` is true.
    """

    settings: Settings = request.app.state.settings
    adapter = getattr(request.app.state, "adapter", None)
    tracing: TracingManager | None = getattr(request.app.state, "tracing", None)
    request_id = getattr(request.state, "request_id", None)
    trace: TraceRun | None = None
    outcome = "ok"
    error_exc: BaseException | None = None

    if tracing is not None:
        trace = tracing.start_run(
            operation="model_probe",
            request_id=(request_id or "req_unknown"),
            inputs={"endpoint": "/internal/model-probe"},
            tags=["model_probe"],
        )

    try:
        if not settings.enable_model_probe:
            log_event(
                "model",
                status="skipped",
                request_id=request_id,
                detail={"reason": _DISABLED_DETAIL, "endpoint": "/internal/model-probe"},
            )
            outcome = "skipped"
            response = JSONResponse(
                status_code=_DISABLED_STATUS_CODE,
                content={
                    "status": "disabled",
                    "detail": _DISABLED_DETAIL,
                    "model": settings.nine_router_model,
                },
            )
            if trace is not None and trace.enabled:
                response.headers["X-Trace-Id"] = trace.trace_id or ""
            return response

        if adapter is None:  # pragma: no cover - lifespan invariant
            log_event(
                "error",
                status="fail",
                request_id=request_id,
                detail={"error": "adapter_not_initialised", "endpoint": "/internal/model-probe"},
            )
            outcome = "error"
            return {
                "status": "error",
                "detail": "adapter_not_initialised",
                "model": settings.nine_router_model,
            }

        try:
            async with asyncio.timeout(settings.request_timeout_seconds):
                probe = await _invoke_probe_chat(adapter)
        except TimeoutError as exc:
            log_event(
                "error",
                status="fail",
                request_id=request_id,
                detail={
                    "error": "request_timeout",
                    "timeout_seconds": settings.request_timeout_seconds,
                    "endpoint": "/internal/model-probe",
                },
            )
            outcome = "error"
            error_exc = exc
            raise RequestTimeoutError(
                timeout_seconds=settings.request_timeout_seconds
            ) from exc
        except AdapterConstructionError:
            outcome = "error"
            raise
        except Exception as exc:  # noqa: BLE001 - normalise all adapter failures
            log_event(
                "error",
                status="fail",
                request_id=request_id,
                detail={"error": type(exc).__name__, "endpoint": "/internal/model-probe"},
            )
            outcome = "error"
            error_exc = exc
            return {
                "status": "error",
                "detail": type(exc).__name__,
                "model": settings.nine_router_model,
            }

        log_event(
            "model",
            status="ok",
            request_id=request_id,
            detail={"endpoint": "/internal/model-probe", "model": probe["model"]},
        )
        return {
            "status": "ok",
            "model": probe["model"],
            "tokens": probe["tokens"],
            "trace_id": trace.trace_id if trace is not None and trace.enabled else None,
        }
    finally:
        if tracing is not None and trace is not None:
            tracing.finish_run(trace, outcome=outcome, error=error_exc)


__all__ = [
    "router",
    "model_probe",
    "ModelProbeDisabledError",
    "ModelCallTimeoutError",
]