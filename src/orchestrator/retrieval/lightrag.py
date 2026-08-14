"""LightRAG read-only retrieval adapter implementation."""

from __future__ import annotations

import asyncio
from typing import Any
import httpx

from orchestrator.config import Settings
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

        upstream_dataset = ds_map["lightrag"]
        payload = {
            "token": request.query,
            "mode": self._settings.lightrag_mode,
            "dataset": upstream_dataset,
        }

        headers = {
            "x-api-key": self._settings.lightrag_api_key,
        }

        try:
            resp = await self._client.post(
                "/context",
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
            if not isinstance(data, list):
                return RetrievalOutcome(reason="invalid_response")

            citations: list[ResearchCitation] = []
            for idx, item in enumerate(data, start=1):
                if not isinstance(item, dict):
                    continue
                doc_id = item.get("id") or item.get("doc_id") or item.get("uri")
                content = item.get("content") or item.get("text") or item.get("excerpt")
                if not doc_id or not content or not isinstance(doc_id, str) or not isinstance(content, str):
                    continue

                excerpt = content[: self._settings.max_evidence_chars_per_source]
                score = item.get("score")
                if score is not None and not isinstance(score, (int, float)):
                    score = None
                rank = item.get("rank")
                if rank is not None and not isinstance(rank, int):
                    rank = idx

                citations.append(
                    ResearchCitation(
                        source_system="lightrag",
                        source_id_or_uri=str(doc_id),
                        excerpt=excerpt,
                        rank=rank,
                        score=float(score) if score is not None else None,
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
        """Ingest text into LightRAG knowledge graph (POST /insert)."""
        headers = {"x-api-key": self._settings.lightrag_api_key}
        payload = {"text": text, "description": description}
        resp = await self._client.post("/insert", json=payload, headers=headers, timeout=15.0)
        if resp.status_code >= 400:
            raise RuntimeError(f"LightRAG ingest_text failed with HTTP {resp.status_code}: {resp.text}")
        return resp.json() if resp.content else {"status": "ok"}

    async def create_relation(self, src_id: str, tgt_id: str, relation_name: str) -> dict[str, Any]:
        """Create explicit entity relation in LightRAG (POST /graph/entity/relation)."""
        headers = {"x-api-key": self._settings.lightrag_api_key}
        payload = {"src_id": src_id, "tgt_id": tgt_id, "relation_name": relation_name}
        resp = await self._client.post("/graph/entity/relation", json=payload, headers=headers, timeout=15.0)
        if resp.status_code >= 400:
            raise RuntimeError(f"LightRAG create_relation failed with HTTP {resp.status_code}: {resp.text}")
        return resp.json() if resp.content else {"status": "ok"}

    async def delete_document(self, doc_id: str) -> dict[str, Any]:
        """Delete document from LightRAG (POST /document/delete)."""
        headers = {"x-api-key": self._settings.lightrag_api_key}
        payload = {"doc_id": doc_id}
        resp = await self._client.post("/document/delete", json=payload, headers=headers, timeout=15.0)
        if resp.status_code >= 400:
            raise RuntimeError(f"LightRAG delete_document failed with HTTP {resp.status_code}: {resp.text}")
        return resp.json() if resp.content else {"status": "ok"}
