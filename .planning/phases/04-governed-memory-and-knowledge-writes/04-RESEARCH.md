# Phase 4: Governed Memory and Knowledge Writes - Research

**Date:** 2026-08-14  
**Author:** AI Research & Engineering  
**Status:** Completed Research / Ready for Planning  

---

## Executive Summary

Phase 4 implements the governed write subsystem for knowledge structures in **LightRAG** and memory structures in **Cognee**. The orchestrator enforces an immutable proposal, human-in-the-loop approval, and single-path execution workflow. No write operation is permitted to reach LightRAG or Cognee directly without going through this proposal lifecycle (Requirements `APR-01` through `APR-06`).

This document details the architectural approach, codebase integration points, key trade-offs, security hazards, and testing strategy necessary to construct a robust implementation plan for Phase 4.

---

## Technical Approach & Architecture

### 1. Proposal State Machine & Lifecycle

Every mutation follows a strict, terminal state machine:

```
[ POST /api/v1/proposals ]  OR  [ MCP Tool: create_proposal ]
                       │
                       ▼
                 ┌──────────┐
                 │ PENDING  │
                 └────┬─────┘
                      │
       ┌──────────────┼──────────────┐
       │ (24h pass)   │ (Admin approve)│ (Admin reject)
       ▼              ▼              ▼
┌───────────┐  ┌───────────┐  ┌─────────────┐
│  EXPIRED  │  │ APPROVED  │  │  REJECTED   │
└───────────┘  └─────┬─────┘  └─────────────┘
                     │ (Synchronous execution)
           ┌─────────┴─────────┐
           ▼                   ▼
    ┌───────────┐       ┌───────────┐
    │ EXECUTED  │       │  FAILED   │
    └───────────┘       └───────────┘
```

- **Transitions:**
  - `pending` $\rightarrow$ `approved`: Allowed only via `POST /api/v1/proposals/{id}/approve` by an authenticated admin user. Triggers immediate synchronous execution.
  - `pending` $\rightarrow$ `rejected`: Allowed via `POST /api/v1/proposals/{id}/reject` with mandatory rejection reason text.
  - `pending` $\rightarrow$ `expired`: Lazy transition evaluated whenever a proposal is fetched or acted upon if `expires_at < utcnow()` (default: 24h lifetime).
  - `approved` $\rightarrow$ `executed`: Set upon successful write completion by the target adapter (LightRAG or Cognee).
  - `approved` $\rightarrow$ `failed`: Set if adapter execution fails, times out, or returns an unhandled HTTP error.

- **Immutability & Integrity:** Once terminal (`executed`, `failed`, `rejected`, or `expired`), no state change is permitted. Re-approval or re-rejection attempts return HTTP 400 Bad Request.

---

### 2. Payload Canonicalization & Tamper Prevention

To satisfy `APR-02` (immutable action type, canonical payload snapshot/hash), payloads must be deterministic across different languages, client formatting, or key re-ordering:

1. **Canonical JSON Serialization:**
   - Keys sorted alphabetically recursively.
   - Standard UTF-8 encoding.
   - Compact separator rules (`separators=(',', ':')`).
2. **SHA-256 Digest:**
   - Compute `payload_hash = sha256(canonical_json_bytes).hexdigest()`.
3. **Database Storage:**
   - Store canonical JSON as `JSONB` or `JSON` in PostgreSQL `proposals` table.
   - Store `payload_hash` as a `String(64)` indexed column.
   - Verify on retrieval/approval that `sha256(canonicalize(payload)).hexdigest() == payload_hash` to detect any manual or accidental database tampering.

---

### 3. PostgreSQL Database Schema Design (`proposals` table)

The `proposals` table is declared in `src/orchestrator/db/models.py`:

```python
class Proposal(Base):
    __tablename__ = "proposals"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", index=True)
    
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_by_actor: Mapped[str] = mapped_column(String(128), nullable=False) # e.g. "mcp:researcher", "rest:admin@example.com"
    
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    
    execution_result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    
    correlation_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    trace_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)
```

---

### 4. Concurrency Control & Row Locking

To fulfill `APR-05` (single idempotent executor path; double-click/race protection):

- Approval and rejection endpoint transactions must wrap query statements with SQLAlchemy's `with_for_update()`:
  ```python
  stmt = select(Proposal).where(Proposal.id == proposal_id).with_for_update()
  result = await db.execute(stmt)
  proposal = result.scalar_one_or_none()
  ```
- This forces PostgreSQL `SELECT FOR UPDATE` row lock, serializing concurrent approval requests for the same proposal ID and ensuring only the first request performs the state transition.
- Subsequent concurrent calls will find `proposal.status != "pending"` after acquiring lock and fail gracefully with HTTP 400 or HTTP 409 Conflict.

---

### 5. Write Execution Adapters for LightRAG & Cognee

Extend `LightRAGReadAdapter` and `CogneeReadAdapter` (or create mutation-capable wrappers `LightRAGWriteAdapter` and `CogneeWriteAdapter`):

- **LightRAG Mutations:**
  - `lightrag_text_ingest`: `POST /insert` (payload: `{"text": "...", "description": "..."}`).
  - `lightrag_graph_entity_relation`: `POST /graph/entity/relation` (payload: `{"src_id": "...", "tgt_id": "...", "relation_name": "..."}`).
  - `lightrag_delete`: `DELETE /document` or `POST /document/delete`.
- **Cognee Mutations:**
  - `cognee_memory_ingest`: `POST /add` / `POST /cognify` (payload: `{"data": "...", "dataset": "..."}`).
  - `cognee_delete`: `POST /delete` or `DELETE /dataset`.

*Note:* Adapter execution is synchronous inside the `approve` request context. If upstream HTTP calls time out or return errors (>=400), the proposal transitions to `failed`, records the error detail, commits DB state, and returns HTTP 502/500 to caller.

---

## Codebase Integration Points & Existing Patterns

1. **Authentication & Authorization:**
   - REST API endpoints for proposal creation, listing, inspection, approval, and rejection rely on `get_current_admin_user` from `src/orchestrator/api/dependencies.py`.
   - MCP tool `create_proposal` is gated by `get_current_mcp_admin_user` in `src/orchestrator/mcp/research.py`.

2. **Audit Logging & Structured Logging:**
   - Every proposal lifecycle event MUST trigger dual logging:
     1. DB row created in `AuditLog` table (`event_type`: `proposal_created`, `proposal_approved`, `proposal_rejected`, `proposal_executed`, `proposal_failed`, `proposal_expired`).
     2. JSON log via `log_event()` in `src/orchestrator/observability/logging.py`.

3. **HTTP Client & Dependency Injection:**
   - In `src/orchestrator/main.py`, HTTP clients and proposal service instances should be mounted to `app.state.proposal_service` during lifespan startup.

---

## Key Trade-offs & Security Hazards

| Area | Trade-off / Hazard | Mitigation |
|---|---|---|
| **Synchronous Approval Execution** | Admin HTTP request blocks while LightRAG/Cognee upstream API completes. | Enforce strict timeouts (e.g. 15s) on HTTP client requests to prevent gateway timeouts. |
| **Double Execution Race Condition** | Admin double-clicks "Approve" button or dual API clients send simultaneous approvals. | Use PostgreSQL `SELECT FOR UPDATE` row-level lock inside async session transaction. |
| **Payload Tampering** | Malicious DB modification or payload distortion before approval. | Compute SHA-256 digest of canonical JSON at submission time and re-verify digest prior to execution. |
| **Lazy Expiry Evaluation** | Expired proposals linger in `pending` status in DB if unaccessed. | Evaluate `expires_at < utcnow()` on any query; transition status to `expired` dynamically upon access attempt. |
| **Credential & Sensitive Data Leakage** | Ingest payloads or rejection reasons contain secret keys or sensitive tokens. | Pass all payload formatting through `redact_sensitive_data()` before writing to audit logs or app logs. |

---

## Validation & Testing Plan

1. **Unit Testing (`tests/unit/test_proposals.py`):**
   - Canonical JSON hash computation and verification.
   - State machine transition rules (preventing terminal state mutation).
   - Lazy expiry logic.

2. **Integration Testing (`tests/integration/test_proposals_api.py`):**
   - REST endpoints for submission, listing, approval, and rejection.
   - Unauthenticated / non-admin access denial (HTTP 401/403).
   - `SELECT FOR UPDATE` race condition simulation (concurrent approval calls).

3. **MCP Tool Testing (`tests/integration/test_proposals_mcp.py`):**
   - `create_proposal` tool execution via FastMCP ASGI app streamable HTTP interface.

---

*Research document generated for Phase 4 planning.*
