"""LightRAG read-only retrieval adapter implementation."""

from __future__ import annotations

import asyncio
from typing import Any
import httpx

from orchestrator.config import Settings
from orchestrator.core.errors import DownstreamRejectedError, ExecutionUncertainError
from orchestrator.research.contracts import (
    ResearchRequest,
    RetrievalOutcome,
    NormalizedEvidence,
    ResearchCitation,
)


class LightRAGReadAdapter:
    """Fixed read-only adapter for LightRAG service context queries."""

    def __init__(self, client: httpx.AsyncClient, settings: Settings) -> None:
        self._client = client
        self._settings = settings

    async def retrieve(
        self,
        request: ResearchRequest,
        *,
        deadline: float,
    ) -> RetrievalOutcome:
        ds_map = self._settings.research_datasets.get(request.dataset)
        if not ds_map or "lightrag" not in ds_map:
            return RetrievalOutcome(reason="unsupported_dataset")

        payload = {
            "query": request.query,
            "mode": self._settings.lightrag_mode,
            "include_chunk_content": True,
        }

        headers = {
            "x-api-key": self._settings.lightrag_api_key,
        }

        try:
            resp = await self._client.post(
                "/query/data",
                json=payload,
                headers=headers,
                timeout=deadline,
            )
        except (httpx.TimeoutException, asyncio.TimeoutError):
            return RetrievalOutcome(reason="timeout")
        except httpx.RequestError:
            return RetrievalOutcome(reason="upstream_error")

        if resp.status_code >= 500:
            return RetrievalOutcome(reason="upstream_error")
        if resp.status_code != 200:
            return RetrievalOutcome(reason="invalid_response")

        try:
            body = resp.json()
            if not isinstance(body, dict):
                return RetrievalOutcome(reason="invalid_response")

            data = body.get("data")
            if not isinstance(data, dict):
                return RetrievalOutcome(reason="invalid_response")

            chunks = data.get("chunks")
            if not isinstance(chunks, list):
                return RetrievalOutcome(reason="invalid_response")

            citations: list[ResearchCitation] = []
            for idx, item in enumerate(chunks, start=1):
                if not isinstance(item, dict):
                    continue
                doc_id = item.get("chunk_id") or item.get("reference_id") or item.get("file_path")
                content = item.get("content")
                if not doc_id or not content or not isinstance(doc_id, str) or not isinstance(content, str):
                    continue

                excerpt = content[: self._settings.max_evidence_chars_per_source]

                citations.append(
                    ResearchCitation(
                        source_system="lightrag",
                        source_id_or_uri=str(doc_id),
                        excerpt=excerpt,
                        rank=idx,
                        score=None,
                    )
                )

            evidence = NormalizedEvidence(
                source_system="lightrag",
                citations=tuple(citations),
            )
            return RetrievalOutcome(evidence=evidence)
        except Exception:
            return RetrievalOutcome(reason="invalid_response")

    async def ingest_text(self, text: str, description: str = "") -> dict[str, Any]:
        """Ingest text into LightRAG knowledge graph (POST /documents/text)."""
        headers = {"x-api-key": self._settings.lightrag_api_key}
        payload = {"text": text, "file_source": description}
        try:
            resp = await self._client.post("/documents/text", json=payload, headers=headers, timeout=15.0)
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise ExecutionUncertainError("LightRAG ingest outcome is uncertain") from exc
        if resp.status_code >= 500:
            raise ExecutionUncertainError("LightRAG ingest outcome is uncertain")
        if not 200 <= resp.status_code < 300:
            raise DownstreamRejectedError(f"LightRAG ingest_text rejected with HTTP {resp.status_code}")
        return resp.json() if resp.content else {"status": "ok"}

    async def create_relation(self, src_id: str, tgt_id: str, relation_name: str) -> dict[str, Any]:
        """Create explicit entity relation in LightRAG (POST /graph/relation/create)."""
        headers = {"x-api-key": self._settings.lightrag_api_key}
        payload = {
            "source_entity": src_id,
            "target_entity": tgt_id,
            "relation_data": {"description": relation_name},
        }
        try:
            resp = await self._client.post("/graph/relation/create", json=payload, headers=headers, timeout=15.0)
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise ExecutionUncertainError("LightRAG relation outcome is uncertain") from exc
        if resp.status_code >= 500:
            raise ExecutionUncertainError("LightRAG relation outcome is uncertain")
        if not 200 <= resp.status_code < 300:
            raise DownstreamRejectedError(f"LightRAG relation rejected with HTTP {resp.status_code}")
        return resp.json() if resp.content else {"status": "ok"}

    async def delete_document(self, doc_id: str) -> dict[str, Any]:
        """Delete document from LightRAG (POST /documents/delete_document)."""
        headers = {"x-api-key": self._settings.lightrag_api_key}
        payload = {"doc_ids": [doc_id]}
        try:
            resp = await self._client.post("/documents/delete_document", json=payload, headers=headers, timeout=15.0)
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise ExecutionUncertainError("LightRAG deletion outcome is uncertain") from exc
        if resp.status_code >= 500:
            raise ExecutionUncertainError("LightRAG deletion outcome is uncertain")
        if not 200 <= resp.status_code < 300:
            raise DownstreamRejectedError(f"LightRAG deletion rejected with HTTP {resp.status_code}")
        return resp.json() if resp.content else {"status": "ok"}
