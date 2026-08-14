---
phase: 02-single-admin-authentication
plan: 04
subsystem: auth-middleware
tags: [fastapi, middleware, dependencies, route-protection, mcp]

requires:
  - phase: 02-single-admin-authentication
    plan: 03
    provides: "Auth REST API endpoints and session verification"
provides:
  - "FastAPI security dependency for requiring authenticated admin user"
  - "Protection for future REST, MCP, and Dashboard routes"
  - "Comprehensive automated test suite for session enforcement"
affects:
  - "Route protection and middleware across the application"

key-files:
  created:
    - src/orchestrator/api/dependencies.py
  modified:
    - tests/integration/test_auth.py

requirements-completed:
  - AUTH-03
---

# Phase 2 Plan 4: Route Security Dependency & Session Enforcement

**Implement authentication dependencies to reject unauthenticated, expired, or revoked sessions across API routes.**

## Tasks

1. **Task 1: Auth Security Dependencies**
   - Implement `get_current_admin_user` dependency in `src/orchestrator/api/dependencies.py`.
   - Extracts JWT from `Authorization: Bearer <token>` header or access cookie.
   - Validates JWT signature, expiration, and active Redis session.
2. **Task 2: Protected Dummy/Test Routes**
   - Apply auth dependency to protected route group.
3. **Task 3: Integration & Security Tests**
   - Assert 401 Unauthorized for missing token, invalid JWT signature, expired JWT, or revoked session.
   - Assert public endpoints (`/health/live`, `/health/ready`) remain publicly accessible without auth headers.
