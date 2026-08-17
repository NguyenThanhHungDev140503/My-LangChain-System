# Phase 5: Admin Dashboard - Context & Scope

## Requirements Mapping
- **DASH-01**: Admin can use web login page to create and refresh authenticated dashboard session without storing bearer token in browser local storage.
- **DASH-02**: Admin can submit research query and view answer, citations, uncertainty, and request status in dashboard.
- **DASH-03**: Admin can view proposal queue/detail and approve or reject proposal with explicit reason.
- **DASH-04**: Admin can view audit history for login, research, decisions, and mutation outcomes.
- **DASH-05**: Dashboard uses polling-compatible request/response behavior when accessed via Cloudflare Quick Tunnel.

## Architecture Decisions
1. **Frontend**: Single-Page App (React + TypeScript + Vite + Tailwind CSS) in `frontend/` directory. Production build generated into static assets served directly by FastAPI.
2. **Authentication / Session**: Cookie-based authentication (`access_token` and `refresh_token` in `HttpOnly`, `SameSite=Strict`, `Secure` cookies).
3. **Data Fetching / Polling**: Standard HTTP fetch / TanStack Query with configurable polling intervals (e.g. 5-10s) for proposal queue and active research queries. No SSE or WebSockets to maintain Cloudflare Quick Tunnel compatibility.
4. **Backend API Extensions**:
   - `/api/v1/auth/login`, `/api/v1/auth/refresh`, `/api/v1/auth/logout`, `/api/v1/auth/me`.
   - `/api/v1/audit` for listing chronological audit entries.
   - SPA static hosting on `/` and `/assets/*`.
