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
| 03-01-01 | 01 | 0 | RES-03, RES-04, RES-05 | T-03-01 | Failing adapter/config test stubs define normalized-field, clipping, retry, fixed-operation, and configuration-rejection behavior. | unit | `pytest tests/unit/test_config.py tests/unit/test_retrieval_lightrag.py tests/unit/test_retrieval_cognee.py -q` | ❌ W0 | ⬜ pending |
| 03-01-02 | 01 | 0 | RES-02, RES-03, RES-05 | T-03-02 | Dependency pins and Settings reject unsafe targets, blank credentials, invalid limits, non-allowlisted Cognee method/path, and malformed MCP origins. | unit + dependency | `pip-compile --generate-hashes --output-file=requirements.lock pyproject.toml && pytest tests/unit/test_config.py -q` | ❌ W0 | ⬜ pending |
| 03-01-03 | 01 | 0 | RES-01, RES-03, RES-04 | T-03-03 | Strict shared contracts and narrow protocol exclude unknown fields, generic transport controls, and raw metadata. | unit | `pytest tests/unit/test_retrieval_lightrag.py tests/unit/test_retrieval_cognee.py -q` | ❌ W0 | ⬜ pending |
| 03-01-04 | 01 | 0 | RES-03, RES-04, RES-05 | T-03-04 | Fixed adapters emit only LightRAG `POST /context` and Cognee `POST /api/v1/search`; writes/arbitrary path-method pairs cannot validate or dispatch. | unit | `pytest tests/unit/test_config.py tests/unit/test_retrieval_lightrag.py tests/unit/test_retrieval_cognee.py -q` | ❌ W0 | ⬜ pending |
| 03-02-01 | 02 | 1 | RES-01, RES-04, RES-05 | T-03-05 | Failing service fixtures define citation authority, no-evidence, retry/deadline, limiter, and injection boundaries. | unit | `pytest tests/unit/test_research_service.py -q` | ❌ W1 | ⬜ pending |
| 03-02-02 | 02 | 1 | RES-01, RES-03, RES-04 | T-03-06 | Fixed prompt isolates malicious evidence as runtime data and permits no tools, provider bypass, or provenance generation. | unit | `pytest tests/unit/test_research_service.py -q` | ❌ W1 | ⬜ pending |
| 03-02-03 | 02 | 1 | RES-01, RES-04, RES-05 | T-03-07 | Service enforces limits/deadline/retry and derives citations/status from adapter evidence, never model output. | unit | `pytest tests/unit/test_research_service.py tests/unit/test_limits.py tests/unit/test_ids.py -q` | ❌ W1 | ⬜ pending |
| 03-03-01 | 03 | 2 | RES-01, RES-02, RES-05 | T-03-08 | Failing REST/MCP integration tests define auth, parity, and pre-dispatch origin cases. | integration | `pytest tests/integration/test_research_rest.py tests/integration/test_research_mcp.py -q` | ❌ W2 | ⬜ pending |
| 03-03-02 | 03 | 2 | RES-01, RES-02 | T-03-09 | REST retains Bearer/cookie policy while MCP extractor accepts Bearer only and rejects before service work. | integration | `pytest tests/integration/test_auth.py tests/integration/test_research_rest.py -q` | ❌ W2 | ⬜ pending |
| 03-03-03 | 03 | 2 | RES-02 | T-03-10 | MCP allows absent, configured trusted, and each fixed loopback Origin with valid Bearer; foreign Origin and all invalid credentials stop before SDK/session/tool dispatch; one tool is exposed. | integration | `pytest tests/integration/test_research_mcp.py -q` | ❌ W2 | ⬜ pending |
| 03-03-04 | 03 | 2 | RES-01, RES-02, RES-03, RES-04, RES-05 | T-03-11 | Lifespan owns/cleans resources, documents fixed operations/origins, and preserves redacted telemetry across shared REST/MCP service use. | integration | `pytest tests/unit tests/integration -q` | ❌ W2 | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `tests/unit/test_retrieval_lightrag.py` and `tests/unit/test_retrieval_cognee.py` — adapter wire-schema, normalization, read-only boundary fixtures.
- [ ] `tests/unit/test_config.py` extensions — hash-locked `mcp`/`httpx` dependencies, retrieval targets, immutable `CogneeReadOperation`, dataset/cap validation, and strict `mcp_allowed_origins` validation.
- [ ] `requirements.lock` regeneration — `mcp==1.12.4` and `httpx==0.28.1` direct pins have reproducible Python 3.12 hashes.

## Later-Wave Test Artifacts

- [ ] Wave 1 / `03-02-01`: `tests/unit/test_research_service.py` — citation-authority, no-evidence, retry/deadline, limiter, and injection fixtures.
- [ ] Wave 2 / `03-03-01`: `tests/integration/test_research_rest.py` — FastAPI auth/contract/correlation tests.
- [ ] Wave 2 / `03-03-01`: `tests/integration/test_research_mcp.py` — Streamable HTTP pre-discovery auth, one-tool, parity, absent-Origin, configured-Origin, all three fixed-loopback origins, and foreign-Origin tests.

---

## Manual-Only Verifications

All phase behaviors have automated verification. Operator should still confirm real LightRAG/Cognee wire schemas and configured endpoint credentials in a private development deployment before production use.

---

## Validation Sign-Off

- [x] All tasks have `<automated>` verify or Wave 0 dependencies
- [x] Sampling continuity: no 3 consecutive tasks without automated verify
- [x] Wave 0 lists only Plan 01 artifacts; later-wave test artifacts remain assigned to their creating tasks
- [x] No watch-mode flags
- [x] Feedback latency < 30s
- [x] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
