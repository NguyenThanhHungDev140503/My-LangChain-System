"""Tests for orchestrator.core.ids and correlation contextvars."""

from __future__ import annotations

import unittest

from orchestrator.core.ids import (
    PROPOSAL_ID_PREFIX,
    REQUEST_ID_PREFIX,
    RESEARCH_RUN_ID_PREFIX,
    clear_request_context,
    current_request_id,
    current_research_run_id,
    new_proposal_id,
    new_request_id,
    new_research_run_id,
    set_request_context,
)


class IdPrefixTests(unittest.TestCase):
    def test_request_id_has_prefix(self) -> None:
        self.assertTrue(new_request_id().startswith(REQUEST_ID_PREFIX))

    def test_research_run_id_has_prefix(self) -> None:
        self.assertTrue(new_research_run_id().startswith(RESEARCH_RUN_ID_PREFIX))

    def test_proposal_id_has_prefix(self) -> None:
        self.assertTrue(new_proposal_id().startswith(PROPOSAL_ID_PREFIX))


class IdUniquenessTests(unittest.TestCase):
    def test_request_ids_are_unique(self) -> None:
        ids = {new_request_id() for _ in range(200)}
        self.assertEqual(len(ids), 200)


class ContextvarTests(unittest.TestCase):
    def test_set_and_clear_context(self) -> None:
        token = set_request_context("req_test")
        try:
            self.assertEqual(current_request_id(), "req_test")
            self.assertIsNone(current_research_run_id())
        finally:
            clear_request_context(token)
        self.assertIsNone(current_request_id())

    def test_clear_handles_single_token(self) -> None:
        from orchestrator.core.ids import _request_id_var

        single_token = _request_id_var.set("req_single")
        try:
            self.assertEqual(current_request_id(), "req_single")
        finally:
            clear_request_context(single_token)
        self.assertIsNone(current_request_id())


if __name__ == "__main__":
    unittest.main()