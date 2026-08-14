# Roadmap: LangChain Research Orchestrator

## Overview

Build vertical slices from safe foundation to authenticated research, governed writes, dashboard, and dev VPS deployment. Each phase maps all v1 requirements exactly once.

### Phase 1: Safe Service Foundation
**Goal:** Operator can run observable, bounded LangChain service that routes models only through 9router.
**Mode:** mvp
**Requirements:** FOUND-01, FOUND-02, FOUND-03, FOUND-04
**Success Criteria:**
1. Docker Compose starts API with health/readiness endpoints, configuration validation, resource/concurrency bounds, and no public dependency ports.
2. A test request reaches configured 9router model adapter and never reveals model credential in API response or log.
3. JSON logs and LangSmith traces correlate request/model/tool outcomes while redacting secrets.

### Phase 2: Single-Admin Authentication
**Goal:** Only bootstrap admin can use protected service routes and sessions are revocable.
**Mode:** mvp
**Requirements:** AUTH-01, AUTH-02, AUTH-03, AUTH-04
**Success Criteria:**
1. Empty auth DB bootstraps exactly one configured admin; no signup endpoint exists.
2. Admin login, refresh, logout, expired-session rejection, and rate limiting work under automated tests.
3. Browser session uses secure cookie design and auth events are audit logged.

### Phase 3: Grounded Research Interfaces
**Goal:** Admin obtains bounded, cited research results through REST and MCP using 9router, LightRAG, and Cognee.
**Mode:** mvp
**Requirements:** RES-01, RES-02, RES-03, RES-04, RES-05
**Success Criteria:**
1. REST and authenticated MCP calls invoke same research application service and return equivalent structured contract.
2. Result includes only adapter-derived citations with source provenance and identifies uncertainty/degraded dependencies.
3. LightRAG/Cognee tool calls are schema-validated, bounded, read-only, and resistant to prompt-injected retrieval content.

### Phase 4: Governed Memory and Knowledge Writes
**Goal:** No mutation reaches LightRAG/Cognee without auditable, expiring, idempotent admin approval.
**Mode:** mvp
**Requirements:** APR-01, APR-02, APR-03, APR-04, APR-05, APR-06
**Success Criteria:**
1. Create proposal persists immutable payload hash, evidence, actor, expiry, and state without downstream write.
2. Authorized approval/rejection performs atomic valid transition and append-only audit event.
3. Executor performs exact approved mutation once; tests cover duplicate request, restart/retry, expiry, rejection, and failed dependency outcome.

### Phase 5: Admin Dashboard
**Goal:** Admin can complete research and approval workflows in browser without exposing tokens or requiring SSE.
**Mode:** mvp
**Requirements:** DASH-01, DASH-02, DASH-03, DASH-04, DASH-05
**Success Criteria:**
1. Login/logout and session refresh work from web UI without local-storage bearer token.
2. Dashboard presents research answer, uncertainty, citations, proposal queue/detail, approve/reject reason, and audit history.
3. Dashboard uses same-origin polling/request-response and works through Quick Tunnel constraints.

### Phase 6: Safe VPS Development Deployment
**Goal:** Operator can deploy/recover v1 on VPS and safely share dashboard for development without exposing dependencies.
**Mode:** mvp
**Requirements:** DEP-01, DEP-02, DEP-03
**Success Criteria:**
1. Compose deployment keeps existing persistent CodeBadger state intact and only exposes intended orchestrator port to Quick Tunnel.
2. Runbook verifies health, network exposure, logs/traces, bootstrap secrets, rollback, and Quick Tunnel dev-only behavior.
3. Optional CodeBadger connector remains disabled/unavailable without breaking core research health or request flow.

## Phase Dependencies

```text
Phase 1 -> Phase 2 -> Phase 3 -> Phase 4 -> Phase 5 -> Phase 6
```

## Progress

| Phase | Status | Requirements | Progress |
|-------|--------|--------------|----------|
| 1. Safe Service Foundation | Complete | FOUND-01..04 | 100% |
| 2. Single-Admin Authentication | Complete | AUTH-01..04 | 100% |
| 3. Grounded Research Interfaces | Pending | RES-01..05 | 0% |
| 4. Governed Memory and Knowledge Writes | Complete | APR-01..06 | 100% |
| 5. Admin Dashboard | Pending | DASH-01..05 | 0% |
| 6. Safe VPS Development Deployment | Pending | DEP-01..03 | 0% |
