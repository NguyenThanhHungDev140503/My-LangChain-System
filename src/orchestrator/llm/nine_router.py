"""Typed configuration payload for the 9router ChatOpenAI adapter.

The adapter layer (:mod:`orchestrator.llm.adapter`) takes a
:class:`NineRouterConfig` so the production factory and tests can both
construct identical clients. Only fields that affect the adapter's
HTTP behaviour are exposed here; everything else lives in
:class:`orchestrator.config.Settings`.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import HttpUrl

from orchestrator.config import Settings


@dataclass(frozen=True)
class NineRouterConfig:
    """Immutable 9router adapter configuration.

    Attributes:
        base_url: OpenAI-compatible endpoint exposed by 9router.
        api_key: Bearer credential for 9router.
        model: Model name passed to 9router.
        max_output_tokens: Upper bound on tokens generated per call.
        request_timeout: Per-call HTTP timeout in seconds. Distinct from
            ``Settings.request_timeout_seconds`` (request envelope) — model
            calls are bounded tighter so a stuck model cannot starve the
            outer request budget.
    """

    base_url: HttpUrl
    api_key: str
    model: str
    max_output_tokens: int
    request_timeout: float


def build_nine_router_config(settings: Settings) -> NineRouterConfig:
    """Derive a :class:`NineRouterConfig` from :class:`Settings`.

    The conversion is the only sanctioned path for building adapter
    configuration; it guarantees the single-endpoint invariant and
    forbids alternate URLs in production.
    """

    return NineRouterConfig(
        base_url=settings.nine_router_base_url,
        api_key=settings.nine_router_api_key,
        model=settings.nine_router_model,
        max_output_tokens=settings.max_output_tokens,
        request_timeout=float(settings.model_timeout_seconds),
    )