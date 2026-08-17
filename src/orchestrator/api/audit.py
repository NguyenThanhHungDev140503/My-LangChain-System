"""REST API routes for dashboard audit history."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.api.dependencies import get_current_admin_user
from orchestrator.core.redaction import redact
from orchestrator.db.models import AuditLog, User
from orchestrator.db.session import get_db

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


class AuditEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    event_type: str
    user_id: str | None
    correlation_id: str | None
    detail: dict
    created_at: str


class AuditListResponse(BaseModel):
    events: list[AuditEventResponse]
    total: int
    limit: int
    offset: int


@router.get("", response_model=AuditListResponse)
async def list_audit_events(
    _: Annotated[User, Depends(get_current_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    event_type: str | None = Query(default=None, max_length=100),
    action: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> AuditListResponse:
    conditions = []
    if event_type:
        conditions.append(AuditLog.event_type == event_type)
    if action:
        conditions.append(AuditLog.detail["action"].as_string() == action)
    total = await db.scalar(select(func.count(AuditLog.id)).where(*conditions)) or 0
    result = await db.execute(select(AuditLog).where(*conditions).order_by(AuditLog.created_at.desc()).limit(limit).offset(offset))
    events = [
        AuditEventResponse(
            id=str(event.id), user_id=str(event.user_id) if event.user_id else None,
            event_type=event.event_type, correlation_id=event.correlation_id,
            detail=redact(event.detail), created_at=event.created_at.isoformat(),
        )
        for event in result.scalars().all()
    ]
    return AuditListResponse(events=events, total=total, limit=limit, offset=offset)
