"""Redis-backed session and authentication-attempt store."""

from __future__ import annotations

import hashlib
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

    @staticmethod
    def login_attempt_key(client_ip: str, email: str) -> str:
        digest = hashlib.sha256(f"{client_ip}\x00{email}".encode()).hexdigest()
        return f"auth:login-failures:{digest}"

    async def login_is_rate_limited(
        self, client_ip: str, email: str, max_attempts: int
    ) -> bool:
        if self.redis is None:
            return False
        value = await self.redis.get(self.login_attempt_key(client_ip, email))
        return value is not None and int(value) >= max_attempts

    async def record_login_failure(
        self, client_ip: str, email: str, window_seconds: int
    ) -> None:
        if self.redis is None:
            return
        key = self.login_attempt_key(client_ip, email)
        if hasattr(self.redis, "incr"):
            count = await self.redis.incr(key)
            if count == 1:
                await self.redis.expire(key, window_seconds)
            return

        # Compatibility path for injected lightweight test stores.
        count = int(await self.redis.get(key) or 0) + 1
        await self.redis.set(key, str(count), ex=window_seconds)

    async def clear_login_failures(self, client_ip: str, email: str) -> None:
        if self.redis is not None:
            await self.redis.delete(self.login_attempt_key(client_ip, email))


def get_session_store(request: Request) -> SessionStore:
    """FastAPI dependency for accessing the session store."""
    return getattr(request.app.state, "session_store", SessionStore())
