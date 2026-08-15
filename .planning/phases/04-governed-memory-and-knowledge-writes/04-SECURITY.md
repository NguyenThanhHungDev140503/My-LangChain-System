# Phase 4 Security Audit: Governed Memory and Knowledge Writes

**Audit date:** 2026-08-14  
**Scope:** APR-01 through APR-06 implementation and direct auth, adapter, logging, and persistence dependencies.  
**Method:** Retroactive STRIDE register built from implementation because Phase 4 plans contain no parseable `<threat_model>` blocks.  
**Standard:** ASVS Level 1. High severity blocks security sign-off.

## OPEN_THREATS

No blocking high findings remain in implemented code. P4-AR-01 and P4-AR-02 remain accepted residual risks below.

| ID | STRIDE | Severity | Status | Threat and evidence | Required mitigation |
|---|---|---:|---|---|---|
| P4-SEC-01 | Elevation of Privilege | High | CLOSED | `_validate_token` now requires successful persisted user lookup, fails with HTTP 503 on DB failure, rejects absent/inactive accounts with 401, rejects non-admin accounts with 403, and never synthesizes a user. `src/orchestrator/api/dependencies.py`. Regression coverage: `tests/integration/test_auth.py`. | No bypass fallback remains. |
| P4-SEC-02 | Information Disclosure / Tampering | High | CLOSED | Lifespan creates separate clients from `lightrag_base_url` and `cognee_base_url`, injects matching clients, and closes both. `src/orchestrator/main.py`. Regression coverage: `tests/integration/test_proposals_execution.py`. | Service credentials stay scoped. |
| P4-SEC-03 | Tampering / Repudiation | High | CLOSED | Approval commits `executing`, stable `execution_key`, and start metadata before dispatch. Successful 2xx responses become `executed`; known downstream HTTP rejection becomes `failed`; request/timeout failures become `execution_uncertain` and are not retryable through approval. `src/orchestrator/proposals/service.py`, `src/orchestrator/db/models.py`, adapters. Regression coverage: `tests/integration/test_proposals_execution.py`. Downstream idempotency is intentionally not claimed. | Uncertain outcomes require reconciliation. |
| P4-SEC-04 | Tampering | High | CLOSED | Action-specific payload models require bounded nonblank fields, forbid unknown keys, reject empty deletion identifiers, remove executor defaults, and revalidate persisted payload immediately before dispatch. `src/orchestrator/proposals/schemas.py`, `src/orchestrator/proposals/executor.py`. Regression coverage: `tests/unit/test_proposals.py`, `tests/unit/test_proposal_executor.py`. | Invalid payloads never dispatch. |
| P4-SEC-05 | Information Disclosure | Medium | CLOSED | Mutation adapters now emit stable typed errors without upstream response bodies; proposal API returns stable public messages and persists only sanitized error text. `src/orchestrator/retrieval/lightrag.py`, `src/orchestrator/retrieval/cognee.py`, `src/orchestrator/proposals/service.py`. Regression coverage: `tests/unit/test_proposal_executor.py`, `tests/integration/test_proposals_execution.py`. |
| P4-SEC-06 | Information Disclosure | Medium | OPEN | `redact()` masks exact keys only. `secret_key`, `client_secret`, arbitrary protected payload fields remain visible unless matching limited string patterns. Proposal previews and creation audit data depend on it. `src/orchestrator/core/redaction.py:20-77`, `80-103`; `src/orchestrator/proposals/service.py:56-69`, `437-450`; `src/orchestrator/proposals/schemas.py:105-154`. | Match sensitive key substrings or use strict proposal-preview allowlists per action. Redact execution errors. Test compound secret keys and non-token protected strings. |
| P4-SEC-07 | Repudiation | Medium | OPEN | Audit records are mutable rows; no append-only enforcement, hash chain, immutable storage, or DB permission boundary. `src/orchestrator/db/models.py:102-128`; audit return path `src/orchestrator/proposals/service.py:125-160`. | Restrict application role to INSERT/SELECT on audit table, add trigger denying UPDATE/DELETE, or export signed append-only audit events. Document DB-admin trust boundary if accepted. |

| ID | STRIDE | Status | Verified mitigation and evidence |
|---|---|---|---|
| P4-SEC-08 | Spoofing | CLOSED | Proposal REST routes require `get_current_admin_user`; bearer token signature and expiry checks occur before route access. `src/orchestrator/api/proposals.py:34-39`, `61-67`, `79-83`, `107-114`, `141-147`; `src/orchestrator/api/dependencies.py:33-67`, `87-104`; `src/orchestrator/core/security.py:51-57`. Residual DB fail-open path tracked separately as P4-SEC-01. |
| P4-SEC-09 | Tampering | CLOSED | Canonical sorted-key JSON SHA-256 snapshot stored at creation and verified before approval/execution. `src/orchestrator/proposals/canonical.py:10-29`; `src/orchestrator/proposals/service.py:417-456`, `214-219`. Test: `tests/unit/test_proposals.py:23-31`. |
| P4-SEC-10 | Tampering / Elevation of Privilege | CLOSED | Action-type allowlist blocks arbitrary executor methods. `src/orchestrator/proposals/schemas.py:11-48`; explicit routing rejects unsupported types at `src/orchestrator/proposals/executor.py:28-53`. Field validation gap tracked P4-SEC-04. |
| P4-SEC-11 | Tampering / Denial of Service | CLOSED | Approval/rejection lock row and accept pending state only; terminal replay rejects. `src/orchestrator/proposals/service.py:163-219`, `314-402`. Expiry blocks pending approval/rejection at `183-206`, `340-363`. Tests: `tests/integration/test_proposals_api.py:355-391`, `tests/integration/test_proposals_execution.py:200-221`. Crash-window replay tracked P4-SEC-03. |
| P4-SEC-12 | Repudiation | CLOSED | Lifecycle events write audit rows for creation, approval, rejection, expiry, execution, failure. `src/orchestrator/proposals/service.py:101-115`, `189-202`, `224-258`, `272-286`, `346-359`, `374-389`, `438-455`. Storage integrity gap tracked P4-SEC-07. |
| P4-SEC-13 | Information Disclosure | CLOSED | Structured logger redacts event detail before JSON serialization. `src/orchestrator/observability/logging.py:45-61`, `91-114`; recursive mechanics `src/orchestrator/core/redaction.py:80-103`. Incomplete key coverage and upstream errors tracked P4-SEC-05/P4-SEC-06. |
| P4-SEC-14 | Tampering | CLOSED | Proposal expiry defaults to 24 hours; inspection lazily expires pending proposals. `src/orchestrator/proposals/service.py:91-123`, `414-456`; timestamps `src/orchestrator/db/models.py:172-185`. |

| ID | STRIDE | Severity | Candidate risk | Decision needed |
|---|---|---:|---|---|
| P4-AR-01 | Tampering / Repudiation | Medium | PostgreSQL administrative users can modify proposal payload/hash, status, and audit rows. Application hash verification detects payload-only tampering but cannot protect against a writer changing both payload and hash. | Accept only if DB administrators remain explicitly trusted security principals and DB access is restricted. Otherwise mitigate with immutable audit controls and signed proposal records. |
| P4-AR-02 | Denial of Service | Low | Approval holds database row lock while waiting up to 15 seconds for downstream HTTP. Same proposal serializes correctly but slow upstream consumes transaction/connection capacity. `src/orchestrator/proposals/service.py:173-260`; `src/orchestrator/retrieval/lightrag.py:111-129`; `src/orchestrator/retrieval/cognee.py:113-128`. | Accept for single-admin v1 only with connection-pool limits and monitoring, or move execution to durable worker after state claim. |

## Verification

Commands run:

```text
pytest tests/
```

Result: `174 passed, 7 skipped, 5 warnings in 10.15s`.

Regression tests now cover failed DB authorization, inactive/non-admin accounts, separate adapter hosts, field-level payload validation, persisted-payload revalidation, uncertain execution state, and upstream error-body sanitization. No runtime compose tests ran because `ORCHESTRATOR_RUNTIME_TESTS=1` was not set.

## Sign-Off

Phase 4 high findings closed in application code. Deployment follow-up required: apply a Postgres migration adding `proposals.execution_key` (unique nullable) and `proposals.execution_started_at` before deploying this version; repository has no Alembic/migration runner wired. Medium residual risks accepted: P4-SEC-06 (redaction key coverage) and P4-SEC-07 (database audit-row mutability). P4-AR-01 remains accepted under the trusted database-administrator boundary. P4-AR-02 remains accepted for single-admin v1.

## OPEN_THREATS

Blocking high findings: none.

High remediation verification: focused proposal/auth suite passes. Full repository suite recorded after implementation.
