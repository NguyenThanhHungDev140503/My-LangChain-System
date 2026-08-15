"""Pydantic schemas for governed proposals."""

from __future__ import annotations

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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

    @model_validator(mode="after")
    def validate_payload_for_action(self) -> "ProposalCreateRequest":
        self.payload = parse_action_payload(self.action_type, self.payload).model_dump()
        return self


class _StrictPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LightRAGTextIngestPayload(_StrictPayload):
    text: str = Field(..., min_length=1, max_length=100_000)
    description: str = Field(default="", max_length=4_000)

    @field_validator("text")
    @classmethod
    def text_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


class CogneeMemoryIngestPayload(_StrictPayload):
    data: str = Field(..., min_length=1, max_length=100_000)
    dataset: str = Field(..., min_length=1, max_length=128)

    @field_validator("data", "dataset")
    @classmethod
    def values_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


class LightRAGRelationPayload(_StrictPayload):
    src_id: str = Field(..., min_length=1, max_length=512)
    tgt_id: str = Field(..., min_length=1, max_length=512)
    relation_name: str = Field(..., min_length=1, max_length=256)

    @field_validator("src_id", "tgt_id", "relation_name")
    @classmethod
    def values_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


class LightRAGDeletePayload(_StrictPayload):
    doc_id: str = Field(..., min_length=1, max_length=512)

    @field_validator("doc_id")
    @classmethod
    def doc_id_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


class CogneeDeletePayload(_StrictPayload):
    dataset_name: str = Field(..., min_length=1, max_length=128)

    @field_validator("dataset_name")
    @classmethod
    def dataset_name_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


ACTION_PAYLOAD_MODELS = {
    "lightrag_text_ingest": LightRAGTextIngestPayload,
    "cognee_memory_ingest": CogneeMemoryIngestPayload,
    "lightrag_graph_entity_relation": LightRAGRelationPayload,
    "lightrag_delete": LightRAGDeletePayload,
    "cognee_delete": CogneeDeletePayload,
}


def parse_action_payload(action_type: str, payload: dict[str, Any]) -> BaseModel:
    model = ACTION_PAYLOAD_MODELS.get(action_type)
    if model is None:
        raise ValueError(f"Unsupported action type: {action_type}")
    try:
        return model.model_validate(payload)
    except Exception as exc:
        raise ValueError(f"Invalid proposal payload for '{action_type}'") from exc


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
