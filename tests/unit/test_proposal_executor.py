"""Unit tests for LightRAG and Cognee write/mutation adapters."""

import pytest
import httpx
from types import SimpleNamespace

from orchestrator.config import Settings
from orchestrator.retrieval.lightrag import LightRAGReadAdapter
from orchestrator.retrieval.cognee import CogneeReadAdapter
from orchestrator.proposals.executor import ProposalExecutor


@pytest.fixture
def test_settings(monkeypatch):
    monkeypatch.setenv("LIGHTRAG_API_KEY", "test_lightrag_key")
    monkeypatch.setenv("COGNEE_API_KEY", "test_cognee_key")
    return Settings(
        NINE_ROUTER_API_KEY="sk-dummy-key",
        LIGHTRAG_API_KEY="test_lightrag_key",
        COGNEE_API_KEY="test_cognee_key",
    )


@pytest.mark.asyncio
async def test_lightrag_write_methods(test_settings):
    """Test LightRAG write adapter methods with mocked HTTP responses."""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/documents/text":
            assert request.headers["x-api-key"] == "test_lightrag_key"
            return httpx.Response(200, json={"status": "inserted"})
        elif request.url.path == "/graph/relation/create":
            return httpx.Response(200, json={"status": "relation_created"})
        elif request.url.path == "/documents/delete_document":
            return httpx.Response(200, json={"status": "deleted"})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport, base_url="http://lightrag.local") as client:
        adapter = LightRAGReadAdapter(client, test_settings)

        res_ingest = await adapter.ingest_text("test text", "desc")
        assert res_ingest["status"] == "inserted"

        res_rel = await adapter.create_relation("src", "tgt", "knows")
        assert res_rel["status"] == "relation_created"

        res_del = await adapter.delete_document("doc-123")
        assert res_del["status"] == "deleted"


@pytest.mark.asyncio
async def test_cognee_write_methods(test_settings):
    """Test Cognee write adapter methods with mocked HTTP responses."""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path in ("/add", "/cognify"):
            assert request.headers["x-api-key"] == "test_cognee_key"
            return httpx.Response(200, json={"status": "ok"})
        elif request.url.path == "/delete":
            return httpx.Response(200, json={"status": "dataset_deleted"})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport, base_url="http://cognee.local") as client:
        adapter = CogneeReadAdapter(client, test_settings)

        res_add = await adapter.add_memory("memory text", "custom_ds")
        assert res_add["status"] == "ok"
        assert res_add["dataset"] == "custom_ds"

        res_del = await adapter.delete_dataset("custom_ds")
        assert res_del["status"] == "dataset_deleted"


@pytest.mark.asyncio
async def test_executor_revalidates_persisted_payload_before_dispatch(test_settings):
    class FailingAdapter:
        async def delete_document(self, doc_id):
            raise AssertionError("invalid payload reached downstream")

    executor = ProposalExecutor(FailingAdapter(), FailingAdapter())
    proposal = SimpleNamespace(action_type="lightrag_delete", payload={"doc_id": ""})

    with pytest.raises(ValueError, match="Invalid proposal payload"):
        await executor.execute(proposal)


@pytest.mark.asyncio
async def test_lightrag_write_error_does_not_include_upstream_body(test_settings):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="Authorization: bearer super-secret upstream payload")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://lightrag.local"
    ) as client:
        adapter = LightRAGReadAdapter(client, test_settings)
        with pytest.raises(Exception) as exc_info:
            await adapter.ingest_text("safe text")
        assert "super-secret" not in str(exc_info.value)
