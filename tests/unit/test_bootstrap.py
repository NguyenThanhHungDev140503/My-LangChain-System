"""Unit and integration tests for database models and admin bootstrap service."""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from orchestrator.config import Settings
from orchestrator.db.models import Base, User
from orchestrator.services.bootstrap import bootstrap_admin


@pytest.fixture
async def in_memory_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    yield sm

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.mark.asyncio
async def test_bootstrap_admin_creates_single_user_on_empty_db(in_memory_db, monkeypatch):
    settings = Settings(
        admin_email="admin@test.com",
        admin_password_hash="$argon2id$v=19$m=65536,t=3,p=4$dummyhash",
    )

    async with in_memory_db() as session:
        created = await bootstrap_admin(session, settings)
        assert created is True

    async with in_memory_db() as session:
        stmt = select(User)
        result = await session.execute(stmt)
        users = result.scalars().all()
        assert len(users) == 1
        admin = users[0]
        assert admin.email == "admin@test.com"
        assert admin.password_hash == "$argon2id$v=19$m=65536,t=3,p=4$dummyhash"
        assert admin.is_admin is True


@pytest.mark.asyncio
async def test_bootstrap_admin_skips_when_user_exists(in_memory_db):
    settings = Settings(
        admin_email="admin@test.com",
        admin_password_hash="$argon2id$v=19$m=65536,t=3,p=4$dummyhash",
    )

    async with in_memory_db() as session:
        first_run = await bootstrap_admin(session, settings)
        assert first_run is True

    async with in_memory_db() as session:
        second_run = await bootstrap_admin(session, settings)
        assert second_run is False

    async with in_memory_db() as session:
        stmt = select(User)
        result = await session.execute(stmt)
        users = result.scalars().all()
        assert len(users) == 1


def test_no_signup_endpoint_in_app():
    from orchestrator.main import create_app
    app = create_app()
    routes = [getattr(route, "path", None) for route in app.routes if hasattr(route, "path")]
    assert "/signup" not in routes
    assert "/register" not in routes
    assert "/api/v1/signup" not in routes
    assert "/api/v1/auth/signup" not in routes
