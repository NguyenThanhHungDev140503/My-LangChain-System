"""Unit tests for ResearchService and grounded synthesis workflow."""

from __future__ import annotations

import asyncio
from typing import Any, Sequence
import pytest
from pydantic import ValidationError

from orchestrator.config import Settings
from langchain_core.runnables import Runnable
from orchestrator.research.contracts import (
    ResearchRequest,
    ResearchResult,
    RetrievalOutcome,
    NormalizedEvidence,
    ResearchCitation,
)
from orchestrator.retrieval.base import ReadAdapter
from orchestrator.core.limits import RequestConcurrencyLimiter
from orchestrator.llm.adapter import ModelAdapter
from orchestrator.observability.tracing import TracingManager
from orchestrator.research.service import ResearchService


class FakeAdapter:
    def __init__(self, outcomes: list[RetrievalOutcome] | None = None, delay: float = 0.0) -> None:
        self.outcomes = outcomes or [RetrievalOutcome()]
        self.call_count = 0
        self.delay = delay

    async def retrieve(self, request: ResearchRequest, *, deadline: float) -> RetrievalOutcome:
        self.call_count += 1
        if self.delay > 0:
            await asyncio.sleep(self.delay)
        idx = min(self.call_count - 1, len(self.outcomes) - 1)
        return self.outcomes[idx]


from langchain_core.messages import AIMessage

class FakeChat(Runnable):
    def __init__(self, response_text: str = "Synthesized answer") -> None:
        self.response_text = response_text
        self.invocations: list[dict[str, Any]] = []

    def invoke(self, input: Any, config: Any = None) -> Any:
        self.invocations.append({"input": input, "config": config})
        return AIMessage(content=self.response_text)

    async def ainvoke(self, input_val: Any, config: Any = None, **kwargs: Any) -> Any:
        self.invocations.append({"input": input_val, "config": config})
        return AIMessage(content=self.response_text)


@pytest.fixture
def default_settings() -> Settings:
    return Settings(
        request_timeout_seconds=5,
        max_input_chars=1000,
        research_datasets={"default": {"lightrag": "default", "cognee": "main_dataset"}},
    )


@pytest.fixture
def fake_limiter() -> RequestConcurrencyLimiter:
    return RequestConcurrencyLimiter(max_concurrent_requests=2)


from orchestrator.llm.nine_router import NineRouterConfig
from pydantic import HttpUrl

@pytest.fixture
def fake_tracing(default_settings: Settings) -> TracingManager:
    return TracingManager.from_settings(default_settings)


@pytest.mark.asyncio
async def test_service_complete_flow(default_settings: Settings, fake_limiter: RequestConcurrencyLimiter, fake_tracing: TracingManager) -> None:
    cit1 = ResearchCitation(source_system="lightrag", source_id_or_uri="doc-1", excerpt="LightRAG excerpt", rank=1, score=0.9)
    cit2 = ResearchCitation(source_system="cognee", source_id_or_uri="cog-1", excerpt="Cognee excerpt", rank=1, score=0.8)

    adapter1 = FakeAdapter([RetrievalOutcome(evidence=NormalizedEvidence(source_system="lightrag", citations=(cit1,)))])
    adapter2 = FakeAdapter([RetrievalOutcome(evidence=NormalizedEvidence(source_system="cognee", citations=(cit2,)))])

    fake_chat = FakeChat("Grounded response with https://invented.invalid/")
    cfg = NineRouterConfig(base_url=HttpUrl("http://9router:8000/v1"), api_key="k", model="m", max_output_tokens=512, request_timeout=20.0)
    model_adapter = ModelAdapter(chat=fake_chat, config=cfg)

    service = ResearchService(
        settings=default_settings,
        lightrag_adapter=adapter1,
        cognee_adapter=adapter2,
        limiter=fake_limiter,
        model_adapter=model_adapter,
        tracing_manager=fake_tracing,
    )

    req = ResearchRequest(query="What is python?", dataset="default")
    result = await service.execute(req)

    assert result.status == "complete"
    assert result.answer == "Grounded response with https://invented.invalid/"
    assert len(result.citations) == 2
    # Citation authority is service-only! Invented URL in answer must NOT affect citations.
    assert result.citations[0].source_id_or_uri == "doc-1"
    assert result.citations[1].source_id_or_uri == "cog-1"
    assert len(fake_chat.invocations) == 1


@pytest.mark.asyncio
async def test_service_no_evidence_short_circuit(default_settings: Settings, fake_limiter: RequestConcurrencyLimiter, fake_tracing: TracingManager) -> None:
    adapter1 = FakeAdapter([RetrievalOutcome(evidence=None, reason="upstream_error")])
    adapter2 = FakeAdapter([RetrievalOutcome(evidence=None, reason="timeout")])

    fake_chat = FakeChat("Should not be called")
    cfg = NineRouterConfig(base_url=HttpUrl("http://9router:8000/v1"), api_key="k", model="m", max_output_tokens=512, request_timeout=20.0)
    model_adapter = ModelAdapter(chat=fake_chat, config=cfg)

    service = ResearchService(
        settings=default_settings,
        lightrag_adapter=adapter1,
        cognee_adapter=adapter2,
        limiter=fake_limiter,
        model_adapter=model_adapter,
        tracing_manager=fake_tracing,
    )

    req = ResearchRequest(query="Test query", dataset="default")
    result = await service.execute(req)

    assert result.status == "no_evidence"
    assert result.citations == ()
    assert len(fake_chat.invocations) == 0  # Zero model calls on no evidence!


@pytest.mark.asyncio
async def test_service_degraded_flow(default_settings: Settings, fake_limiter: RequestConcurrencyLimiter, fake_tracing: TracingManager) -> None:
    cit1 = ResearchCitation(source_system="lightrag", source_id_or_uri="doc-1", excerpt="LightRAG excerpt", rank=1, score=0.9)
    adapter1 = FakeAdapter([RetrievalOutcome(evidence=NormalizedEvidence(source_system="lightrag", citations=(cit1,)))])
    adapter2 = FakeAdapter([RetrievalOutcome(evidence=None, reason="timeout")])

    fake_chat = FakeChat("Degraded synthesis")
    cfg = NineRouterConfig(base_url=HttpUrl("http://9router:8000/v1"), api_key="k", model="m", max_output_tokens=512, request_timeout=20.0)
    model_adapter = ModelAdapter(chat=fake_chat, config=cfg)

    service = ResearchService(
        settings=default_settings,
        lightrag_adapter=adapter1,
        cognee_adapter=adapter2,
        limiter=fake_limiter,
        model_adapter=model_adapter,
        tracing_manager=fake_tracing,
    )

    req = ResearchRequest(query="Test query", dataset="default")
    result = await service.execute(req)

    assert result.status == "degraded"
    assert len(result.citations) == 1
    assert "timeout" in result.reasons or "cognee:timeout" in result.reasons
    assert len(fake_chat.invocations) == 1


@pytest.mark.asyncio
async def test_service_retry_behavior(default_settings: Settings, fake_limiter: RequestConcurrencyLimiter, fake_tracing: TracingManager) -> None:
    # 5xx retries once (total 2 attempts); 4xx does not retry (total 1 attempt)
    adapter1 = FakeAdapter([
        RetrievalOutcome(reason="upstream_error"),
        RetrievalOutcome(evidence=NormalizedEvidence(source_system="lightrag", citations=(
            ResearchCitation(source_system="lightrag", source_id_or_uri="doc-1", excerpt="ok"),
        )))
    ])
    adapter2 = FakeAdapter([RetrievalOutcome(reason="invalid_response")])

    fake_chat = FakeChat("Retry synthesis")
    cfg = NineRouterConfig(base_url=HttpUrl("http://9router:8000/v1"), api_key="k", model="m", max_output_tokens=512, request_timeout=20.0)
    model_adapter = ModelAdapter(chat=fake_chat, config=cfg)

    service = ResearchService(
        settings=default_settings,
        lightrag_adapter=adapter1,
        cognee_adapter=adapter2,
        limiter=fake_limiter,
        model_adapter=model_adapter,
        tracing_manager=fake_tracing,
    )

    req = ResearchRequest(query="Test query", dataset="default")
    result = await service.execute(req)

    assert adapter1.call_count == 2
    assert adapter2.call_count == 1
    assert result.status == "degraded"
    assert len(result.citations) == 1


@pytest.mark.asyncio
async def test_service_unsupported_dataset(default_settings: Settings, fake_limiter: RequestConcurrencyLimiter, fake_tracing: TracingManager) -> None:
    adapter1 = FakeAdapter()
    adapter2 = FakeAdapter()
    fake_chat = FakeChat()
    cfg = NineRouterConfig(base_url=HttpUrl("http://9router:8000/v1"), api_key="k", model="m", max_output_tokens=512, request_timeout=20.0)
    model_adapter = ModelAdapter(chat=fake_chat, config=cfg)

    service = ResearchService(
        settings=default_settings,
        lightrag_adapter=adapter1,
        cognee_adapter=adapter2,
        limiter=fake_limiter,
        model_adapter=model_adapter,
        tracing_manager=fake_tracing,
    )

    req = ResearchRequest(query="Test query", dataset="unknown_ds")
    result = await service.execute(req)

    assert result.status == "no_evidence"
    assert "unsupported_dataset" in result.reasons
    assert adapter1.call_count == 0
    assert adapter2.call_count == 0
