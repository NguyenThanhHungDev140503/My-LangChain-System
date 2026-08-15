"""Integration tests for MCP create_proposal tool."""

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
async def test_create_proposal_mcp_tool(async_db: AsyncSession):
    """Test proposal creation directly via ProposalService for MCP tool integration."""
    settings = Settings(
        ADMIN_EMAIL="admin@example.com",
        ADMIN_PASSWORD_HASH=hash_password("admin_password_123"),
        JWT_SECRET_KEY="test_jwt_secret_key_for_proposals_testing_min_32_bytes",
        NINE_ROUTER_API_KEY="sk-dummy-key",
    )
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

    from orchestrator.proposals.schemas import ProposalCreateRequest
    from orchestrator.proposals.service import ProposalService

    service = ProposalService()
    req = ProposalCreateRequest(
        action_type="cognee_memory_ingest",
        payload={"data": "Memory snippet", "dataset": "main_dataset"},
        reason="MCP agent memory storage proposal",
    )

    proposal = await service.create_proposal(
        db=async_db,
        req=req,
        user=admin_user,
        actor="mcp:admin@example.com",
        correlation_id="corr-mcp-123",
    )

    assert proposal.status == "pending"
    assert proposal.created_by_actor == "mcp:admin@example.com"
    assert len(proposal.payload_hash) == 64

    # Verify audit log row created
    audit_stmt = select(AuditLog).where(AuditLog.event_type == "proposal_created")
    audit_log = (await async_db.execute(audit_stmt)).scalar_one_or_none()
    assert audit_log is not None
    assert audit_log.detail["actor"] == "mcp:admin@example.com"
