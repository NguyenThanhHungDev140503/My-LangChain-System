"""Tests for orchestrator.core.redaction."""
from __future__ import annotations

import unittest

from orchestrator.core.redaction import REDACTED, is_sensitive_key, redact


class SensitiveKeyTests(unittest.TestCase):
    def test_recognises_password(self) -> None:
        self.assertTrue(is_sensitive_key("password"))

    def test_recognises_api_key_case_insensitive(self) -> None:
        self.assertTrue(is_sensitive_key("API_KEY"))
        self.assertTrue(is_sensitive_key("api_key"))

    def test_recognises_compound_secret_keys(self) -> None:
        for key in ("secret_key", "client_secret", "signing_private_key", "database_password"):
            self.assertTrue(is_sensitive_key(key), key)

    def test_non_sensitive_key(self) -> None:
        self.assertFalse(is_sensitive_key("username"))
        self.assertFalse(is_sensitive_key(None))
        self.assertFalse(is_sensitive_key(42))


class RedactMappingTests(unittest.TestCase):
    def test_redacts_password_key(self) -> None:
        out = redact({"username": "alice", "password": "hunter2"})
        self.assertEqual(out["username"], "alice")
        self.assertEqual(out["password"], REDACTED)

    def test_redacts_nested_mapping(self) -> None:
        out = redact({"headers": {"Authorization": "Bearer xyz", "X-Trace": "abc"}})
        self.assertEqual(out["headers"]["Authorization"], REDACTED)
        self.assertEqual(out["headers"]["X-Trace"], "abc")

    def test_redacts_compound_secret_values(self) -> None:
        out = redact({"client_secret": "plain-secret", "database_password": "db-pass"})
        self.assertEqual(out["client_secret"], REDACTED)
        self.assertEqual(out["database_password"], REDACTED)

    def test_redacts_list_of_mappings(self) -> None:
        out = redact([{"token": "abc"}, {"safe": "value"}])
        self.assertEqual(out[0]["token"], REDACTED)
        self.assertEqual(out[1]["safe"], "value")

    def test_preserves_non_sensitive_keys(self) -> None:
        out = redact({"research_run_id": "run_abcdef0123", "latency_ms": 12})
        self.assertEqual(out["research_run_id"], "run_abcdef0123")
        self.assertEqual(out["latency_ms"], 12)


class RedactStringTests(unittest.TestCase):
    def test_redacts_openai_style_key(self) -> None:
        out = redact("leaked sk-abcdefghijklmnopqrstuv")
        self.assertEqual(out, REDACTED)

    def test_redacts_bearer_token(self) -> None:
        out = redact("Bearer eyJabc.def.ghi")
        self.assertTrue(out.lower().startswith("bearer "))
        self.assertTrue(out.endswith(REDACTED))

    def test_redacts_cookie_header(self) -> None:
        out = redact("session=abc123; tracking=public")
        self.assertIn("session=[REDACTED]", out)
        self.assertIn("tracking=[REDACTED]", out)

    def test_passes_plain_string(self) -> None:
        out = redact("research completed")
        self.assertEqual(out, "research completed")


class RedactNonStringTests(unittest.TestCase):
    def test_passes_numbers(self) -> None:
        self.assertEqual(redact(42), 42)
        self.assertEqual(redact(3.14), 3.14)

    def test_passes_none(self) -> None:
        self.assertIsNone(redact(None))

    def test_handles_tuple(self) -> None:
        out = redact(("a", {"secret": "b"}))
        self.assertIsInstance(out, tuple)
        self.assertEqual(out[0], "a")
        self.assertEqual(out[1]["secret"], REDACTED)


if __name__ == "__main__":
    unittest.main()
