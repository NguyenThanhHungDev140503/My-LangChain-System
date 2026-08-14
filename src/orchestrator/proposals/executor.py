"""Proposal execution engine for processing approved proposals through downstream adapters."""

from __future__ import annotations

from typing import Any

from orchestrator.db.models import Proposal
from orchestrator.retrieval.cognee import CogneeReadAdapter
from orchestrator.retrieval.lightrag import LightRAGReadAdapter


class ProposalExecutor:
    """Idempotent proposal execution engine."""

    def __init__(
        self,
        lightrag_adapter: LightRAGReadAdapter,
        cognee_adapter: CogneeReadAdapter,
    ) -> None:
        self.lightrag = lightrag_adapter
        self.cognee = cognee_adapter

    async def execute(self, proposal: Proposal) -> dict[str, Any]:
        """Dispatch an approved proposal payload to the corresponding adapter write method."""
        action_type = proposal.action_type
        payload = proposal.payload or {}

        if action_type == "lightrag_text_ingest":
            text = payload.get("text", "")
            description = payload.get("description", "")
            return await self.lightrag.ingest_text(text, description)

        elif action_type == "cognee_memory_ingest":
            data = payload.get("data", "")
            dataset = payload.get("dataset", "default")
            return await self.cognee.add_memory(data, dataset)

        elif action_type == "lightrag_graph_entity_relation":
            src_id = payload.get("src_id", "")
            tgt_id = payload.get("tgt_id", "")
            relation_name = payload.get("relation_name", "")
            return await self.lightrag.create_relation(src_id, tgt_id, relation_name)

        elif action_type == "lightrag_delete":
            doc_id = payload.get("doc_id", "")
            return await self.lightrag.delete_document(doc_id)

        elif action_type == "cognee_delete":
            dataset_name = payload.get("dataset_name", "")
            return await self.cognee.delete_dataset(dataset_name)

        else:
            raise ValueError(f"Unsupported action type for execution: '{action_type}'")
