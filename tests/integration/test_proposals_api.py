"""Integration tests for REST API proposals endpoints."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from orchestrator.config import Settings
from orchestrator.core.security import create_access_token, hash_password
from orchestrator.core.session_store import SessionStore
from orchestrator.db.models import Base, AuditLog, Proposal, User
from orchestrator.db.session import get_db
from orchestrator.main import create_app


class FakeRedis:
    def __init__(self):
        self.store = {}

    async def set(self, name: str, value: str, ex: int | None = None):
        self.store[name] = value

    async def get(self, name: str) -> str | None:
        return self.store.get(name)

    async def delete(self, *names: str):
        for name in names:
            self.store.pop(name, None)


@pytest.fixture
async def async_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        yield session

    await engine.dispose()


@pytest.mark.asyncio
async def test_create_proposal_rest_api(async_db: AsyncSession):
    """Test creating a proposal via REST API POST /api/v1/proposals."""
    settings = Settings(
        ADMIN_EMAIL="admin@example.com",
        ADMIN_PASSWORD_HASH=hash_password("admin_password_123"),
        JWT_SECRET_KEY="test_jwt_secret_key_for_proposals_testing_min_32_bytes",
        NINE_ROUTER_API_KEY="sk-dummy-key",
    )
    app = create_app(settings)
    fake_redis = FakeRedis()
    session_store = SessionStore(fake_redis)

    app.state.session_store = session_store

    async def _override_get_db():
        yield async_db

    app.dependency_overrides[get_db] = _override_get_db

    # Create admin user in DB
    user_id = uuid.uuid4()
    admin_user = User(
        id=user_id,
        email="admin@example.com",
        password_hash=hash_password("admin_password_123"),
        is_admin=True,
        is_active=True,
    )
    async_db.add(admin_user)
    await async_db.commit()

    session_id = uuid.uuid4()
    await session_store.store_refresh_session(str(session_id), str(user_id), "dummy_refresh", 3600)
    access_token = create_access_token(
        str(user_id), "admin@example.com", str(session_id), settings, timedelta(minutes=15)
    )
    auth_headers = {"Authorization": f"Bearer {access_token}"}

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        # 1. Unauthenticated creation fails 401
        unauth_res = await client.post(
            "/api/v1/proposals",
            json={
                "action_type": "lightrag_text_ingest",
                "payload": {"text": "Document content"},
                "reason": "Adding doc to RAG",
            },
        )
        assert unauth_res.status_code == 401

        # 2. Authenticated creation succeeds 201
        create_res = await client.post(
            "/api/v1/proposals",
            headers=auth_headers,
            json={
                "action_type": "lightrag_text_ingest",
                "payload": {"text": "Document content"},
                "reason": "Adding doc to RAG",
                "evidence": {"source": "test_suite"},
            },
        )
        if create_res.status_code != 201:
            print("CREATE RES BODY:", create_res.json())
        assert create_res.status_code == 201
        res_data = create_res.json()

        assert res_data["action_type"] == "lightrag_text_ingest"
        assert res_data["status"] == "pending"
        assert res_data["created_by_actor"] == "rest:admin@example.com"
        assert len(res_data["payload_hash"]) == 64
        assert "id" in res_data
        assert "expires_at" in res_data

    # 3. Verify DB state & audit log row
    prop_stmt = select(Proposal).where(Proposal.id == uuid.UUID(res_data["id"]))
    prop = (await async_db.execute(prop_stmt)).scalar_one_or_none()
    assert prop is not None
    assert prop.reason == "Adding doc to RAG"

    audit_stmt = select(AuditLog).where(
        AuditLog.event_type == "proposal_created"
    )
    audit_log = (await async_db.execute(audit_stmt)).scalar_one_or_none()
    assert audit_log is not None
    assert audit_log.detail["proposal_id"] == str(prop.id)

