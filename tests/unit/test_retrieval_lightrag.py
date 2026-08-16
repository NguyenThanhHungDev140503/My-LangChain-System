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
        assert request.url.path == "/query/data"
        assert request.headers.get("x-api-key") == "test-lightrag-key" or request.headers.get("authorization") == "Bearer test-lightrag-key"
        
        body = request.read().decode("utf-8")
        assert '"query":"test query"' in body
        assert '"mode":"hybrid"' in body
        assert '"include_chunk_content":true' in body
        
        # 700 chars text
        long_text = "A" * 700
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "chunks": [
                        {
                            "content": long_text,
                            "file_path": "/docs/doc-1.txt",
                            "chunk_id": "chunk-1",
                            "reference_id": "1",
                        }
                    ],
                    "entities": [],
                    "relationships": [],
                    "references": [],
                },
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
        assert cit.source_id_or_uri == "chunk-1"
        assert len(cit.excerpt) <= 500
        assert cit.score is None
        assert cit.rank == 1


@pytest.mark.asyncio
async def test_lightrag_retrieve_malformed_response(dummy_settings: Settings) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "success", "data": {"chunks": "invalid_data_shape"}})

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


@pytest.mark.asyncio
async def test_lightrag_mutations_use_vps_api(dummy_settings: Settings) -> None:
    paths: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        body = request.read().decode("utf-8")
        if request.url.path == "/documents/text":
            assert '"text":"hello"' in body
            assert '"file_source":"source.txt"' in body
        elif request.url.path == "/graph/relation/create":
            assert '"source_entity":"A"' in body
            assert '"target_entity":"B"' in body
            assert '"description":"related"' in body
        elif request.url.path == "/documents/delete_document":
            assert '"doc_ids":["doc-1"]' in body
        return httpx.Response(200, json={"status": "ok"})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport, base_url="http://lightrag:8020") as client:
        adapter = LightRAGReadAdapter(client=client, settings=dummy_settings)
        await adapter.ingest_text("hello", "source.txt")
        await adapter.create_relation("A", "B", "related")
        await adapter.delete_document("doc-1")

    assert paths == [
        "/documents/text",
        "/graph/relation/create",
        "/documents/delete_document",
    ]
