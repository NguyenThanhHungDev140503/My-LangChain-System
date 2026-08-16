# Phase 4 Code Review Report: Governed Memory and Knowledge Writes

**Phase:** 4 - Governed Memory and Knowledge Writes  
**Scope:** `src/orchestrator/db/models.py`, `src/orchestrator/proposals/canonical.py`, `src/orchestrator/proposals/schemas.py`, `src/orchestrator/proposals/service.py`, `src/orchestrator/proposals/executor.py`, `src/orchestrator/api/proposals.py`, `src/orchestrator/retrieval/lightrag.py`, `src/orchestrator/retrieval/cognee.py`, `src/orchestrator/main.py`, `src/orchestrator/api/dependencies.py`  
**Review Depth:** Standard  
**Date:** 2026-08-14  

---

## Executive Summary

Phase 4 introduces governed memory and knowledge writes, enforcing a mandatory Human-in-the-Loop proposal-approval workflow (APR-01..APR-06) for all LightRAG and Cognee mutations. The implementation establishes robust database models (`Proposal`, `AuditLog`), deterministic SHA-256 canonical payload hashing, 24-hour expiration handling, PostgreSQL row locking (`SELECT FOR UPDATE`), and idempotent execution via `ProposalExecutor`.

Overall code quality is high, with excellent separation of concerns, strong tamper verification, and thorough audit logging. However, several findings were identified across Critical, Warning, and Info severity levels:

1. **Critical:** `LightRAGReadAdapter` and `CogneeReadAdapter` evidence generation contains an indentation bug causing only the last citation to be included in returned `NormalizedEvidence`.
2. **Warning:** `ProposalService.get_proposal_detail` uses an invalid SQLAlchemy JSON query (`AuditLog.detail["proposal_id"].as_string()`) that fails on PostgreSQL engines.
3. **Warning:** In `ProposalService`, `create_proposal`, `approve_proposal`, and `reject_proposal` audit log generation defaults `user_id` handling incorrectly in edge cases (or omits audit log context when proposal execution fails).
4. **Warning:** `ProposalExecutor` methods in `lightrag.py` and `cognee.py` use hardcoded 15.0s HTTP timeouts instead of configured/contextual deadlines.
5. **Info:** MCP tools for proposals (`create_proposal`, `list_proposals`, etc.) are implemented in service layers but not explicitly exposed as FastMCP tool endpoints on `/mcp`.

---

## Detailed Findings

### Critical Severity

#### 1. Indentation Bug in `LightRAGReadAdapter` and `CogneeReadAdapter` `retrieve()` Methods
- **File:** `src/orchestrator/retrieval/lightrag.py` (lines 99-103), `src/orchestrator/retrieval/cognee.py` (lines 101-105)
- **Description:** Inside the `for idx, item in enumerate(data, start=1):` citation loop, the instantiation of `NormalizedEvidence` and `return RetrievalOutcome(evidence=evidence)` is incorrectly indented inside the loop body. As a result, the loop terminates immediately on processing the first citation item, or improperly constructs `NormalizedEvidence` with a partial tuple on each iteration, returning early and discarding subsequent citations.
- **Impact:** Multi-citation search results from LightRAG and Cognee are truncated to a single item, degrading research retrieval completeness and citations.
- **Recommendation:** Indent `evidence = NormalizedEvidence(...)` and `return RetrievalOutcome(...)` outside the `for` loop so all citations are collected prior to returning.

---

### Warning Severity

#### 1. Incompatible SQLAlchemy JSON Query for Audit Logs
- **File:** `src/orchestrator/proposals/service.py` (lines 126-132)
- **Description:** `AuditLog.detail["proposal_id"].as_string()` is used to filter audit logs. In SQLAlchemy with PostgreSQL JSON/JSONB types, `.as_string()` is not a standard column element method (or behaves as an element comparator rather than text extraction), leading to runtime errors on PostgreSQL.
- **Impact:** Fetching proposal detail with audit logs via `GET /api/v1/proposals/{proposal_id}` throws a 500 internal server error when connected to PostgreSQL.
- **Recommendation:** Use SQLAlchemy's `func.json_extract_path_text(AuditLog.detail, "proposal_id") == str(proposal.id)` or `AuditLog.detail["proposal_id"].astext == str(proposal.id)` for PostgreSQL compatibility, or query by `correlation_id`.

#### 2. Audit Log User ID Handling and Exception Context in `ProposalService`
- **File:** `src/orchestrator/proposals/service.py` (lines 101-113, 268-294)
- **Description:** 
  - Lazy expiration in `get_proposal_detail` creates an `AuditLog` entry with `user_id=None` even if an authenticated admin user triggered the detail lookup.
  - When `self.executor.execute(proposal)` fails during `approve_proposal`, `proposal.status` is set to `"failed"`, `fail_audit` is added, and `HTTPException(502)` is raised. However, `db.commit()` is called inside the exception handler while `db.refresh(proposal)` is called after. If the transaction was partially dirtied by executor state, DB errors can occur.
- **Impact:** Audit logs for lazy expiration lack actor attribution; execution failure handling can leak uncommitted session state.
- **Recommendation:** Pass `user_id` into `get_proposal_detail` when available, and ensure DB transaction handling in `approve_proposal` cleanly rolls back non-audit DB mutations if needed.

#### 3. Hardcoded HTTP Timeout in `ProposalExecutor` Upstream Calls
- **File:** `src/orchestrator/retrieval/lightrag.py` (lines 111, 120, 129), `src/orchestrator/retrieval/cognee.py` (lines 113, 118, 128)
- **Description:** Write adapter methods (`ingest_text`, `create_relation`, `delete_document`, `add_memory`, `delete_dataset`) hardcode `timeout=15.0` in `httpx.post`.
- **Impact:** Heavy ingestion operations (such as Cognee `/cognify` or LightRAG batch text insertion) taking longer than 15 seconds will fail with a timeout exception during proposal execution.
- **Recommendation:** Allow `timeout` to be configured via `Settings` or passed from the caller.

---

### Info Severity

#### 1. MCP Exposure for Proposal Management
- **File:** `src/orchestrator/mcp/research.py`
- **Description:** Requirement APR-01 specifies that proposals can be created via REST API or MCP. While `ProposalService` handles creation with `created_by_actor="mcp:..."`, `research.py` currently only registers the `research` tool on FastMCP.
- **Impact:** External MCP clients (such as Claude Desktop or Cursor) cannot directly invoke a `create_proposal` MCP tool unless added to FastMCP.
- **Recommendation:** Expose `create_proposal` as a tool on `FastMCP` in `src/orchestrator/mcp/research.py`.

#### 2. Status Code Deprecation Warnings in FastAPI/Starlette
- **File:** `src/orchestrator/api/proposals.py` (line 166), `src/orchestrator/proposals/service.py` (line 325)
- **Description:** Starlette deprecates `HTTP_422_UNPROCESSABLE_ENTITY` in favor of `HTTP_422_UNPROCESSABLE_CONTENT`.
- **Impact:** Clean logs without deprecation warnings.
- **Recommendation:** Replace `status.HTTP_422_UNPROCESSABLE_ENTITY` with `status.HTTP_422_UNPROCESSABLE_CONTENT` (or 422 integer constant).

---

## Requirement Compliance Checklist (APR-01 .. APR-06)

| Requirement | Description | Status | Evidence / Notes |
|---|---|---|---|
| **APR-01** | Explicit human approval required for write mutations | **Pass** | All LightRAG/Cognee write methods routed exclusively through `Proposal` state machine. |
| **APR-02** | Proposal record with action, payload, reason, evidence, actor | **Pass** | Handled by `Proposal` model & `ProposalCreateRequest`. Hashing via `canonicalize_payload`. |
| **APR-03** | Auto-expire pending proposals after 24 hours | **Pass** | 24h expiration set on creation; lazy check in `get_proposal_detail`, `approve_proposal`, `reject_proposal`. |
| **APR-04** | Prevent modification of approved/rejected/expired proposals | **Pass** | Enforced by `SELECT FOR UPDATE` and status check `if proposal.status != "pending": raise 400`. |
| **APR-05** | Cryptographic payload hash verification before execution | **Pass** | `verify_payload_hash(proposal.payload, proposal.payload_hash)` checked in `approve_proposal`. |
| **APR-06** | Complete audit logging for all proposal state transitions | **Pass** | `AuditLog` created for `created`, `approved`, `rejected`, `executed`, `failed`, `expired`. |

---

## Recommended Next Steps

1. Fix the indentation bug in `LightRAGReadAdapter.retrieve` and `CogneeReadAdapter.retrieve`.
2. Update audit log JSON querying in `ProposalService.get_proposal_detail` for PostgreSQL compatibility.
3. Expose `create_proposal` tool in `src/orchestrator/mcp/research.py`.
