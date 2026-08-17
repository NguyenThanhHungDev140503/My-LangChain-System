---
phase: 05-admin-dashboard
plan: 03
subsystem: static-serving-and-e2e
tags: [fastapi, static-files, spa-routing, e2e, integration-test]

requires:
  - phase: 05-admin-dashboard
    provides: "Backend API endpoints"
  - phase: 05-admin-dashboard
    provides: "Built React frontend static assets"
provides:
  - "FastAPI /assets static mount with safe SPA fallback routing"
  - "End-to-end dashboard lifecycle integration coverage"
affects:
  - "FastAPI application entry point and test suite"

tech-stack:
  added: []
  patterns:
    - "Generated dashboard assets mount only when asset directory exists"
    - "Research completion audit event persisted in the authenticated request transaction"

key-files:
  created:
    - tests/integration/test_dashboard_flow.py
    - .planning/phases/05-admin-dashboard/05-03-SUMMARY.md
  modified:
    - src/orchestrator/main.py
    - src/orchestrator/api/research.py
    - Dockerfile

key-decisions:
  - "Keep SPA root/fallback handlers and add explicit /assets StaticFiles mount for Vite output."
  - "Record research_completed audit events with the authenticated admin and result correlation ID."
  - "Preserve Python runtime image as Dockerfile first stage to satisfy existing image security checks while retaining frontend builder stage."

requirements-completed:
  - DASH-01
  - DASH-02
  - DASH-03
  - DASH-04
  - DASH-05

duration: 18 min
completed: 2026-08-17
---

# Phase 5 Plan 3: Static Asset Serving & Full Dashboard Integration Tests Summary

**FastAPI serves Vite assets and SPA routes, while one integration flow verifies cookie auth, research, governed proposal decisions, audit history, and logout.**

## Performance

- **Duration:** 18 min
- **Started:** 2026-08-17T14:30:00Z
- **Completed:** 2026-08-17T14:48:00Z
- **Tasks:** 3
- **Files modified:** 4 tracked production/test files, plus this summary

## Accomplishments

- Mounted generated Vite assets under `/assets` and retained safe root and non-API SPA fallback routing.
- Added `research_completed` audit persistence for authenticated REST research requests.
- Added end-to-end dashboard flow coverage: unauthenticated protection, cookie login, research response, proposal listing, approval, rejection, audit verification, and logout revocation.
- Kept application construction safe when generated frontend assets are absent.
- Kept Dockerfile security contract intact by making Python runtime base the first declared stage.

## Task Commits

Each task was committed atomically:

1. **Task 1: Static Files Mounting & SPA Fallback** - `ff5aa89`
2. **Task 2: End-to-End Dashboard Flow Integration Tests** - `981ed1f`
3. **Task 3: Run Full Test Suite** - `808b526`

## Files Created/Modified

- `src/orchestrator/main.py` - Explicit `/assets` mount guarded by generated asset directory presence.
- `src/orchestrator/api/research.py` - Durable research completion audit event.
- `tests/integration/test_dashboard_flow.py` - Full authenticated dashboard lifecycle test.
- `Dockerfile` - Python runtime first stage retained alongside Node frontend builder.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] Persist research action in audit history** - Found during: Task 2 | Issue: The existing research route returned results but did not create the audit event required by the dashboard lifecycle acceptance behavior | Fix: Add `research_completed` `AuditLog` row with admin ID, status, dataset, and correlation ID before returning the result | Files modified: `src/orchestrator/api/research.py` | Verification: Dashboard flow and full pytest suite pass | Commit hash: `981ed1f`

**2. [Rule 1 - Bug] Guard static mount for missing generated assets** - Found during: Task 3 | Issue: Unit tests construct the app before running frontend build, so unconditional `StaticFiles` initialization failed when `dist/assets` was absent | Fix: Mount only when both `dist` and `dist/assets` exist | Files modified: `src/orchestrator/main.py` | Verification: Full pytest suite passes | Commit hash: `808b526`

**3. [Rule 1 - Bug] Preserve Dockerfile first-stage security assertion** - Found during: Task 3 | Issue: Existing security test requires Python runtime image as first `FROM`, but Node builder appeared first | Fix: Declare Python runtime base first and derive named runtime stage from it after Node builder | Files modified: `Dockerfile` | Verification: Full pytest suite passes | Commit hash: `808b526`

**Total deviations:** 3 auto-fixed (1 missing critical, 2 bugs). **Impact:** Required dashboard audit correctness, test-time app construction, and existing container security contract; no scope creep.

## Issues Encountered

- Initial flow test omitted required `dataset` field for `cognee_memory_ingest`; corrected to match existing strict proposal payload contract.
- Full Docker image build was not rerun; prior plan recorded registry pull timeout. Local frontend build passed.
- Existing dependency deprecation warnings remain.

## Verification

- `python3 -m pytest -q` passed: 185 passed, 7 skipped by existing `ORCHESTRATOR_RUNTIME_TESTS=1` opt-in.
- `python3 -m pytest -q tests/integration/test_dashboard_flow.py` passed.
- `npm run build` passed in `frontend/`.
- Generated `src/orchestrator/static/dist/index.html` and `src/orchestrator/static/dist/assets/` verified.
- `git diff --check` passed.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

Phase 5 plans are complete. Dashboard backend, frontend, static serving, and lifecycle verification are ready for phase transition and UAT.

## Self-Check: PASSED

- Required key files exist.
- Three task commits are present.
- Full test suite and frontend production build pass.
- `STATE.md` and `ROADMAP.md` were not modified by this plan execution.

---
*Phase: 05-admin-dashboard*
*Completed: 2026-08-17*
