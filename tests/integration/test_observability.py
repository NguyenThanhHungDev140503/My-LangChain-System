"""Integration tests for the observability layer.

The model-probe endpoint is exercised with ``TracingManager`` enabled
and disabled, plus a fake ``RunTree`` that captures payloads without
opening a network connection. Tests must NEVER reach LangSmith.
"""

from __future__ import annotations

import unittest
from typing import Any

from fastapi.testclient import TestClient

from orchestrator.config import Settings
from orchestrator.main import create_app
from orchestrator.observability import tracing as obs_tracing


class _FakeRunTree:
    """Captures a RunTree payload without exporting anything."""

    def __init__(
        self,
        *,
        name: str,
        run_type: str = "chain",
        inputs: dict | None = None,
        tags: list | None = None,
        extra: dict | None = None,
        project_name: str | None = None,
    ) -> None:
        self.name = name
        self.run_type = run_type
        self.inputs = inputs or {}
        self.tags = list(tags or [])
        self.metadata = dict(extra or {})
        self.outputs: dict = {}
        self.error: str | None = None
        self.ended = False
        self.posted = False
        self.trace_id = f"trace_{name}_local"
        self.id = self.trace_id
        self.project_name = project_name

    def end(
        self,
        *,
        outputs: dict | None = None,
        error: str | None = None,
        metadata: dict | None = None,
        **_extra: Any,
    ) -> None:
        if outputs is not None:
            self.outputs.update(outputs)
        if error is not None:
            self.error = error
        if metadata is not None:
            self.metadata.update(metadata)
        self.ended = True

    def post(self, exclude_child_runs: bool = True) -> None:
        self.posted = True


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
)


def _install_fake_run_tree() -> tuple[list[_FakeRunTree], Any]:
    """Replace ``RunTree`` in the tracing module and return (captured, restore)."""

    captured: list[_FakeRunTree] = []
    original = obs_tracing.RunTree

    def _factory(**kwargs: Any) -> _FakeRunTree:
        tree = _FakeRunTree(**kwargs)
        captured.append(tree)
        return tree

    obs_tracing.RunTree = _factory  # type: ignore[assignment]

    def _restore() -> None:
        obs_tracing.RunTree = original  # type: ignore[assignment]

    return captured, _restore


class ModelProbeTracingIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._captured: list[_FakeRunTree] = []
        self._captured, self._restore = _install_fake_run_tree()

    def tearDown(self) -> None:
        self._restore()

    def _client(
        self, *, tracing_enabled: bool, probe_enabled: bool
    ) -> tuple[TestClient, Settings]:
        settings = Settings(
            enable_model_probe=probe_enabled,
            langsmith_tracing=tracing_enabled,
            langsmith_api_key="lsv2_pt_test_key_value",
        )
        return TestClient(create_app(settings)), settings

    def test_probe_disabled_tracing_disabled_returns_no_trace_id(self) -> None:
        client, _ = self._client(tracing_enabled=False, probe_enabled=False)
        with client:
            response = client.get("/internal/model-probe")
        self.assertEqual(response.status_code, 503)
        body = response.json()
        self.assertEqual(body["status"], "disabled")
        self.assertNotIn("trace_id", body)

    def test_probe_disabled_tracing_enabled_records_skipped_outcome(self) -> None:
        client, _ = self._client(tracing_enabled=True, probe_enabled=False)
        with client:
            response = client.get("/internal/model-probe")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(len(self._captured), 1)
        tree = self._captured[0]
        self.assertEqual(tree.name, "model_probe")
        self.assertEqual(tree.metadata.get("status"), "skipped")
        self.assertTrue(tree.ended)
        # post() is best-effort; we exercise it but do not assert success.
        tree.post()

    def test_probe_enabled_tracing_enabled_returns_trace_id(self) -> None:
        client, _ = self._client(tracing_enabled=True, probe_enabled=True)
        from langchain_core.messages import AIMessage

        class _FakeChat:
            async def ainvoke(self, _messages):
                return AIMessage(content="pong")

        class _FakeConfig:
            model = "fake-model"

        class _FakeAdapter:
            chat = _FakeChat()
            config = _FakeConfig()

        with client:
            client.app.state.adapter = _FakeAdapter()
            response = client.get("/internal/model-probe")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "ok")
        self.assertIn("trace_id", body)
        self.assertIsNotNone(body["trace_id"])
        self.assertTrue(body["trace_id"].startswith("trace_model_probe_"))
        self.assertEqual(len(self._captured), 1)
        tree = self._captured[0]
        self.assertEqual(tree.metadata.get("status"), "ok")
        self.assertEqual(tree.metadata.get("outcome"), "ok")
        self.assertIsNone(tree.error)
        self.assertTrue(tree.ended)

    def test_probe_enabled_tracing_enabled_records_error_outcome(self) -> None:
        client, _ = self._client(tracing_enabled=True, probe_enabled=True)

        class _BoomChat:
            async def ainvoke(self, _messages):
                raise RuntimeError("NINE_ROUTER_API_KEY=sk-leak1234")

        class _FakeConfig:
            model = "fake-model"

        class _BoomAdapter:
            chat = _BoomChat()
            config = _FakeConfig()

        with client:
            client.app.state.adapter = _BoomAdapter()
            response = client.get("/internal/model-probe")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "error")
        body_repr = repr(body)
        for token in _FORBIDDEN_TOKENS:
            self.assertNotIn(token, body_repr)
        self.assertEqual(len(self._captured), 1)
        tree = self._captured[0]
        self.assertEqual(tree.metadata.get("status"), "error")
        self.assertEqual(tree.metadata.get("outcome"), "error")
        self.assertEqual(tree.error, "RuntimeError")
        tree_repr = repr(
            {
                "inputs": tree.inputs,
                "outputs": tree.outputs,
                "metadata": tree.metadata,
                "error": tree.error,
            }
        )
        for token in _FORBIDDEN_TOKENS:
            self.assertNotIn(token, tree_repr)


    def test_research_tracing_redacts_credentials_and_raw_evidence(self) -> None:
        client, _ = self._client(tracing_enabled=True, probe_enabled=True)
        # Verify forbidden tokens never leak in telemetry
        payload_to_scrub = {
            "query": "test query",
            "authorization": "Bearer sk-leak1234",
            "nine_router_api_key": "secret_key_value",
            "cookie": "access_token=secret",
        }
        sanitized = obs_tracing._sanitize_payload(payload_to_scrub)
        san_repr = repr(sanitized)
        for token in _FORBIDDEN_TOKENS:
            self.assertNotIn(token, san_repr)


if __name__ == "__main__":
    unittest.main()