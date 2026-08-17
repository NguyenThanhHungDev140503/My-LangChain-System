"""Cookie-based authentication routes for the admin dashboard."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.api.dependencies import get_current_admin_user
from orchestrator.config import Settings
from orchestrator.core.security import create_access_token, verify_password
from orchestrator.core.session_store import SessionStore, get_session_store
from orchestrator.db.models import AuditLog, RefreshSession, User
from orchestrator.db.session import get_db
from orchestrator.observability.logging import log_event

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class LoginRequest(BaseModel):
    email: str
    password: str = Field(min_length=1)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or value.startswith("@") or value.endswith("@"):
            raise ValueError("Invalid email address")
        return value


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    is_admin: bool


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _cookie_options(settings: Settings) -> dict[str, object]:
    return {
        "httponly": True,
        "secure": True,
        "samesite": "strict",
        "path": "/",
    }


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str, settings: Settings) -> None:
    options = _cookie_options(settings)
    response.set_cookie("access_token", access_token, max_age=settings.access_token_expire_minutes * 60, **options)
    response.set_cookie("refresh_token", refresh_token, max_age=settings.refresh_token_expire_days * 86400, **options)


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    options = _cookie_options(settings)
    response.delete_cookie("access_token", path=options["path"], samesite=options["samesite"])
    response.delete_cookie("refresh_token", path=options["path"], samesite=options["samesite"])


async def _create_session(db: AsyncSession, store: SessionStore, user: User, settings: Settings) -> tuple[str, str]:
    session_id = uuid.uuid4()
    refresh_token = f"{session_id}.{secrets.token_urlsafe(32)}"
    expires_at = datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days)
    db.add(RefreshSession(id=session_id, user_id=user.id, session_token_hash=_token_hash(refresh_token), expires_at=expires_at))
    await store.store_refresh_session(str(session_id), str(user.id), refresh_token, settings.refresh_token_expire_days * 86400)
    access_token = create_access_token(str(user.id), user.email, str(session_id), settings)
    return access_token, refresh_token


async def _audit(db: AsyncSession, event_type: str, user_id: uuid.UUID | None, request: Request) -> None:
    db.add(AuditLog(event_type=event_type, user_id=user_id, detail={"action": event_type}, correlation_id=request.headers.get("X-Correlation-ID")))


@router.post("/login", response_model=UserResponse)
async def login(request: Request, response: Response, db: Annotated[AsyncSession, Depends(get_db)], store: Annotated[SessionStore, Depends(get_session_store)]) -> UserResponse:
    try:
        body = LoginRequest.model_validate(await request.json())
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid login request") from exc
    client_ip = request.client.host if request.client is not None else "unknown"
    settings = _settings(request)
    try:
        if await store.login_is_rate_limited(client_ip, str(body.email), settings.login_rate_limit_attempts):
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many login attempts")
    except HTTPException:
        raise
    except Exception as exc:
        log_event("auth.login_rate_limit", status="failed", detail={"error": type(exc).__name__})
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Authentication service unavailable") from exc
    result = await db.execute(select(User).where(User.email == str(body.email).lower()))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active or not user.is_admin or not verify_password(body.password, user.password_hash):
        try:
            await store.record_login_failure(client_ip, str(body.email), settings.login_rate_limit_window_seconds)
        except Exception as exc:
            log_event("auth.login_rate_limit", status="failed", detail={"error": type(exc).__name__})
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Authentication service unavailable") from exc
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    access_token, refresh_token = await _create_session(db, store, user, _settings(request))
    _set_auth_cookies(response, access_token, refresh_token, _settings(request))
    await _audit(db, "login", user.id, request)
    await db.commit()
    await store.clear_login_failures(client_ip, str(body.email))
    log_event("auth.login", detail={"user_id": str(user.id)})
    return UserResponse.model_validate(user)


@router.post("/refresh", response_model=UserResponse)
async def refresh(request: Request, response: Response, db: Annotated[AsyncSession, Depends(get_db)], store: Annotated[SessionStore, Depends(get_session_store)]) -> UserResponse:
    raw_token = request.cookies.get("refresh_token")
    if not raw_token or "." not in raw_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh session")
    session_id, _ = raw_token.split(".", 1)
    try:
        session_uuid = uuid.UUID(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh session") from exc
    result = await db.execute(
        select(RefreshSession)
        .where(
            RefreshSession.id == session_uuid,
            RefreshSession.session_token_hash == _token_hash(raw_token),
        )
        .with_for_update()
    )
    session = result.scalar_one_or_none()
    now = datetime.now(timezone.utc)
    expires_at = session.expires_at if session is not None else None
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if session is None or session.is_revoked or expires_at is None or expires_at <= now or not await store.is_session_active(session_id):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh session")
    session.is_revoked = True
    await store.revoke_session(session_id)
    user_result = await db.execute(select(User).where(User.id == session.user_id))
    user = user_result.scalar_one_or_none()
    if user is None or not user.is_active or not user.is_admin:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is unavailable")
    access_token, refresh_token = await _create_session(db, store, user, _settings(request))
    _set_auth_cookies(response, access_token, refresh_token, _settings(request))
    await _audit(db, "refresh", user.id, request)
    await db.commit()
    return UserResponse.model_validate(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response, db: Annotated[AsyncSession, Depends(get_db)], store: Annotated[SessionStore, Depends(get_session_store)]) -> None:
    raw_token = request.cookies.get("refresh_token")
    user_id = None
    if raw_token and "." in raw_token:
        session_id, _ = raw_token.split(".", 1)
        try:
            session_uuid = uuid.UUID(session_id)
            result = await db.execute(select(RefreshSession).where(RefreshSession.id == session_uuid, RefreshSession.session_token_hash == _token_hash(raw_token)))
            session = result.scalar_one_or_none()
            if session:
                session.is_revoked = True
                user_id = session.user_id
                await store.revoke_session(session_id)
        except ValueError:
            pass
    if user_id is not None:
        await _audit(db, "logout", user_id, request)
        await db.commit()
    _clear_auth_cookies(response, _settings(request))


@router.get("/me", response_model=UserResponse)
async def me(user: Annotated[User, Depends(get_current_admin_user)]) -> UserResponse:
    return UserResponse.model_validate(user)
