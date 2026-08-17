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


@pytest.mark.asyncio
async def test_lifespan_uses_service_specific_http_clients(monkeypatch):
    settings = Settings(
        lightrag_base_url="http://lightrag.test:8020",
        cognee_base_url="http://cognee.test:8000",
        secret_key="test_jwt_secret_key_for_proposals_testing_min_32_bytes",
        nine_router_api_key="sk-dummy-key",
    )

    class SessionMaker:
        def __call__(self):
            return self

        async def __aenter__(self):
            return object()

        async def __aexit__(self, *args):
            return False

    async def no_bootstrap(db, settings):
        return None

    monkeypatch.setattr("orchestrator.main.get_sessionmaker", lambda settings: SessionMaker())
    monkeypatch.setattr("orchestrator.main.bootstrap_admin", no_bootstrap)
    app = create_app(settings)

    async with app.router.lifespan_context(app):
        assert str(app.state.lightrag_client.base_url) == "http://lightrag.test:8020/"
        assert str(app.state.cognee_client.base_url) == "http://cognee.test:8000/"


@pytest.mark.asyncio
async def test_lifespan_initializes_production_session_store(monkeypatch):
    settings = Settings(
        app_env="production",
        redis_url="redis://redis.test:6379/0",
        secret_key="test_jwt_secret_key_for_proposals_testing_min_32_bytes",
        nine_router_api_key="sk-dummy-key",
    )

    class SessionMaker:
        def __call__(self):
            return self

        async def __aenter__(self):
            return object()

        async def __aexit__(self, *args):
            return False

    class FakeRedisClient:
        def __init__(self, url, decode_responses):
            self.url = url

        async def aclose(self):
            pass

    async def no_bootstrap(db, settings):
        return None

    monkeypatch.setattr("orchestrator.main.get_sessionmaker", lambda settings: SessionMaker())
    monkeypatch.setattr("orchestrator.main.bootstrap_admin", no_bootstrap)
    monkeypatch.setattr("orchestrator.main.Redis", type("RedisFactory", (), {"from_url": staticmethod(FakeRedisClient)}))
    app = create_app(settings)

    async with app.router.lifespan_context(app):
        assert isinstance(app.state.session_store, SessionStore)
        assert app.state.session_store.redis.url == "redis://redis.test:6379/0"


@pytest.mark.asyncio
async def test_lifespan_preserves_injected_session_store(monkeypatch):
    settings = Settings(
        app_env="production",
        secret_key="test_jwt_secret_key_for_proposals_testing_min_32_bytes",
        nine_router_api_key="sk-dummy-key",
    )

    class SessionMaker:
        def __call__(self):
            return self

        async def __aenter__(self):
            return object()

        async def __aexit__(self, *args):
            return False

    async def no_bootstrap(db, settings):
        return None

    monkeypatch.setattr("orchestrator.main.get_sessionmaker", lambda settings: SessionMaker())
    monkeypatch.setattr("orchestrator.main.bootstrap_admin", no_bootstrap)
    app = create_app(settings)
    injected = SessionStore(FakeRedis())
    app.state.session_store = injected

    async with app.router.lifespan_context(app):
        assert app.state.session_store is injected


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
        if request.url.path == "/documents/text":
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
        return httpx.Response(400, text="Internal server error downstream")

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
        assert "Internal server error downstream" not in detail_res.json()["error_detail"]
        assert detail_res.json()["error_detail"] == "LightRAG ingest_text rejected with HTTP 400"

        # Re-attempting approval on failed proposal returns HTTP 400
        reapprove_res = await client.post(
            f"/api/v1/proposals/{prop_id}/approve",
            headers=auth_headers,
        )
        assert reapprove_res.status_code == 400


@pytest.mark.asyncio
async def test_proposal_execution_request_failure_is_uncertain(async_db: AsyncSession):
    settings = Settings(
        JWT_SECRET_KEY="test_jwt_secret_key_for_proposals_testing_min_32_bytes",
        NINE_ROUTER_API_KEY="sk-dummy-key",
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network detail with secret", request=request)

    mock_client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://lightrag.local"
    )
    executor = ProposalExecutor(
        LightRAGReadAdapter(mock_client, settings), CogneeReadAdapter(mock_client, settings)
    )
    ps = ProposalService(executor=executor)
    user = User(
        id=uuid.uuid4(), email="admin@example.com", password_hash="x", is_admin=True, is_active=True
    )
    async_db.add(user)
    await async_db.commit()

    from orchestrator.proposals.schemas import ProposalCreateRequest

    proposal = await ps.create_proposal(
        async_db,
        ProposalCreateRequest(
            action_type="lightrag_text_ingest", payload={"text": "uncertain"}, reason="test"
        ),
        user,
        "test",
    )

    with pytest.raises(Exception):
        await ps.approve_proposal(async_db, proposal.id, user)

    await async_db.refresh(proposal)
    assert proposal.status == "execution_uncertain"
    assert proposal.execution_key
    assert "network detail" not in (proposal.error_detail or "")


@pytest.mark.asyncio
async def test_generic_execution_failure_writes_uncertainty_audit(async_db: AsyncSession):
    settings = Settings(JWT_SECRET_KEY="test_jwt_secret_key_for_proposals_testing_min_32_bytes", NINE_ROUTER_API_KEY="sk-dummy-key")

    class UnexpectedExecutor:
        async def execute(self, proposal):
            raise RuntimeError("secret downstream detail")

    ps = ProposalService(executor=UnexpectedExecutor())
    user = User(id=uuid.uuid4(), email="admin@test.com", password_hash="x", is_admin=True, is_active=True)
    async_db.add(user)
    await async_db.commit()
    from orchestrator.proposals.schemas import ProposalCreateRequest

    proposal = await ps.create_proposal(
        async_db,
        ProposalCreateRequest(action_type="lightrag_text_ingest", payload={"text": "uncertain"}, reason="test"),
        user,
        "test",
    )

    with pytest.raises(Exception):
        await ps.approve_proposal(async_db, proposal.id, user)

    events = (await async_db.execute(select(AuditLog).where(AuditLog.event_type == "proposal_execution_uncertain"))).scalars().all()
    assert len(events) == 1
    assert events[0].detail["error"] == "Unexpected execution failure: RuntimeError"
    assert "secret downstream detail" not in str(events[0].detail)
