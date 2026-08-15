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


@pytest.mark.asyncio
async def test_create_proposal_validation_does_not_reflect_secret_input(async_db: AsyncSession):
    settings = Settings(
        JWT_SECRET_KEY="test_jwt_secret_key_for_proposals_testing_min_32_bytes",
        NINE_ROUTER_API_KEY="sk-dummy-key",
    )
    app = create_app(settings)
    session_store = SessionStore(FakeRedis())
    app.state.session_store = session_store

    async def _override_get_db():
        yield async_db

    app.dependency_overrides[get_db] = _override_get_db
    user_id = uuid.uuid4()
    async_db.add(User(id=user_id, email="admin@example.com", password_hash="x", is_admin=True, is_active=True))
    await async_db.commit()
    session_id = str(uuid.uuid4())
    await session_store.store_refresh_session(session_id, str(user_id), "refresh", 3600)
    token = create_access_token(str(user_id), "admin@example.com", session_id, settings)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/v1/proposals",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "action_type": "lightrag_delete",
                "payload": {"doc_id": "", "client_secret": "do-not-reflect-this"},
                "reason": "test",
            },
        )

    assert response.status_code == 422
    body = response.json()
    assert "do-not-reflect-this" not in response.text
    assert "input" not in str(body).lower()


@pytest.mark.asyncio
async def test_list_and_get_proposal_detail_rest_api(async_db: AsyncSession):
    """Test GET /api/v1/proposals listing, filtering, and GET /api/v1/proposals/{id} detail with lazy expiry."""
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

    # Create admin user
    user_id = uuid.uuid4()
    admin_user = User(
        id=user_id,
        email="admin@example.com",
        password_hash=hash_password("admin_password_123"),
        is_admin=True,
        is_active=True,
    )
    async_db.add(admin_user)

    # Seed proposals: 1 pending, 1 expired pending, 1 rejected
    now = datetime.now(timezone.utc)
    p_pending = Proposal(
        id=uuid.uuid4(),
        action_type="lightrag_text_ingest",
        payload={"secret_key": "sk-secret-12345678901234567890", "text": "Hello world"},
        payload_hash="a" * 64,
        reason="Reason 1",
        status="pending",
        created_by_actor="test:user",
        created_at=now,
        expires_at=now + timedelta(hours=24),
        updated_at=now,
    )
    p_expired = Proposal(
        id=uuid.uuid4(),
        action_type="cognee_memory_ingest",
        payload={"data": "Old data"},
        payload_hash="b" * 64,
        reason="Reason 2",
        status="pending",
        created_by_actor="test:user",
        created_at=now - timedelta(hours=30),
        expires_at=now - timedelta(hours=6),
        updated_at=now - timedelta(hours=30),
    )
    p_rejected = Proposal(
        id=uuid.uuid4(),
        action_type="lightrag_delete",
        payload={"doc_id": "123"},
        payload_hash="c" * 64,
        reason="Reason 3",
        status="rejected",
        rejection_reason="Not needed",
        created_by_actor="test:user",
        created_at=now,
        expires_at=now + timedelta(hours=24),
        updated_at=now,
    )
    async_db.add_all([p_pending, p_expired, p_rejected])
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
        # 1. List all proposals
        list_res = await client.get("/api/v1/proposals", headers=auth_headers)
        assert list_res.status_code == 200
        list_data = list_res.json()
        assert list_data["total"] == 3
        assert len(list_data["proposals"]) == 3

        # Verify redacted preview in summary
        summary_pending = next(p for p in list_data["proposals"] if p["id"] == str(p_pending.id))
        assert summary_pending["payload_preview"]["secret_key"] == "[REDACTED]"

        # 2. Filter by status=rejected
        filtered_res = await client.get("/api/v1/proposals?status=rejected", headers=auth_headers)
        assert filtered_res.status_code == 200
        filtered_data = filtered_res.json()
        assert filtered_data["total"] == 1
        assert filtered_data["proposals"][0]["id"] == str(p_rejected.id)

        # 3. Get detail of pending proposal
        detail_res = await client.get(f"/api/v1/proposals/{p_pending.id}", headers=auth_headers)
        assert detail_res.status_code == 200
        detail_data = detail_res.json()
        assert detail_data["status"] == "pending"
        assert detail_data["payload_preview"]["secret_key"] == "[REDACTED]"
        assert detail_data["payload"]["secret_key"] == "[REDACTED]"
        assert "audit_logs" in detail_data

        # 4. Get detail of expired pending proposal -> triggers lazy expiration to 'expired'
        exp_detail_res = await client.get(f"/api/v1/proposals/{p_expired.id}", headers=auth_headers)
        assert exp_detail_res.status_code == 200
        exp_detail_data = exp_detail_res.json()
        assert exp_detail_data["status"] == "expired"

    # Verify DB state of p_expired updated to 'expired'
    exp_stmt = select(Proposal).where(Proposal.id == p_expired.id)
    updated_exp = (await async_db.execute(exp_stmt)).scalar_one()
    assert updated_exp.status == "expired"


@pytest.mark.asyncio
async def test_approve_and_reject_proposal_rest_api(async_db: AsyncSession):
    """Test POST /api/v1/proposals/{id}/approve and /reject endpoints with row locks, tamper detection, and validation."""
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

    # Create admin user
    user_id = uuid.uuid4()
    admin_user = User(
        id=user_id,
        email="admin@example.com",
        password_hash=hash_password("admin_password_123"),
        is_admin=True,
        is_active=True,
    )
    async_db.add(admin_user)

    now = datetime.now(timezone.utc)
    # Seed 1 valid pending proposal, 1 tampered proposal, 1 expired proposal
    valid_payload = {"text": "Valid payload content"}

    from orchestrator.proposals.canonical import canonicalize_payload
    _, valid_hash = canonicalize_payload(valid_payload)

    p_valid = Proposal(
        id=uuid.uuid4(),
        action_type="lightrag_text_ingest",
        payload=valid_payload,
        payload_hash=valid_hash,
        reason="Testing valid approval",
        status="pending",
        created_by_actor="test:user",
        created_at=now,
        expires_at=now + timedelta(hours=24),
        updated_at=now,
    )
    p_tampered = Proposal(
        id=uuid.uuid4(),
        action_type="lightrag_text_ingest",
        payload={"text": "Original payload"},
        payload_hash="0" * 64, # Bad hash
        reason="Testing tampered approval",
        status="pending",
        created_by_actor="test:user",
        created_at=now,
        expires_at=now + timedelta(hours=24),
        updated_at=now,
    )
    p_expired = Proposal(
        id=uuid.uuid4(),
        action_type="cognee_memory_ingest",
        payload={"data": "Expired data"},
        payload_hash="1" * 64,
        reason="Testing expired approval",
        status="pending",
        created_by_actor="test:user",
        created_at=now - timedelta(hours=25),
        expires_at=now - timedelta(hours=1),
        updated_at=now,
    )
    p_to_reject = Proposal(
        id=uuid.uuid4(),
        action_type="lightrag_delete",
        payload={"doc_id": "999"},
        payload_hash="2" * 64,
        reason="Testing rejection",
        status="pending",
        created_by_actor="test:user",
        created_at=now,
        expires_at=now + timedelta(hours=24),
        updated_at=now,
    )
    async_db.add_all([p_valid, p_tampered, p_expired, p_to_reject])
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
        # 1. Approve tampered proposal fails 400
        tamp_res = await client.post(f"/api/v1/proposals/{p_tampered.id}/approve", headers=auth_headers)
        assert tamp_res.status_code == 400
        assert "tampered" in tamp_res.json()["detail"]

        # 2. Approve expired proposal fails 400
        exp_res = await client.post(f"/api/v1/proposals/{p_expired.id}/approve", headers=auth_headers)
        assert exp_res.status_code == 400
        assert "expired" in exp_res.json()["detail"]

        # 3. Reject without reason fails 422
        rej_no_reason = await client.post(f"/api/v1/proposals/{p_to_reject.id}/reject", headers=auth_headers, json={})
        assert rej_no_reason.status_code == 422

        # 4. Reject with empty string reason fails 422
        rej_empty_reason = await client.post(f"/api/v1/proposals/{p_to_reject.id}/reject", headers=auth_headers, json={"reason": ""})
        assert rej_empty_reason.status_code == 422

        # 5. Successfully reject proposal
        rej_res = await client.post(f"/api/v1/proposals/{p_to_reject.id}/reject", headers=auth_headers, json={"reason": "Not appropriate for memory"})
        assert rej_res.status_code == 200
        assert rej_res.json()["status"] == "rejected"
        assert rej_res.json()["rejection_reason"] == "Not appropriate for memory"

        # 6. Re-rejecting a rejected proposal fails 400
        re_rej_res = await client.post(f"/api/v1/proposals/{p_to_reject.id}/reject", headers=auth_headers, json={"reason": "Already rejected"})
        assert re_rej_res.status_code == 400

        # 7. Successfully approve valid proposal
        app_res = await client.post(f"/api/v1/proposals/{p_valid.id}/approve", headers=auth_headers, json={"reason": "Approved by admin"})
        assert app_res.status_code == 200
        assert app_res.json()["status"] == "approved"
        assert app_res.json()["approved_by_user_id"] == str(user_id)

        # 8. Double-approving an approved proposal fails 400
        double_app_res = await client.post(f"/api/v1/proposals/{p_valid.id}/approve", headers=auth_headers)
        assert double_app_res.status_code == 400

