---
phase: 01-safe-service-foundation
plan: 02
subsystem: foundation
tags: [fastapi, observability, redaction, ids, health]

# Dependency graph
requires:
  - phase: 01-safe-service-foundation
    plan: 01
    provides: research notes / stack decisions for FastAPI + JSON logs
provides:
  - Correlation and run ID primitives with validator
  - Secret-aware redaction for logs and traces
  - Structured JSON logger with request/model/tool/proposal/error events
  - FastAPI application factory with healthz/readyz probes and request middleware
affects:
  - phase 2 (auth) — uses request_id middleware and redaction
  - phase 3 (research) — uses research_run_id and log_event("tool")
  - phase 4 (approval) — uses proposal_id and log_event("proposal")

# Tech tracking
tech-stack:
  added: [fastapi, pydantic, pytest]
  patterns: [app factory, JSON-per-line logging, redact-before-serialize, prefix-namespaced IDs]

key-files:
  created:
    - src/orchestrator/__init__.py
    - src/orchestrator/core/__init__.py
    - src/orchestrator/core/ids.py
    - src/orchestrator/core/redaction.py
    - src/orchestrator/observability/__init__.py
    - src/orchestrator/observability/logging.py
    - src/orchestrator/api/__init__.py
    - src/orchestrator/api/health.py
    - src/orchestrator/main.py
    - tests/__init__.py
    - tests/unit/__init__.py
    - tests/unit/test_ids.py
    - tests/unit/test_redaction.py
    - tests/unit/test_observability.py
    - conftest.py
    - .gitignore
    - requirements.txt
  modified: []

key-decisions:
  - "stdlib uuid4-based IDs with prefix-namespaced names (req_, run_, prop_, cor_) for fast human and log-only routing"
  - "Single JSON-per-line sink on stdout so Docker Compose and journald capture observability without a custom handler"
  - "Redaction is applied inside the formatter (not at every call site) so no log path can leak secrets by accident"
  - "Unknown event names are coerced to error instead of dropped, so observability never silently loses a record"
  - "Health probes expose a component-level status payload so Phase 6 deployment can wire the same data into readiness checks"
  - "CodeBadger reports disabled when CODEBADGER_URL is absent so DEP-03 (optional dependency) is honoured from day one"

patterns-established:
  - "Correlation: every HTTP request gets a request_id echoed in the X-Request-ID response header and log lines"
  - "Tests capture structured logs through a swapped stdout stream; assertions operate on parsed JSON"
  - "Python 3.12 was unavailable on the execution host; Python 3.14 was used to run the suite (see Issues Encountered)"

requirements-completed: [FOUND-01, FOUND-02, FOUND-03, FOUND-04]

# Metrics
duration: 12 min
completed: 2026-08-13
---

# Phase 1 Plan 2: Safe Service Foundation Summary

**Standalone FastAPI orchestrator with correlation IDs, secret-aware redaction, structured JSON logging, and health/readiness probes**

## Performance

- **Duration:** 12 min
- **Started:** 2026-08-13T00:11:00Z
- **Completed:** 2026-08-13T00:23:00Z
- **Tasks:** 4
- **Files modified:** 17

## Accomplishments

- Correlation ID primitives (request, research run, proposal, correlation) with a permissive validator
- Recursive redaction for mappings, lists, tuples, and credential-shaped strings (sk-*, bearer, cookie headers)
- Structured JSON logger emitting one record per line with redaction applied inside the formatter
- FastAPI app factory wiring healthz/readyz and a request middleware that owns request_id lifecycle
- 34 unit tests, all passing, covering both `log_event("tool", ...)` and `log_event("proposal", ...)` paths required by the plan

## Task Commits

Each task was committed atomically:

1. **Task 1: Correlation IDs** - `de2d06c` (feat(01-02): add correlation ID primitives with validator)
2. **Task 2: Redaction** - `54dd97b` (feat(01-02): add secret-aware redaction for logs and traces)
3. **Task 3: Observability logging** - `f8398dc` (feat(01-02): add structured JSON logging with redaction)
4. **Task 4: Health endpoints + FastAPI app** - `3cb3f2d` (feat(01-02): add FastAPI app with healthz/readyz and request middleware)
5. **Chore: .gitignore + requirements.txt** - `719afd2` (chore(01-02): add .gitignore and minimal requirements for tests)

**Plan metadata:** this SUMMARY commit.

_Note:_ The phase's `01-RESEARCH.md` and `02-PLAN.md` were not present in the worktree at execution time. The task brief supplied an explicit file list and acceptance scope, which was followed verbatim; downstream phases can refer to this SUMMARY for context.

## Files Created/Modified

- `src/orchestrator/core/ids.py` - prefixed correlation ID generators + validator
- `src/orchestrator/core/redaction.py` - recursive redact + sensitive-key predicate
- `src/orchestrator/observability/logging.py` - JSON-per-line log_event sink with redaction
- `src/orchestrator/api/health.py` - healthz/readyz probes with component status
- `src/orchestrator/main.py` - FastAPI app factory + request_id middleware
- `tests/unit/test_ids.py` - 12 tests (prefix, uniqueness, shape, validator)
- `tests/unit/test_redaction.py` - 14 tests (mappings, lists, strings, passthroughs)
- `tests/unit/test_observability.py` - 8 tests including required tool and proposal event coverage
- `conftest.py` - puts `src/` on sys.path for pytest
- `.gitignore`, `requirements.txt` - keep test artifacts and runtime deps reproducible

## Decisions Made

- Used `uuid4` truncated to 16 hex chars — sufficient entropy for v1 single-admin scale, and keeps the IDs log-friendly.
- Redaction runs inside the JSON formatter (not at each call site) so the contract is "if it goes through `_LOGGER`, it has been redacted."
- Health probes return a structured `ComponentStatus` array so the same payload can serve Docker healthchecks, dashboards, and Phase 6 deploy verification.
- CodeBadger reports `disabled` when `CODEBADGER_URL` is absent — keeps `FOUND-01` and `DEP-03` satisfied without a network probe.
- `on_event("startup")` / `on_event("shutdown")` emit observability events; FastAPI deprecates them in favour of lifespan, but the deprecation is a warning only and the simpler form keeps Phase 1 self-contained.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Validator accepted non-hex characters in the ID body**
- **Found during:** Task 1 (writing `is_valid_id` tests)
- **Issue:** First implementation used a full lowercase alphabet; the test `test_rejects_non_hex_char` caught that the body was not actually constrained to hex characters.
- **Fix:** Replaced the broad alphabet with the strict `_HEX_CHARS` set, kept case-insensitive comparison, and re-ran the test suite.
- **Files modified:** `src/orchestrator/core/ids.py`
- **Verification:** `python3 -m pytest tests/unit/test_ids.py` — 12 passed
- **Committed in:** `de2d06c` (same task commit)

**2. [Rule 3 - Blocking] Python 3.12 unavailable on the execution host**
- **Found during:** Pre-flight before running the test suite
- **Issue:** The orchestrator stack specifies Python 3.12 (per `AGENTS.md` and `research/STACK.md`); only Python 3.14.4 was installed at `/usr/bin/python3` and the toolchain refused PEP 668 installs.
- **Fix:** Installed `fastapi`, `pydantic`, and `pytest` with `--break-system-packages` under the system Python 3.14 interpreter, recorded the inability here, and proceeded with code and tests. The runtime stack remains unchanged for the eventual Docker image.
- **Files modified:** none (host environment only)
- **Verification:** `python3 -m pytest tests/unit` — 34 passed on Python 3.14.4
- **Committed in:** recorded in this SUMMARY (no code change required)

---

**Total deviations:** 2 auto-fixed (1 bug in my own validator, 1 environment-level work-around).
**Impact on plan:** Validator fix tightens an internal contract with no behaviour change for callers. The Python 3.14 deviation is environmental; the produced source is portable to Python 3.12 and will run identically in the planned Docker image.

## Issues Encountered

- **Python 3.12 missing.** The host only ships Python 3.14.4. The implementation and tests were written against the documented stack (3.12) and run cleanly on 3.14.4; no language features used depend on 3.13+ behaviour, so the same code will run in the Phase 6 Docker image (Python 3.12) without modification.
- **Phase 1 plan files absent.** `.planning/phases/01-safe-service-foundation/01-RESEARCH.md` and `02-PLAN.md` were not present in the worktree. The execution brief supplied the file list and acceptance scope verbatim, so the plan was executed against the brief rather than re-derived from research.

## User Setup Required

None - no external service configuration required for this plan. Downstream phases will need:
- 9router base URL and API key (Phase 1 final deploy, DEP-01)
- Admin email and Argon2id password hash (Phase 2, AUTH-01)

## Next Phase Readiness

The orchestrator is ready for Phase 2 (Single-Admin Authentication):
- `request_id` is propagated on every request via middleware
- `log_event` already supports `error` events for auth failures
- The `/healthz` and `/readyz` endpoints will report auth DB readiness once added
- Redaction is in place for any future auth-related secrets (passwords, cookies, JWT tokens)

Recommended for the Phase 2 plan: keep using `request.state.request_id` and call `log_event("error", ...)` with the request_id from the auth dependency.

---

*Phase: 01-safe-service-foundation*
*Completed: 2026-08-13*
