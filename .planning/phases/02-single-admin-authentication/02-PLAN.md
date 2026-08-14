---
phase: 02-single-admin-authentication
plan: 02
subsystem: auth-core
tags: [security, argon2, jwt, redis, session, rate-limiting]

requires:
  - phase: 02-single-admin-authentication
    plan: 01
    provides: "Database models for users and refresh sessions"
provides:
  - "Password verification using Argon2id"
  - "Access JWT generation and verification"
  - "Redis-backed refresh token rotation and revocation tracking"
  - "Login rate limiter"
affects:
  - "Core security and authentication utilities"

key-files:
  created:
    - src/orchestrator/core/security.py
    - src/orchestrator/core/session_store.py
    - src/orchestrator/core/rate_limit.py
  modified:
    - src/orchestrator/config.py

requirements-completed:
  - AUTH-02
  - AUTH-04
---

# Phase 2 Plan 2: Core Auth Primitives (Argon2id, JWT, Redis Sessions)

**Implement secure password hashing/verification, short-lived access JWTs, Redis session tracking, and rate limiting.**

## Tasks

1. **Task 1: Security Utilities (Argon2id & JWT)**
   - Implement password verification using `pwdlib[argon2]`.
   - Implement `create_access_token` and `verify_access_token` using `PyJWT`.
2. **Task 2: Redis Session Store**
   - Implement `SessionStore` using Redis for storing active/revoked refresh session tokens with TTL.
   - Implement session rotation logic and explicit revocation.
3. **Task 3: Rate Limiting Primitive**
   - Implement login attempt rate limiter using Redis sliding window/fixed window counter.
4. **Task 4: Unit Tests**
   - Test password verification against valid and invalid hashes.
   - Test JWT creation, expiration, and invalid signature rejection.
   - Test Redis session storage, rotation, and revocation.
