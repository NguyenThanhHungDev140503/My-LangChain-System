"""Typed error taxonomy for the orchestrator.

All adapter- and route-level failures that the application needs to
distinguish should be a subclass of :class:`OrchestratorError`. Concrete
categories give the HTTP layer a stable surface to map onto responses
without scraping string messages, and give tests a target to assert.
"""

from __future__ import annotations


class OrchestratorError(Exception):
    """Base class for all orchestrator-defined errors."""


class InputTooLargeError(OrchestratorError):
    """Raised when a prompt or payload exceeds ``Settings.max_input_chars``."""

    def __init__(self, *, limit: int, actual: int) -> None:
        self.limit = limit
        self.actual = actual
        super().__init__(
            f"input length {actual} exceeds configured limit {limit}"
        )


class ModelProbeDisabledError(OrchestratorError):
    """Raised when ``/internal/model-probe`` is hit while the flag is off."""

    def __init__(self) -> None:
        super().__init__("model probe is disabled (ENABLE_MODEL_PROBE=false)")


class AdapterConstructionError(OrchestratorError):
    """Raised when the 9router adapter cannot be built from settings."""


class ModelCallTimeoutError(OrchestratorError):
    """Raised when a model call exceeds ``Settings.model_timeout_seconds``."""

    def __init__(self, *, timeout_seconds: float) -> None:
        self.timeout_seconds = timeout_seconds
        super().__init__(f"model call exceeded {timeout_seconds}s timeout")


class RequestTimeoutError(OrchestratorError):
    """Raised when an HTTP request envelope exceeds ``Settings.request_timeout_seconds``."""

    def __init__(self, *, timeout_seconds: float) -> None:
        self.timeout_seconds = timeout_seconds
        super().__init__(f"request exceeded {timeout_seconds}s timeout")


class DownstreamRejectedError(OrchestratorError):
    """Downstream rejected mutation before accepting it."""


class ExecutionUncertainError(OrchestratorError):
    """Request outcome is unknown after dispatch began."""


class InvalidProposalPayloadError(OrchestratorError, ValueError):
    """Persisted proposal payload failed action-specific validation."""
