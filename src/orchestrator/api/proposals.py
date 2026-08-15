"""REST API routes for governed proposals."""

from __future__ import annotations

from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.api.dependencies import get_current_admin_user
from orchestrator.db.models import User
from orchestrator.db.session import get_db
from orchestrator.proposals.schemas import (
    ProposalApproveRequest,
    ProposalCreateRequest,
    ProposalDetailResponse,
    ProposalListResponse,
    ProposalRejectRequest,
    ProposalResponse,
)
from orchestrator.proposals.service import ProposalService

router = APIRouter(prefix="/api/v1/proposals", tags=["proposals"])
proposal_service = ProposalService()


@router.post(
    "",
    response_model=ProposalResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a governed write proposal",
)
async def create_proposal(
    request: Request,
    admin_user: Annotated[User, Depends(get_current_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    x_correlation_id: Annotated[str | None, Header(alias="X-Correlation-ID")] = None,
) -> ProposalResponse:
    """Create a new pending proposal for LightRAG/Cognee mutation."""
    data = await request.json()
    try:
        req = ProposalCreateRequest.model_validate(data)
    except ValidationError as exc:
        fields = sorted({".".join(str(part) for part in error.get("loc", ())) for error in exc.errors()})
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "invalid_proposal", "fields": fields},
        )
    actor = f"rest:{admin_user.email}"

    proposal = await proposal_service.create_proposal(
        db=db,
        req=req,
        user=admin_user,
        actor=actor,
        correlation_id=x_correlation_id,
        trace_id=None,
    )
    return ProposalResponse.model_validate(proposal)


@router.get(
    "",
    response_model=ProposalListResponse,
    summary="List governed proposals",
)
async def list_proposals(
    admin_user: Annotated[User, Depends(get_current_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> ProposalListResponse:
    """List proposals with optional status filter and pagination."""
    return await proposal_service.list_proposals(
        db=db, status_filter=status, limit=limit, offset=offset
    )


@router.get(
    "/{proposal_id}",
    response_model=ProposalDetailResponse,
    summary="Get proposal detail and audit history",
)
async def get_proposal_detail(
    proposal_id: str,
    admin_user: Annotated[User, Depends(get_current_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ProposalDetailResponse:
    """Get full proposal details, payload preview, and audit history."""
    try:
        pid = uuid.UUID(proposal_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid proposal UUID format",
        )

    detail = await proposal_service.get_proposal_detail(db, pid)
    if not detail:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Proposal '{proposal_id}' not found",
        )
    return detail


@router.post(
    "/{proposal_id}/approve",
    response_model=ProposalResponse,
    summary="Approve a governed proposal",
)
async def approve_proposal(
    proposal_id: str,
    request: Request,
    admin_user: Annotated[User, Depends(get_current_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    req: ProposalApproveRequest | None = None,
    x_correlation_id: Annotated[str | None, Header(alias="X-Correlation-ID")] = None,
) -> ProposalResponse:
    """Approve a proposal with PostgreSQL row locking and tamper verification."""
    try:
        pid = uuid.UUID(proposal_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid proposal UUID format",
        )

    reason = req.reason if req else None
    service = getattr(request.app.state, "proposal_service", proposal_service)
    proposal = await service.approve_proposal(
        db=db,
        proposal_id=pid,
        user=admin_user,
        reason=reason,
        correlation_id=x_correlation_id,
    )
    return ProposalResponse.model_validate(proposal)


@router.post(
    "/{proposal_id}/reject",
    response_model=ProposalResponse,
    summary="Reject a governed proposal",
)
async def reject_proposal(
    proposal_id: str,
    request: Request,
    admin_user: Annotated[User, Depends(get_current_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    x_correlation_id: Annotated[str | None, Header(alias="X-Correlation-ID")] = None,
) -> ProposalResponse:
    """Reject a proposal with mandatory text reason and PostgreSQL row locking."""
    try:
        pid = uuid.UUID(proposal_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid proposal UUID format",
        )

    try:
        body = await request.json()
    except Exception:
        body = {}

    try:
        req = ProposalRejectRequest.model_validate(body)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "invalid_rejection", "fields": ["reason"]},
        )

    service = getattr(request.app.state, "proposal_service", proposal_service)
    proposal = await service.reject_proposal(
        db=db,
        proposal_id=pid,
        user=admin_user,
        reason=req.reason,
        correlation_id=x_correlation_id,
    )
    return ProposalResponse.model_validate(proposal)
