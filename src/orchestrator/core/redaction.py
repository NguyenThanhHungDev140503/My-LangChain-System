"""Redaction of secrets, credentials, and protected payloads.

All log emitters and trace exporters MUST run values through
:func:`redact` before serialization. The default redaction strategy masks
known sensitive keys in dictionaries and replaces credential-shaped strings
inline.

Design goals:

* Never raise on malformed input — fail closed by returning a placeholder.
* Be deterministic so log assertions can be written in tests.
* Avoid leaking substrings of the original value in the mask.
"""
from __future__ import annotations

from typing import Any, Mapping

REDACTED: str = "[REDACTED]"

_SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "api_key",
        "apikey",
        "token",
        "access_token",
        "refresh_token",
        "authorization",
        "cookie",
        "set-cookie",
        "session",
        "session_id",
        "credential",
        "credentials",
        "private",
        "private_key",
        # Compound credential names — must be masked even when the
        # provider's bare token (e.g. ``api_key``) is not the suffix.
        "nine_router_api_key",
        "langsmith_api_key",
        "openai_api_key",
    }
)

_SENSITIVE_KEY_PARTS: tuple[str, ...] = (
    "password",
    "secret",
    "api_key",
    "apikey",
    "token",
    "credential",
    "private_key",
)

# Substrings that always mean a credential, regardless of surrounding
# casing. Used to scrub values when the key was overlooked.
_SENSITIVE_SUBSTRINGS: tuple[str, ...] = (
    "nine_router_api_key",
    "langsmith_api_key",
    "openai_api_key",
)

_BEARER_PREFIX: str = "bearer "


def _scrub_string(value: str) -> str:
    """Mask credential-looking substrings inside an arbitrary string."""
    lowered = value.lower()
    if "sk-" in lowered and len(value) >= 20:
        return REDACTED
    if any(sub in lowered for sub in _SENSITIVE_SUBSTRINGS):
        return REDACTED
    if value.lower().startswith(_BEARER_PREFIX) and len(value) > len(_BEARER_PREFIX) + 8:
        return f"{_BEARER_PREFIX}{REDACTED}"
    if "=" in value and ";" in value:
        # Cookie header shape: ``name=value; name=value`` — mask each value.
        pieces: list[str] = []
        for piece in value.split(";"):
            key, sep, val = piece.partition("=")
            if not sep:
                pieces.append(piece)
                continue
            pieces.append(f"{key.strip()}={REDACTED}")
        return ";".join(pieces)
    return value


def redact(value: Any) -> Any:
    """Return ``value`` with sensitive information masked.

    * ``Mapping`` inputs are walked recursively; sensitive keys are replaced
      with :data:`REDACTED` while non-sensitive values are themselves
      redacted.
    * ``str`` inputs are scrubbed for credential shapes.
    * Sequences (list/tuple) are recursed element-wise.
    * Any other value is returned unchanged.
    """
    if isinstance(value, Mapping):
        result: dict[Any, Any] = {}
        for key, inner in value.items():
            if isinstance(key, str) and is_sensitive_key(key):
                result[key] = REDACTED
            else:
                result[key] = redact(inner)
        return result
    if isinstance(value, str):
        return _scrub_string(value)
    if isinstance(value, (list, tuple)):
        scrubbed = [redact(item) for item in value]
        return type(value)(scrubbed) if isinstance(value, tuple) else scrubbed
    return value


def is_sensitive_key(key: object) -> bool:
    """Return True if ``key`` is a known sensitive dictionary key."""
    if not isinstance(key, str):
        return False
    normalized = key.lower().replace("-", "_")
    return normalized in _SENSITIVE_KEYS or any(part in normalized for part in _SENSITIVE_KEY_PARTS)
