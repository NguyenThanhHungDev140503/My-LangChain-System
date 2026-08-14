"""REST API routes for governed proposals."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.api.dependencies import get_current_admin_user
from orchestrator.db.models import User
from orchestrator.db.session import get_db
from orchestrator.proposals.schemas import (
    ProposalCreateRequest,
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
