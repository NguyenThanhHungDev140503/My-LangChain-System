"""Unit tests for proposals canonical payload hashing and schemas."""

import pytest
from pydantic import ValidationError

from orchestrator.proposals.canonical import canonicalize_payload, verify_payload_hash
from orchestrator.proposals.schemas import ProposalCreateRequest


def test_canonicalize_payload_determinism():
    """Verify that payload key ordering does not affect the SHA-256 digest."""
    payload1 = {"b": 2, "a": 1, "nested": {"z": 100, "y": 200}}
    payload2 = {"a": 1, "nested": {"y": 200, "z": 100}, "b": 2}

    bytes1, hash1 = canonicalize_payload(payload1)
    bytes2, hash2 = canonicalize_payload(payload2)

    assert hash1 == hash2
    assert bytes1 == bytes2
    assert len(hash1) == 64


def test_verify_payload_hash():
    """Verify expected hash matching and tamper detection."""
    payload = {"action": "ingest", "text": "hello world"}
    _, expected_hash = canonicalize_payload(payload)

    assert verify_payload_hash(payload, expected_hash) is True

    tampered_payload = {"action": "ingest", "text": "hello world!"}
    assert verify_payload_hash(tampered_payload, expected_hash) is False


def test_proposal_create_request_allowlist_validation():
    """Verify that allowlisted action types pass and non-allowlisted types fail."""
    valid_req = ProposalCreateRequest(
        action_type="lightrag_text_ingest",
        payload={"text": "test"},
        reason="Testing proposal creation",
    )
    assert valid_req.action_type == "lightrag_text_ingest"

    with pytest.raises(ValidationError) as exc_info:
        ProposalCreateRequest(
            action_type="unauthorized_mutation",
            payload={"test": 1},
            reason="Testing failure",
        )
    assert "not allowlisted" in str(exc_info.value)
