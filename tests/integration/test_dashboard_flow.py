"""End-to-end integration coverage for the admin dashboard lifecycle."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from orchestrator.config import Settings
from orchestrator.core.security import hash_password
from orchestrator.core.session_store import SessionStore
from orchestrator.db.models import AuditLog, Base, User
from orchestrator.db.session import get_db
from orchestrator.main import create_app
from orchestrator.research.contracts import ResearchCitation, ResearchResult
import orchestrator.main as main_module


class FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def set(self, name: str, value: str, ex: int | None = None) -> None:
        self.store[name] = value

    async def get(self, name: str) -> str | None:
        return self.store.get(name)

    async def delete(self, *names: str) -> None:
        for name in names:
            self.store.pop(name, None)


class FakeResearchService:
    async def execute(self, request: Any) -> ResearchResult:
        return ResearchResult(
            answer=f"Grounded answer for: {request.query}",
            status="complete",
            uncertainty=0.1,
            reasons=(),
            citations=(
                ResearchCitation(
                    source_system="lightrag",
                    source_id_or_uri="doc-1",
                    excerpt="Evidence excerpt",
                    rank=1,
                    score=0.9,
                ),
            ),
            correlation_id="research-flow-1",
            trace_id="trace-flow-1",
        )


@pytest.fixture
async def dashboard_client():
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

    app = create_app(Settings(secret_key="test-secret-key-for-dashboard-flow"))
    app.state.session_store = SessionStore(FakeRedis())
    app.state.research_service = FakeResearchService()

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://testserver"
    ) as client:
        yield client, session_factory

    await engine.dispose()


@pytest.mark.asyncio
async def test_dashboard_auth_research_proposals_and_audit_flow(dashboard_client):
    client, session_factory = dashboard_client

    assert (await client.get("/api/v1/auth/me")).status_code == 401

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@test.com", "password": "correct-password"},
    )
    assert login.status_code == 200
    assert "access_token" in login.cookies
    assert "refresh_token" in login.cookies

    research = await client.post(
        "/api/v1/research", json={"query": "Explain grounded retrieval"}
    )
    assert research.status_code == 200
    assert research.json()["answer"] == "Grounded answer for: Explain grounded retrieval"

    approve_create = await client.post(
        "/api/v1/proposals",
        json={
            "action_type": "lightrag_text_ingest",
            "payload": {"text": "Approved document"},
            "reason": "Retain verified document",
        },
    )
    reject_create = await client.post(
        "/api/v1/proposals",
        json={
            "action_type": "cognee_memory_ingest",
            "payload": {"data": "Rejected memory", "dataset": "main_dataset"},
            "reason": "Review candidate memory",
        },
    )
    assert approve_create.status_code == 201
    assert reject_create.status_code == 201
    approve_id = approve_create.json()["id"]
    reject_id = reject_create.json()["id"]

    pending = await client.get("/api/v1/proposals?status=pending")
    assert pending.status_code == 200
    assert pending.json()["total"] == 2

    approved = await client.post(f"/api/v1/proposals/{approve_id}/approve")
    rejected = await client.post(
        f"/api/v1/proposals/{reject_id}/reject",
        json={"reason": "Evidence is insufficient"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"

    audit = await client.get("/api/v1/audit?limit=100")
    assert audit.status_code == 200
    event_types = {event["event_type"] for event in audit.json()["events"]}
    assert {
        "login",
        "research_completed",
        "proposal_created",
        "proposal_approved",
        "proposal_rejected",
    } <= event_types

    async with session_factory() as session:
        audit_rows = (await session.execute(select(AuditLog))).scalars().all()
    assert len(audit_rows) >= 5

    logout = await client.post("/api/v1/auth/logout")
    assert logout.status_code == 204
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    assert (await client.get("/api/v1/proposals")).status_code == 401


@pytest.mark.asyncio
async def test_unknown_api_route_returns_not_found(dashboard_client):
    client, _ = dashboard_client

    response = await client.get("/api/v1/does-not-exist")

    assert response.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/api", "/health", "/internal"])
async def test_unknown_exact_service_prefix_returns_not_found(dashboard_client, path):
    client, _ = dashboard_client

    response = await client.get(path)

    assert response.status_code == 404
    assert response.text != "dashboard"


@pytest.mark.asyncio
async def test_dashboard_fallback_serves_safe_routes(dashboard_client):
    client, _ = dashboard_client
    index = await client.get("/")

    for path in ("/dashboard", "/unknown-route"):
        response = await client.get(path)

        assert response.status_code == 200
        assert response.text == index.text


@pytest.mark.asyncio
async def test_dashboard_fallback_cannot_serve_file_outside_static_root(tmp_path, monkeypatch):
    module_root = tmp_path / "orchestrator"
    static_dist = module_root / "static" / "dist"
    static_dist.mkdir(parents=True)
    (static_dist / "assets").mkdir()
    (static_dist / "index.html").write_text("dashboard")
    secret = tmp_path / "secret.txt"
    secret.write_text("not dashboard content")
    (static_dist / "linked-secret.txt").symlink_to(secret)
    monkeypatch.setattr(main_module, "__file__", str(module_root / "main.py"))

    app = create_app(Settings(secret_key="test-secret-key-for-dashboard-fallback"))
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://testserver"
    ) as client:
        response = await client.get("/linked-secret.txt")

    assert response.status_code == 200
    assert response.text == "dashboard"
