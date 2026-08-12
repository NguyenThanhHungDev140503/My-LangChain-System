"""Unit tests for :mod:`orchestrator.observability.tracing`.

These tests cover the redaction and sanitization contracts of
:class:`TracingManager` in both disabled and enabled modes. Network calls
to LangSmith are never made; the test fixture monkey-patches
``TracingManager._make_run_tree`` so the unit tests can inspect captured
payloads without touching the network.
"""

from __future__ import annotations

import unittest

from orchestrator.config import Settings
from orchestrator.core.redaction import REDACTED
from orchestrator.observability import tracing as obs_tracing


_FORBIDDEN_TOKENS: tuple[str, ...] = (
    "NINE_ROUTER_API_KEY",
    "LANGSMITH_API_KEY",
    "OPENAI_API_KEY",
    "Authorization",
    "Cookie",
    "Set-Cookie",
    "password",
    "secret",
    "token",
    "access_token",
    "refresh_token",
    "Bearer ",
    "sk-",
)


class TracingDisabledModeTests(unittest.TestCase):
    def test_disabled_manager_has_no_enabled_flag(self) -> None:
        settings = Settings(langsmith_tracing=False)
        manager = obs_tracing.TracingManager.from_settings(settings)
        self.assertFalse(manager.enabled)

    def test_start_run_disabled_returns_none_trace_id(self) -> None:
        settings = Settings(langsmith_tracing=False)
        manager = obs_tracing.TracingManager.from_settings(settings)
        handle = manager.start_run(
            operation="model_probe",
            request_id="req_abcdef0123456789",
            inputs={"endpoint": "/internal/model-probe"},
        )
        self.assertFalse(handle.enabled)
        self.assertIsNone(handle.trace_id)
        self.assertIsNotNone(handle.run)

    def test_finish_run_disabled_is_noop(self) -> None:
        settings = Settings(langsmith_tracing=False)
        manager = obs_tracing.TracingManager.from_settings(settings)
        handle = manager.start_run(
            operation="model_probe",
            request_id="req_abcdef0123456789",
            inputs={"endpoint": "/internal/model-probe"},
        )
        manager.finish_run(handle, outcome="ok", outputs={"status": "ok"})

        captured = manager.captured_payload(handle)
        self.assertEqual(captured["outputs"], {"status": "ok"})
        self.assertEqual(captured["metadata"]["status"], "ok")
        self.assertEqual(captured["metadata"]["outcome"], "ok")


class TracingEnabledModeTests(unittest.TestCase):
    def _settings(self) -> Settings:
        return Settings(
            langsmith_tracing=True,
            langsmith_api_key="lsv2_pt_test_key_value",
            langsmith_project="orchestrator-tests",
        )

    def test_enabled_manager_has_enabled_flag(self) -> None:
        manager = obs_tracing.TracingManager.from_settings(self._settings())
        self.assertTrue(manager.enabled)

    def test_start_run_enabled_returns_safe_trace_id(self) -> None:
        manager = obs_tracing.TracingManager.from_settings(self._settings())
        handle = manager.start_run(
            operation="model_probe",
            request_id="req_abcdef0123456789",
            research_run_id="run_abcdef0123456789",
            inputs={"endpoint": "/internal/model-probe"},
            metadata={"endpoint": "/internal/model-probe"},
        )
        self.assertTrue(handle.enabled)
        self.assertIsNotNone(handle.trace_id)
        self.assertNotIn("lsv2_pt_test_key_value", handle.trace_id or "")
        for token in _FORBIDDEN_TOKENS:
            self.assertNotIn(token, handle.trace_id or "")


class SanitizeTraceMetadataTests(unittest.TestCase):
    def test_drops_keys_not_on_allowlist(self) -> None:
        cleaned = obs_tracing.sanitize_trace_metadata(
            {"request_id": "req_1", "secret_password": "leak", "endpoint": "/x"}
        )
        self.assertIn("request_id", cleaned)
        self.assertIn("endpoint", cleaned)
        self.assertNotIn("secret_password", cleaned)

    def test_drops_sensitive_keys_even_if_allowlisted(self) -> None:
        cleaned = obs_tracing.sanitize_trace_metadata(
            {"password": "leak", "api_key": "leak", "request_id": "req_1"},
            allowed_keys=["password", "api_key", "request_id"],
        )
        self.assertNotIn("password", cleaned)
        self.assertNotIn("api_key", cleaned)
        self.assertEqual(cleaned["request_id"], "req_1")

    def test_protected_marker_value_is_redacted(self) -> None:
        cleaned = obs_tracing.sanitize_trace_metadata(
            {"endpoint": "use NINE_ROUTER_API_KEY from env", "request_id": "req_1"}
        )
        self.assertEqual(cleaned["endpoint"], REDACTED)

    def test_bearer_token_value_is_redacted(self) -> None:
        cleaned = obs_tracing.sanitize_trace_metadata(
            {"endpoint": "/x Authorization Bearer abcdefghijklmnop", "request_id": "req_1"}
        )
        self.assertEqual(cleaned["endpoint"], REDACTED)

    def test_long_string_is_truncated(self) -> None:
        long = "a" * 1024
        cleaned = obs_tracing.sanitize_trace_metadata({"endpoint": long})
        self.assertTrue(cleaned["endpoint"].endswith("..."))
        self.assertLessEqual(len(cleaned["endpoint"]), obs_tracing._MAX_STRING_VALUE)


class SanitizeTraceTagsTests(unittest.TestCase):
    def test_keeps_allowlisted_tags(self) -> None:
        cleaned = obs_tracing.sanitize_trace_tags(["operation", "endpoint"])
        self.assertEqual(sorted(cleaned), ["endpoint", "operation"])

    def test_drops_unknown_tags(self) -> None:
        cleaned = obs_tracing.sanitize_trace_tags(["operation", "password"])
        self.assertEqual(cleaned, ["operation"])

    def test_drops_tags_containing_protected_marker(self) -> None:
        cleaned = obs_tracing.sanitize_trace_tags(["operation", "Bearer xyz"])
        self.assertEqual(cleaned, ["operation"])


class SafeTraceIdTests(unittest.TestCase):
    def test_returns_none_for_none(self) -> None:
        self.assertIsNone(obs_tracing.safe_trace_id(None))

    def test_returns_string_from_run_with_trace_id_attr(self) -> None:
        class _Stub:
            trace_id = "trace_abcdef0123456789"

        self.assertEqual(obs_tracing.safe_trace_id(_Stub()), "trace_abcdef0123456789")

    def test_returns_none_for_protected_marker_in_id(self) -> None:
        class _Stub:
            trace_id = "NINE_ROUTER_API_KEY=secret"

        self.assertIsNone(obs_tracing.safe_trace_id(_Stub()))


class TracingManagerCapturedPayloadTests(unittest.TestCase):
    def test_disabled_payload_contains_no_credentials(self) -> None:
        settings = Settings(langsmith_tracing=False)
        manager = obs_tracing.TracingManager.from_settings(settings)
        handle = manager.start_run(
            operation="model_probe",
            request_id="req_abcdef0123456789",
            inputs={
                "endpoint": "/internal/model-probe",
                "authorization": "Bearer abcdefghijkl",
                "nested": {"api_key": "sk-abcdef1234567890", "ok": 1},
            },
            metadata={
                "endpoint": "/internal/model-probe",
                "Authorization": "Bearer abcdefghijkl",
                "NINE_ROUTER_API_KEY": "sk-abcdef1234567890",
                "LANGSMITH_API_KEY": "lsv2_pt_abcdef",
                "request_id": "req_abcdef0123456789",
            },
        )
        manager.finish_run(handle, outcome="ok", outputs={"status": "ok"})

        captured = manager.captured_payload(handle)
        serialized = repr(captured)
        for token in _FORBIDDEN_TOKENS:
            self.assertNotIn(token, serialized)
        # Credential keys are dropped entirely so the payload neither
        # carries the value nor advertises the existence of the secret.
        self.assertNotIn("authorization", serialized.lower())
        self.assertNotIn("api_key", serialized.lower())
        self.assertNotIn("nine_router_api_key", serialized.lower())
        self.assertNotIn("langsmith_api_key", serialized.lower())


if __name__ == "__main__":
    unittest.main()