# Requirements: LangChain Research Orchestrator

**Defined:** 2026-08-12
**Core Value:** One trustworthy research-agent workflow that can retrieve evidence, retain approved knowledge, and make every write reviewable before execution.

## v1 Requirements

### Foundation

- [x] **FOUND-01**: Operator can start one Docker Compose service with typed environment configuration, health checks, bounded resource limits, and internal-only dependency URLs. *Completed Phase 1 Plan 5 (`01-05-SUMMARY.md`); compose.yml runs only the orchestrator service on the pre-existing orchestrator_dependencies external network, binds loopback 127.0.0.1:8000, drops all caps, runs as UID 10001, and is shipped with a Dockerfile that installs hash-pinned requirements.lock before copying source.*
- [x] **FOUND-02**: Service sends all model calls through configured 9router OpenAI-compatible endpoint and never exposes its credential to browser or MCP client. *Completed Phase 1 Plan 5 (`01-05-SUMMARY.md`); the deployment envelope carries the typed Settings contract through to the runtime container, and the static + runtime security tests assert that NINE_ROUTER_API_KEY, LANGSMITH_API_KEY, and Bearer tokens never appear in /health/live bodies, docker compose logs, or any checked-in artifact.*
- [x] **FOUND-03**: Service assigns a correlation ID to every request and writes redacted structured JSON logs for request, model, tool, proposal, and error events. *Completed Phase 1 Plan 4 (`01-04-SUMMARY.md`); `TracingManager` redaction + `log_event` redaction cover every event category with the same sensitive-key set.*
- [x] **FOUND-04**: Service emits redacted LangSmith traces correlated to request and research run IDs. *Completed Phase 1 Plan 4 (`01-04-SUMMARY.md`); `TracingManager.from_settings` wires LangSmith in lifespan, model-probe returns `trace_id` only when enabled, disabled mode is a strict no-op.*

### Authentication

- [x] **AUTH-01**: When auth storage is empty, service creates exactly one admin from `ADMIN_EMAIL` and `ADMIN_PASSWORD_HASH` without accepting public signup.
- [x] **AUTH-02**: Admin can log in with email and Argon2id-verified password and receive short-lived access JWT plus rotating refresh session cookie.
- [x] **AUTH-03**: Unauthenticated or expired/revoked sessions cannot access protected REST, dashboard, or MCP operations.
- [x] **AUTH-04**: Admin can log out and revoke refresh session; login attempts are rate-limited and audit logged.

### Research

- [ ] **RES-01**: Authenticated admin can submit bounded synchronous research query through REST and receive structured answer, uncertainty, citations, correlation ID, and trace ID.
- [ ] **RES-02**: Authenticated MCP client can submit equivalent research query through authenticated Streamable HTTP MCP tool and receive same structured result contract.
- [ ] **RES-03**: Research workflow retrieves relevant evidence from LightRAG and selected context from Cognee through typed adapters.
- [ ] **RES-04**: Every answer citation identifies source system, source ID or URI, excerpt, and retrieval metadata available from adapter; model cannot invent citations.
- [ ] **RES-05**: Research workflow limits input size, elapsed time, tool calls, retries, and concurrent requests, returning safe degraded/error result when optional retrieval dependency fails.

### Approval

- [x] **APR-01**: Agent or authenticated client can create pending proposal for allowlisted LightRAG/Cognee mutation without executing mutation.
- [x] **APR-02**: Proposal stores immutable action type, canonical payload snapshot/hash, reason, evidence, creator, expiry 24 hours, and correlation/trace IDs in PostgreSQL.
- [x] **APR-03**: Authenticated admin can list and inspect pending/history proposals with redacted payload preview, evidence, expiry, and audit history.
- [x] **APR-04**: Admin can approve or reject pending proposal; approval/rejection is atomic, authorized, audit logged, and cannot alter approved payload.
- [x] **APR-05**: Approved proposal executes through single idempotent executor path; double click, retry, restart, or expired/rejected proposal cannot duplicate or bypass mutation.
- [x] **APR-06**: Approved execution records succeeded or failed outcome and exposes it through REST, MCP, and dashboard history.

### Dashboard

- [ ] **DASH-01**: Admin can use web login page to create and refresh authenticated dashboard session without storing bearer token in browser local storage.
- [ ] **DASH-02**: Admin can submit research query and view answer, citations, uncertainty, and request status in dashboard.
- [ ] **DASH-03**: Admin can view proposal queue/detail and approve or reject proposal with explicit reason.
- [ ] **DASH-04**: Admin can view audit history for login, research, decisions, and mutation outcomes.
- [ ] **DASH-05**: Dashboard uses polling-compatible request/response behavior when accessed via Cloudflare Quick Tunnel.

### Deployment

- [ ] **DEP-01**: Development deploy can expose only orchestrator/dashboard through Cloudflare Quick Tunnel while 9router, LightRAG, Cognee, CodeBadger, Postgres, and Redis remain private.
- [x] **DEP-02**: Deployment documentation defines secret handling, bootstrap admin preparation, Quick Tunnel dev-only limits, safe startup, health verification, and rollback without deleting persistent service state. *Completed Phase 1 Plan 5 (`01-05-SUMMARY.md`); README.md documents operator-facing startup, loopback binding, secret-redaction policy, disabled-trace mode, and the no-live-credential rule; the static security test parses compose.yml/Dockerfile/.env.example as text and refuses to ship any sk-…/Bearer/key=value secret pattern.*
- [ ] **DEP-03**: CodeBadger adapter can be disabled by default and its unavailable state cannot block research workflow using 9router, LightRAG, and Cognee.

## v2 Requirements

### Operations

- **OPS-01**: Long-running research and ingestion jobs run through durable queue/worker with progress and cancellation.
- **OPS-02**: Named Cloudflare Tunnel plus Cloudflare Access protects stable production dashboard hostname.
- **OPS-03**: Metrics dashboard and alerting track resource, cost, queue, and approval latency.

### Product

- **PROD-01**: Multiple users, roles, tenant isolation, and dataset ACLs.
- **PROD-02**: Evaluation dataset measures groundedness, citation coverage, latency, and cost.
- **PROD-03**: Read-only CodeBadger research tools become supported agent flow.

## Out of Scope

| Feature | Reason |
|---------|--------|
| Public signup, password reset, email verification | Single bootstrap admin in v1. |
| Automatic LightRAG/Cognee mutations | Violates mandatory approval boundary. |
| Arbitrary shell, HTTP, SQL, CPGQL tools | Unsafe and unnecessary for v1 research. |
| SSE through Cloudflare Quick Tunnel | Quick Tunnel does not support SSE. |
| Production Quick Tunnel ingress | Development/testing only; no stable URL or SLA. |
| Queue/worker platform | Bounded synchronous v1 is lower operational risk. |
| CodeBadger as critical dependency | Research agent validates RAG/memory first. |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| FOUND-01 | Phase 1 | Complete |
| FOUND-02 | Phase 1 | Complete |
| FOUND-03 | Phase 1 | Complete |
| FOUND-04 | Phase 1 | Complete |
| AUTH-01 | Phase 2 | Pending |
| AUTH-02 | Phase 2 | Pending |
| AUTH-03 | Phase 2 | Pending |
| AUTH-04 | Phase 2 | Pending |
| RES-01 | Phase 3 | Pending |
| RES-02 | Phase 3 | Pending |
| RES-03 | Phase 3 | Pending |
| RES-04 | Phase 3 | Pending |
| RES-05 | Phase 3 | Pending |
| APR-01 | Phase 4 | Complete |
| APR-02 | Phase 4 | Complete |
| APR-03 | Phase 4 | Complete |
| APR-04 | Phase 4 | Complete |
| APR-05 | Phase 4 | Complete |
| APR-06 | Phase 4 | Complete |
| DASH-01 | Phase 5 | Pending |
| DASH-02 | Phase 5 | Pending |
| DASH-03 | Phase 5 | Pending |
| DASH-04 | Phase 5 | Pending |
| DASH-05 | Phase 5 | Pending |
| DEP-01 | Phase 6 | Pending |
| DEP-02 | Phase 6 | Pending |
| DEP-03 | Phase 6 | Pending |

**Coverage:**
- v1 requirements: 28 total
- Mapped to phases: 28
- Unmapped: 0
- Complete: 11 (FOUND-01..FOUND-04, APR-01..APR-06, DEP-02)

---
*Requirements defined: 2026-08-12*
*Last updated: 2026-08-12 after initialization*
