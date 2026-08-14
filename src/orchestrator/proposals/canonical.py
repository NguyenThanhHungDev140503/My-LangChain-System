"""Canonical JSON payload formatting and SHA-256 hashing."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonicalize_payload(payload: dict[str, Any]) -> tuple[bytes, str]:
    """Convert payload to canonical JSON bytes (sorted keys, compact separators) and SHA-256 hex digest.

    Args:
        payload: Dictionary payload to canonicalize.

    Returns:
        Tuple of (canonical_json_bytes, sha256_hex_digest).
    """
    canonical_json_str = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    canonical_bytes = canonical_json_str.encode("utf-8")
    digest = hashlib.sha256(canonical_bytes).hexdigest()
    return canonical_bytes, digest


def verify_payload_hash(payload: dict[str, Any], expected_hash: str) -> bool:
    """Verify whether a payload matches an expected SHA-256 canonical hash digest.

    Args:
        payload: Dictionary payload to verify.
        expected_hash: Hex digest string to compare against.

    Returns:
        True if hashes match, False otherwise.
    """
    _, digest = canonicalize_payload(payload)
    return digest == expected_hash
