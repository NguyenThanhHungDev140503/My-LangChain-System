---
phase: 02-single-admin-authentication
plan: 01
subsystem: auth-db
tags: [database, sqlalchemy, alembic, postgres, bootstrap, admin]

requires:
  - phase: 01-safe-service-foundation
    provides: "Typed Settings & Async Database setup ready"
provides:
  - "PostgreSQL schema & Alembic migration for users, refresh_sessions, and audit_logs"
  - "Bootstrap logic to create initial admin from ADMIN_EMAIL & ADMIN_PASSWORD_HASH when DB is empty"
affects:
  - "Database schema and startup initialization flow"

key-files:
  created:
    - src/orchestrator/db/__init__.py
    - src/orchestrator/db/models.py
    - src/orchestrator/db/session.py
    - src/orchestrator/services/bootstrap.py
    - alembic/env.py
  modified:
    - src/orchestrator/main.py

requirements-completed:
  - AUTH-01
---

# Phase 2 Plan 1: Auth Database Schema & Single-Admin Bootstrap

**Set up PostgreSQL models, Alembic migrations, and startup single-admin bootstrap from environment.**

## Tasks

1. **Task 1: Database Setup & Models**
   - Create SQLAlchemy async engine and sessionmaker.
   - Define `User`, `RefreshSession`, and `AuditLog` models in `src/orchestrator/db/models.py`.
2. **Task 2: Alembic Migrations**
   - Configure Alembic for async SQLAlchemy and generate initial migration for auth tables.
3. **Task 3: Bootstrap Single Admin**
   - Create `bootstrap_admin` service in `src/orchestrator/services/bootstrap.py` checking if `users` table is empty.
   - If empty, insert single admin user using `ADMIN_EMAIL` and `ADMIN_PASSWORD_HASH` from Settings.
   - Wire `bootstrap_admin` into FastAPI lifespan startup.
4. **Task 4: Unit & Integration Tests**
   - Test admin bootstrap idempotency (runs when DB empty, skips when DB populated).
   - Verify no signup endpoint exists in route definitions.
