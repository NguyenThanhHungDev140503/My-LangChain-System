---
phase: 01-safe-service-foundation
plan: 03
subsystem: foundation
tags: [langchain-openai, fastapi, pydantic-settings, asyncio, limits, model-probe]

# Dependency graph
requires:
  - phase: 01-safe-service-foundation
    plan: 01
    provides: typed Settings with nine_router_* fields, ENABLE_MODEL_PROBE flag, FastAPI factory
  - phase: 01-safe-service-foundation
    plan: 02
    provides: request_id middleware, structured JSON logging with redaction, /healthz endpoint

provides:
  - Bounded resource primitives (input length guard, concurrency semaphore)
  - Typed error taxonomy (InputTooLargeError, ModelProbeDisabledError, AdapterConstructionError, ModelCallTimeoutError, RequestTimeoutError)
  - Single 9router ChatOpenAI adapter with max_retries=0 and no alternate endpoints
  - Always-registered /internal/model-probe endpoint with stable 503 disabled response and asyncio.timeout(request_timeout_seconds) envelope
  - Adapter wired into FastAPI lifespan; requirements.txt pins langchain-openai

affects:
  - phase 02-auth (will reuse RequestTimeoutError + ModelAdapter from app.state)
  - phase 03-research (the adapter is the only authorised model gateway)
  - phase 06-deployment (model-probe is the readiness check against 9router)

# Tech tracking
tech-stack:
  added: [langchain-openai 0.2.12]
  patterns:
    - "Singleton adapter per process, built in lifespan, stored on app.state.adapter"
    - "Disabled-mode short-circuit before any adapter invocation"
    - "asyncio.timeout(request_timeout_seconds) distinct from per-model timeout"
    - "Redact-by-default through the structured JSON formatter"

key-files:
  created:
    - src/orchestrator/core/limits.py
    - src/orchestrator/core/errors.py
    - src/orchestrator/llm/__init__.py
    - src/orchestrator/llm/adapter.py
    - src/orchestrator/llm/nine_router.py
    - src/orchestrator/api/model_probe.py
    - tests/unit/test_limits.py
    - tests/unit/test_nine_router.py
    - tests/integration/test_model_probe.py
  modified:
    - src/orchestrator/main.py
    - requirements.txt

key-decisions:
  - "9router is the sole LLM gateway — the adapter layer refuses alternate endpoints at construction (no openai_api_base/azure_endpoint/api_base kwargs are forwarded)"
  - "Adapter is constructed once in the FastAPI lifespan and stored on app.state.adapter so the request handler never holds construction logic"
  - "/internal/model-probe is ALWAYS registered; ENABLE_MODEL_PROBE controls behaviour, not registration, so the route exists for Phase 6 readiness probes in all envs"
  - "Disabled mode returns a stable 503 model_probe_disabled body BEFORE the adapter is touched — no log noise, no dependency coupling, no flaky startup"
  - "Enabled mode wraps the call in asyncio.timeout(request_timeout_seconds); the per-model timeout from Settings.model_timeout_seconds is enforced inside the adapter (the two values are distinct)"
  - "log_event does not accept arbitrary kwargs — unsupported keys are folded into detail so the schema stays stable and redaction still runs"

patterns-established:
  - "request envelope timeout and per-model timeout are two separate, named values; do not collapse them"
  - "Adapters live in orchestrator.llm; routes import them, never construct them"
  - "Stable response payloads (e.g. model_probe_disabled) are constants in the route module so tests can reference the exact string"

requirements-completed: [FOUND-01, FOUND-02]

# Metrics
duration: 18 min
completed: 2026-08-12
---

# Phase 1 Plan 3: Safe Service Foundation Summary

**9router ChatOpenAI adapter with single-endpoint invariant, bounded resource primitives, and always-registered /internal/model-probe with stable 503 disabled response**

## Performance

- **Duration:** ~18 min
- **Started:** 2026-08-12T17:27:00Z
- **Completed:** 2026-08-12T17:45:00Z
- **Tasks:** 6
- **Files modified:** 11 created, 2 modified

## Accomplishments

- `core/limits.py` adds `enforce_input_limit` (input length guard) and `RequestConcurrencyLimiter` (semaphore wrapper sized from `Settings.max_concurrent_requests`)
- `core/errors.py` adds typed error categories used by the adapter and the probe route (`InputTooLargeError`, `ModelProbeDisabledError`, `AdapterConstructionError`, `ModelCallTimeoutError`, `RequestTimeoutError`)
- `llm/nine_router.py` + `llm/adapter.py` build a single `ChatOpenAI` against `Settings.nine_router_base_url/api_key/model/max_output_tokens/model_timeout_seconds` with `max_retries=0`; no alternate endpoint kwargs (`openai_api_base`, `azure_endpoint`, `api_base`) are forwarded
- `api/model_probe.py` is **always** registered; disabled mode short-circuits to a stable 503 `model_probe_disabled` before any adapter work; enabled mode wraps the cheap `ainvoke([HumanMessage("ping")])` in `asyncio.timeout(settings.request_timeout_seconds)`, distinct from the per-model budget
- `main.py` lifespan builds the singleton adapter once and stashes it on `app.state.adapter`; the model-probe router is mounted alongside the health router
- `requirements.txt` pins `langchain-openai==0.2.12` matching `pyproject.toml`
- 28 new pytest cases (10 limits + 10 nine_router + 8 model_probe integration), all passing on Python 3.14.4

## Task Commits

Each task was committed atomically:

1. **Task 1: Core limits + errors** - `f441ddf` (feat(01-03): add bounded input/concurrency primitives and error taxonomy)
2. **Task 2: 9router adapter + requirements.txt pin** - `dd50b7f` (feat(01-03): add 9router ChatOpenAI adapter with single-endpoint invariant)
3. **Task 3: Model probe endpoint** - `cf442b7` (feat(01-03): add /internal/model-probe endpoint with bounded timeout)
4. **Task 4: Lifespan wiring + router registration** - `98bee94` (feat(01-03): wire 9router adapter into lifespan and register probe route)
5. **Task 5a: Limits tests** - `9f214fb` (test(01-03): cover core limits (input cap + concurrency semaphore))
6. **Task 5b: Nine router tests** - `97bd980` (test(01-03): cover 9router adapter single-endpoint and retry invariants)
7. **Task 5c: Model probe integration tests** - `6a83f58` (test(01-03): cover /internal/model-probe disabled and bounded-enable paths)
8. **Task 6: log_event kwarg folding fix** - `46c1977` (fix(01-03): fold unsupported log_event kwargs into the detail payload)

**Plan metadata:** this SUMMARY commit.

_Note:_ A separate `chore(01-02): resolve wave 1 merge conflicts and consolidate plan 01/02 source` commit (`dc57548`) precedes plan 03 work; it resolved unresolved merge markers that blocked test collection in this worktree.

## Files Created/Modified

- `src/orchestrator/core/limits.py` - input cap + bounded semaphore
- `src/orchestrator/core/errors.py` - typed error hierarchy
- `src/orchestrator/llm/__init__.py` - re-exports `ModelAdapter`, `NineRouterConfig`, builders
- `src/orchestrator/llm/nine_router.py` - frozen config dataclass + `build_nine_router_config`
- `src/orchestrator/llm/adapter.py` - `ModelAdapter`, `build_adapter`, `_construct_chat` (single sanctioned constructor)
- `src/orchestrator/api/model_probe.py` - `/internal/model-probe` router with disabled/enabled paths
- `src/orchestrator/main.py` - lifespan now builds adapter; probe router registered
- `requirements.txt` - pins `pydantic-settings==2.7.0`, `structlog==24.4.0`, `langchain==0.3.21`, `langchain-core==0.3.55`, `langchain-openai==0.2.12`
- `tests/unit/test_limits.py` - 10 cases
- `tests/unit/test_nine_router.py` - 10 cases (single endpoint, retries=0, timeouts, max_tokens, model name)
- `tests/integration/test_model_probe.py` - 8 cases (always-registered, 503 disabled short-circuit, enabled success, adapter failure normalisation, request_timeout vs model_timeout)

## Decisions Made

- Single adapter construction: `build_adapter(settings)` is the only sanctioned entry point; the constructor helper is intentionally private so tests can patch it without monkey-patching LangChain.
- Disabled-mode short-circuit fires BEFORE reading `app.state.adapter`. A sentinel adapter in one of the tests proves the disabled path cannot accidentally call the network.
- The probe timeout is `request_timeout_seconds` (envelope), not `model_timeout_seconds` (per-model). The integration test forces both values to be different and asserts that an overrun of `request_timeout_seconds` raises `RequestTimeoutError`.
- `NineRouterConfig` is a frozen dataclass so production code cannot mutate the configured base URL after construction.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Fold unsupported `log_event` kwargs into `detail`**

- **Found during:** Task 4 (wiring the adapter into the lifespan) and Task 5c (running the integration tests).
- **Issue:** Plans 01 and 02 called `log_event("startup", env=..., model=...)`, `log_event("request.start", method=..., path=...)` and `log_event("request.end", method=..., path=..., status=...)`. The current `log_event` signature accepts only `status`, `detail`, `request_id`, `research_run_id`, `proposal_id` and `latency_ms`, so the lifespan and middleware raised `TypeError` on every TestClient run. Without the fix, plan 03's integration tests could not run.
- **Fix:** Folded `env`, `model`, `method`, `path` and `status` into the `detail` mapping (which is already redacted). Re-ran the suite — 28 new tests pass.
- **Files modified:** `src/orchestrator/main.py`
- **Verification:** `python3 -m pytest tests/unit/test_limits.py tests/unit/test_nine_router.py tests/integration/test_model_probe.py` — 28 passed on Python 3.14.4.
- **Committed in:** `46c1977`

**2. [Rule 2 - Missing Critical] `requirements.txt` was under-pinned for plan 03**

- **Found during:** Task 2 (writing the adapter import test).
- **Issue:** The committed `requirements.txt` only listed `fastapi`, `pydantic`, `pytest` — `pydantic-settings`, `structlog`, `langchain`, `langchain-core` and `langchain-openai` were missing. `pyproject.toml` already pinned every runtime dep; the text file had drifted.
- **Fix:** Added the same pins as `pyproject.toml`, including `langchain-openai==0.2.12` to match.
- **Files modified:** `requirements.txt`
- **Verification:** Test environment installs against the new pins (via `--no-deps` because the host is missing `libffi-dev`; runtime imports succeed).
- **Committed in:** `dd50b7f` (same commit as the adapter creation, since it was needed for the new test imports)

---

**Total deviations:** 2 auto-fixed (1 blocking for plan 03 tests, 1 missing-critical pinning).
**Impact on plan:** Both fixes were required for plan 03 to land cleanly. The kwarg-folding fix is also a net improvement for plan 02 callers — it surfaces the schema constraint instead of silently dropping fields.

## Issues Encountered

- **Python 3.12 unavailable on the execution host.** Only Python 3.14.4 was installed. The orchestrator runtime stack remains `requires-python = ">=3.12,<3.13"`; tests were validated under Python 3.14.4 with `--no-deps` installs (libffi-dev was not installable in the sandbox). No language feature used in the new files depends on 3.13+ behaviour, so the same code will run unchanged in the planned Phase 6 Docker image.
- **Merge conflicts in plan 01/02 files at worktree startup.** The worktree was created from a botched merge (`<<<<<<< HEAD` markers in `.gitignore`, `__init__.py`, `tests`). The `chore(01-02)` commit resolved them before plan 03 work began; the diff for plan 03 then lands cleanly on top.

## User Setup Required

None - no external service configuration required for plan 03. Downstream phases will need:
- 9router base URL + API key (Phase 6 deployment, DEP-01)
- A research proxy that respects the `model_probe` 503 contract (Phase 6 readiness probe)

## Next Phase Readiness

Phase 2 (Single-Admin Authentication) can mount its router via `app.include_router(...)` and use:
- `app.state.settings` for typed config
- `app.state.adapter` for the singleton LangChain client
- `orchestrator.core.errors.RequestTimeoutError` / `ModelCallTimeoutError` for typed auth-path failures
- `orchestrator.core.limits.RequestConcurrencyLimiter` to throttle login attempts against the auth dependency
- `orchestrator.observability.logging.log_event("error", ...)` for audit events

The model probe is the first Phase 6 readiness check, so Phase 6 deployment can wire it into Compose healthchecks directly.

---

*Phase: 01-safe-service-foundation*
*Completed: 2026-08-12*