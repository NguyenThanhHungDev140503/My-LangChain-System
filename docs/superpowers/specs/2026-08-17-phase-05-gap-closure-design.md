# Phase 05 Gap Closure Design

## Goal

Close the three findings recorded in `.planning/phases/05-admin-dashboard/05-VERIFICATION.md` without changing dashboard API behavior beyond returning correct `404` responses for unknown service routes.

## Design

### Safe SPA Fallback

Resolve both the dashboard static root and requested path before checking or serving files. Serve a requested file only when its resolved path is contained by the resolved static root. Otherwise serve `index.html` for safe browser routes. Exclude `/api/`, `/health/`, `/internal/`, and `/mcp/` from the catch-all fallback so unknown service routes return `404`.

### Single-Use Refresh Rotation

Load the refresh-session row with SQLAlchemy `with_for_update()`. Validate expiry, revocation, token hash, and session-store state while the row is locked. Revoke the old row, revoke its store entry, create the replacement row, and commit as one transaction. Add regression coverage proving a rotated token cannot be accepted twice.

### Verification

Add focused integration tests for path traversal, unknown API routing, and refresh-token reuse. Run the focused tests, full Python suite, frontend production build, and `git diff --check`. Docker build remains an environment-dependent verification item if registry access times out.

## Scope

Files expected to change:

- `src/orchestrator/main.py`
- `src/orchestrator/api/auth.py`
- Existing or new integration tests for dashboard/auth behavior
- Gap-closure planning and verification artifacts

No frontend redesign, schema migration, or token-format change.
