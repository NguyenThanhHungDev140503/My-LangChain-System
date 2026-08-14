"""Integration tests for end-to-end proposal downstream execution."""

import uuid
from datetime import timedelta

import pytest
import httpx
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from orchestrator.config import Settings
from orchestrator.core.security import create_access_token, hash_password
from orchestrator.core.session_store import SessionStore
from orchestrator.db.models import Base, AuditLog, Proposal, User
from orchestrator.db.session import get_db
from orchestrator.main import create_app
from orchestrator.proposals.executor import ProposalExecutor
from orchestrator.proposals.service import ProposalService, proposal_service
from orchestrator.retrieval.cognee import CogneeReadAdapter
from orchestrator.retrieval.lightrag import LightRAGReadAdapter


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
async def test_proposal_execution_success(async_db: AsyncSession, monkeypatch):
    """Test successful proposal approval and downstream execution to LightRAG."""
    monkeypatch.setenv("LIGHTRAG_API_KEY", "test_key")
    settings = Settings(
        ADMIN_EMAIL="admin@example.com",
        ADMIN_PASSWORD_HASH=hash_password("admin_password_123"),
        JWT_SECRET_KEY="test_jwt_secret_key_for_proposals_testing_min_32_bytes",
        NINE_ROUTER_API_KEY="sk-dummy-key",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/insert":
            return httpx.Response(200, json={"status": "inserted", "doc_id": "123"})
        return httpx.Response(404)

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://lightrag.local")
    lightrag_adapter = LightRAGReadAdapter(mock_client, settings)
    cognee_adapter = CogneeReadAdapter(mock_client, settings)
    executor = ProposalExecutor(lightrag_adapter, cognee_adapter)
    ps = ProposalService(executor=executor)

    app = create_app(settings)
    app.state.proposal_executor = executor
    app.state.proposal_service = ps
    fake_redis = FakeRedis()
    session_store = SessionStore(fake_redis)
    app.state.session_store = session_store

    async def _override_get_db():
        yield async_db

    app.dependency_overrides[get_db] = _override_get_db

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

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Create proposal
        create_res = await client.post(
            "/api/v1/proposals",
            headers=auth_headers,
            json={
                "action_type": "lightrag_text_ingest",
                "payload": {"text": "Grounded research content"},
                "reason": "Ingesting new evidence",
            },
        )
        assert create_res.status_code == 201
        prop_id = create_res.json()["id"]

        # Approve proposal -> triggers synchronous execution
        approve_res = await client.post(
            f"/api/v1/proposals/{prop_id}/approve",
            headers=auth_headers,
            json={"reason": "Approved for insertion"},
        )
        assert approve_res.status_code == 200
        approve_data = approve_res.json()

        assert approve_data["status"] == "executed"
        assert approve_data["execution_result"] == {"status": "inserted", "doc_id": "123"}

    # Verify audit log
    audit_stmt = select(AuditLog).where(AuditLog.event_type == "proposal_executed")
    audit_log = (await async_db.execute(audit_stmt)).scalar_one_or_none()
    assert audit_log is not None


@pytest.mark.asyncio
async def test_proposal_execution_failure(async_db: AsyncSession, monkeypatch):
    """Test proposal approval when downstream adapter fails -> proposal marks failed."""
    monkeypatch.setenv("LIGHTRAG_API_KEY", "test_key")
    settings = Settings(
        ADMIN_EMAIL="admin@example.com",
        ADMIN_PASSWORD_HASH=hash_password("admin_password_123"),
        JWT_SECRET_KEY="test_jwt_secret_key_for_proposals_testing_min_32_bytes",
        NINE_ROUTER_API_KEY="sk-dummy-key",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="Internal server error downstream")

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://lightrag.local")
    lightrag_adapter = LightRAGReadAdapter(mock_client, settings)
    cognee_adapter = CogneeReadAdapter(mock_client, settings)
    executor = ProposalExecutor(lightrag_adapter, cognee_adapter)
    ps = ProposalService(executor=executor)

    app = create_app(settings)
    app.state.proposal_executor = executor
    app.state.proposal_service = ps
    fake_redis = FakeRedis()
    session_store = SessionStore(fake_redis)
    app.state.session_store = session_store

    async def _override_get_db():
        yield async_db

    app.dependency_overrides[get_db] = _override_get_db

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

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Create proposal
        create_res = await client.post(
            "/api/v1/proposals",
            headers=auth_headers,
            json={
                "action_type": "lightrag_text_ingest",
                "payload": {"text": "Grounded research content"},
                "reason": "Ingesting new evidence",
            },
        )
        assert create_res.status_code == 201
        prop_id = create_res.json()["id"]

        # Approve proposal -> triggers execution which fails -> returns HTTP 502
        approve_res = await client.post(
            f"/api/v1/proposals/{prop_id}/approve",
            headers=auth_headers,
        )
        assert approve_res.status_code == 502

        # Check DB status is failed
        detail_res = await client.get(
            f"/api/v1/proposals/{prop_id}",
            headers=auth_headers,
        )
        assert detail_res.status_code == 200
        assert detail_res.json()["status"] == "failed"
        assert "Internal server error" in detail_res.json()["error_detail"]

        # Re-attempting approval on failed proposal returns HTTP 400
        reapprove_res = await client.post(
            f"/api/v1/proposals/{prop_id}/approve",
            headers=auth_headers,
        )
        assert reapprove_res.status_code == 400
