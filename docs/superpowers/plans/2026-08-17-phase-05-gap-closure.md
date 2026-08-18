# Phase 05 Gap Closure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close Phase 05 path traversal, refresh-token rotation race, and unknown API fallback gaps with regression coverage.

**Architecture:** Keep FastAPI routing and cookie auth structure unchanged. Harden the catch-all route with resolved-path containment and service-prefix exclusion. Make refresh-session validation row-locked and transactionally single-use, while tests verify reuse rejection and routing behavior.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy async, pytest, React/Vite build.

## Global Constraints

- Preserve HttpOnly, Secure, SameSite=Strict cookie authentication.
- Do not change token format, frontend behavior, schema, or unrelated APIs.
- Do not expose files outside `src/orchestrator/static/dist`.
- Unknown service routes must return HTTP `404`, not dashboard HTML.

---

### Task 1: Add Regression Tests for Routing and Refresh Reuse

**Files:**
- Modify: `tests/integration/test_dashboard_flow.py`
- Modify: `tests/integration/test_auth_api.py` or the existing auth integration test file discovered by the executor

**Interfaces:**
- Consumes: `create_app`, dashboard static fallback, `/api/v1/auth/refresh`.
- Produces: failing tests that reproduce traversal, unknown API fallback, and refresh-token reuse.

- [ ] **Step 1: Add routing regression assertions**

  Use the existing dashboard app fixture/setup. Assert `GET /api/v1/does-not-exist` returns `404`. Assert a traversal-shaped dashboard request does not return file content outside the static root and returns the SPA shell or `404` according to route handling.

- [ ] **Step 2: Add refresh reuse regression assertion**

  Login once, save the issued refresh cookie, call `/api/v1/auth/refresh` once, then send the original cookie to `/api/v1/auth/refresh` again. Assert first call succeeds and second call returns `401`.

- [ ] **Step 3: Run focused tests and confirm failure**

  Run:

  ```bash
  python3 -m pytest -q tests/integration/test_dashboard_flow.py tests/integration/test_auth_api.py
  ```

  Expected: new traversal/API or refresh regression test fails before implementation.

- [ ] **Step 4: Commit tests**

  ```bash
  git add tests/integration/test_dashboard_flow.py tests/integration/test_auth_api.py
  git commit -m "test(05-gap): cover dashboard security regressions"
  ```

### Task 2: Harden SPA Fallback and Refresh Rotation

**Files:**
- Modify: `src/orchestrator/main.py:181-195`
- Modify: `src/orchestrator/api/auth.py:119-137`

**Interfaces:**
- Consumes: existing FastAPI route registry, `RefreshSession`, `SessionStore`.
- Produces: safe fallback routing and one-time refresh rotation under database transaction locking.

- [ ] **Step 1: Harden fallback path resolution**

  Resolve `static_dist` once. Resolve `static_dist / path` before checking `is_file()`. Serve only if the candidate is within the resolved root. Return `index.html` only for non-service paths. Return `404` for paths beginning with `/api/`, `/health/`, `/internal/`, or `/mcp/`.

- [ ] **Step 2: Lock refresh session row**

  Change the refresh query to `select(RefreshSession).where(...).with_for_update()`. Keep validation and `session.is_revoked = True` in the same transaction. Create replacement session and audit event before the existing commit.

- [ ] **Step 3: Run focused tests**

  ```bash
  python3 -m pytest -q tests/integration/test_dashboard_flow.py tests/integration/test_auth_api.py
  ```

  Expected: all focused tests pass.

- [ ] **Step 4: Commit implementation**

  ```bash
  git add src/orchestrator/main.py src/orchestrator/api/auth.py
  git commit -m "fix(05-gap): harden dashboard routing and refresh rotation"
  ```

### Task 3: Full Verification

**Files:**
- Modify: `.planning/phases/05-admin-dashboard/05-REVIEW.md`
- Modify: `.planning/phases/05-admin-dashboard/05-VERIFICATION.md`

**Interfaces:**
- Consumes: completed implementation and regression tests.
- Produces: updated review/verification evidence and phase completion readiness.

- [ ] **Step 1: Run full Python suite**

  ```bash
  python3 -m pytest -q
  ```

- [ ] **Step 2: Build frontend**

  ```bash
  npm run build
  ```

  Run from `frontend/`.

- [ ] **Step 3: Check diff and security findings**

  ```bash
  git diff --check
  ```

  Confirm all three findings are closed. Document Docker build status if registry access remains unavailable.

- [ ] **Step 4: Commit verification artifacts**

  ```bash
  git add .planning/phases/05-admin-dashboard/05-REVIEW.md .planning/phases/05-admin-dashboard/05-VERIFICATION.md
  git commit -m "docs(05-gap): verify dashboard gap closure"
  ```
