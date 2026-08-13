"""Strict Pydantic contracts and protocols for research retrieval."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class ResearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    query: str = Field(min_length=1)
    dataset: str = Field(default="default", min_length=1)


class ResearchCitation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_system: Literal["lightrag", "cognee"]
    source_id_or_uri: str = Field(min_length=1)
    excerpt: str = Field(max_length=500)
    rank: int | None = Field(default=None, ge=1)
    score: float | None = Field(default=None)


class NormalizedEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_system: Literal["lightrag", "cognee"]
    citations: tuple[ResearchCitation, ...] = Field(default_factory=tuple)


ResearchReason = Literal[
    "invalid_response",
    "upstream_error",
    "unsupported_dataset",
    "timeout",
    "cancelled",
]


class RetrievalOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence: NormalizedEvidence | None = None
    reason: ResearchReason | None = None


class ResearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    answer: str
    status: Literal["complete", "degraded", "no_evidence"]
    uncertainty: float = Field(ge=0.0, le=1.0)
    reasons: tuple[str, ...] = Field(default_factory=tuple)
    citations: tuple[ResearchCitation, ...] = Field(default_factory=tuple)
    correlation_id: str
    trace_id: str
