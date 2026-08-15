# Phase 4 Security Audit: Governed Memory and Knowledge Writes

**Audit date:** 2026-08-15
**Audit baseline:** commit `01a3fd1` plus security-fix worktree changes
**Scope:** Phase 4 requirements APR-01 through APR-06; affected implementation files; regression tests; Phase 4 plans, context, review, validation, and `.planning/REQUIREMENTS.md`.
**Method:** Manual STRIDE/ASVS review, changed-file diff review, mutation-sink census, secret/error-flow review, migration artifact review, RED/GREEN focused regression suite, and full test suite.
**Standard:** ASVS Level 1. High deployment or governance blockers prevent security sign-off.

## Audit Metrics

| Metric | Result |
|---|---:|
| Implementation files read | 14 |
| Phase 4 regression test files read | 7 |
| Phase planning/requirements artifacts read | 7 |
| Direct downstream mutation sinks | 5 adapter methods, executor-only dispatch |
| Full test suite | 180 passed, 7 skipped, 6 warnings |
| Focused security suite | 31 passed, 5 warnings |
| Runtime Compose tests | Not run; requires `ORCHESTRATOR_RUNTIME_TESTS=1` |
| Migration artifacts for execution columns | 1 reviewed |
| New security regression tests | 7 |

## Findings

| ID | STRIDE | Severity | Status | Evidence | Required action |
|---|---|---:|---|---|---|
| P4-SEC-01 | Elevation of Privilege | High | CLOSED | `_validate_token` rejects invalid claims, requires active persisted `User`, returns 503 on DB failure, and requires `is_admin`. Evidence: `src/orchestrator/api/dependencies.py:27-87`; `tests/integration/test_auth.py:225-271`. | None. |
| P4-SEC-02 | Information Disclosure / Tampering | High | CLOSED | Lifespan builds independent clients from `lightrag_base_url` and `cognee_base_url`, injects matching adapters, and closes both. Evidence: `src/orchestrator/main.py:66-114`; `tests/integration/test_proposals_execution.py:25-52`. | None. |
| P4-SEC-03 | Tampering / Repudiation | High | CLOSED WITH DEPLOYMENT ARTIFACT | Approval persists `executing`, unique `execution_key`, and `execution_started_at` before dispatch. 2xx becomes `executed`; rejection becomes `failed`; transport/timeout/unhandled failures become `execution_uncertain`. Evidence: `src/orchestrator/proposals/service.py:219-346`, `src/orchestrator/db/models.py:164-167`, `migrations/20260815_phase4_execution_claim.sql`, `tests/unit/test_phase4_migration.py`. Migration execution remains an explicit operator step because no runner exists. | Run SQL migration before deployment. |
| P4-SEC-04 | Tampering | High | CLOSED | Strict per-action models reject blank/missing/unknown fields; executor revalidates persisted payload before dispatch. Evidence: `src/orchestrator/proposals/schemas.py:20-135`, `src/orchestrator/proposals/executor.py:25-58`, proposal tests. | None. |
| P4-SEC-05 | Information Disclosure | Medium | CLOSED | Adapters omit upstream response bodies; public execution errors are stable; persisted typed errors are sanitized. Evidence: adapter methods, `src/orchestrator/proposals/service.py:278-347`, execution tests. | None. |
| P4-SEC-06 | Information Disclosure | Medium | CLOSED | Redaction matches compound sensitive-key parts including `secret_key`, `client_secret`, `database_password`, and `private_key`. Proposal detail payload/evidence/result/error fields and audit details are redacted. Evidence: `src/orchestrator/core/redaction.py:20-119`, `src/orchestrator/proposals/service.py:141-174`; `tests/unit/test_redaction.py`, `tests/integration/test_proposals_api.py`. | None for reviewed proposal paths. |
| P4-SEC-07 | Repudiation | Medium | ACCEPTED RISK | `AuditLog` rows lack append-only DB constraints, trigger, hash chain, signed export, or application-role permission boundary. Evidence: `src/orchestrator/db/models.py:102-128`. Trigger/permissions need separate DB ownership and migration coordination. | Keep trusted DBA boundary explicit; add DB controls in separately approved migration if required. |
| P4-SEC-08 | Availability / Governance | Medium | CLOSED | MCP gate opens configured DB session, validates bearer token against persisted active admin and session store, fails closed, uses public `streamable_http_app()`, and registers `research` plus `create_proposal`. Evidence: `src/orchestrator/mcp/research.py:26-65`, `120-164`; `tests/integration/test_research_mcp.py`. | None. |
| P4-SEC-09 | Information Disclosure | Medium | CLOSED | REST proposal validation returns stable error code and field names only; raw Pydantic `input` and exception context are excluded. Evidence: `src/orchestrator/api/proposals.py:42-53`, `167-174`; secret-bearing malformed payload test. | None. |
| P4-SEC-10 | Repudiation | Medium | CLOSED | Generic executor exceptions persist type-only error and write `proposal_execution_uncertain` audit event. Evidence: `src/orchestrator/proposals/service.py:326-347`; regression test in `tests/integration/test_proposals_execution.py`. | None. |

## Requirements Evidence

| Requirement | Result | Evidence |
|---|---|---|
| APR-01 | Pass | REST proposal creation and registered MCP `create_proposal` are admin-protected and do not dispatch. |
| APR-02 | Pass | Canonical SHA-256 payload, actor, reason, evidence, expiry, IDs, and durable execution columns represented; SQL migration documented. |
| APR-03 | Pass | Admin-protected listing/detail, redacted previews, expiry, and audit history. |
| APR-04 | Pass | Admin dependency, row lock, pending-only transition, expiry, hash verification, and audit writes. |
| APR-05 | Pass | Executor-only mutation dispatch, execution claim, strict revalidation, terminal uncertainty, and migration artifact. |
| APR-06 | Pass with accepted audit-storage risk | Success/failure/uncertainty events recorded and redacted; mutable DB audit rows remain P4-SEC-07. |

## Verification

RED phase:

```text
pytest tests/unit/test_phase4_migration.py tests/unit/test_redaction.py tests/integration/test_research_mcp.py tests/integration/test_proposals_api.py tests/integration/test_proposals_execution.py
7 failed, 24 passed; failures matched missing migration, MCP DB wiring, weak redaction, raw validation reflection, raw detail payload, and generic uncertainty audit.
```

GREEN phase:

```text
pytest tests/unit/test_phase4_migration.py tests/unit/test_redaction.py tests/integration/test_research_mcp.py tests/integration/test_proposals_api.py tests/integration/test_proposals_execution.py
31 passed, 5 warnings in 6.02s

pytest tests/
180 passed, 7 skipped, 6 warnings in 12.46s

git diff --check
passed
```

Skipped runtime Compose tests require `ORCHESTRATOR_RUNTIME_TESTS=1`. Migration SQL syntax was contract-tested; migration execution was not run because repository has no migration runner and no target PostgreSQL deployment was provided.

## Sign-Off

`threats_open=1`: only accepted residual risk P4-SEC-07 remains. No blocking high findings remain. Migration execution remains an explicit operator step documented in `README.md` and `migrations/20260815_phase4_execution_claim.sql`.

## OPEN_THREATS

No blocking high findings remain.

Accepted residual risk:

- `P4-SEC-07`: Audit rows remain mutable by trusted database administrators. No trigger was added because DB permissions and migration ownership are not established in this repository.
