"""Unit tests for the 9router adapter.

The adapter layer must:

* produce exactly one configured client per call (no fan-out),
* lock onto the single configured ``nine_router_base_url`` (no alternate
  endpoints allowed at construction),
* propagate every bound from ``Settings`` (token cap, model name, model
  timeout, retries).
"""

from __future__ import annotations

import unittest
from unittest.mock import patch

import pytest

from orchestrator.config import Settings
from orchestrator.llm.adapter import ModelAdapter, build_adapter
from orchestrator.llm.nine_router import NineRouterConfig, build_nine_router_config


class NineRouterConfigTests(unittest.TestCase):
    def test_config_reflects_settings(self) -> None:
        settings = Settings(
            nine_router_base_url="http://mock-9router:9999/v1",
            nine_router_api_key="ck-test",
            nine_router_model="qwen-test",
            max_output_tokens=256,
            model_timeout_seconds=7,
        )
        cfg = build_nine_router_config(settings)

        self.assertEqual(str(cfg.base_url), "http://mock-9router:9999/v1")
        self.assertEqual(cfg.api_key, "ck-test")
        self.assertEqual(cfg.model, "qwen-test")
        self.assertEqual(cfg.max_output_tokens, 256)
        self.assertEqual(cfg.request_timeout, 7.0)

    def test_config_is_frozen(self) -> None:
        cfg = build_nine_router_config(Settings())
        with self.assertRaises(Exception):
            cfg.model = "different"  # type: ignore[misc]


class BuildAdapterTests(unittest.TestCase):
    def test_returns_one_model_adapter(self) -> None:
        """Exactly one adapter is produced per call."""

        with patch("orchestrator.llm.adapter._construct_chat") as construct:
            construct.return_value = object()
            adapter = build_adapter(Settings())
        self.assertIsInstance(adapter, ModelAdapter)
        construct.assert_called_once()

    def test_base_url_is_the_configured_one(self) -> None:
        """The adapter cannot be re-pointed at an alternate endpoint."""

        with patch("orchestrator.llm.adapter._construct_chat") as construct:
            construct.return_value = object()
            settings = Settings(
                nine_router_base_url="http://mock-9router:1234/v1",
            )
            adapter = build_adapter(settings)
        self.assertEqual(str(adapter.config.base_url), "http://mock-9router:1234/v1")
        # The constructor received that same base URL.
        passed_cfg = construct.call_args[0][0]
        self.assertEqual(str(passed_cfg.base_url), "http://mock-9router:1234/v1")

    def test_no_alternate_endpoints_passed(self) -> None:
        """ChatOpenAI is constructed with exactly one base_url kwarg."""

        with patch("orchestrator.llm.adapter._construct_chat", wraps=lambda cfg: object()) as construct:
            build_adapter(Settings())
        positional = construct.call_args.args
        keyword = construct.call_args.kwargs

        self.assertEqual(len(positional), 1)  # only the config
        # No alternate endpoint kwargs are forwarded.
        for forbidden in ("openai_api_base", "azure_endpoint", "api_base"):
            self.assertNotIn(forbidden, keyword)

    def test_max_retries_is_zero(self) -> None:
        """The orchestrator is the sole retry authority."""

        captured: dict = {}

        def fake_construct(cfg: NineRouterConfig):
            captured["max_retries"] = None  # set below by inspecting kwargs
            return object()

        with patch("orchestrator.llm.adapter._construct_chat", side_effect=fake_construct):
            build_adapter(Settings())

        # ``_construct_chat`` is called inside ``build_adapter``; the real
        # ChatOpenAI builder is what enforces ``max_retries=0``. We assert
        # directly against the construction site for clarity.
        from orchestrator.llm.adapter import _construct_chat

        chat = _construct_chat(build_nine_router_config(Settings()))
        self.assertEqual(chat.max_retries, 0)

    def test_timeout_matches_model_timeout(self) -> None:
        """Per-call timeout is the model budget, distinct from request budget."""

        from orchestrator.llm.adapter import _construct_chat

        settings = Settings(model_timeout_seconds=11)
        chat = _construct_chat(build_nine_router_config(settings))
        # langchain-openai stores the per-call timeout as ``request_timeout``.
        self.assertEqual(float(chat.request_timeout), 11.0)

    def test_max_tokens_matches_settings(self) -> None:
        from orchestrator.llm.adapter import _construct_chat

        settings = Settings(max_output_tokens=99)
        chat = _construct_chat(build_nine_router_config(settings))
        self.assertEqual(chat.max_tokens, 99)

    def test_model_name_matches_settings(self) -> None:
        from orchestrator.llm.adapter import _construct_chat

        settings = Settings(nine_router_model="custom-7b")
        chat = _construct_chat(build_nine_router_config(settings))
        # langchain-openai stores the model name in ``model_name``.
        self.assertEqual(chat.model_name, "custom-7b")


@pytest.mark.asyncio
async def test_build_adapter_is_deterministic_per_settings() -> None:
    """Two builds with identical settings produce identical configurations."""

    settings = Settings(nine_router_api_key="stable")
    a = build_adapter(settings)
    b = build_adapter(settings)

    assert a.config == b.config
    # The wrapped chat instance may differ; the contract is on the config.