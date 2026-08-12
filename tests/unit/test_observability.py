"""Tests for orchestrator.observability.logging.

Covers ``log_event`` for every supported event category, including the
``tool`` and ``proposal`` events required by the phase plan, plus the
redaction contract and correlation-ID propagation.
"""
from __future__ import annotations

import io
import json
import logging
import unittest

from orchestrator.core.redaction import REDACTED
from orchestrator.observability import logging as obs_logging


def _capture_log(call) -> list[dict]:
    """Run ``call`` and return the JSON records emitted on the logger."""
    stream = io.StringIO()
    obs_logging.configure(level=logging.INFO, stream=stream)
    try:
        call()
    finally:
        # Restore default stdout sink for subsequent tests.
        obs_logging.configure(level=logging.INFO)
    records: list[dict] = []
    for line in stream.getvalue().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            records.append({"_raw": line})
    return records


class LogEventShapeTests(unittest.TestCase):
    def test_request_event(self) -> None:
        records = _capture_log(
            lambda: obs_logging.log_event(
                "request",
                status="received",
                request_id="req_abcdef0123456789",
                detail={"method": "GET", "path": "/healthz"},
            )
        )
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec["event"], "request")
        self.assertEqual(rec["status"], "received")
        self.assertEqual(rec["request_id"], "req_abcdef0123456789")
        self.assertEqual(rec["detail"]["method"], "GET")

    def test_tool_event(self) -> None:
        records = _capture_log(
            lambda: obs_logging.log_event(
                "tool",
                status="ok",
                research_run_id="run_abcdef0123456789",
                detail={"name": "lightrag_query", "args": {"q": "x"}},
                latency_ms=42,
            )
        )
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec["event"], "tool")
        self.assertEqual(rec["research_run_id"], "run_abcdef0123456789")
        self.assertEqual(rec["latency_ms"], 42)
        self.assertEqual(rec["detail"]["name"], "lightrag_query")

    def test_proposal_event(self) -> None:
        records = _capture_log(
            lambda: obs_logging.log_event(
                "proposal",
                status="pending",
                proposal_id="prop_abcdef0123456789",
                detail={"action": "lightrag_upsert", "payload_hash": "h123"},
            )
        )
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec["event"], "proposal")
        self.assertEqual(rec["status"], "pending")
        self.assertEqual(rec["proposal_id"], "prop_abcdef0123456789")
        self.assertEqual(rec["detail"]["action"], "lightrag_upsert")

    def test_model_event(self) -> None:
        records = _capture_log(
            lambda: obs_logging.log_event(
                "model",
                status="ok",
                request_id="req_abcdef0123456789",
                detail={"model": "gpt-4o", "tokens": 100},
            )
        )
        self.assertEqual(rec := records[0], rec)  # noqa: PLW0127 - binding trick
        self.assertEqual(rec["event"], "model")
        self.assertEqual(rec["detail"]["model"], "gpt-4o")

    def test_error_event(self) -> None:
        records = _capture_log(
            lambda: obs_logging.log_event(
                "error",
                status="fail",
                request_id="req_abcdef0123456789",
                detail={"error": "TimeoutError", "tool": "lightrag_query"},
            )
        )
        self.assertEqual(records[0]["event"], "error")
        self.assertEqual(records[0]["status"], "fail")

    def test_unknown_event_falls_back_to_error(self) -> None:
        records = _capture_log(
            lambda: obs_logging.log_event(
                "mystery",
                status="ok",
            )
        )
        self.assertEqual(records[0]["event"], "error")


class LogEventRedactionTests(unittest.TestCase):
    def test_detail_payload_is_redacted(self) -> None:
        records = _capture_log(
            lambda: obs_logging.log_event(
                "tool",
                status="ok",
                detail={"name": "x", "token": "leak-me", "headers": {"Authorization": "Bearer abc"}},
            )
        )
        detail = records[0]["detail"]
        self.assertEqual(detail["token"], "[REDACTED]")
        self.assertEqual(detail["headers"]["Authorization"], REDACTED)
        self.assertEqual(detail["name"], "x")


class LogEventCorrelationTests(unittest.TestCase):
    def test_all_three_correlation_ids_propagate(self) -> None:
        records = _capture_log(
            lambda: obs_logging.log_event(
                "tool",
                status="ok",
                request_id="req_abcdef0123456789",
                research_run_id="run_abcdef0123456789",
                proposal_id="prop_abcdef0123456789",
            )
        )
        rec = records[0]
        self.assertEqual(rec["request_id"], "req_abcdef0123456789")
        self.assertEqual(rec["research_run_id"], "run_abcdef0123456789")
        self.assertEqual(rec["proposal_id"], "prop_abcdef0123456789")


if __name__ == "__main__":
    unittest.main()
