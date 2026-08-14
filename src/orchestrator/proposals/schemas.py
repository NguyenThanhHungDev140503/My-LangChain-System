"""Pydantic schemas for governed proposals."""

from __future__ import annotations

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

ALLOWLISTED_ACTION_TYPES = {
    "lightrag_text_ingest",
    "cognee_memory_ingest",
    "lightrag_graph_entity_relation",
    "lightrag_delete",
    "cognee_delete",
}


class ProposalCreateRequest(BaseModel):
    """Schema for creating a new memory/knowledge write proposal."""

    action_type: str = Field(
        ...,
        description="Type of mutation (must be in allowlist)",
        examples=["lightrag_text_ingest"],
    )
    payload: dict[str, Any] = Field(
        ..., description="Raw mutation payload parameters"
    )
    reason: str = Field(
        ...,
        min_length=1,
        description="Justification/reason for why this write proposal is being made",
    )
    evidence: dict[str, Any] = Field(
        default_factory=dict,
        description="Metadata or citation evidence backing this proposal",
    )

    @field_validator("action_type")
    @classmethod
    def validate_action_type(cls, value: str) -> str:
        if value not in ALLOWLISTED_ACTION_TYPES:
            raise ValueError(
                f"Action type '{value}' is not allowlisted. Must be one of: {sorted(ALLOWLISTED_ACTION_TYPES)}"
            )
        return value


class ProposalApproveRequest(BaseModel):
    """Optional schema for proposal approval."""

    reason: str | None = Field(
        default=None, description="Optional text comment for approval"
    )


class ProposalRejectRequest(BaseModel):
    """Schema for proposal rejection."""

    reason: str = Field(
        ..., min_length=1, description="Mandatory text reason for rejecting proposal"
    )


class AuditLogResponse(BaseModel):
    """Schema for audit log entry."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_type: str
    user_id: uuid.UUID | None = None
    correlation_id: str | None = None
    detail: dict[str, Any]
    created_at: datetime


class ProposalResponse(BaseModel):
    """Full detail response schema for a proposal."""

    model_config = ConfigDict(from_attributes=True)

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


class ProposalSummaryResponse(BaseModel):
    """Summary response schema for listing proposals with redacted payload preview."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    action_type: str
    payload_preview: dict[str, Any]
    payload_hash: str
    reason: str
    status: str
    created_by_actor: str
    created_at: datetime
    expires_at: datetime


class ProposalListResponse(BaseModel):
    """Paginated list response for proposals."""

    proposals: list[ProposalSummaryResponse]
    total: int
    limit: int
    offset: int


class ProposalDetailResponse(BaseModel):
    """Full detail response schema for a proposal with redacted preview and audit logs."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    action_type: str
    payload: dict[str, Any]
    payload_preview: dict[str, Any]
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
    audit_logs: list[AuditLogResponse] = Field(default_factory=list)
