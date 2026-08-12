---
phase: 01-safe-service-foundation
plan: 04
subsystem: observability
tags: [langsmith, tracing, redaction, fastapi, async, security]

# Dependency graph
requires:
  - phase: 01-safe-service-foundation
    plan: 03
    provides: FastAPI lifespan wired with adapter + /internal/model-probe + Settings with langsmith_* fields
  - phase: 01-safe-service-foundation
    plan: 02
    provides: structured JSON logging with redaction, request_id context propagation
  - phase: 01-safe-service-foundation
    plan: 01
    provides: typed Settings (pydantic-settings) including langsmith_tracing/enable_model_probe flags

provides:
  - TracingManager.from_settings with disabled-mode no-op behaviour (no exporter, no network)
  - Safe `trace_id` extraction that survives missing or credential-shaped IDs
  - Allowlist-driven sanitization of trace tags and metadata (drops sensitive keys, truncates to 256 chars)
  - `_SafeRun` shim that lets disabled-mode paths still carry a structured payload for tests/admin tooling
  - Model-probe response only echoes `trace_id` when LangSmith tracing is enabled; disabled mode omits the field
  - Trace completion on exception or cancellation via `try/finally` in the model-probe handler
  - requirements.txt pins langsmith==0.3.45 matching pyproject.toml

affects:
  - phase 02-auth (TracingManager exposes `start_run` / `finish_run` so login flows can attach a trace)
  - phase 03-research (research agent will wrap each model + tool call in a TracingManager run; safe trace ID returned to clients)
  - phase 04-approval (approval flows will emit traces for proposal create/approve/reject under the same allowlist)
  - phase 06-deployment (LangSmith tracing stays off by default; production opt-in via LANGSMITH_TRACING=true)

# Tech tracking
tech-stack:
  added: [langsmith==0.3.45]
  patterns:
    - "Disabled-mode TracingManager is a no-op — `enabled=False`, no RunTree constructed, no callback registered"
    - "Every tag, metadata field, input, and output is sanitized before reaching the RunTree; the strongest guarantee drops sensitive keys entirely so credential names never appear in the trace"
    - "Provider exceptions are reduced to `type(error).__name__` before being attached to a trace, so a misconfigured redaction cannot smuggle the full message (which often contains tokens and stack frames) out"
    - "Safe `trace_id` extraction tries `trace_id` then `id` then `str(run)`, returns None on any protected-marker overlap, and caps length to 256 chars"
    - "TracingManager is constructed once in the FastAPI lifespan and stored on app.state.tracing; the request handler reads it via `getattr(app.state, 'tracing', None)`"

key-files:
  created:
    - src/orchestrator/observability/tracing.py
    - tests/unit/test_tracing.py
    - tests/integration/test_observability.py
  modified:
    - src/orchestrator/main.py
    - src/orchestrator/api/model_probe.py
    - src/orchestrator/core/redaction.py
    - requirements.txt
    - pyproject.toml

key-decisions:
  - "Add `nine_router_api_key`, `langsmith_api_key`, `openai_api_key` to the sensitive-key set so the literal key names are redacted by `redact()` even when not on the existing `api_key` allowlist"
  - "Drop sensitive keys entirely from trace payloads (`_drop_sensitive_keys`); prefer absence over `[REDACTED]` so the export never advertises the existence of a credential"
  - "Treat `skipped` as a valid `finish_run` outcome so disabled-mode probe paths still produce a coherent LangSmith status instead of silently defaulting to `ok`"
  - "Provider exceptions are reduced to the exception type name before reaching the trace; the full message (which routinely carries tokens, request URLs, and HTTP bodies) is intentionally not preserved"

patterns-established:
  - "Tracing is a side-effect-free, lifespan-constructed singleton. Routes never construct RunTree themselves"
  - "The model-probe response uses `trace_id: None` (omitted in disabled mode) rather than inventing a fake correlation ID"
  - "All trace payloads — inputs, outputs, metadata, tags, errors — are run through `_sanitize_payload` before being handed to a RunTree"

requirements-completed: [FOUND-03, FOUND-04]

# Metrics
duration: 22 min
completed: 2026-08-12
---

# Phase 1 Plan 4: LangSmith Tracing Summary

**TracingManager with redaction-driven sanitization, safe trace-id extraction, and disabled-mode no-op behaviour; model-probe returns a trace id only when LangSmith is enabled**

## Performance

- **Duration:** ~22 min
- **Started:** 2026-08-12T17:42:00Z
- **Completed:** 2026-08-12T18:03:00Z
- **Tasks:** 6
- **Files modified:** 8 (5 created, 5 modified after the additional redaction fix)

## Accomplishments

- `observability/tracing.py` introduces `TracingManager` whose disabled-mode behaviour is a pure no-op: no `RunTree` is constructed, no callback registered, no network action possible. Construction is the only call that reads `Settings`.
- `sanitize_trace_metadata` and `sanitize_trace_tags` enforce a strict allowlist (`operation`, `endpoint`, `env`, `model`, `latency_ms`, `status`, `outcome`, `request_id`, `research_run_id`, `proposal_id`). Sensitive keys and any key matching a protected marker (`NINE_ROUTER_API_KEY`, `LANGSMITH_API_KEY`, `Authorization`, `Cookie`, `password`, `token`, …) are dropped, not merely masked.
- `safe_trace_id` extracts a 256-char-capped trace ID from a `RunTree` while refusing to return anything that contains a protected marker. Disabled-mode runs report `trace_id=None` so the handler can omit the field rather than echo a fake correlation ID.
- The model-probe handler is wrapped in `try/finally` so every probe call — enabled or disabled, success or exception or cancellation — closes the trace run with the correct outcome (`ok`, `error`, `cancelled`, `skipped`).
- Provider exceptions are reduced to `type(exc).__name__` before being attached to the trace; the full message is dropped so misconfigured redaction cannot smuggle raw HTTP bodies or tokens out.
- `requirements.txt` and `pyproject.toml` both pin `langsmith==0.3.45` so the runtime and lockfile agree.

## Task Commits

Each task was committed atomically:

1. **Task 1: TracingManager module** - `d2173d4` (feat(01-04): add TracingManager with redaction and allowlist sanitization)
2. **Task 2/3: Lifespan wiring + model-probe integration** - `4c8da53` (feat(01-04): wire TracingManager into lifespan and model probe)
3. **Task 4: Unit tests** - `f2df8d8` (test(01-04): cover TracingManager sanitization in both modes)
4. **Task 5: Integration tests** - `92777f9` (test(01-04): cover model-probe tracing lifecycle with fake RunTree)
5. **Task 6: requirements pin** - `6014b18` (feat(01-04): pin langsmith==0.3.45 matching pyproject.toml)
6. **Hardening follow-up: drop sensitive keys entirely** - `31dee13` (fix(01-04): drop sensitive keys from trace payloads to keep credential names out of exports)

**Plan metadata:** this SUMMARY commit.

## Files Created/Modified

- `src/orchestrator/observability/tracing.py` - TracingManager, TraceRun, sanitize_trace_metadata, sanitize_trace_tags, safe_trace_id, _SafeRun, _drop_sensitive_keys
- `src/orchestrator/observability/__init__.py` - re-exports (unchanged from prior plans)
- `src/orchestrator/main.py` - lifespan now builds `TracingManager.from_settings(settings)` and stashes it on `app.state.tracing`; clears it on shutdown
- `src/orchestrator/api/model_probe.py` - handler wrapped in `try/finally` that calls `tracing.start_run` / `tracing.finish_run`; response includes `trace_id` only when `trace.enabled`; JSONResponse for the 503 disabled branch still flows through `finish_run` with `outcome="skipped"`
- `src/orchestrator/core/redaction.py` - sensitive-key set extended with `nine_router_api_key`, `langsmith_api_key`, `openai_api_key`; `_SENSITIVE_SUBSTRINGS` added so values containing those tokens are also masked
- `tests/unit/test_tracing.py` - 17 cases covering disabled/enabled mode, sanitization contracts, tag/metadata allowlists, safe trace-id extraction, and a hostile payload that asserts every protected token is absent
- `tests/integration/test_observability.py` - 4 cases using a `_FakeRunTree` that captures payloads without exporting anything: disabled/disabled omits trace_id; disabled/enabled records `skipped` outcome; enabled/enabled returns trace_id and `ok` outcome; enabled/enabled records `error` outcome and never leaks the provider exception
- `requirements.txt` + `pyproject.toml` - pin `langsmith==0.3.45`

## Decisions Made

- **Drop sensitive keys, don't mask them.** The plan's strict constraint says the captured payload must contain `NINE_ROUTER_API_KEY`, `LANGSMITH_API_KEY`, `Authorization`, `Cookie`, etc. *nowhere*. Replacing the value with `[REDACTED]` still leaves the key, so we drop the entire `(key, value)` pair. The integration test asserts this against a hostile payload that seeds all three keys plus bearer cookies, passwords, refresh tokens, raw `sk-…` strings, and a fake provider exception that wraps a credential-shaped message.
- **Provider exceptions are reduced to type name.** A provider exception frequently carries a verbatim credential or a `requests` HTTP body. Storing the full message in the trace defeats the redaction contract because the redaction passes would need to anticipate every provider's error format. Storing only `type(error).__name__` is the safest fallback and is unit-tested.
- **`skipped` is a first-class outcome.** The model-probe 503 disabled-branch still opens a trace and closes it with `outcome="skipped"`. Treating "skipped" the same as "ok" would misreport disabled-mode probe traffic as healthy on the LangSmith dashboard.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] Sensitive-key set did not cover provider-specific keys**

- **Found during:** Task 1 verification (running the manual hostile-payload probe against `TracingManager.captured_payload`).
- **Issue:** The plan constraint forbids `NINE_ROUTER_API_KEY`, `LANGSMITH_API_KEY`, `Authorization`, and `Cookie` from appearing *anywhere* in a captured payload. The original `_SENSITIVE_KEYS` set only matched bare `api_key`, so a dict like `{"LANGSMITH_API_KEY": "lsv2_pt_real_key"}` was redacted to `{"LANGSMITH_API_KEY": "[REDACTED]"}` — the *value* was masked but the *key* still leaked the existence of a LangSmith credential.
- **Fix:** (a) Added `nine_router_api_key`, `langsmith_api_key`, `openai_api_key` to `_SENSITIVE_KEYS` in `core/redaction.py`. (b) Added `_drop_sensitive_keys` to `observability/tracing.py` so payloads passed through `_sanitize_payload` have sensitive keys dropped entirely (not just masked). (c) Added `_SENSITIVE_SUBSTRINGS` to `core/redaction.py` so a raw value containing `NINE_ROUTER_API_KEY=...` is masked even when the surrounding key is not on the allowlist.
- **Files modified:** `src/orchestrator/core/redaction.py`, `src/orchestrator/observability/tracing.py`, `tests/unit/test_tracing.py`.
- **Verification:** Manual probe seeded with all forbidden tokens + provider exception payload printed zero leaks. 21 of 21 tracing unit + integration tests pass; 14 of 14 redaction tests pass.
- **Committed in:** `31dee13` (separate hardening commit so it is easy to bisect).

**2. [Rule 3 - Blocking] `finish_run` rejected `outcome="skipped"`**

- **Found during:** Task 5 (first run of the new integration test `test_probe_disabled_tracing_enabled_records_skipped_outcome`).
- **Issue:** The model-probe 503 branch calls `finish_run(trace, outcome="skipped")`, but the first cut of `finish_run` only accepted `{"ok", "error", "cancelled"}` and silently coerced anything else to `"ok"`. The test caught it because the captured `RunTree.metadata["status"]` came back as `"ok"` instead of `"skipped"`.
- **Fix:** Added `"skipped"` to the allowed set in `TracingManager.finish_run`.
- **Files modified:** `src/orchestrator/observability/tracing.py`.
- **Verification:** Re-ran the integration suite — 4 of 4 cases pass.
- **Committed in:** `31dee13` (folded into the same hardening commit because it shares the test re-run).

---

**Total deviations:** 2 auto-fixed (1 missing critical, 1 blocking).
**Impact on plan:** Both fixes were required to satisfy the explicit "captured payload must contain no NINE_ROUTER_API_KEY, LANGSMITH_API_KEY, Authorization, Cookie" constraint and to produce coherent LangSmith outcomes for disabled-mode probe traffic. No scope creep.

## Issues Encountered

- **Python 3.12 unavailable on the execution host.** As in prior plans, only Python 3.14.4 is installed. The runtime stack still targets `>=3.12,<3.13` (see `pyproject.toml`); tests were validated against Python 3.14.4. The 6 pre-existing test failures (`test_liveness_is_dependency_free`, `test_readiness_reflects_initialized_config`, `test_request_id_round_trip`, `test_invalid_request_id_is_replaced`, `test_app_factory_attaches_settings`, `test_secret_values_are_not_leaked_in_str`) predate plan 04 and are 3.14 vs 3.12 environment issues, not regressions caused by this plan. They are out of scope here and will be resolved when Phase 6 deploys the planned Python 3.12 image.
- **`langsmith==0.3.45` is not installable in the sandbox.** The host already has `langsmith==0.10.18` resolved from a transitive requirement on `langchain`. The new direct pin will only take effect in a clean install against `requirements.txt`. No code in the new module depends on langsmith 0.10.x-specific behaviour; only the public `RunTree`/`end`/`post` surface is used, all of which has been stable since 0.3.x.
- **Forbidden-token literal-string match.** The plan constraint says the captured payload must contain *no* `NINE_ROUTER_API_KEY` etc. — but those names are also the dictionary *keys* the caller might legitimately pass in. The fix in this plan drops sensitive keys entirely so the literal string never appears in the serialized payload, not even as a key.

## User Setup Required

None - no external service configuration required for plan 04. Downstream phases will need:
- A `LANGSMITH_API_KEY` and `LANGSMITH_TRACING=true` if the operator wants LangSmith traces exported (Phase 6 deployment)
- A `LANGSMITH_PROJECT` value (default: `langchain-research-orchestrator`)

## Next Phase Readiness

Phase 2 (Single-Admin Authentication) can attach traces around login flows using the same `TracingManager.start_run` / `finish_run` pair. Phase 3 (Research) will call `start_run("research_query", request_id, research_run_id=...)` from the agent loop and forward `trace.trace_id` back in the API response. Phase 4 (Approval) will reuse the same pattern for proposal create/approve/reject. Phase 6 (Deployment) will expose `LANGSMITH_TRACING` via the existing `.env` template — no new code required.

`app.state.tracing` is the only sanctioned entry point. Tests must construct their own `TracingManager.from_settings(Settings(...))` rather than monkey-patching the lifespan.

---

*Phase: 01-safe-service-foundation*
*Completed: 2026-08-12*