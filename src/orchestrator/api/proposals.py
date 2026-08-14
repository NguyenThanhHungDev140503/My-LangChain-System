"""REST API routes for governed proposals."""

from __future__ import annotations

from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.api.dependencies import get_current_admin_user
from orchestrator.db.models import User
from orchestrator.db.session import get_db
from orchestrator.proposals.schemas import (
    ProposalCreateRequest,
    ProposalDetailResponse,
    ProposalListResponse,
    ProposalResponse,
)
from orchestrator.proposals.service import ProposalService

router = APIRouter(prefix="/api/v1/proposals", tags=["proposals"])
proposal_service = ProposalService()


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
    req = ProposalCreateRequest.model_validate(data)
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
