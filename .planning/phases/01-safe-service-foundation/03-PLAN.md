---
phase: 1
plan: 3
type: implementation
wave: 3
depends_on: [01-PLAN.md, 02-PLAN.md]
files_modified:
  - src/orchestrator/core/limits.py
  - src/orchestrator/core/errors.py
  - src/orchestrator/llm/adapter.py
  - src/orchestrator/llm/nine_router.py
  - src/orchestrator/api/model_probe.py
  - src/orchestrator/main.py
  - tests/unit/test_limits.py
  - tests/unit/test_nine_router.py
  - tests/integration/test_model_probe.py
autonomous: true
requirements: [FOUND-01, FOUND-02, FOUND-03, FOUND-04]
---

# 9router Adapter and Bounded Probe

<objective>Prove one bounded model call through the configured OpenAI-compatible 9router adapter, with no alternate endpoint/provider path and safe public errors.</objective>

<verification>Run `python3.12 -m pytest tests/unit/test_limits.py tests/unit/test_nine_router.py tests/integration/test_model_probe.py -q`.</verification>

<success_criteria>
- `NineRouterModelClient` constructs one `ChatOpenAI` using only configured `NINE_ROUTER_BASE_URL`, `NINE_ROUTER_API_KEY`, and `NINE_ROUTER_MODEL`; requests cannot override any of them.
- `ModelClient.ainvoke(prompt, request_context) -> ModelResult` applies `MAX_INPUT_CHARS`, `MODEL_TIMEOUT_SECONDS`, `MAX_OUTPUT_TOKENS`, bounded retry policy of zero automatic retries, and semaphore `MAX_CONCURRENT_REQUESTS`.
- `POST /internal/model-probe` accepts `{"prompt": string}` only, returns sanitized model text/status/request ID, and maps timeout/provider/malformed/saturation failures to stable safe errors.
- Credential, provider headers, provider error bodies, and raw exception text never enter body, response headers, logs, or captured trace payloads.
</success_criteria>

<must_haves>
- Saturation rejects with finite `429`/safe error rather than creating unbounded tasks.
- `asyncio.timeout()` and semaphore release happen on cancellation.
 - Probe route is always registered, returns stable `503` with `model_probe_disabled` when `ENABLE_MODEL_PROBE=false` (default), and is documented as temporary internal/admin-test-only until Phase 2 auth.
- Model event logging uses model name, operation, latency, outcome, and safe error class only.
</must_haves>

<threat_model>Unauthenticated probe exposure can cause model spend, arbitrary model/provider selection can bypass 9router, and provider failures can leak credentials in exception bodies. Bounds prevent memory/cost exhaustion; adapter-only construction preserves the trust boundary.</threat_model>

<tasks>
  <task>
    <files>src/orchestrator/core/limits.py; src/orchestrator/core/errors.py; src/orchestrator/llm/adapter.py; tests/unit/test_limits.py</files>
    <read_first>Read `src/orchestrator/config.py`, `.planning/phases/01-safe-service-foundation/01-RESEARCH.md` lines 103-119 and 134-159, plus official dependency lock decisions in `pyproject.toml` once created.</read_first>
    <action>Create limiter, safe errors, and adapter protocol/result types. Keep semaphore bounded, cancellation-safe, and separate configured model timeout from request timeout enforcement owned by probe handling.</action>
    <acceptance_criteria>Limits reject empty/oversized input; semaphore slots release after success/error/cancellation; error serialization exposes stable code/message/request ID only.</acceptance_criteria>
    <done>Two slots permit exactly two calls, third call rejects safely, cancellation restores capacity, prompt boundary is tested, and `ModelResult` has no credential/provider fields.</done>
    <verify>Run `python3.12 -m pytest tests/unit/test_limits.py -q`.</verify>
  </task>
  <task>
    <files>src/orchestrator/llm/nine_router.py; src/orchestrator/llm/adapter.py; tests/unit/test_nine_router.py</files>
    <read_first>Read `src/orchestrator/core/limits.py`, `src/orchestrator/core/errors.py`, `src/orchestrator/config.py`, and `.planning/REQUIREMENTS.md` lines 10-13.</read_first>
    <action>Use exact Plan 1 pins. Construct exactly one `ChatOpenAI` only from configured `NINE_ROUTER_BASE_URL`, `NINE_ROUTER_API_KEY`, and `NINE_ROUTER_MODEL` with configured output tokens, `MODEL_TIMEOUT_SECONDS`, and `max_retries=0`; normalize safe result fields and classify provider failures without retaining text. Tests use a mock/local gateway only by setting `NINE_ROUTER_BASE_URL`; no fallback, default endpoint, alternate provider, or per-request adapter construction exists.</action>
    <acceptance_criteria>Static/mock tests assert one adapter construction receives configured `NINE_ROUTER_BASE_URL` and reject direct provider SDK, default OpenAI endpoint, fallback, per-request URL/key/model, alternate endpoint, or automatic retries; key never enters `ModelResult`.</acceptance_criteria>
    <done>Mock construction captures exact configured base URL/model/key, timeout/tokens/retries; adapter emits only safe text/usage/status and all alternate endpoint tests fail closed.</done>
    <verify>Run `python3.12 -m pytest tests/unit/test_nine_router.py -q`.</verify>
  </task>
  <task>
    <files>src/orchestrator/api/model_probe.py; src/orchestrator/main.py; src/orchestrator/core/errors.py; tests/integration/test_model_probe.py</files>
    <read_first>Read `src/orchestrator/main.py`, `src/orchestrator/api/health.py`, `src/orchestrator/llm/adapter.py`, and `src/orchestrator/llm/nine_router.py`.</read_first>
    <action>Create probe request/response models and route. Always register route; disabled mode returns `503 model_probe_disabled` before adapter. Enabled mode injects lifespan client, validates input, acquires limiter, wraps entire probe handling in `asyncio.timeout(settings.REQUEST_TIMEOUT_SECONDS)`, and cancels/reaps adapter work on expiry. Keep `MODEL_TIMEOUT_SECONDS` inside adapter as distinct downstream timeout. Reject URL/key/model/header/tool overrides and return stable safe errors.</action>
    <acceptance_criteria>Probe reaches 9router only through `ModelClient`; disabled mode cannot invoke model; request timeout returns `408`/safe `request_timeout`, cancels work and releases limiter; model timeout remains distinct; provider/malformed/saturation errors and secret absence are stable.</acceptance_criteria>
    <done>Tests prove disabled, success, request timeout with cancellation, model timeout, provider/protocol, saturation, bounded prompt, and override rejection; next request succeeds after timeout.</done>
    <verify>Run `python3.12 -m pytest tests/integration/test_model_probe.py -q`; expected PASS with adapter/HTTP gateway mocks and no live credentials/network.</verify>
  </task>
</tasks>
