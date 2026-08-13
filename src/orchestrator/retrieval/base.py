"""Base protocol for read-only retrieval adapters."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from orchestrator.research.contracts import ResearchRequest, RetrievalOutcome


@runtime_checkable
class ReadAdapter(Protocol):
    """Narrow interface for fixed read-only retrieval operations."""

    async def retrieve(
        self,
        request: ResearchRequest,
        *,
        deadline: float,
    ) -> RetrievalOutcome:
        ...
