# Phase 5: Admin Dashboard - Context

**Gathered:** 2026-08-17
**Status:** Ready for planning

<domain>
## Phase Boundary

Phase 5 implements the Admin Dashboard single-page web interface (SPA) that enables the single administrator to:
- Authenticate and manage sessions securely via HttpOnly/SameSite cookies (no bearer tokens in localStorage).
- Submit bounded research queries, view structured answers, inspect citations with excerpts, and evaluate uncertainty warnings.
- Manage the governed write proposal queue: inspect canonical hashes, payloads, reasons, approve or reject with mandatory reasons.
- View system audit history and health status.
- Operate reliably over Cloudflare Quick Tunnel using HTTP polling (no SSE/WebSocket dependencies).

CodeBadger research integration and async queue workers remain out of scope for Phase 5.

</domain>

<decisions>
## Implementation Decisions

### 1. Frontend Architecture & Tech Stack
- **D-01:** Tech stack: React + TypeScript + Vite + Tailwind CSS + Lucide Icons inside `frontend/` directory.
- **D-02:** Build artifacts: Vite builds to `src/orchestrator/static/dist` so FastAPI packages and serves them directly in production/Docker.
- **D-03:** Development mode: Vite dev server with proxy to backend `/api/v1` and `/health`.

### 2. Authentication & Session Management
- **D-04:** Strict cookie-only authentication (`access_token` and `refresh_token` in `HttpOnly`, `SameSite=Strict`, `Secure` cookies).
- **D-05:** Zero access tokens stored in `localStorage` or `sessionStorage` (satisfying DASH-01).
- **D-06:** Auth backend endpoints:
  - `POST /api/v1/auth/login`: verifies password via Argon2id, sets HttpOnly cookies, logs audit event.
  - `POST /api/v1/auth/refresh`: rotates refresh session in Redis/DB and updates cookies.
  - `POST /api/v1/auth/logout`: revokes session in Redis/DB, clears cookies, logs audit event.
  - `GET /api/v1/auth/me`: retrieves authenticated admin profile.

### 3. Real-Time Sync & Cloudflare Quick Tunnel Compatibility
- **D-07:** Polling mechanism: Interval polling via standard HTTP GET (default 5s for active Proposal Queue, paused when tab is in background).
- **D-08:** Zero SSE or WebSocket dependencies to prevent connection drops or proxy buffering under Cloudflare Quick Tunnel (satisfying DASH-05).

### 4. Research & Proposal UI Capabilities
- **D-09:** Research View:
  - Query prompt input with clear parameters.
  - Formatted Markdown rendering of answers.
  - Uncertainty alert banner highlighting degraded retrieval dependencies or missing context.
  - Citation list drawer/popover displaying source system (LightRAG/Cognee), source URI/ID, excerpt, and retrieval metadata.
  - Export: Copy Markdown and Export JSON buttons for research outcomes.
- **D-10:** Proposals View:
  - Pending queue badge and status filter (pending, approved, rejected, executed, failed, expired).
  - Proposal detail inspection showing SHA-256 canonical hash, action type, evidence, and raw payload preview.
  - Approve action with optional note.
  - Reject action with mandatory text reason dialog.
- **D-11:** Audit Log & System Health View:
  - `GET /api/v1/audit` endpoint providing paginated audit records with event-type filtering.
  - Audit tab displaying chronological history (logins, research queries, proposal decisions, and mutation outcomes).
  - Health badge showing `/health/live` and `/health/ready` status.

### Claude's Discretion
- Exact layout spacing, color palettes (Tailwind CSS slate/indigo dark/light themes), and icon choices.
- Specific component file decomposition in `frontend/src/`.
- Toast notifications and modal animation styles.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Phase and Product Scope
- `.planning/ROADMAP.md` — Phase 5 goal, requirements (DASH-01..DASH-05), and success criteria.
- `.planning/REQUIREMENTS.md` — Dashboard requirement definitions.
- `.planning/PROJECT.md` — Core architectural constraints (9router only, reviewable writes, secure sessions).
- `docs/superpowers/specs/2026-08-17-phase-5-admin-dashboard-design.md` — Phase 5 design specification.

### Existing Service Patterns & Endpoints
- `src/orchestrator/api/dependencies.py` — `get_current_admin_user` supporting cookie and header auth.
- `src/orchestrator/api/proposals.py` — Existing proposal listing, detail, approve, and reject REST routes.
- `src/orchestrator/api/research.py` — Existing research execution REST route.
- `src/orchestrator/core/security.py` — JWT token generation & verification.
- `src/orchestrator/core/session_store.py` — Redis session tracking and revocation.
- `src/orchestrator/db/models.py` — `User`, `RefreshSession`, `Proposal`, `AuditEvent` models.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `get_current_admin_user`: Already checks `request.cookies.get("access_token")`.
- `ProposalService`: Provides full CRUD and atomic locking logic for proposals.
- `ResearchService`: Returns structured `ResearchResponse` contract with `citations` and `uncertainty`.
- `AuditEvent`: PostgreSQL table logging all system events.

### Integration Points
- Add `src/orchestrator/api/auth.py` for `/api/v1/auth/*` routes.
- Add `src/orchestrator/api/audit.py` for `/api/v1/audit` route.
- Mount `StaticFiles` in `src/orchestrator/main.py` pointing to `src/orchestrator/static/dist`.
- Implement React SPA in `frontend/` directory.

</code_context>

<specifics>
## Specific Ideas

- Polling interval set to 5 seconds for proposals queue.
- Research results offer 1-click Copy Markdown and Export JSON buttons.
- Build output path fixed to `src/orchestrator/static/dist`.

</specifics>

<deferred>
## Deferred Ideas

- WebSockets or Server-Sent Events for real-time streaming (v2 / named Cloudflare tunnels only).
- Multi-user RBAC or client accounts (v2).
- Dark/light mode theme toggle customization persistence.

</deferred>

---

*Phase: 05-admin-dashboard*
*Context gathered: 2026-08-17*
