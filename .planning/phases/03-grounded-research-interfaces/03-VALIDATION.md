---
phase: 03
slug: grounded-research-interfaces
status: draft
nyquist_compliant: true
wave_0_complete: false
created: 2026-08-13
---

# Phase 03 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 8.3.4 + pytest-asyncio 0.25.0 |
| **Config file** | `pyproject.toml` |
| **Quick run command** | `pytest tests/unit -q` |
| **Full suite command** | `pytest tests/unit tests/integration -q` |
| **Estimated runtime** | ~30 seconds |

---

## Sampling Rate

- **After every task commit:** Run `pytest tests/unit -q`
- **After every plan wave:** Run `pytest tests/unit tests/integration -q`
- **Before `/gsd:verify-work`:** Full suite must be green
- **Max feedback latency:** 30 seconds

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 03-01-01 | 01 | 1 | RES-03, RES-04 | T-03-01 | Strict evidence/citation schema admits only safe normalized fields and clips excerpts. | unit | `pytest tests/unit/test_retrieval*.py -q` | ❌ W0 | ⬜ pending |
| 03-01-02 | 01 | 1 | RES-03, RES-05 | T-03-02 | Fixed read-only adapters reject write/arbitrary endpoint behavior and map malformed upstream responses to safe reasons. | unit | `pytest tests/unit/test_retrieval*.py -q` | ❌ W0 | ⬜ pending |
| 03-02-01 | 02 | 2 | RES-01, RES-04, RES-05 | T-03-03 | Service enforces limits/deadline/retry and derives citations/status from adapter evidence, never model output. | unit | `pytest tests/unit/test_research_service.py -q` | ❌ W0 | ⬜ pending |
| 03-02-02 | 02 | 2 | RES-01, RES-03, RES-04, RES-05 | T-03-04 | Malicious evidence cannot override fixed prompt policy, expand tools, expose secrets, or alter citations. | unit | `pytest tests/unit/test_research_service.py -q` | ❌ W0 | ⬜ pending |
| 03-03-01 | 03 | 3 | RES-01, RES-02, RES-05 | T-03-05 | REST/MCP share request/result models; REST auth and bounded structured outcomes are asserted. | integration | `pytest tests/integration/test_research_rest.py -q` | ❌ W0 | ⬜ pending |
| 03-03-02 | 03 | 3 | RES-02 | T-03-06 | MCP Bearer auth rejects before discovery and valid token exposes exactly `research`; REST/MCP parity holds. | integration | `pytest tests/integration/test_research_mcp.py -q` | ❌ W0 | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `tests/unit/test_retrieval_lightrag.py` and `tests/unit/test_retrieval_cognee.py` — adapter wire-schema, normalization, read-only boundary fixtures.
- [ ] `tests/unit/test_research_service.py` — citation-authority, no-evidence, retry/deadline, limiter, and injection fixtures.
- [ ] `tests/integration/test_research_rest.py` — FastAPI auth/contract/correlation tests.
- [ ] `tests/integration/test_research_mcp.py` — Streamable HTTP pre-discovery auth, one-tool, and parity tests.
- [ ] `tests/conftest.py` extensions — deterministic fake adapters/model/clock fixtures.

---

## Manual-Only Verifications

All phase behaviors have automated verification. Operator should still confirm real LightRAG/Cognee wire schemas and configured endpoint credentials in a private development deployment before production use.

---

## Validation Sign-Off

- [x] All tasks have `<automated>` verify or Wave 0 dependencies
- [x] Sampling continuity: no 3 consecutive tasks without automated verify
- [x] Wave 0 covers all MISSING references
- [x] No watch-mode flags
- [x] Feedback latency < 30s
- [x] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
