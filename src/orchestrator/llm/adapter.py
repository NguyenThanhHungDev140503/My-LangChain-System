"""Adapter construction for the 9router OpenAI-compatible endpoint.

The orchestrator owns exactly **one** :class:`ModelAdapter` instance per
process. The factory :func:`build_adapter` is the single sanctioned
constructor — modules that want to talk to the model import the adapter
from :mod:`orchestrator.llm` rather than instantiating ``ChatOpenAI``
themselves.

Constraints honoured here:

* One configured ``base_url`` only; the adapter cannot be re-pointed
  after construction.
* ``max_retries=0`` so the orchestrator's own bounded concurrency
  remains the sole retry authority.
* ``timeout`` comes from :class:`Settings.model_timeout_seconds` (the
  per-model budget) and is distinct from the request-envelope timeout
  applied by the HTTP layer.
* ``max_tokens`` from :class:`Settings.max_output_tokens` bounds
  every generation.
"""

from __future__ import annotations

from dataclasses import dataclass

from langchain_openai import ChatOpenAI

from orchestrator.config import Settings
from orchestrator.core.errors import AdapterConstructionError
from orchestrator.llm.nine_router import NineRouterConfig, build_nine_router_config


@dataclass(frozen=True)
class ModelAdapter:
    """Immutable handle on the configured 9router client."""

    chat: ChatOpenAI
    config: NineRouterConfig


def _construct_chat(cfg: NineRouterConfig) -> ChatOpenAI:
    """Build the underlying ``ChatOpenAI`` instance.

    Kept as a private helper so tests can patch the constructor and
    exercise :func:`build_adapter` without a live HTTP client.
    """

    try:
        return ChatOpenAI(
            base_url=str(cfg.base_url),
            api_key=cfg.api_key,
            model=cfg.model,
            max_tokens=cfg.max_output_tokens,
            timeout=cfg.request_timeout,
            max_retries=0,
        )
    except Exception as exc:  # pragma: no cover - defensive
        raise AdapterConstructionError(str(exc)) from exc


def build_adapter(settings: Settings) -> ModelAdapter:
    """Build the singleton :class:`ModelAdapter` for the orchestrator."""

    cfg = build_nine_router_config(settings)
    chat = _construct_chat(cfg)
    return ModelAdapter(chat=chat, config=cfg)