"""Core security utilities for password hashing and JWT management."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from pwdlib import PasswordHash

from orchestrator.config import Settings

_password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """Hash a plain text password using Argon2id."""
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plain text password against an Argon2id hash."""
    try:
        return _password_hash.verify(password, password_hash)
    except Exception:
        return False


def create_access_token(
    user_id: str,
    email: str,
    session_id: str,
    settings: Settings,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed JWT access token."""
    now = datetime.now(timezone.utc)
    delta = expires_delta if expires_delta is not None else timedelta(minutes=settings.access_token_expire_minutes)
    expire = now + delta

    payload = {
        "sub": user_id,
        "email": email,
        "sid": session_id,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def verify_access_token(token: str, settings: Settings) -> dict[str, Any] | None:
    """Verify a JWT access token signature and expiration."""
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
        return payload
    except jwt.PyJWTError:
        return None
