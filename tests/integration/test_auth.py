"""Integration tests for route security dependency and session enforcement (Phase 2 Plan 4)."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from orchestrator.config import Settings
from orchestrator.core.security import create_access_token
from orchestrator.core.session_store import SessionStore
from orchestrator.db.models import Base, User
from orchestrator.db.session import get_db
from orchestrator.main import create_app
from orchestrator.api.dependencies import get_db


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


class UnavailableRedis(FakeRedis):
    async def get(self, name: str) -> str | None:
        raise RuntimeError("redis unavailable")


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
def fake_redis():
    return FakeRedis()


@pytest.fixture
async def async_client(test_db, fake_redis):
    settings = Settings(secret_key="test-secret-key-for-jwt-verification")
    app = create_app(settings)

    async def override_get_db():
        async with test_db() as session:
            yield session

    session_store = SessionStore(fake_redis)

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides["get_session_store"] = lambda: session_store
    app.state.session_store = session_store

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        yield client, session_store, settings


@pytest.mark.asyncio
async def test_public_health_endpoints_remain_accessible(async_client):
    client, _, _ = async_client

    response_live = await client.get("/health/live")
    assert response_live.status_code == 200

    response_ready = await client.get("/health/ready")
    assert response_ready.status_code == 200


@pytest.mark.asyncio
async def test_protected_route_rejects_missing_auth(async_client):
    client, _, _ = async_client

    response = await client.get("/api/v1/protected/me")
    assert response.status_code == 401
    assert "Authentication credentials were not provided" in response.json()["detail"]


@pytest.mark.asyncio
async def test_protected_route_rejects_invalid_jwt_signature(async_client, admin_user):
    client, _, _ = async_client

    wrong_settings = Settings(secret_key="different-secret-key")
    token = create_access_token(
        user_id=admin_user,
        email="admin@test.com",
        session_id="session-123",
        settings=wrong_settings,
    )

    response = await client.get(
        "/api/v1/protected/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401
    assert "Invalid or expired authentication token" in response.json()["detail"]


@pytest.mark.asyncio
async def test_protected_route_rejects_expired_jwt(async_client, admin_user):
    client, _, settings = async_client

    token = create_access_token(
        user_id=admin_user,
        email="admin@test.com",
        session_id="session-123",
        settings=settings,
        expires_delta=timedelta(seconds=-10),
    )

    response = await client.get(
        "/api/v1/protected/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401
    assert "Invalid or expired authentication token" in response.json()["detail"]


@pytest.mark.asyncio
async def test_protected_route_rejects_revoked_session(async_client, admin_user):
    client, session_store, settings = async_client

    session_id = "revoked-session-456"
    # Session is not active in session_store / Redis

    token = create_access_token(
        user_id=admin_user,
        email="admin@test.com",
        session_id=session_id,
        settings=settings,
    )

    response = await client.get(
        "/api/v1/protected/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401
    assert "Session has been revoked or expired" in response.json()["detail"]


@pytest.mark.asyncio
async def test_protected_route_allows_valid_bearer_token(async_client, admin_user):
    client, session_store, settings = async_client

    session_id = "valid-session-789"
    await session_store.store_refresh_session(
        session_id=session_id,
        user_id=admin_user,
        refresh_token="valid-refresh-token",
        ttl_seconds=3600,
    )

    token = create_access_token(
        user_id=admin_user,
        email="admin@test.com",
        session_id=session_id,
        settings=settings,
    )

    response = await client.get(
        "/api/v1/protected/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["user_id"] == admin_user
    assert data["email"] == "admin@test.com"
    assert data["is_admin"] is True


@pytest.mark.asyncio
async def test_protected_route_allows_valid_access_cookie(async_client, admin_user):
    client, session_store, settings = async_client

    session_id = "valid-cookie-session-101"
    await session_store.store_refresh_session(
        session_id=session_id,
        user_id=admin_user,
        refresh_token="valid-refresh-token",
        ttl_seconds=3600,
    )

    token = create_access_token(
        user_id=admin_user,
        email="admin@test.com",
        session_id=session_id,
        settings=settings,
    )

    client.cookies.set("access_token", token)

    response = await client.get("/api/v1/protected/me")
    assert response.status_code == 200
    assert response.json()["user_id"] == admin_user


@pytest.mark.asyncio
async def test_protected_route_fails_closed_when_database_lookup_fails(async_client, admin_user):
    client, session_store, settings = async_client
    session_id = "db-failure-session"
    await session_store.store_refresh_session(session_id, admin_user, "valid-refresh-token", 3600)
    token = create_access_token(admin_user, "admin@test.com", session_id, settings)

    class FailingSession:
        async def execute(self, statement):
            raise RuntimeError("database unavailable")

    async def failing_db():
        yield FailingSession()

    app = client._transport.app
    app.dependency_overrides[get_db] = failing_db
    response = await client.get(
        "/api/v1/protected/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 503


@pytest.mark.asyncio
async def test_protected_route_fails_closed_when_session_store_unavailable(async_client, admin_user):
    client, _, settings = async_client
    session_store = SessionStore(UnavailableRedis())
    client._transport.app.state.session_store = session_store
    session_id = "redis-failure-session"
    token = create_access_token(admin_user, "admin@test.com", session_id, settings)

    response = await client.get(
        "/api/v1/protected/me", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Authentication service unavailable"


@pytest.mark.asyncio
async def test_protected_route_rejects_inactive_and_non_admin_users(async_client, test_db):
    client, session_store, settings = async_client
    inactive_id = uuid.uuid4()
    non_admin_id = uuid.uuid4()
    async with test_db() as session:
        session.add_all(
            [
                User(id=inactive_id, email="inactive@test.com", password_hash="x", is_active=False, is_admin=True),
                User(id=non_admin_id, email="user@test.com", password_hash="x", is_active=True, is_admin=False),
            ]
        )
        await session.commit()

    for user_id, email, expected_status in (
        (inactive_id, "inactive@test.com", 401),
        (non_admin_id, "user@test.com", 403),
    ):
        session_id = f"session-{user_id}"
        await session_store.store_refresh_session(session_id, str(user_id), "refresh", 3600)
        token = create_access_token(str(user_id), email, session_id, settings)
        response = await client.get(
            "/api/v1/protected/me", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == expected_status
