"""Unit tests for proposals canonical hashing, schemas, and validation."""

from datetime import datetime, timezone
import uuid

import pytest
from pydantic import ValidationError

from orchestrator.proposals.canonical import canonicalize_payload, verify_payload_hash
from orchestrator.proposals.schemas import (
    ALLOWLISTED_ACTION_TYPES,
    ProposalCreateRequest,
    ProposalResponse,
)


def test_canonicalize_payload_key_sorting_and_compactness():
    """Verify canonicalize_payload sorts keys and produces deterministic sha256."""
    payload1 = {"b": 2, "a": 1, "nested": {"z": 100, "y": 200}}
    payload2 = {"a": 1, "nested": {"y": 200, "z": 100}, "b": 2}

    bytes1, hash1 = canonicalize_payload(payload1)
    bytes2, hash2 = canonicalize_payload(payload2)

    assert bytes1 == bytes2
    assert hash1 == hash2
    assert bytes1 == b'{"a":1,"b":2,"nested":{"y":200,"z":100}}'
    assert len(hash1) == 64


def test_verify_payload_hash():
    """Verify hash verification utility."""
    payload = {"data": "test content", "dataset": "main"}
    _, expected_hash = canonicalize_payload(payload)

    assert verify_payload_hash(payload, expected_hash) is True
    assert verify_payload_hash({"data": "modified"}, expected_hash) is False


def test_proposal_create_request_allowlist_validation():
    """Verify action_type allowlist validation."""
    for action in ALLOWLISTED_ACTION_TYPES:
        req = ProposalCreateRequest(
            action_type=action,
            payload={"key": "val"},
            reason="valid reason",
        )
        assert req.action_type == action

    with pytest.raises(ValidationError) as excinfo:
        ProposalCreateRequest(
            action_type="disallowed_action",
            payload={"key": "val"},
            reason="some reason",
        )
    assert "not allowlisted" in str(excinfo.value)


def test_proposal_response_serialization():
    """Verify ProposalResponse serialization."""
    now = datetime.now(timezone.utc)
    proposal_data = {
        "id": uuid.uuid4(),
        "action_type": "lightrag_text_ingest",
        "payload": {"text": "hello"},
        "payload_hash": "a" * 64,
        "reason": "testing",
        "evidence": {},
        "status": "pending",
        "created_by_actor": "admin@example.com",
        "created_at": now,
        "expires_at": now,
        "updated_at": now,
    }
    resp = ProposalResponse(**proposal_data)
    assert resp.action_type == "lightrag_text_ingest"
    assert resp.status == "pending"
