"""Unit tests for Cognee read-only retrieval adapter."""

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
from orchestrator.retrieval.cognee import CogneeReadAdapter


@pytest.fixture
def dummy_settings() -> Settings:
    return Settings(
        cognee_base_url="http://cognee:8000",
        cognee_api_key="test-cognee-key",
    )


@pytest.mark.asyncio
async def test_cognee_retrieve_success(dummy_settings: Settings) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/api/v1/search"
        
        body_text = request.read().decode("utf-8")
        assert "test query" in body_text
        
        long_text = "B" * 700
        return httpx.Response(
            200,
            json=[
                {
                    "id": "cog-1",
                    "text": long_text,
                    "score": 0.88,
                }
            ],
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport, base_url="http://cognee:8000") as client:
        adapter = CogneeReadAdapter(client=client, settings=dummy_settings)
        req = ResearchRequest(query="test query", dataset="default")
        outcome = await adapter.retrieve(req, deadline=10.0)

        assert outcome.evidence is not None
        assert outcome.evidence.source_system == "cognee"
        assert len(outcome.evidence.citations) == 1
        cit = outcome.evidence.citations[0]
        assert cit.source_system == "cognee"
        assert cit.source_id_or_uri == "cog-1"
        assert len(cit.excerpt) <= 500
        assert cit.score == 0.88


@pytest.mark.asyncio
async def test_cognee_retrieve_malformed_response(dummy_settings: Settings) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"results": "invalid_shape"})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport, base_url="http://cognee:8000") as client:
        adapter = CogneeReadAdapter(client=client, settings=dummy_settings)
        req = ResearchRequest(query="test query", dataset="default")
        outcome = await adapter.retrieve(req, deadline=10.0)

        assert outcome.evidence is None
        assert outcome.reason == "invalid_response"


@pytest.mark.asyncio
async def test_cognee_request_cannot_emit_write_path(dummy_settings: Settings) -> None:
    recorded_requests: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        recorded_requests.append(request)
        return httpx.Response(200, json=[])

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport, base_url="http://cognee:8000") as client:
        adapter = CogneeReadAdapter(client=client, settings=dummy_settings)
        req = ResearchRequest(query="test query", dataset="default")
        await adapter.retrieve(req, deadline=10.0)

        assert len(recorded_requests) == 1
        req_sent = recorded_requests[0]
        assert req_sent.method == "POST"
        assert req_sent.url.path == "/api/v1/search"
        assert req_sent.url.path not in (
            "/api/v1/remember",
            "/api/v1/cognify",
            "/api/v1/add",
            "/api/v1/delete",
            "/api/v1/forget",
        )
