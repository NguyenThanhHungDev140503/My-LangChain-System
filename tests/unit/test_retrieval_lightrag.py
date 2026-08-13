"""Unit tests for LightRAG read-only retrieval adapter."""

from __future__ import annotations

import pytest
import httpx
from pydantic import ValidationError

from orchestrator.config import Settings
from orchestrator.research.contracts import (
    ResearchRequest,
    NormalizedEvidence,
    ResearchCitation,
)
from orchestrator.retrieval.lightrag import LightRAGReadAdapter


@pytest.fixture
def dummy_settings() -> Settings:
    return Settings(
        lightrag_base_url="http://lightrag:8020",
        lightrag_api_key="test-lightrag-key",
        lightrag_mode="hybrid",
    )


@pytest.mark.asyncio
async def test_lightrag_retrieve_success(dummy_settings: Settings) -> None:
    # Deterministic fake async HTTP transport
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/context"
        assert request.headers.get("x-api-key") == "test-lightrag-key" or request.headers.get("authorization") == "Bearer test-lightrag-key"
        
        body_text = request.read().decode("utf-8")
        assert "hybrid" in body_text
        assert "test query" in body_text
        
        # 700 chars text
        long_text = "A" * 700
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": [
                    {
                        "id": "doc-1",
                        "content": long_text,
                        "score": 0.95,
                        "rank": 1,
                    }
                ],
            },
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport, base_url="http://lightrag:8020") as client:
        adapter = LightRAGReadAdapter(client=client, settings=dummy_settings)
        req = ResearchRequest(query="test query", dataset="default")
        outcome = await adapter.retrieve(req, deadline=10.0)

        assert outcome.evidence is not None
        assert outcome.evidence.source_system == "lightrag"
        assert len(outcome.evidence.citations) == 1
        cit = outcome.evidence.citations[0]
        assert cit.source_system == "lightrag"
        assert cit.source_id_or_uri == "doc-1"
        assert len(cit.excerpt) <= 500
        assert cit.score == 0.95
        assert cit.rank == 1


@pytest.mark.asyncio
async def test_lightrag_retrieve_malformed_response(dummy_settings: Settings) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "success", "data": "invalid_data_shape"})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport, base_url="http://lightrag:8020") as client:
        adapter = LightRAGReadAdapter(client=client, settings=dummy_settings)
        req = ResearchRequest(query="test query", dataset="default")
        outcome = await adapter.retrieve(req, deadline=10.0)

        assert outcome.evidence is None
        assert outcome.reason == "invalid_response"


@pytest.mark.asyncio
async def test_lightrag_retrieve_500_error(dummy_settings: Settings) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="Internal Server Error")

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport, base_url="http://lightrag:8020") as client:
        adapter = LightRAGReadAdapter(client=client, settings=dummy_settings)
        req = ResearchRequest(query="test query", dataset="default")
        outcome = await adapter.retrieve(req, deadline=10.0)

        assert outcome.evidence is None
        assert outcome.reason == "upstream_error"
