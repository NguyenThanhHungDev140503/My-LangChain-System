---
phase: 02-single-admin-authentication
plan: 03
subsystem: auth-api
tags: [fastapi, rest, cookies, authentication, login, logout, refresh]

requires:
  - phase: 02-single-admin-authentication
    plan: 02
    provides: "Security primitives, JWT, Redis session store, rate limiting"
provides:
  - "REST endpoints: POST /api/v1/auth/login, POST /api/v1/auth/refresh, POST /api/v1/auth/logout, GET /api/v1/auth/me"
  - "Secure HttpOnly, Secure, SameSite=Strict cookie handling"
  - "Audit logging for authentication events"
affects:
  - "Auth API routes"

key-files:
  created:
    - src/orchestrator/api/auth.py
    - src/orchestrator/services/audit.py
  modified:
    - src/orchestrator/main.py

requirements-completed:
  - AUTH-02
  - AUTH-04
---

# Phase 2 Plan 3: Auth REST Endpoints & Audit Logging

**Ship login, refresh, logout, and me REST endpoints with secure cookie management and audit logging.**

## Tasks

1. **Task 1: Audit Logging Service**
   - Create `AuditService` to log auth events (login_success, login_failure, logout, refresh) to Postgres `audit_logs` and structured JSON logs.
2. **Task 2: Login Endpoint**
   - `POST /api/v1/auth/login`: verify rate limit, check credentials via Argon2id, create access JWT and refresh session, set `HttpOnly` refresh cookie, log audit event.
3. **Task 3: Refresh & Logout Endpoints**
   - `POST /api/v1/auth/refresh`: validate refresh cookie, rotate refresh token in Redis/DB, update cookie, issue new access JWT.
   - `POST /api/v1/auth/logout`: revoke session in Redis, clear cookie, log audit event.
   - `GET /api/v1/auth/me`: return authenticated user info.
4. **Task 4: Integration Tests**
   - Test login success/failure, rate limit triggering, cookie options (`HttpOnly`, `SameSite=Strict`), refresh rotation, and logout cleanup.
