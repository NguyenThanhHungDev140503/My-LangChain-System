"""Integration tests for dashboard audit log listing."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from orchestrator.config import Settings
from orchestrator.core.security import create_access_token, hash_password
from orchestrator.core.session_store import SessionStore
from orchestrator.db.models import AuditLog, Base, User
from orchestrator.db.session import get_db
from orchestrator.main import create_app


class FakeRedis:
    def __init__(self):
        self.store: dict[str, str] = {}

    async def set(self, name: str, value: str, ex: int | None = None):
        self.store[name] = value

    async def get(self, name: str) -> str | None:
        return self.store.get(name)


@pytest.mark.asyncio
async def test_audit_listing_requires_admin_and_filters_events():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    user_id = uuid.uuid4()
    session_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    async with session_factory() as session:
        session.add_all(
            [
                User(id=user_id, email="admin@test.com", password_hash=hash_password("pw")),
                AuditLog(user_id=user_id, event_type="login", detail={"action": "login"}, created_at=now),
                 AuditLog(
                     user_id=user_id,
                     event_type="proposal_approved",
                     detail={
                         "action": "approve",
                         "password": "do-not-leak",
                         "metadata": {"api_key": "also-do-not-leak", "status": "safe"},
                     },
                     created_at=now + timedelta(seconds=1),
                 ),
            ]
        )
        await session.commit()

    settings = Settings(secret_key="test-secret-key-for-audit-api")
    app = create_app(settings)
    store = SessionStore(FakeRedis())
    app.state.session_store = store
    await store.store_refresh_session(session_id, str(user_id), "refresh", 3600)

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    token = create_access_token(str(user_id), "admin@test.com", session_id, settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://testserver") as client:
        unauthenticated = await client.get("/api/v1/audit")
        assert unauthenticated.status_code == 401

        response = await client.get(
            "/api/v1/audit?event_type=proposal_approved&limit=1",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["limit"] == 1
    assert body["events"][0]["event_type"] == "proposal_approved"
    assert body["events"][0]["detail"] == {
        "action": "approve",
        "password": "[REDACTED]",
        "metadata": {"api_key": "[REDACTED]", "status": "safe"},
    }

    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://testserver") as client:
        action_response = await client.get(
            "/api/v1/audit?action=approve",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert action_response.status_code == 200
    assert action_response.json()["total"] == 1
    await engine.dispose()
