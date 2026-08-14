# Phase 2 Research: Single-Admin Authentication

## Executive Summary

Phase 2 ships single-admin authentication for the LangChain Research Orchestrator. When auth storage (PostgreSQL) is empty, the service bootstraps exactly one admin account using `ADMIN_EMAIL` and `ADMIN_PASSWORD_HASH` from environment settings. Public signup is forbidden. Authenticated access uses short-lived JWT access tokens and rotating refresh session tokens stored in `HttpOnly`, `Secure`, `SameSite=Strict` cookies. Redis tracks session revocation and login rate limiting.

## Key Requirements & Scope

- **AUTH-01:** Bootstrap single admin from `ADMIN_EMAIL` and `ADMIN_PASSWORD_HASH` when auth DB is empty; zero public signup endpoints.
- **AUTH-02:** Login with email + Argon2id password verification; issues short-lived access JWT + rotating refresh cookie.
- **AUTH-03:** Protected routes (REST, Dashboard, MCP) reject unauthenticated, expired, or revoked sessions.
- **AUTH-04:** Logout revokes session; login attempts rate-limited (Redis) and audit-logged (Postgres + structured JSON logs).

## Recommended Plan Breakdown

1. **Plan 01: Database Models & Alembic Migration (AUTH-01, AUTH-04)**
   - Database schema: `users`, `refresh_sessions`, `audit_logs`.
   - Async SQLAlchemy models + Alembic migration.
   - Admin bootstrapper logic on application startup (lifespan).

2. **Plan 02: Core Auth Primitives (Argon2id, JWT, Redis Session Store) (AUTH-02, AUTH-03, AUTH-04)**
   - Password verification via `pwdlib[argon2]`.
   - Access token JWT signing and verification via `PyJWT`.
   - Redis-backed session tracking and revocation storage.
   - Rate limiting helper for login attempts.

3. **Plan 03: Auth API Endpoints & Cookie Handling (AUTH-01, AUTH-02, AUTH-04)**
   - `POST /api/v1/auth/login` (rate limited, sets cookies/returns payload).
   - `POST /api/v1/auth/refresh` (cookie-based rotation).
   - `POST /api/v1/auth/logout` (revokes session, clears cookies).
   - `GET /api/v1/auth/me` (current admin info).
   - Audit logging for auth events.

4. **Plan 04: Security Middleware & Route Protection (AUTH-03)**
   - FastAPI dependencies / middleware for protecting REST routes, MCP endpoint, and dashboard endpoints.
   - Automated tests for unauthenticated/expired/revoked session rejection.
