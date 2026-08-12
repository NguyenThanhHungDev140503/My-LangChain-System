---
phase: 1
plan: 4
type: implementation
wave: 4
depends_on: [02-PLAN.md, 03-PLAN.md]
files_modified:
  - src/orchestrator/observability/tracing.py
  - src/orchestrator/main.py
  - src/orchestrator/api/model_probe.py
  - tests/unit/test_tracing.py
  - tests/integration/test_observability.py
autonomous: true
requirements: [FOUND-01, FOUND-02, FOUND-03, FOUND-04]
---

# Sanitized LangSmith Trace Plumbing

<objective>Connect optional LangSmith tracing to request/model context without exporting credentials, authorization/cookie fields, raw prompts/results, provider errors, or protected payloads.</objective>

<verification>Run `python3.12 -m pytest tests/unit/test_tracing.py tests/integration/test_observability.py -q`.</verification>

<success_criteria>
- `TracingManager` is disabled when `LANGSMITH_TRACING=false` and performs no network export in that mode.
- Enabled traces carry only `request_id`, optional `research_run_id`, service version, operation, and outcome as tags/metadata; `research_run_id` remains optional in Phase 1.
- Inputs/outputs are metadata-only sanitized summaries with max 256 characters and no raw prompt/result by default.
 - Captured LangSmith callback/export payloads contain no `NINE_ROUTER_API_KEY`, `LANGSMITH_API_KEY`, `Authorization`, `Cookie`, password/token/secret values, raw protected marker, or unsanitized provider exception.
</success_criteria>

<must_haves>
- `LANGSMITH_ENDPOINT` and `LANGSMITH_PROJECT` are configuration-only and never public response fields.
- Trace IDs returned by probe are safe identifiers only; no callback object or API credential crosses transport boundary.
- Logging and tracing use same request context and clear it after request completion.
- Local test suite captures exporter calls instead of making live LangSmith requests.
</must_haves>

<threat_model>LangChain callbacks may capture raw prompts/results by default; LangSmith credentials may leak through callback configuration or metadata; trace payloads may retain provider exception text. Explicit allowlisting and metadata-only summaries prevent exfiltration.</threat_model>

<tasks>
  <task>
    <files>pyproject.toml; src/orchestrator/observability/tracing.py; tests/unit/test_tracing.py</files>
    <read_first>Read `src/orchestrator/core/ids.py`, `src/orchestrator/core/redaction.py`, `src/orchestrator/llm/adapter.py`, `.planning/phases/01-safe-service-foundation/01-RESEARCH.md` lines 121-132, and the LangSmith policy in `docs/superpowers/specs/2026-08-12-langchain-research-orchestrator-design.md` lines 80-84.</read_first>
    <action>Add pinned `langsmith==0.3.45` if absent. Create tracing manager and sanitized metadata/export behavior with allowlisted tags and 256-character redacted summaries omitted by default.</action>
    <acceptance_criteria>Disabled mode performs no exporter/network action; enabled capture contains only allowlisted metadata/tags and safe trace ID; no raw input/output or credential appears.</acceptance_criteria>
    <done>Trace tests cover disabled/enabled, optional research ID, redaction, cap, safe ID extraction, and seeded secret absence.</done>
    <verify>Run `python3.12 -m pytest tests/unit/test_tracing.py -q`.</verify>
  </task>
  <task>
    <files>src/orchestrator/main.py; src/orchestrator/api/model_probe.py; src/orchestrator/observability/tracing.py; tests/integration/test_observability.py; tests/integration/test_model_probe.py</files>
    <read_first>Read `src/orchestrator/main.py`, `src/orchestrator/api/model_probe.py`, and `src/orchestrator/observability/tracing.py`.</read_first>
    <action>Wire tracing into lifespan and probe execution. Start/finish one trace per probe, including `request_timeout`, and guarantee completion on success, errors, and cancellation without changing stable API mapping. Return only safe trace ID/request ID.</action>
    <acceptance_criteria>Every probe outcome produces correlated capture when enabled; disabled tracing preserves behavior; captured artifacts omit credentials, headers, raw protected payload, provider error body, and exception text.</acceptance_criteria>
    <done>Integration tests observe correlated traces for success, request timeout, model timeout, provider/protocol, saturation, disabled mode, and cancellation.</done>
    <verify>Run `python3.12 -m pytest tests/integration/test_observability.py tests/integration/test_model_probe.py -q`.</verify>
  </task>
</tasks>
