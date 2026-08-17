"""Redis-backed session store for tracking active and revoked refresh tokens."""

from __future__ import annotations

from typing import Any

from fastapi import Request


class SessionStore:
    """Redis-backed refresh token and active session tracker."""

    def __init__(self, redis_client: Any = None):
        self.redis = redis_client

    async def store_refresh_session(
        self, session_id: str, user_id: str, refresh_token: str, ttl_seconds: int
    ) -> None:
        if self.redis is None:
            return
        key = f"session:{session_id}"
        val = f"{user_id}:{refresh_token}"
        await self.redis.set(key, val, ex=ttl_seconds)

    async def is_session_active(self, session_id: str) -> bool:
        if self.redis is None:
            return False
        key = f"session:{session_id}"
        val = await self.redis.get(key)
        return val is not None

    async def revoke_session(self, session_id: str) -> None:
        if self.redis is None:
            return
        key = f"session:{session_id}"
        await self.redis.delete(key)

    async def get_session(self, session_id: str) -> str | None:
        """Return active session value, or None when session is unavailable."""
        if self.redis is None:
            return None
        return await self.redis.get(f"session:{session_id}")


def get_session_store(request: Request) -> SessionStore:
    """FastAPI dependency for accessing the session store."""
    return getattr(request.app.state, "session_store", SessionStore())
