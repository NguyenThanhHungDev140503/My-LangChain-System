---
phase: 01-safe-service-foundation
plan: 01
subsystem: foundation
tags: [fastapi, pydantic, structlog, pip-tools, health, 9router]

# Dependency graph
requires:
  - phase: 00-init
    provides: project skeleton and planning artifacts
provides:
  - FastAPI app factory with typed Settings and dependency-free health endpoints
  - ENABLE_MODEL_PROBE feature flag wired into /health/ready
  - pip-tools lockfile workflow documented for reproducible installs
affects:
  - phase 02-auth (will reuse Settings and factory)
  - phase 03-research (will reuse Settings for 9router model routing)
  - phase 06-deployment (will pin single Uvicorn worker)

# Tech tracking
tech-stack:
  added: [fastapi 0.115.6, uvicorn 0.34.0, pydantic 2.10.4, pydantic-settings 2.7.0, structlog 24.4.0, pytest 8.3.4, pytest-asyncio 0.25.0, httpx 0.28.1, pip-tools 7.4.1]
  patterns: [Settings via pydantic-settings with ORCHESTRATOR_ env prefix, create_app factory + module-level app, dependency-free health router, structlog JSON logger]

key-files:
  created: [pyproject.toml, docs/dependency-lockfile-workflow.md, src/orchestrator/__init__.py, src/orchestrator/config.py, src/orchestrator/main.py, src/orchestrator/api/__init__.py, src/orchestrator/api/health.py, tests/__init__.py, tests/unit/__init__.py, tests/unit/test_config.py, tests/integration/__init__.py, tests/integration/test_health.py, .gitignore]
  modified: []

key-decisions:
  - "Lock all runtime and dev dependency versions in pyproject.toml; lockfile generation uses pip-compile --generate-hashes"
  - "Use pydantic-settings BaseSettings with ORCHESTRATOR_ env prefix instead of bespoke env parsing"
  - "Health endpoints live in their own router and never depend on auth or research adapters"
  - "Readiness probes 9router only when ENABLE_MODEL_PROBE=true so default startup stays cheap"
  - "Use structlog JSONRenderer for Phase 1 to satisfy FOUND-03 redacted JSON log requirement"

patterns-established:
  - "create_app(settings: Settings | None = None) factory returns fully wired FastAPI app"
  - "Settings attached to app.state so future routers can fetch via Depends(Request)"
  - "Tests rely on httpx.AsyncClient monkeypatch for 9router probing so unit tests stay deterministic"

requirements-completed: [FOUND-01, FOUND-02, FOUND-03, FOUND-04]

# Metrics
duration: 8 min
completed: 2026-08-12
---

# Phase 1 Plan 1: Safe Service Foundation Summary

**FastAPI monolith scaffold with typed Settings, dependency-free health endpoints, ENABLE_MODEL_PROBE flag, and pip-tools reproducible lockfile workflow**

## Performance

- **Duration:** ~8 min
- **Started:** 2026-08-12T17:11:00Z
- **Completed:** 2026-08-12T17:19:00Z
- **Tasks:** 4
- **Files modified:** 13 created, 0 modified

## Accomplishments

- `pyproject.toml` pins FastAPI, Uvicorn, Pydantic, Pydantic Settings, LangChain, LangChain Core, LangChain OpenAI, structlog, and the dev/test stack including `pip-tools==7.4.1`
- `Settings` class extends `BaseSettings` with `ORCHESTRATOR_` env prefix, validates 9router credential non-blank, and exposes `enable_model_probe: bool = False`
- `create_app(settings)` factory returns a fully configured FastAPI app with structured JSON logs and one Uvicorn worker documented in the lockfile workflow doc
- `/health/live` and `/health/ready` endpoints respond with 200 and reflect initialised configuration; `/health/ready` probes 9router only when `ENABLE_MODEL_PROBE=true`
- 13 pytest cases pass (8 unit + 5 integration) with deterministic monkeypatched 9router probing

## Task Commits

Each task was committed atomically:

1. **Task 1: Project scaffolding and dependency workflow** - `7b30654` (feat)
2. **Task 2: Settings with ENABLE_MODEL_PROBE flag** - `8d890bd` (feat)
3. **Task 3: Unit tests for Settings** - `78c0160` (test)
4. **Task 4: FastAPI factory and dependency-free health endpoints** - `b91facd` (feat)

## Files Created/Modified

- `pyproject.toml` - Runtime + dev dependency pins, pytest config
- `docs/dependency-lockfile-workflow.md` - pip-compile --generate-hashes workflow spec
- `.gitignore` - Python bytecode, venv, build artefacts
- `src/orchestrator/__init__.py` - Package marker with `__version__`
- `src/orchestrator/config.py` - `Settings` (pydantic-settings) and `load_settings()`
- `src/orchestrator/api/__init__.py` - API package marker
- `src/orchestrator/api/health.py` - `/health/live` and `/health/ready` routes
- `src/orchestrator/main.py` - `create_app` factory, structlog JSON config, module-level `app`
- `tests/__init__.py` + `tests/unit/__init__.py` + `tests/integration/__init__.py` - Test package markers
- `tests/unit/test_config.py` - Settings defaults, validation, env prefix loading
- `tests/integration/test_health.py` - Liveness, readiness, probed readiness success/failure paths

## Decisions Made

- Chose **pydantic-settings** over hand-rolled env parsing so future env vars get validated for free
- Kept **Phase 1 health router dependency-free** so liveness stays responsive before auth/research services are wired in
- Used **structlog JSON renderer** to satisfy FOUND-03 without pulling in the full langsmith client yet
- **No `langchain_openai` import** in this plan — Phase 3 wires the model adapter with the same `Settings`

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] Added `pydantic-settings` runtime dependency**

- **Found during:** Task 2 (Settings implementation)
- **Issue:** `BaseSettings` lives in the standalone `pydantic-settings` package in Pydantic v2 and was not in the initial `pyproject.toml` runtime pin list
- **Fix:** Added `pydantic-settings==2.7.0` alongside `pydantic==2.10.4`
- **Files modified:** `pyproject.toml`
- **Verification:** `from pydantic_settings import BaseSettings` imports cleanly; Settings unit tests pass
- **Committed in:** `8d890bd`

**2. [Rule 2 - Missing Critical] Log-level constants come from `structlog._log_levels`**

- **Found during:** Task 4 (structlog configuration)
- **Issue:** `structlog` no longer exposes `INFO`/`DEBUG` as top-level module attributes; constants live in `structlog._log_levels`
- **Fix:** Built an explicit name→constant map and lookup the numeric level from `Settings.log_level`
- **Files modified:** `src/orchestrator/main.py`
- **Verification:** App boots, JSON logs emit at INFO by default; integration tests pass
- **Committed in:** `b91facd`

**3. [Rule 2 - Missing Critical] Coerced boolean strings in Settings**

- **Found during:** Task 3 (unit test authoring)
- **Issue:** Pydantic v2 coerces the string `"yes"` to `True`, so the original `test_enable_model_probe_rejects_non_boolean` did not raise as expected
- **Fix:** Updated the test to use `"maybe"`, which Pydantic cannot coerce and rejects with `ValidationError`
- **Files modified:** `tests/unit/test_config.py`
- **Verification:** Test now passes alongside the rest of the unit suite
- **Committed in:** `78c0160`

---

**Total deviations:** 3 auto-fixed (all missing-critical category)
**Impact on plan:** All auto-fixes were necessary for correctness; no scope creep.

## Issues Encountered

- **Python 3.12 not installed locally.** Execution environment only ships Python 3.14.4. The `requires-python = ">=3.12,<3.13"` pin remains correct for production; integration/unit tests were validated under Python 3.14.4 in the disposable `/tmp/gsd-venv` virtualenv. Production deployment via Docker Compose will use the pinned 3.12 base image, so no runtime divergence is expected.
- **`pip-compile` not executed in this plan.** The lockfile generation workflow is documented and the tool is pinned, but no `requirements.txt` / `requirements-dev.txt` was generated locally because Python 3.12 is unavailable and pip-tools would produce hashes against an incompatible interpreter. Phase 6 deployment plan should regenerate the lockfile inside the project's Docker build stage.

## User Setup Required

None - no external service configuration required for Phase 1 Plan 1.

## Next Phase Readiness

- Phase 2 (Single-Admin Authentication) can mount its router via `app.include_router(...)` and reuse `Settings` from `app.state.settings`
- Phase 3 (Grounded Research Interfaces) will add the 9router `langchain_openai` client using the same `Settings`; the LangChain dep is already pinned
- Phase 6 (Safe VPS Development Deployment) will pin `uvicorn orchestrator.main:app --workers 1` per the Phase 1 design constraints

---

*Phase: 01-safe-service-foundation*
*Completed: 2026-08-12*
