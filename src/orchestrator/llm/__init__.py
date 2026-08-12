"""LLM gateway adapters.

The orchestrator talks to *one* model gateway: 9router, which exposes an
OpenAI-compatible HTTP API. This package wraps ``langchain_openai.ChatOpenAI``
with the orchestrator's required configuration (single endpoint, no retries,
bounded timeout, explicit max output tokens).

Adapter construction is centralised in :func:`orchestrator.llm.adapter.build_adapter`
so that the application always owns one configured client. ``nine_router``
provides the typed configuration payload used by :func:`build_adapter`.
"""

from orchestrator.llm.adapter import ModelAdapter, build_adapter
from orchestrator.llm.nine_router import NineRouterConfig, build_nine_router_config

__all__ = [
    "ModelAdapter",
    "NineRouterConfig",
    "build_adapter",
    "build_nine_router_config",
]