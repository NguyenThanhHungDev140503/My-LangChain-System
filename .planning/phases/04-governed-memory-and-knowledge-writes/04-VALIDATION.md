---
phase: 04
slug: governed-memory-and-knowledge-writes
status: draft
nyquist_compliant: true
wave_0_complete: false
created: 2026-08-14
---

# Phase 04 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 8.x |
| **Config file** | `pyproject.toml` |
| **Quick run command** | `pytest tests/unit/test_proposals.py` |
| **Full suite command** | `pytest tests/unit/test_proposals.py tests/integration/test_proposals_api.py tests/integration/test_proposals_mcp.py` |
| **Estimated runtime** | ~5 seconds |

---

## Sampling Rate

- **After every task commit:** Run `pytest tests/unit/test_proposals.py`
- **After every plan wave:** Run `pytest tests/`
- **Before `/gsd:verify-work`:** Full suite must be green
- **Max feedback latency:** 10 seconds

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 04-01-01 | 01 | 1 | APR-02 | T-04-01 | Proposal schema & canonical payload hashing | unit | `pytest tests/unit/test_proposals.py` | ❌ W0 | ⬜ pending |
| 04-01-02 | 01 | 1 | APR-01, APR-02 | T-04-02 | Create proposal via REST & MCP | integration | `pytest tests/integration/test_proposals_api.py` | ❌ W0 | ⬜ pending |
| 04-02-01 | 02 | 2 | APR-03, APR-04 | T-04-03 | Admin inspect, approve, and reject transitions | integration | `pytest tests/integration/test_proposals_api.py` | ❌ W0 | ⬜ pending |
| 04-02-02 | 02 | 2 | APR-04, APR-05 | T-04-04 | SELECT FOR UPDATE prevents double-execution races | integration | `pytest tests/integration/test_proposals_api.py` | ❌ W0 | ⬜ pending |
| 04-03-01 | 03 | 3 | APR-05, APR-06 | T-04-05 | Synchronous execution to LightRAG/Cognee write adapters | integration | `pytest tests/integration/test_proposals_api.py` | ❌ W0 | ⬜ pending |

---

## Wave 0 Requirements

- [ ] `tests/unit/test_proposals.py` — unit tests for canonical payload hashing & state transitions
- [ ] `tests/integration/test_proposals_api.py` — integration tests for REST API endpoints & concurrency
- [ ] `tests/integration/test_proposals_mcp.py` — integration tests for MCP `create_proposal` tool

---

## Manual-Only Verifications

*All phase behaviors have automated verification.*

---

## Validation Sign-Off

- [x] All tasks have `<automated>` verify or Wave 0 dependencies
- [x] Sampling continuity: no 3 consecutive tasks without automated verify
- [x] Wave 0 covers all MISSING references
- [x] No watch-mode flags
- [x] Feedback latency < 10s
- [x] `nyquist_compliant: true` set in frontmatter

**Approval:** approved 2026-08-14
