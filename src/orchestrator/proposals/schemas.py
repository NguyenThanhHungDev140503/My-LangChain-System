"""Pydantic schemas for Proposal API and MCP requests/responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

ALLOWLISTED_ACTION_TYPES: frozenset[str] = frozenset(
    {
        "lightrag_text_ingest",
        "cognee_memory_ingest",
        "lightrag_graph_entity_relation",
        "lightrag_delete",
        "cognee_delete",
    }
)


class ProposalCreateRequest(BaseModel):
    """Schema for submitting a write proposal."""

    action_type: str = Field(
        ...,
        description="Allowlisted mutation action type",
        examples=["lightrag_text_ingest"],
    )
    payload: dict[str, Any] = Field(
        ...,
        description="Mutation payload details",
    )
    reason: str = Field(
        ...,
        min_length=1,
        description="Justification for why this mutation should occur",
    )
    evidence: dict[str, Any] = Field(
        default_factory=dict,
        description="Supporting evidence excerpts, URLs, or metadata",
    )

    @field_validator("action_type")
    @classmethod
    def validate_action_type(cls, value: str) -> str:
        if value not in ALLOWLISTED_ACTION_TYPES:
            allowed = ", ".join(sorted(ALLOWLISTED_ACTION_TYPES))
            raise ValueError(
                f"Action type '{value}' is not allowlisted. Allowed action types: {allowed}"
            )
        return value


class ProposalResponse(BaseModel):
    """Detailed schema for proposal responses."""

    id: uuid.UUID
    action_type: str
    payload: dict[str, Any]
    payload_hash: str
    reason: str
    evidence: dict[str, Any]
    status: str
    created_by_user_id: uuid.UUID | None = None
    created_by_actor: str
    approved_by_user_id: uuid.UUID | None = None
    rejection_reason: str | None = None
    execution_result: dict[str, Any] | None = None
    error_detail: str | None = None
    correlation_id: str | None = None
    trace_id: str | None = None
    created_at: datetime
    expires_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProposalSummaryResponse(BaseModel):
    """Summary schema for proposal listings."""

    id: uuid.UUID
    action_type: str
    payload_hash: str
    reason: str
    status: str
    created_by_actor: str
    created_at: datetime
    expires_at: datetime

    model_config = ConfigDict(from_attributes=True)
