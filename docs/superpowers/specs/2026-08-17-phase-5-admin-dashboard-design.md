# Design: Phase 5 - Admin Dashboard

## 1. Overview
Admin Dashboard provides single-page interface for single-admin operation:
- Research workflow interface (query submission, structured response rendering, citations, uncertainty, degraded dependencies).
- Governed write proposal queue & detail inspection (immutable hash verification, preview, approve/reject with reason).
- Audit history inspection (logins, research queries, decisions, mutation outcomes).
- Authentication handling (cookie-based login/logout/refresh, no local-storage bearer tokens).
- Cloudflare Quick Tunnel compatible: request/response & interval polling, no SSE/WebSocket requirements.

## 2. Architecture & Tech Stack
- **Frontend Core**: SPA (React + TypeScript + Vite + Tailwind CSS + Lucide Icons).
- **Build & Serve**:
  - Development: Vite dev server with proxy to backend `/api/v1` and `/health`.
  - Production: Vite builds into `src/orchestrator/static/dist` (or `static/`), mounted and served as static files via FastAPI `StaticFiles` and SPA fallback route `/` -> `index.html`.
- **Security & Session**:
  - `access_token` and `refresh_token` stored exclusively in `HttpOnly`, `SameSite=Strict`, `Secure` cookies.
  - No access tokens stored in `localStorage` or `sessionStorage`.
  - CSRF / Same-origin protection.
  - Session refresh on 401 or timer via `/api/v1/auth/refresh`.
- **Real-time / Sync**:
  - Periodic HTTP polling (e.g. 5s/10s interval for pending proposals queue and long-running queries) via standard `fetch` / TanStack Query.
  - Safe for Cloudflare Quick Tunnel buffers and connection drops.

## 3. Backend Endpoints Required
1. **Authentication Routes** (`/api/v1/auth`):
   - `POST /login`: authenticate with email + password, set HttpOnly cookies (`access_token`, `refresh_token`), record audit log.
   - `POST /refresh`: rotate refresh token, update cookies.
   - `POST /logout`: revoke session in Redis & DB, clear cookies.
   - `GET /me`: get current user status, email, role.
2. **Research Routes** (`/api/v1/research`):
   - Already implemented: `POST /api/v1/research`.
3. **Proposals Routes** (`/api/v1/proposals`):
   - Already implemented: `GET /api/v1/proposals`, `GET /api/v1/proposals/{id}`, `POST /api/v1/proposals/{id}/approve`, `POST /api/v1/proposals/{id}/reject`.
4. **Audit Log Routes** (`/api/v1/audit`):
   - `GET /api/v1/audit`: list audit logs with pagination and filters (events: login, research, proposal decisions, etc.).
5. **Static & SPA Routing**:
   - `GET /`: returns dashboard `index.html`.
   - `GET /assets/*`: static bundles.
   - SPA fallback for client-side routing.

## 4. UI Components & UX
- **Layout**:
  - Top navigation: System status badge (Health/Ready), current admin email, Logout button.
  - Sidebar / Tabs:
    1. **Research**: Query prompt input, options (system select, depth), formatted Markdown response, Uncertainty alert box, Citation list (with source system, ID, excerpt drawer/popover).
    2. **Proposals**: Pending queue badge counter, Proposal cards/table with action type, target system, created time, canonical hash. Detail modal/drawer showing payload preview, reason, evidence, approve button (optional note), reject button (mandatory reason modal).
    3. **Audit Log**: Chronological event table, event type filter, actor, timestamp, correlation ID, payload diff/details.
    4. **System Health**: Backend live/ready status, 9router model indicator, dependency readiness indicators.

## 5. Testing & Verification
- **Unit Tests**:
  - React component rendering, state handling, API client error handlers.
- **Integration Tests (Backend)**:
  - Auth flow via cookies (`/login`, `/refresh`, `/logout`, `/me`).
  - Audit log query endpoint with pagination and filtering.
  - Static files and SPA fallback routing.
- **E2E / Security Tests**:
  - Verify tokens never leaked into DOM or localStorage.
  - Verify polling behavior and proposal approval/rejection cycle through API client.
