---
phase: 02-single-admin-authentication
plan: 01
subsystem: auth-db
tags: [database, sqlalchemy, alembic, postgres, bootstrap, admin]

requires:
  - phase: 01-safe-service-foundation
    provides: "Typed Settings & Async Database setup ready"
provides:
  - "PostgreSQL schema for users, refresh_sessions, and audit_logs"
  - "Bootstrap logic to create initial admin from ADMIN_EMAIL & ADMIN_PASSWORD_HASH when DB is empty"
affects:
  - "Database schema and startup initialization flow"

key-files:
  created:
    - src/orchestrator/db/__init__.py
    - src/orchestrator/db/models.py
    - src/orchestrator/db/session.py
    - src/orchestrator/services/bootstrap.py
    - tests/unit/test_bootstrap.py
  modified:
    - src/orchestrator/main.py
    - requirements.txt

requirements-completed:
  - AUTH-01
---

# Phase 2 Plan 1 Summary: Auth Database Schema & Single-Admin Bootstrap

**Set up SQLAlchemy models (`User`, `RefreshSession`, `AuditLog`), session/engine helpers, startup single-admin bootstrapper, and unit tests.**

## Accomplishments

1. **SQLAlchemy Models (`src/orchestrator/db/models.py`):**
   - Created `User`, `RefreshSession`, and `AuditLog` models mapped via `sqlalchemy.orm.DeclarativeBase`.
   - Wired relationship cascades and UUID primary keys.

2. **Session and Engine Helpers (`src/orchestrator/db/session.py`):**
   - Created singleton async engine and sessionmaker factories.
   - Built FastAPI `get_db` generator dependency.

3. **Bootstrap Admin Service (`src/orchestrator/services/bootstrap.py`):**
   - Created `bootstrap_admin` checking if `users` table is empty.
   - Bootstraps single admin user from `ADMIN_EMAIL` and `ADMIN_PASSWORD_HASH`.
   - Integrated into FastAPI application lifespan startup.

4. **Unit Tests (`tests/unit/test_bootstrap.py`):**
   - Verified single admin creation on empty DB.
   - Verified idempotency (skips when user already exists).
   - Asserted zero public signup endpoints exist in route table.
