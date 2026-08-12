"""Tests for orchestrator.core.ids."""
from __future__ import annotations

import unittest

from orchestrator.core.ids import (
    CORRELATION_ID_PREFIX,
    PROPOSAL_ID_PREFIX,
    REQUEST_ID_PREFIX,
    RESEARCH_RUN_ID_PREFIX,
    is_valid_id,
    new_correlation_id,
    new_proposal_id,
    new_request_id,
    new_research_run_id,
)


class IdPrefixTests(unittest.TestCase):
    def test_request_id_has_prefix(self) -> None:
        self.assertTrue(new_request_id().startswith(REQUEST_ID_PREFIX))

    def test_research_run_id_has_prefix(self) -> None:
        self.assertTrue(new_research_run_id().startswith(RESEARCH_RUN_ID_PREFIX))

    def test_proposal_id_has_prefix(self) -> None:
        self.assertTrue(new_proposal_id().startswith(PROPOSAL_ID_PREFIX))

    def test_correlation_id_has_prefix(self) -> None:
        self.assertTrue(new_correlation_id().startswith(CORRELATION_ID_PREFIX))


class IdUniquenessTests(unittest.TestCase):
    def test_request_ids_are_unique(self) -> None:
        ids = {new_request_id() for _ in range(200)}
        self.assertEqual(len(ids), 200)

    def test_proposal_ids_are_unique(self) -> None:
        ids = {new_proposal_id() for _ in range(200)}
        self.assertEqual(len(ids), 200)


class IdShapeTests(unittest.TestCase):
    def test_generated_ids_pass_validator(self) -> None:
        self.assertTrue(is_valid_id(new_request_id(), prefix=REQUEST_ID_PREFIX))
        self.assertTrue(is_valid_id(new_research_run_id(), prefix=RESEARCH_RUN_ID_PREFIX))
        self.assertTrue(is_valid_id(new_proposal_id(), prefix=PROPOSAL_ID_PREFIX))
        self.assertTrue(is_valid_id(new_correlation_id(), prefix=CORRELATION_ID_PREFIX))

    def test_rejects_non_string(self) -> None:
        self.assertFalse(is_valid_id(None))
        self.assertFalse(is_valid_id(12345))
        self.assertFalse(is_valid_id([]))

    def test_rejects_wrong_prefix(self) -> None:
        self.assertFalse(is_valid_id("run_abcdef0123", prefix=REQUEST_ID_PREFIX))

    def test_rejects_short_body(self) -> None:
        self.assertFalse(is_valid_id("req_short", prefix=REQUEST_ID_PREFIX))

    def test_accepts_case_insensitive_body(self) -> None:
        # The validator is case-insensitive: callers may pass either case.
        self.assertTrue(is_valid_id("req_ABCDEF12345678", prefix=REQUEST_ID_PREFIX))

    def test_rejects_non_hex_char(self) -> None:
        self.assertFalse(is_valid_id("req_zzzzzzzzz", prefix=REQUEST_ID_PREFIX))


if __name__ == "__main__":
    unittest.main()
