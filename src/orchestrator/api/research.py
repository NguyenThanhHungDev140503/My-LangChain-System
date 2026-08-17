"""FastAPI router exposing the research synthesis service over REST."""

from __future__ import annotations

from typing import Annotated
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.api.dependencies import get_current_admin_user
from orchestrator.db.models import AuditLog, User
from orchestrator.db.session import get_db
from orchestrator.research.contracts import ResearchRequest, ResearchResult

router = APIRouter(prefix="/api/v1", tags=["research"])


@router.post("/research", response_model=ResearchResult)
async def execute_research(
    request: Request,
    response: Response,
    current_user: Annotated[User, Depends(get_current_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ResearchResult:
    """Execute a grounded research synthesis query."""

    request_body = ResearchRequest.model_validate(await request.json())
    service = request.app.state.research_service
    result = await service.execute(request_body)
    db.add(
        AuditLog(
            event_type="research_completed",
            user_id=current_user.id,
            correlation_id=result.correlation_id,
            detail={
                "action": "research",
                "status": result.status,
                "dataset": request_body.dataset,
            },
        )
    )
    await db.commit()
    response.headers["X-Request-ID"] = result.correlation_id
    return result
