"""FastAPI security dependencies for authentication and route protection."""

from __future__ import annotations

from typing import Annotated
import uuid

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.config import Settings
from orchestrator.core.security import verify_access_token
from orchestrator.core.session_store import SessionStore, get_session_store
from orchestrator.db.models import User
from orchestrator.db.session import get_db

bearer_scheme = HTTPBearer(auto_error=False)


def get_settings(request: Request) -> Settings:
    """Extract app settings from request state."""
    return getattr(request.app.state, "settings", Settings())


async def _validate_token(
    request: Request,
    token: str | None,
    session_store: SessionStore | None,
    db: AsyncSession | None,
) -> User:
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided",
            headers={"WWW-Authenticate": "Bearer"},
        )

    settings = get_settings(request)
    payload = verify_access_token(token, settings)

    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = payload.get("sub")
    session_id = payload.get("sid")

    if not user_id or not session_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token claims",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if session_store is not None:
        try:
            is_active = await session_store.is_session_active(session_id)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication service unavailable",
            ) from exc
        if not is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has been revoked or expired",
                headers={"WWW-Authenticate": "Bearer"},
            )

    if db is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Authentication service unavailable")

    try:
        user_uuid = uuid.UUID(str(user_id))
    except (ValueError, AttributeError, TypeError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token claims")

    try:
        result = await db.execute(select(User).where(User.id == user_uuid))
        user = result.scalar_one_or_none()
    except Exception:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Authentication service unavailable")

    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is unavailable")
    if not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator access is required")
    return user


async def get_current_admin_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)] = None,
    session_store: Annotated[SessionStore, Depends(get_session_store)] = None,
    db: Annotated[AsyncSession, Depends(get_db)] = None,
) -> User:
    """Require an authenticated admin user.

    Token can be provided via Authorization: Bearer <token> header or `access_token` cookie.
    """
    token: str | None = None

    if credentials and credentials.credentials:
        token = credentials.credentials
    else:
        token = request.cookies.get("access_token")

    return await _validate_token(request, token, session_store, db)


async def get_current_mcp_admin_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)] = None,
    session_store: Annotated[SessionStore, Depends(get_session_store)] = None,
    db: Annotated[AsyncSession, Depends(get_db)] = None,
) -> User:
    """Require an authenticated admin user via Bearer token only (no cookies)."""
    token: str | None = None

    if credentials and credentials.credentials:
        token = credentials.credentials

    return await _validate_token(request, token, session_store, db)
