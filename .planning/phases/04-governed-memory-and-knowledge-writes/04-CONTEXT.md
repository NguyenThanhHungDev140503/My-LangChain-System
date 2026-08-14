# Phase 4: Governed Memory and Knowledge Writes - Context

**Gathered:** 2026-08-14
**Status:** Ready for planning

<domain>
## Phase Boundary

Phase 4 implements governed memory and knowledge writes for LightRAG and Cognee. No mutation reaches LightRAG or Cognee without an auditable, expiring, idempotent proposal workflow. Clients and agents create pending proposals; authorized admins inspect, approve, or reject them; approved proposals execute through a single idempotent executor.

Dashboard UI, CodeBadger mutation proposals, and async background workers stay out of scope.

</domain>

<decisions>
## Implementation Decisions

### Proposal Creation & Payload Structure
- **D-01:** Proposal submission supported via authenticated REST API (`POST /api/v1/proposals`) and authenticated MCP tool (`create_proposal`).
- **D-02:** Allowlisted mutation types:
  - `lightrag_text_ingest`: Ingest raw text/documents into LightRAG knowledge graph.
  - `cognee_memory_ingest`: Add text content into Cognee memory.
  - `lightrag_graph_entity_relation`: Create explicit entity/relation nodes in LightRAG graph.
  - `lightrag_delete` / `cognee_delete`: Delete documents or wipe memory datasets.
- **D-03:** Payload canonicalization and tamper prevention:
  - Payloads are normalized into a canonical JSON structure (sorted keys).
  - SHA-256 hex digest is computed from canonical JSON bytes and stored as `payload_hash`.
  - Mutation payload is saved immutably in PostgreSQL `proposals` table.
- **D-04:** Every proposal records creation actor, reason, evidence excerpt/links, 24-hour expiry time (`created_at + 24 hours`), status (`pending`), and request correlation/trace IDs.

### Approval/Rejection & Audit State
- **D-05:** Status transitions follow a strict state machine: `pending` -> `approved` or `rejected`. Once terminal, re-approval or re-rejection is forbidden.
- **D-06:** Approval requires authenticated admin user (`get_current_admin_user`).
- **D-07:** Text reason is optional when approving, but mandatory when rejecting.
- **D-08:** Audit records:
  - All lifecycle events (`proposal_created`, `proposal_approved`, `proposal_rejected`, `proposal_executed`, `proposal_failed`, `proposal_expired`) write to `audit_logs` PostgreSQL table.
  - Redacted event details are also emitted to structured JSON application logs.

### Proposal Execution & Idempotency
- **D-09:** Approved proposals execute synchronously during the approval request (`POST /api/v1/proposals/{id}/approve`).
- **D-10:** Race condition protection:
  - Row-level lock (`SELECT FOR UPDATE`) on PostgreSQL proposal row during status transition and execution.
  - Ensures atomic state change and prevents double-execution (e.g. double-clicking approve).
- **D-11:** Outcome handling:
  - If LightRAG/Cognee adapter execution succeeds, proposal status transitions to `executed`, and execution result payload is stored.
  - If adapter execution fails or times out, proposal status transitions to `failed`, error details are recorded in DB and audit log, and HTTP 502/500 response is returned to caller.
- **D-12:** 24-hour expiry enforcement:
  - Expiry timestamp enforced lazily on fetch/approve/reject attempts (evaluating `expires_at < utcnow()`).
  - Attempting to approve/reject an expired proposal marks status as `expired` and rejects the request with HTTP 400.

### Claude's Discretion
- Database schema column details and indices for `proposals` table.
- Adapter method signatures and error mapping logic for LightRAG/Cognee mutations.
- Specific Pydantic schemas for REST API and MCP tool payloads.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Phase and Product Scope
- `.planning/ROADMAP.md` — Phase 4 goal, requirements (APR-01..APR-06), and success criteria.
- `.planning/REQUIREMENTS.md` — Approval and governance requirement definitions.
- `.planning/PROJECT.md` — Core value of reviewable writes and architectural constraints.
- `.planning/STATE.md` — Current project decisions and completed auth/research foundations.

### Existing Service Patterns
- `src/orchestrator/db/models.py` — SQLAlchemy base, `User`, `RefreshSession`, and `AuditLog` models.
- `src/orchestrator/api/dependencies.py` — Admin authentication dependency (`get_current_admin_user`).
- `src/orchestrator/retrieval/lightrag.py` — LightRAG adapter foundation.
- `src/orchestrator/retrieval/cognee.py` — Cognee adapter foundation.
- `src/orchestrator/research/contracts.py` — Pydantic schema conventions in the project.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `get_current_admin_user` (`src/orchestrator/api/dependencies.py`): Protects REST endpoints for listing, inspecting, approving, and rejecting proposals.
- `AuditLog` (`src/orchestrator/db/models.py`): Model for append-only DB audit trails.
- `get_db_session` (`src/orchestrator/db/session.py`): Async SQLAlchemy session dependency supporting transactions and `SELECT FOR UPDATE`.
- `log_event` (`src/orchestrator/observability/logging.py`): Structured JSON logger with redaction support.

### Integration Points
- Create new model `Proposal` in `src/orchestrator/db/models.py` and Alembic migration.
- Add proposal service & repository layer in `src/orchestrator/proposals/`.
- Add REST endpoints in `src/orchestrator/api/proposals.py`.
- Expose `create_proposal` tool in MCP server in `src/orchestrator/mcp/`.
- Add write/mutation methods to `LightRAGAdapter` and `CogneeAdapter`.

</code_context>

<specifics>
## Specific Ideas

- SHA-256 canonical hashing ensures tamper detection if payload data is altered.
- Synchronous execution on approval simplifies state management in v1 without needing background task workers.
- Strict state transitions guarantee proposals cannot be re-executed or modified once acted upon.

</specifics>

<deferred>
## Deferred Ideas

- Async background worker queue for long-running ingestion proposals (v2).
- Dashboard UI components for visual proposal management (Phase 5).

</deferred>

---

*Phase: 04-governed-memory-and-knowledge-writes*
*Context gathered: 2026-08-14*
