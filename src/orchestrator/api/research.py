"""FastAPI router exposing the research synthesis service over REST."""

from __future__ import annotations

from typing import Annotated
from fastapi import APIRouter, Depends, Request, Response

from orchestrator.api.dependencies import get_current_admin_user
from orchestrator.db.models import User
from orchestrator.research.contracts import ResearchRequest, ResearchResult

router = APIRouter(prefix="/api/v1", tags=["research"])


@router.post("/research", response_model=ResearchResult)
async def execute_research(
    request: Request,
    response: Response,
    current_user: Annotated[User, Depends(get_current_admin_user)],
) -> ResearchResult:
    """Execute a grounded research synthesis query."""

    request_body = ResearchRequest.model_validate(await request.json())
    service = request.app.state.research_service
    result = await service.execute(request_body)
    response.headers["X-Request-ID"] = result.correlation_id
    return result
