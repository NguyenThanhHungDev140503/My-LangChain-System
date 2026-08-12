"""LangSmith tracing with redaction and bounded export.

This module owns the ``TracingManager`` — a single object created at lifespan
start that decides whether traces are exported. It exists so that:

* **Disabled mode** is a pure no-op — no exporter is constructed, no
  callback is registered, no network request can ever fire.
* **Enabled mode** runs every tag, metadata, input and output through
  :mod:`orchestrator.core.redaction`, drops anything not on the allowlist,
  and caps string lengths at 256 chars before handing the payload to a
  LangSmith ``RunTree``.
* Captured payloads can never carry credentials, cookies, raw protected
  markers, or unsanitized provider exceptions.

The manager does **not** call 9router, LangSmith, LightRAG, Cognee, or any
external service directly. It only manipulates ``RunTree`` objects built
in-process. Network export is performed by LangSmith's own batching client
once :meth:`TracingManager.finish_run` calls ``post()`` — and even that is
gated on :attr:`Settings.langsmith_tracing` being true.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from orchestrator.config import Settings
from orchestrator.core.redaction import REDACTED, is_sensitive_key, redact

try:  # langsmith is required runtime; kept in a try-block so the module
    # can still be imported in unit tests that only exercise disabled mode
    # without crashing on a missing optional install.
    from langsmith.run_trees import RunTree  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - defensive
    RunTree = None  # type: ignore[assignment]

# ---------------------------------------------------------------------------
# Allowlists and caps. Anything not on these lists is omitted; anything over
# the cap is truncated. The cap is intentionally tiny so even a successful
# redaction cannot smuggle large payloads out.
# ---------------------------------------------------------------------------

_TRACE_TAG_ALLOWLIST: frozenset[str] = frozenset(
    {
        "operation",
        "endpoint",
        "env",
        "model",
    }
)

_TRACE_METADATA_ALLOWLIST: frozenset[str] = frozenset(
    {
        "request_id",
        "research_run_id",
        "proposal_id",
        "operation",
        "endpoint",
        "env",
        "model",
        "latency_ms",
        "status",
        "outcome",
    }
)

_MAX_STRING_VALUE = 256
_MAX_PAYLOAD_KEYS = 32

_PROTECTED_MARKERS: tuple[str, ...] = (
    "NINE_ROUTER_API_KEY",
    "LANGSMITH_API_KEY",
    "OPENAI_API_KEY",
    "Authorization",
    "Cookie",
    "Set-Cookie",
    "password",
    "passwd",
    "secret",
    "token",
    "access_token",
    "refresh_token",
)

# Matches ``sk-...`` shaped strings, ``Bearer xxx`` sequences, and obvious
# API key prefixes — anything that should never reach a trace payload.
_PROTECTED_VALUE_PATTERN = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|"
    r"Bearer\s+[A-Za-z0-9._\-]{8,}|"
    r"9router[_-]?api[_-]?key\s*[:=]\s*\S+|"
    r"langsmith[_-]?api[_-]?key\s*[:=]\s*\S+)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TraceRun:
    """Handle returned by :meth:`TracingManager.start_run`.

    * ``run`` is the underlying LangSmith ``RunTree`` when enabled, else
      ``None``. Callers must always finish via :meth:`TracingManager.finish_run`
      rather than mutating it directly.
    * ``trace_id`` is the safe correlation ID exposed to clients. When
      tracing is disabled it is ``None`` so the caller can choose to omit
      the field from the response instead of inventing a fake ID.
    * ``enabled`` echoes :attr:`Settings.langsmith_tracing` so callers do
      not need to read settings to know whether the run is live.
    """

    run: Any
    operation: str
    request_id: str
    research_run_id: str | None
    trace_id: str | None
    enabled: bool


@dataclass
class _SafeRun:
    """Minimal stand-in used in disabled mode so callers can still finish."""

    name: str
    inputs: dict[str, Any] = field(default_factory=dict)
    outputs: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    error: str | None = None


def _truncate(value: Any, *, depth: int = 0) -> Any:
    """Return ``value`` with strings capped to :data:`_MAX_STRING_VALUE`."""

    if depth > 4:
        return None
    if isinstance(value, str):
        if len(value) <= _MAX_STRING_VALUE:
            return value
        return value[: _MAX_STRING_VALUE - 3] + "..."
    if isinstance(value, Mapping):
        items: list[tuple[Any, Any]] = []
        for idx, (key, inner) in enumerate(value.items()):
            if idx >= _MAX_PAYLOAD_KEYS:
                items.append((key, REDACTED))
                continue
            items.append((key, _truncate(inner, depth=depth + 1)))
        return dict(items)
    if isinstance(value, (list, tuple)):
        scrubbed = [_truncate(item, depth=depth + 1) for item in value[:_MAX_PAYLOAD_KEYS]]
        return type(value)(scrubbed) if isinstance(value, tuple) else scrubbed
    return value


def _scrub_value(value: Any) -> Any:
    """Return ``value`` with protected markers replaced by :data:`REDACTED`."""

    if isinstance(value, str):
        if not value:
            return value
        if any(marker.lower() in value.lower() for marker in _PROTECTED_MARKERS):
            return REDACTED
        if _PROTECTED_VALUE_PATTERN.search(value):
            return REDACTED
        return value
    return value


def sanitize_trace_metadata(
    metadata: Mapping[str, Any] | None,
    *,
    allowed_keys: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Return a sanitized copy of ``metadata`` safe to attach to a trace.

    Operations applied in order:

    1. Drop any key whose lowercased name is sensitive
       (:func:`orchestrator.core.redaction.is_sensitive_key`) or
       matches a protected marker (e.g. ``NINE_ROUTER_API_KEY``,
       ``LANGSMITH_API_KEY``, ``Authorization``) or is not on the
       allowlist (``allowed_keys`` or :data:`_TRACE_METADATA_ALLOWLIST`).
    2. Walk the value and apply :func:`orchestrator.core.redaction.redact`,
       which already handles credential-shaped strings.
    3. Run :func:`_scrub_value` so protected markers like
       ``"NINE_ROUTER_API_KEY"`` or ``"Bearer xxxxxx"`` are replaced with
       :data:`REDACTED` even when they appear as raw values.
    4. Cap string lengths with :func:`_truncate`.
    """

    if metadata is None:
        return {}
    allow = (
        frozenset(k.lower() for k in allowed_keys)
        if allowed_keys is not None
        else _TRACE_METADATA_ALLOWLIST
    )
    cleaned: dict[str, Any] = {}
    for key, value in metadata.items():
        if not isinstance(key, str):
            continue
        if is_sensitive_key(key):
            continue
        if any(marker.lower() == key.lower() for marker in _PROTECTED_MARKERS):
            continue
        if key.lower() not in allow:
            continue
        inner = _scrub_value(value)
        inner = redact(inner)
        inner = _truncate(inner)
        cleaned[key] = inner
    return cleaned


def sanitize_trace_tags(
    tags: Sequence[str] | None,
    *,
    allowed_tags: Sequence[str] | None = None,
) -> list[str]:
    """Return the subset of ``tags`` that match the trace-tag allowlist."""

    if not tags:
        return []
    allow = (
        frozenset(t.lower() for t in allowed_tags)
        if allowed_tags is not None
        else _TRACE_TAG_ALLOWLIST
    )
    out: list[str] = []
    for tag in tags:
        if not isinstance(tag, str):
            continue
        lowered = tag.lower()
        if lowered not in allow:
            continue
        if any(marker.lower() in lowered for marker in _PROTECTED_MARKERS):
            continue
        if len(tag) > _MAX_STRING_VALUE:
            tag = tag[: _MAX_STRING_VALUE - 3] + "..."
        out.append(tag)
    return out


def safe_trace_id(run: Any) -> str | None:
    """Extract a string trace ID from ``run`` without leaking internal refs.

    Returns ``None`` when ``run`` is missing or has no usable trace ID —
    never raises. Tries, in order:

    * ``run.trace_id`` (LangSmith ``RunTree`` primary attribute)
    * ``run.id`` (legacy / fallback)
    * ``str(run)`` as a last resort, trimmed to the safe length cap.
    """

    if run is None:
        return None
    for attr in ("trace_id", "id"):
        value = getattr(run, attr, None)
        if isinstance(value, str) and value:
            if any(marker.lower() in value.lower() for marker in _PROTECTED_MARKERS):
                return None
            if len(value) > _MAX_STRING_VALUE:
                return value[: _MAX_STRING_VALUE - 3] + "..."
            return value
    try:
        text = str(run)
    except Exception:  # pragma: no cover - defensive
        return None
    if not text or text == "None":
        return None
    if len(text) > _MAX_STRING_VALUE:
        text = text[: _MAX_STRING_VALUE - 3] + "..."
    return text


def _sanitize_payload(value: Any) -> Any:
    """Redact, scrub, drop sensitive keys, and truncate a payload."""

    if value is None:
        return None
    redacted = redact(value)
    scrubbed = _scrub_value(redacted)
    cleaned = _drop_sensitive_keys(scrubbed)
    return _truncate(cleaned)


def _drop_sensitive_keys(value: Any) -> Any:
    """Remove dict keys whose name is on the protected marker list.

    Sensitive key names (``NINE_ROUTER_API_KEY``, ``LANGSMITH_API_KEY``,
    ``Authorization``, ``Cookie`` etc.) leak the existence of a secret
    even when the value is already ``[REDACTED]``. Drop them entirely
    from a payload so the trace never even hints at a credential.
    """

    if isinstance(value, Mapping):
        out: dict[Any, Any] = {}
        for key, inner in value.items():
            if isinstance(key, str) and is_sensitive_key(key):
                continue
            out[key] = _drop_sensitive_keys(inner)
        return out
    if isinstance(value, (list, tuple)):
        scrubbed = [_drop_sensitive_keys(item) for item in value]
        return type(value)(scrubbed) if isinstance(value, tuple) else scrubbed
    return value


class TracingManager:
    """Single owner of LangSmith trace state for the running process.

    Construction is side-effect free: nothing touches the network.
    :meth:`from_settings` returns a manager whose :attr:`enabled` flag
    matches ``Settings.langsmith_tracing``. When disabled, every other
    method is a cheap no-op.
    """

    def __init__(
        self,
        *,
        enabled: bool,
        endpoint: str,
        project: str,
        api_key: str,
    ) -> None:
        self._enabled = bool(enabled)
        self._endpoint = endpoint
        self._project = project
        self._api_key = api_key

    @classmethod
    def from_settings(cls, settings: Settings) -> "TracingManager":
        """Construct a manager from typed settings.

        The instance is the only one the application ever uses; tests
        should construct a fresh one via this factory (or via the
        constructor directly) rather than mutating shared state.
        """

        return cls(
            enabled=bool(settings.langsmith_tracing),
            endpoint=settings.langsmith_endpoint,
            project=settings.langsmith_project,
            api_key=settings.langsmith_api_key,
        )

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def endpoint(self) -> str:
        return self._endpoint

    @property
    def project(self) -> str:
        return self._project

    # ------------------------------------------------------------------ start
    def start_run(
        self,
        operation: str,
        request_id: str,
        *,
        research_run_id: str | None = None,
        inputs: Mapping[str, Any] | None = None,
        tags: Sequence[str] | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> TraceRun:
        """Open a trace run for ``operation``.

        * Disabled mode returns a handle whose ``run`` is a minimal
          ``_SafeRun`` and whose ``trace_id`` is ``None``. No LangSmith
          object is created; no callback is registered.
        * Enabled mode constructs a real ``RunTree`` with sanitized tags
          and metadata, and returns a trace ID safe to share with the
          caller.
        """

        op_name = operation or "operation"
        safe_meta = sanitize_trace_metadata(
            {
                "operation": op_name,
                "request_id": request_id,
                "research_run_id": research_run_id,
                "endpoint": (metadata or {}).get("endpoint"),
                "env": (metadata or {}).get("env"),
                "model": (metadata or {}).get("model"),
                "status": (metadata or {}).get("status"),
                "latency_ms": (metadata or {}).get("latency_ms"),
            }
        )
        safe_tags = sanitize_trace_tags(
            [op_name, *(tags or [])]
        )

        if not self._enabled or RunTree is None:
            stub = _SafeRun(name=op_name, inputs=_sanitize_payload(dict(inputs or {})))
            stub.tags.extend(safe_tags)
            stub.metadata.update(safe_meta)
            return TraceRun(
                run=stub,
                operation=op_name,
                request_id=request_id,
                research_run_id=research_run_id,
                trace_id=None,
                enabled=False,
            )

        try:
            tree = RunTree(
                name=op_name,
                run_type="chain",
                inputs=_sanitize_payload(dict(inputs or {})),
                tags=safe_tags,
                extra=safe_meta,
                project_name=self._project,
            )
        except Exception:  # pragma: no cover - construction must never raise
            stub = _SafeRun(name=op_name, inputs=_sanitize_payload(dict(inputs or {})))
            stub.tags.extend(safe_tags)
            stub.metadata.update(safe_meta)
            return TraceRun(
                run=stub,
                operation=op_name,
                request_id=request_id,
                research_run_id=research_run_id,
                trace_id=None,
                enabled=False,
            )

        trace_id = safe_trace_id(tree)
        return TraceRun(
            run=tree,
            operation=op_name,
            request_id=request_id,
            research_run_id=research_run_id,
            trace_id=trace_id,
            enabled=True,
        )

    # ------------------------------------------------------------------ finish
    def finish_run(
        self,
        run: TraceRun,
        outcome: str,
        *,
        outputs: Mapping[str, Any] | None = None,
        error: BaseException | None = None,
    ) -> None:
        """Close ``run`` and flush to LangSmith if enabled.

        ``outcome`` is one of ``"ok"``, ``"error"``, ``"cancelled"``,
        ``"skipped"`` — the caller decides which; the manager only
        stores it on the trace. Any exception raised during ``end()`` /
        ``post()`` is swallowed because tracing must never break the
        request path.
        """

        if run is None or run.run is None:
            return
        allowed = {"ok", "error", "cancelled", "skipped"}
        status = outcome if outcome in allowed else "ok"
        safe_outputs = _sanitize_payload(dict(outputs or {}))
        safe_error = None
        if error is not None:
            # The full provider exception often carries tokens, request
            # bodies and stack frames — collapse it to a type name so a
            # misconfigured redaction cannot leak it.
            safe_error = type(error).__name__

        if not run.enabled:
            stub = run.run
            stub.outputs.update(safe_outputs or {})
            stub.metadata["status"] = status
            stub.metadata["outcome"] = status
            if safe_error:
                stub.metadata["error_type"] = safe_error
                stub.error = safe_error
            return

        try:
            tree = run.run
            tree.metadata = {**getattr(tree, "metadata", {}), "status": status, "outcome": status}
            if safe_error:
                tree.metadata["error_type"] = safe_error
            tree.end(outputs=safe_outputs, error=safe_error)
        except Exception:
            return
        try:
            run.run.post()
        except Exception:
            # Export failures must never propagate — the trace is best
            # effort and the request path already returned to the user.
            return

    # ------------------------------------------------------------- introspection
    def captured_payload(self, run: TraceRun) -> dict[str, Any]:
        """Return the payload that *would* be sent to LangSmith.

        Used by tests and admin tooling to verify redaction. The returned
        mapping only includes fields that survive sanitization; no raw
        inputs/outputs are ever echoed. Never call this in hot paths.
        """

        if run is None or run.run is None:
            return {}
        if isinstance(run.run, _SafeRun):
            return {
                "name": run.run.name,
                "inputs": run.run.inputs,
                "outputs": run.run.outputs,
                "tags": list(run.run.tags),
                "metadata": dict(run.run.metadata),
                "error": run.run.error,
            }
        return {
            "name": getattr(run.run, "name", None),
            "inputs": getattr(run.run, "inputs", {}),
            "tags": list(getattr(run.run, "tags", [])),
            "metadata": dict(getattr(run.run, "metadata", {})),
            "error": getattr(run.run, "error", None),
        }


__all__ = [
    "TracingManager",
    "TraceRun",
    "sanitize_trace_metadata",
    "sanitize_trace_tags",
    "safe_trace_id",
]