"""Dummy / protected test router to verify dependency enforcement."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from orchestrator.api.dependencies import get_current_admin_user
from orchestrator.db.models import User

router = APIRouter(prefix="/api/v1/protected", tags=["protected"])


@router.get("/me")
async def protected_me(current_user: Annotated[User, Depends(get_current_admin_user)]):
    return {
        "status": "ok",
        "user_id": str(current_user.id),
        "email": current_user.email,
        "is_admin": current_user.is_admin,
    }
