"""Integration tests for REST research API endpoint."""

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
        cit = ResearchCitation(source_system="lightrag", source_id_or_uri="doc-1", excerpt="test excerpt", rank=1, score=0.9)
        return ResearchResult(
            answer="Grounded REST response",
            status="complete",
            uncertainty=0.1,
            reasons=(),
            citations=(cit,),
            correlation_id="req_test_123",
            trace_id="trace_test_123",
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
async def async_client(test_db):
    settings = Settings(secret_key="test-secret-key-for-jwt-verification")
    app = create_app(settings)

    async def override_get_db():
        async with test_db() as session:
            yield session

    fake_redis = FakeRedis()
    session_store = SessionStore(fake_redis)

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides["get_session_store"] = lambda: session_store
    app.state.session_store = session_store

    fake_service = FakeResearchService()
    app.state.research_service = fake_service

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        yield client, session_store, settings, fake_service


@pytest.mark.asyncio
async def test_rest_research_unauthenticated_returns_401(async_client):
    client, _, _, fake_service = async_client

    response = await client.post("/api/v1/research", json={"query": "test query"})
    assert response.status_code == 401
    assert len(fake_service.calls) == 0


@pytest.mark.asyncio
async def test_rest_research_bearer_auth_success(async_client, admin_user):
    client, session_store, settings, fake_service = async_client

    session_id = "session-rest-1"
    await session_store.store_refresh_session(
        session_id=session_id, user_id=admin_user, refresh_token="rf-1", ttl_seconds=3600
    )
    token = create_access_token(
        user_id=admin_user, email="admin@test.com", session_id=session_id, settings=settings
    )

    response = await client.post(
        "/api/v1/research",
        json={"query": "What is Python?", "dataset": "default"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["answer"] == "Grounded REST response"
    assert data["status"] == "complete"
    assert data["correlation_id"] == "req_test_123"
    assert response.headers.get("x-request-id") == "req_test_123"
    assert len(fake_service.calls) == 1


@pytest.mark.asyncio
async def test_rest_research_cookie_auth_success(async_client, admin_user):
    client, session_store, settings, fake_service = async_client

    session_id = "session-rest-2"
    await session_store.store_refresh_session(
        session_id=session_id, user_id=admin_user, refresh_token="rf-2", ttl_seconds=3600
    )
    token = create_access_token(
        user_id=admin_user, email="admin@test.com", session_id=session_id, settings=settings
    )

    client.cookies.set("access_token", token)

    response = await client.post(
        "/api/v1/research",
        json={"query": "What is Python?", "dataset": "default"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["answer"] == "Grounded REST response"
    assert len(fake_service.calls) == 1
