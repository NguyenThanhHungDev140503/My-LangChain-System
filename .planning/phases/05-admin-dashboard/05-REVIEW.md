---
phase: 05-admin-dashboard
reviewed_scope: "Phase 5 dashboard backend, frontend, static serving, and integration tests"
depth: standard
status: approved
---

# Phase 5 Code Review

## Findings

### Closed: SPA fallback permits path traversal

- **Location:** `src/orchestrator/main.py:190-195`
- **Impact:** A crafted non-API path containing encoded traversal segments can make `static_dist / path` resolve to a file outside `static/dist`. The check only tests lexical parent membership, then `FileResponse` follows the path. This can disclose any readable file available to the service account.
- **Fix:** Resolve both candidate and static root, then serve the candidate only when the resolved candidate is inside the resolved static root. Reject traversal before `FileResponse`; retain SPA fallback for safe paths.
- **Evidence:** `src/orchestrator/main.py` resolves static root and candidate before containment checking. Regression test verifies outside symlink content is not served.
- **Severity:** High, closed

### Closed: Refresh-token rotation is raceable

- **Location:** `src/orchestrator/api/auth.py:119-127`
- **Impact:** Refresh validation reads the row without `SELECT ... FOR UPDATE`, then marks it revoked. Concurrent refresh requests using the same token can both observe `is_revoked = false` before either transaction commits and both receive replacement sessions. This weakens one-time refresh-token replay protection.
- **Fix:** Lock the `RefreshSession` row during validation (`with_for_update()` on the database path), and ensure the revoked-state update and replacement-session creation commit atomically. Add a concurrent refresh regression test asserting one request succeeds and the other returns `401`.
- **Evidence:** `src/orchestrator/api/auth.py` uses `with_for_update()` during refresh validation. Fresh full-suite verification includes the original-token reuse regression, which returns `401`. No separate concurrent-request test is present; this is recorded as a test coverage limitation, not an implementation finding.
- **Severity:** High, closed

### Closed: Unknown API GET routes return dashboard HTML

- **Location:** `src/orchestrator/main.py:190-195`
- **Impact:** The catch-all route handles every unmatched path after registered routes. An unknown `GET /api/...` therefore returns `index.html` with a successful response instead of an API `404`. Clients, monitoring, and proxies can misclassify missing API endpoints as valid dashboard responses.
- **Fix:** Exclude `/api/`, `/health/`, `/internal/`, and `/mcp/` paths from SPA fallback, or scope the fallback to dashboard routes and return `404` for unmatched API paths. Add an integration assertion for an unknown API route.
- **Evidence:** Service prefixes return `404`; regression test verifies unknown API routes do not receive dashboard HTML.
- **Severity:** Medium, closed

## Quality Notes

- Frontend production build passed with `npm run build`.
- Dashboard lifecycle integration test passed with `python3 -m pytest -q tests/integration/test_dashboard_flow.py`.
- Fresh full suite passed: 187 passed, 7 skipped.
- Fresh frontend production build passed with `npm run build`.
- Fresh `git diff --check` passed.
- Fresh source/test inspection confirms cookie-only auth, no browser token storage, request/response polling, path containment, and unknown API `404` behavior.
- Full Docker image build remains unverified because prior registry image pull timed out; rerun before release.
- Gap-closure commits: `135a198`, `9355bf9`.

## Status

**Approved for local verification.** All three findings have fixes. Path traversal and unknown API routing have regression tests; refresh-token single-use has sequential reuse coverage plus row-lock implementation evidence, but no standalone concurrent-request test exists. Docker image build remains unverified because registry access remains unavailable.
