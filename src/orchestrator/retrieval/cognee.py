"""Cognee read-only retrieval adapter implementation."""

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


class CogneeReadAdapter:
    """Fixed read-only adapter for Cognee search operation."""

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
        if not ds_map or "cognee" not in ds_map:
            return RetrievalOutcome(reason="unsupported_dataset")

        upstream_dataset = ds_map["cognee"]
        op = self._settings.cognee_read_operation

        payload = {
            "query": request.query,
            "datasets": [upstream_dataset],
        }

        headers = {
            "x-api-key": self._settings.cognee_api_key,
        }

        try:
            resp = await self._client.request(
                op.method,
                op.path,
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
            if isinstance(body, dict) and "data" in body and isinstance(body["data"], list):
                data = body["data"]
            elif isinstance(body, list):
                data = body
            else:
                return RetrievalOutcome(reason="invalid_response")

            citations: list[ResearchCitation] = []
            for idx, item in enumerate(data, start=1):
                if not isinstance(item, dict):
                    continue
                doc_id = item.get("id") or item.get("doc_id") or item.get("uri")
                text = item.get("text") or item.get("content") or item.get("excerpt")
                if not doc_id or not text or not isinstance(doc_id, str) or not isinstance(text, str):
                    continue

                excerpt = text[: self._settings.max_evidence_chars_per_source]
                score = item.get("score")
                if score is not None and not isinstance(score, (int, float)):
                    score = None
                rank = item.get("rank")
                if rank is not None and not isinstance(rank, int):
                    rank = idx

                citations.append(
                    ResearchCitation(
                        source_system="cognee",
                        source_id_or_uri=str(doc_id),
                        excerpt=excerpt,
                        rank=rank,
                        score=float(score) if score is not None else None,
                    )
                )

            evidence = NormalizedEvidence(
                source_system="cognee",
                citations=tuple(citations),
            )
            return RetrievalOutcome(evidence=evidence)
        except Exception:
            return RetrievalOutcome(reason="invalid_response")

    async def add_memory(self, data: str, dataset: str = "default") -> dict[str, Any]:
        """Add text data into Cognee memory (POST /add & POST /cognify)."""
        headers = {"x-api-key": self._settings.cognee_api_key}
        add_payload = {"data": data, "dataset_name": dataset}
        try:
            resp = await self._client.post("/add", json=add_payload, headers=headers, timeout=15.0)
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise ExecutionUncertainError("Cognee add outcome is uncertain") from exc
        if resp.status_code >= 500:
            raise ExecutionUncertainError("Cognee add outcome is uncertain")
        if not 200 <= resp.status_code < 300:
            raise DownstreamRejectedError(f"Cognee add rejected with HTTP {resp.status_code}")

        cog_payload = {"dataset_name": dataset}
        try:
            resp_cog = await self._client.post("/cognify", json=cog_payload, headers=headers, timeout=15.0)
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise ExecutionUncertainError("Cognee cognify outcome is uncertain") from exc
        if resp_cog.status_code >= 500:
            raise ExecutionUncertainError("Cognee cognify outcome is uncertain")
        if not 200 <= resp_cog.status_code < 300:
            raise DownstreamRejectedError(f"Cognee cognify rejected with HTTP {resp_cog.status_code}")

        return {"status": "ok", "dataset": dataset}

    async def delete_dataset(self, dataset_name: str) -> dict[str, Any]:
        """Delete dataset/memory from Cognee (POST /delete)."""
        headers = {"x-api-key": self._settings.cognee_api_key}
        payload = {"dataset_name": dataset_name}
        try:
            resp = await self._client.post("/delete", json=payload, headers=headers, timeout=15.0)
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise ExecutionUncertainError("Cognee deletion outcome is uncertain") from exc
        if resp.status_code >= 500:
            raise ExecutionUncertainError("Cognee deletion outcome is uncertain")
        if not 200 <= resp.status_code < 300:
            raise DownstreamRejectedError(f"Cognee deletion rejected with HTTP {resp.status_code}")
        return resp.json() if resp.content else {"status": "ok"}
