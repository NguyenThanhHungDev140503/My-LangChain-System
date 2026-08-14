"""Canonical payload serialization and hashing utilities."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonicalize_payload(payload: dict[str, Any]) -> tuple[bytes, str]:
    """Convert payload dictionary to canonical JSON bytes and SHA-256 hex digest.

    Sorting keys recursively ensures deterministic hashing regardless of key order.
    """
    canonical_json_str = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    payload_bytes = canonical_json_str.encode("utf-8")
    payload_hash = hashlib.sha256(payload_bytes).hexdigest()
    return payload_bytes, payload_hash


def verify_payload_hash(payload: dict[str, Any], expected_hash: str) -> bool:
    """Verify that a payload matches its expected SHA-256 canonical hash."""
    _, actual_hash = canonicalize_payload(payload)
    return actual_hash.lower() == expected_hash.lower()
