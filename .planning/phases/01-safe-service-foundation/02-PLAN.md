---
phase: 1
plan: 2
type: implementation
wave: 2
depends_on: [01-PLAN.md]
files_modified:
  - src/orchestrator/core/ids.py
  - src/orchestrator/core/redaction.py
  - src/orchestrator/observability/logging.py
  - src/orchestrator/api/health.py
  - src/orchestrator/main.py
  - tests/unit/test_ids.py
  - tests/unit/test_redaction.py
  - tests/unit/test_observability.py
autonomous: true
requirements: [FOUND-01, FOUND-02, FOUND-03, FOUND-04]
---

# Correlation IDs and Redacted JSON Logging

<objective>Install fail-closed request context and structured logging foundations that every later model, tool, proposal, and error event can reuse without passing IDs through every function signature.</objective>

<verification>Run `python3.12 -m pytest tests/unit/test_ids.py tests/unit/test_redaction.py tests/unit/test_observability.py -q`.</verification>

<success_criteria>
- Valid inbound `X-Request-ID` is accepted only for 1-128 ASCII characters matching `[A-Za-z0-9._:-]+`; invalid or oversized values receive a generated UUID4.
- `request_id` and optional `research_run_id` use contextvars and are cleared after every response.
- Every emitted event is one JSON object with `event`, `request_id`, operation, status/latency or safe error class.
- Case-insensitive nested keys and secret values are redacted before serialization, including `api_key`, `authorization`, `cookie`, `set-cookie`, `password`, `token`, `secret`, provider headers, credential-bearing URLs, and oversized protected values.
</success_criteria>

<must_haves>
- `redact(value)` never mutates caller-owned dict/list objects.
- Unknown secret-like keys fail closed as `[REDACTED]`; raw prompts, outputs, cookies, headers, and exception text are not default log fields.
- Middleware returns safe `X-Request-ID` and clears context on success, error, and cancellation.
 - Event vocabulary includes request, model, tool, proposal, and error names; executable tests invoke `log_event("tool", ...)` and `log_event("proposal", ...)` and validate their redacted JSON/correlation fields.
</must_haves>

<threat_model>Attackers may submit malicious request IDs, embed credentials in URLs or exception messages, or trigger nested structures designed to bypass shallow filtering. Prevent log injection and cross-request ID leakage. Treat every unrecognized secret-like field as sensitive.</threat_model>

<tasks>
  <task>
    <files>src/orchestrator/core/ids.py; src/orchestrator/core/redaction.py; src/orchestrator/observability/logging.py; tests/unit/test_ids.py; tests/unit/test_redaction.py; tests/unit/test_observability.py</files>
    <read_first>Read `.planning/phases/01-safe-service-foundation/01-RESEARCH.md` lines 121-132 and `docs/superpowers/specs/2026-08-12-langchain-research-orchestrator-design.md` lines 80-84.</read_first>
    <action>Create context, redaction, and JSON logging modules as specified. Add recursive fail-closed secret handling, URL credential removal, exception sanitization, truncation, and event vocabulary for request/model/tool/proposal/error.</action>
    <acceptance_criteria>Identifiers exist exactly; redaction precedes serialization; output is one valid JSON object without control-character injection or caller-object mutation.</acceptance_criteria>
    <done>All listed modules/tests exist; seeded secret, bearer token, cookie, nested header, URL credential, exception, long-value, non-mutation, tool/proposal, and correlation assertions pass.</done>
    <verify>Run `python3.12 -m pytest tests/unit/test_ids.py tests/unit/test_redaction.py tests/unit/test_observability.py -q`.</verify>
  </task>
  <task>
    <files>src/orchestrator/main.py; src/orchestrator/api/health.py; tests/unit/test_observability.py; tests/integration/test_health.py</files>
    <read_first>Read `src/orchestrator/main.py`, `src/orchestrator/api/health.py`, `src/orchestrator/core/ids.py`, and `src/orchestrator/observability/logging.py`.</read_first>
    <action>Modify middleware to validate/generate IDs, set state/contextvars, emit safe request/error events, return `X-Request-ID`, and clear both contextvars in `finally`, including cancellation. Keep `research_run_id` unset until Phase 3.</action>
    <acceptance_criteria>Success, exception, and cancellation clear context; events contain ID and latency/status; protected request data never appears.</acceptance_criteria>
    <done>Two sequential requests receive isolated IDs; valid inbound ID survives response; invalid ID is replaced; success/error/cancellation tests observe cleared context and safe JSON events.</done>
    <verify>Run `python3.12 -m pytest tests/unit/test_observability.py tests/integration/test_health.py -q`.</verify>
  </task>
</tasks>
