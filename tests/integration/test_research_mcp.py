"""Integration tests for Streamable HTTP MCP research interface."""

import uuid
from typing import Any
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from orchestrator.config import Settings
from orchestrator.core.security import create_access_token
from orchestrator.core.session_store import SessionStore
from orchestrator.db.models import Base, User
from orchestrator.db.session import get_db
from orchestrator.main import create_app
from orchestrator.research.contracts import ResearchResult, ResearchCitation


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


class FakeResearchService:
    def __init__(self):
        self.calls = []

    async def execute(self, request: Any) -> ResearchResult:
        self.calls.append(request)
        cit = ResearchCitation(source_system="lightrag", source_id_or_uri="doc-1", excerpt="mcp excerpt", rank=1, score=0.9)
        return ResearchResult(
            answer="Grounded MCP response",
            status="complete",
            uncertainty=0.1,
            reasons=(),
            citations=(cit,),
            correlation_id="req_mcp_123",
            trace_id="trace_mcp_123",
        )


@pytest.fixture
async def test_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    yield sm

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture
async def admin_user(test_db):
    user_id = uuid.uuid4()
    async with test_db() as session:
        user = User(
            id=user_id,
            email="admin@test.com",
            password_hash="$argon2id$v=19$m=65536,t=3,p=4$dummy",
            is_admin=True,
            is_active=True,
        )
        session.add(user)
        await session.commit()
    return str(user_id)


@pytest.fixture
async def mcp_client(test_db):
    settings = Settings(
        secret_key="test-secret-key-for-jwt-verification",
        mcp_allowed_origins=("https://admin.orchestrator.test",),
    )
    app = create_app(settings)

    async def override_get_db():
        async with test_db() as session:
            yield session

    fake_redis = FakeRedis()
    session_store = SessionStore(fake_redis)

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides["get_session_store"] = lambda: session_store
    app.state.session_store = session_store
    app.state.mcp_sessionmaker = test_db

    fake_service = FakeResearchService()
    app.state.research_service = fake_service

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        yield client, session_store, settings, fake_service


@pytest.mark.asyncio
async def test_mcp_unauthenticated_returns_401(mcp_client):
    client, _, _, fake_service = mcp_client

    response = await client.post(
        "/mcp/",
        json={"jsonrpc": "2.0", "method": "initialize", "params": {}, "id": 1},
    )
    assert response.status_code == 401
    assert "WWW-Authenticate" in response.headers
    assert len(fake_service.calls) == 0


@pytest.mark.asyncio
async def test_mcp_cookie_only_rejected_401(mcp_client, admin_user):
    client, session_store, settings, fake_service = mcp_client

    session_id = "session-mcp-cookie"
    await session_store.store_refresh_session(
        session_id=session_id, user_id=admin_user, refresh_token="rf-cookie", ttl_seconds=3600
    )
    token = create_access_token(
        user_id=admin_user, email="admin@test.com", session_id=session_id, settings=settings
    )

    client.cookies.set("access_token", token)

    response = await client.post(
        "/mcp/",
        json={"jsonrpc": "2.0", "method": "initialize", "params": {}, "id": 1},
    )
    # MCP MUST reject cookie-only auth to prevent CSRF!
    assert response.status_code == 401
    assert len(fake_service.calls) == 0


@pytest.mark.asyncio
async def test_mcp_foreign_origin_rejected_403(mcp_client, admin_user):
    client, session_store, settings, fake_service = mcp_client

    session_id = "session-mcp-origin"
    await session_store.store_refresh_session(
        session_id=session_id, user_id=admin_user, refresh_token="rf-origin", ttl_seconds=3600
    )
    token = create_access_token(
        user_id=admin_user, email="admin@test.com", session_id=session_id, settings=settings
    )

    response = await client.post(
        "/mcp/",
        json={"jsonrpc": "2.0", "method": "initialize", "params": {}, "id": 1},
        headers={
            "Authorization": f"Bearer {token}",
            "Origin": "https://evil.origin.com",
        },
    )
    assert response.status_code == 403
    assert len(fake_service.calls) == 0


@pytest.mark.asyncio
async def test_mcp_allowed_origin_and_loopback(mcp_client, admin_user):
    client, session_store, settings, _ = mcp_client

    session_id = "session-mcp-ok"
    await session_store.store_refresh_session(
        session_id=session_id, user_id=admin_user, refresh_token="rf-ok", ttl_seconds=3600
    )
    token = create_access_token(
        user_id=admin_user, email="admin@test.com", session_id=session_id, settings=settings
    )

    allowed_origins = [
        "https://admin.orchestrator.test",
        "http://localhost",
        "http://127.0.0.1",
        "http://[::1]",
    ]

    for orig in allowed_origins:
        headers = {"Authorization": f"Bearer {token}", "Origin": orig}
        resp = await client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "method": "initialize", "params": {}, "id": 1},
            headers=headers,
        )
        assert resp.status_code != 403, f"Origin {orig} should be accepted"
        assert resp.status_code != 401
        assert resp.status_code != 503


@pytest.mark.asyncio
async def test_mcp_bearer_auth_requires_persisted_admin_and_reaches_server(mcp_client, admin_user):
    client, session_store, settings, _ = mcp_client
    session_id = "session-mcp-persisted-admin"
    await session_store.store_refresh_session(session_id, user_id=admin_user, refresh_token="rf-admin", ttl_seconds=3600)
    token = create_access_token(user_id=admin_user, email="admin@test.com", session_id=session_id, settings=settings)

    response = await client.post(
        "/mcp/",
        headers={"Authorization": f"Bearer {token}"},
        json={"jsonrpc": "2.0", "method": "initialize", "params": {}, "id": 1},
    )
    assert response.status_code not in {401, 403, 503}, response.text
