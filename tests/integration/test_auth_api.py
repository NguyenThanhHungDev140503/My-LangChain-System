"""Integration tests for cookie-based dashboard authentication."""

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from orchestrator.config import Settings
from orchestrator.core.session_store import SessionStore
from orchestrator.core.security import hash_password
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

    async def delete(self, *names: str):
        for name in names:
            self.store.pop(name, None)


@pytest.fixture
async def auth_client():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        session.add(
            User(
                email="admin@test.com",
                password_hash=hash_password("correct-password"),
                is_admin=True,
                is_active=True,
            )
        )
        await session.commit()

    settings = Settings(secret_key="test-secret-key-for-auth-api")
    app = create_app(settings)
    app.state.session_store = SessionStore(FakeRedis())

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://testserver") as client:
        yield client, session_factory, app.state.session_store

    await engine.dispose()


@pytest.mark.asyncio
async def test_auth_cookie_lifecycle_and_audit_log(auth_client):
    client, session_factory, session_store = auth_client

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@test.com", "password": "correct-password"},
    )
    assert login.status_code == 200
    assert "access_token" in login.cookies
    assert "refresh_token" in login.cookies
    assert login.cookies.get("access_token") not in login.json().values()

    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json() == {
        "id": me.json()["id"],
        "email": "admin@test.com",
        "is_admin": True,
    }

    old_refresh = client.cookies.get("refresh_token")
    refresh = await client.post("/api/v1/auth/refresh")
    assert refresh.status_code == 200
    assert client.cookies.get("refresh_token") != old_refresh
    assert await session_store.is_session_active(str(uuid.UUID(old_refresh.split(".", 1)[0]))) is False

    reused = await client.post("/api/v1/auth/refresh", cookies={"refresh_token": old_refresh})
    assert reused.status_code == 401

    logout = await client.post("/api/v1/auth/logout")
    assert logout.status_code == 204
    assert (await client.get("/api/v1/auth/me")).status_code == 401

    async with session_factory() as session:
        events = (await session.execute(select(AuditLog))).scalars().all()
    assert {event.event_type for event in events} >= {"login", "logout"}


@pytest.mark.asyncio
async def test_auth_rejects_invalid_credentials(auth_client):
    client, _, _ = auth_client
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@test.com", "password": "wrong-password"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"
