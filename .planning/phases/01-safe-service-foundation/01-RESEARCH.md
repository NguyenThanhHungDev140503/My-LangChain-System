# Phase 1 Research: Safe Service Foundation

## Phase Goal

Operator can run one observable, bounded Python 3.12 service whose model traffic goes only through configured 9router. Phase delivers the execution boundary needed by later authentication and research phases, not user auth, retrieval adapters, proposal persistence, dashboard workflows, or deployment to the VPS.

## Research Inputs

- `.planning/ROADMAP.md`
- `.planning/PROJECT.md`
- `.planning/REQUIREMENTS.md`
- `.planning/STATE.md`
- `.planning/research/ARCHITECTURE.md`
- `.planning/research/FEATURES.md`
- `.planning/research/PITFALLS.md`
- `.planning/research/STACK.md`
- `.planning/research/SUMMARY.md`
- `docs/superpowers/specs/2026-08-12-langchain-research-orchestrator-design.md`
- `AGENTS.md`

## Requirements Covered

- `FOUND-01`: Docker Compose starts service with typed configuration, health checks, bounded resources, and private dependency URLs.
- `FOUND-02`: All model calls use configured 9router OpenAI-compatible endpoint; credential never enters response or logs.
- `FOUND-03`: Every request gets correlation ID; request/model/tool/proposal/error log vocabulary is redaction-safe. Phase 1 can establish request/model/error events and extension points for later tool/proposal events.
- `FOUND-04`: LangSmith traces carry sanitized request/research correlation metadata. Phase 1 must provide trace plumbing even though `research_run_id` is not created until Phase 3.

## Locked Constraints

- Python 3.12.
- FastAPI + Uvicorn monolith.
- LangChain `create_agent` is the later agent entry point; Phase 1 should prove a minimal model invocation through the same adapter boundary.
- `langchain-openai` talks to 9router through OpenAI-compatible `base_url`; no direct provider SDK or fallback model endpoint.
- One application worker, low concurrency, explicit timeout and input/output bounds.
- Internal dependencies use Docker-private hostnames and no published ports. The app is the only published service port.
- JSON logs must include correlation identifiers and never emit API keys, authorization headers, cookies, passwords, or raw protected content.
- LangSmith receives only sanitized metadata and safe inputs/outputs. Disabled tracing must remain a valid local configuration.
- PostgreSQL/Redis are later durable/support dependencies. Do not make Phase 1 depend on auth or proposal schemas.
- No arbitrary URL fetch, shell, SQL, CPGQL, or direct downstream mutation.
- Do not delete or replace existing VPS CodeBadger state; VPS deployment belongs to Phase 6.

## Recommended Module Boundary

Use a `src/orchestrator/` package with dependency direction from transport into application/core and from adapters into external services. Keep policy and sanitization independent from FastAPI so tests can exercise them without a server.

```text
.
├── pyproject.toml                 # pinned runtime/dependency/tool configuration
├── Dockerfile                     # non-root Python 3.12 runtime, single app process
├── compose.yml                    # app plus private network wiring; only app port published
├── .env.example                   # variable names and safe example values, no secrets
├── alembic.ini                    # create only if Phase 1 bootstrap needs DB migrations; otherwise defer
├── src/orchestrator/
│   ├── __init__.py
│   ├── main.py                    # FastAPI factory, lifespan, middleware, route registration
│   ├── config.py                  # typed env settings, validation, safe config summary
│   ├── api/
│   │   ├── health.py              # liveness/readiness only
│   │   └── model_probe.py         # minimal internal/testable model request contract
│   ├── core/
│   │   ├── ids.py                 # request_id and optional research_run_id context
│   │   ├── limits.py              # input, timeout, concurrency, output/tool budget guards
│   │   ├── redaction.py            # recursive key/value/header/error sanitization
│   │   └── errors.py               # safe public error taxonomy and response mapping
│   ├── llm/
│   │   ├── adapter.py             # narrow ModelClient protocol and result type
│   │   └── nine_router.py          # sole langchain-openai construction; secret stays private
│   └── observability/
│       ├── logging.py              # JSON formatter, context fields, redaction filter
│       └── tracing.py              # LangSmith setup/callback context with sanitized metadata
└── tests/
    ├── unit/test_config.py
    ├── unit/test_redaction.py
    ├── unit/test_limits.py
    ├── unit/test_ids.py
    ├── unit/test_nine_router.py
    ├── unit/test_observability.py
    └── integration/test_service.py
```

Boundary rules:

- `config.py` owns environment parsing and cross-field validation. No module reads `os.environ` directly after startup.
- `main.py` owns composition. Routes receive dependencies; routes do not construct clients or configure logging.
- `nine_router.py` owns all 9router-specific URL/header/model configuration. Callers see `ModelClient`, not API key or provider details.
- `redaction.py` is applied before JSON serialization and before LangSmith callback/export. Redaction must be fail-closed for unknown secret-like keys and oversized values.
- `ids.py` uses request context (`contextvars` or equivalent) so logs from model calls inherit request ID without passing it through every function signature. Explicit IDs remain in application result types.
- `limits.py` owns one bounded concurrency mechanism and request/model timeout policy. Do not use unbounded FastAPI background tasks or a queue.
- `health.py` distinguishes liveness (process can answer) from readiness (required configuration and model adapter initialized; do not make readiness perform an expensive model call).
- `tracing.py` owns enable/disable behavior and sanitized run metadata. API keys and raw prompts/results never become trace metadata by default.

## Configuration Contract

Names should be finalized in the plan and documented in `.env.example`. Minimum expected groups:

- `APP_ENV`, `APP_HOST`, `APP_PORT`, `LOG_LEVEL`.
- `NINE_ROUTER_BASE_URL`, `NINE_ROUTER_API_KEY`, `NINE_ROUTER_MODEL`.
- `REQUEST_TIMEOUT_SECONDS`, `MODEL_TIMEOUT_SECONDS`, `MAX_CONCURRENT_REQUESTS`, `MAX_INPUT_CHARS`, `MAX_OUTPUT_TOKENS`.
- `LANGSMITH_TRACING`, `LANGSMITH_ENDPOINT`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`.

Validation must reject missing model URL/key/model, non-positive or unsafe bounds, malformed URLs, and production-like settings that publish dependency ports. Error output should identify variable names and validation reason, never values. Safe startup log may report environment name, selected model name, configured limits, and tracing enabled state, but not endpoint credentials or headers.

## Runtime and Compose Shape

- Build one application image from Python 3.12 slim (exact image tag, not `latest`), install locked dependencies, run as non-root.
- Compose publishes only `${APP_PORT:-8000}:8000` for the app. Do not add `ports:` for 9router, LightRAG, Cognee, PostgreSQL, Redis, or CodeBadger.
- Put app and internal services on an explicit private network. Use service DNS names in internal URLs, not public hostnames or browser-provided URLs.
- Set one worker in the command. Bound application concurrency with a semaphore and reject excess work with a safe status/error contract.
- Set container memory/CPU limits appropriate for VPS capacity and document them as configurable defaults. Exact numbers are an unresolved operator decision; tests should verify limits exist and are finite, not overfit an unapproved number.
- Add Docker healthcheck against `/health/live`; readiness endpoint must expose no secret/config values.
- Use graceful shutdown so in-flight bounded requests receive cancellation/timeout handling; no durable work is promised in Phase 1.

## 9router Adapter Design

Construct `ChatOpenAI` or the current supported `langchain-openai` OpenAI-compatible client once during lifespan from typed settings. Set `base_url` to 9router, `api_key` from private settings, and configured model. Do not allow per-request base URL, provider, API key, or arbitrary model override.

Expose a narrow adapter protocol such as `ainvoke(prompt, request_context) -> ModelResult`, where result contains sanitized text/usage/status metadata only. Keep LangChain object creation in `llm/nine_router.py`; this makes unit tests mock the protocol and proves no alternate model path exists. The eventual `create_agent` in Phase 3 should receive this configured model and bounded tools, not construct another model client.

The Phase 1 probe endpoint should be explicitly internal/admin-test-only in later auth integration. Since auth is Phase 2, document that temporary probe route must not be treated as a production public API and either gate it behind a development setting or keep it test-only. Never return raw provider response, request headers, provider error bodies, or credential-bearing exception text.

## Correlation and Observability

Request middleware:

1. Accept a valid client-supplied `X-Request-ID` only after strict length/character validation, or generate a UUID otherwise.
2. Store ID in request state and logging context.
3. Return only the safe request ID in response header/body where contract requires it.
4. Clear context after response to prevent cross-request leakage.

Use optional `research_run_id` context now so Phase 3 can set it without redesign. Model call logs include request ID, model name (not credential), operation, latency, outcome, and safe error class. Log structured JSON to stdout/stderr. Redaction must cover case-insensitive keys and nested structures including `api_key`, `authorization`, `cookie`, `set-cookie`, `password`, `token`, `secret`, and provider-specific headers. Protect against secret values embedded in exception strings and URLs with query credentials. Cap or hash large payloads rather than logging raw prompts/results.

LangSmith integration should use environment/configured tracing and callback context, with tags/metadata limited to request ID, optional research run ID, service version, operation, and outcome. Disable network export when tracing is off. Tests should monkeypatch/export-capture callbacks and assert seeded secrets, cookies, authorization values, and raw protected payload markers never appear.

## Testing Strategy

Unit tests first:

- Settings accept valid config and reject missing/invalid URL, credential, model, and unsafe bounds without echoing secret values.
- Request IDs preserve valid safe input, replace invalid/oversized input, propagate into logs, and clear after request.
- Redaction recursively handles dict/list/exception/headers/URLs, is case-insensitive, and does not mutate caller-owned data unexpectedly.
- Limits reject oversized input, enforce timeout values, and cap concurrent model calls. Cancellation releases semaphore slots.
- Adapter passes configured 9router URL/model and private key only to client construction; no alternate provider construction exists.
- Logging and tracing capture safe fields while excluding seeded secrets and raw sensitive values.

Integration tests:

- FastAPI test client returns liveness/readiness and request correlation headers.
- Mock 9router receives a model request through adapter and response excludes credential/provider headers.
- Timeout, provider failure, malformed response, and concurrency saturation return stable safe errors and structured events.
- App startup fails closed on invalid configuration.

Compose smoke checks:

- `docker compose config` succeeds with `.env.example`.
- Container starts as non-root, listens on configured app port, and healthcheck passes.
- `docker compose ps` shows no dependency `published` ports.
- A mock/local 9router endpoint can receive one probe request; logs/traces remain redacted.

Avoid live 9router/LangSmith tests in default CI. Use explicit opt-in integration markers and never commit real credentials.

## Exact Acceptance Checks

1. `python --version` reports Python 3.12.x in local/test image.
2. `docker compose config` exits zero using `.env.example` and shows only orchestrator published port.
3. `docker compose up` starts one app worker; `/health/live` returns 200; `/health/ready` returns 200 only with valid required config and 503 when required initialization/config is invalid.
4. Static/config test proves no dependency service has a published host port and all dependency URLs use private/internal configuration.
5. Test request with mock 9router returns expected model result, safe request ID, and no `NINE_ROUTER_API_KEY` value in body, headers, logs, captured exceptions, or LangSmith export payload.
6. Model client construction uses configured 9router `base_url`; test fails if an alternate provider/default endpoint is used.
7. Concurrent requests beyond configured bound are rejected or safely queued only within finite bound; no unbounded task creation occurs.
8. Input, model timeout, output-token, and provider retry limits are enforced and tested.
9. Every request log is valid JSON and includes request ID, operation, latency/status or safe error class; correlation context does not leak between requests.
10. Captured LangSmith trace metadata correlates request ID and optional research run ID while excluding credentials, authorization/cookie fields, raw protected payloads, and unsanitized error bodies.
11. Shutdown/cancellation test releases concurrency slot and leaves service able to process next request.

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| OpenAI-compatible 9router behavior differs from `langchain-openai` assumptions | Model calls fail or leak provider errors | Adapter contract, mocked compatibility tests, safe error mapping, opt-in live smoke test |
| LangSmith callback captures raw inputs by default | Credential/protected data exfiltration | Explicit sanitized callback metadata, export-capture tests, tracing disabled by default locally |
| Redaction misses secrets embedded in exceptions or URLs | Secret disclosure | Recursive redaction plus URL/header/error tests and fail-closed unknown secret-like keys |
| Async semaphore or timeout mishandled | Memory exhaustion or stuck worker | Cancellation tests, finite limits, one worker, bounded client timeout |
| Readiness performs dependency call | Startup hangs or false outage | Readiness checks initialized config/client only; dependency probe explicit and bounded |
| Probe route becomes unauthenticated production API | Unauthorized model spend | Mark route temporary/internal, gate with config, remove or protect in Phase 2 before exposure |
| Compose port/network drift exposes dependencies | Internal services become public | Config smoke assertion scans published ports and network definitions |
| Dependency versions drift | Reproducibility/API mismatch | Pin Python/package/image versions and run lockfile/compile checks |

## Unresolved Decisions

- Exact 9router URL path, authentication header convention, model name, and whether gateway requires special timeout/usage headers.
- Exact `langchain-openai` and LangChain versions compatible with Python 3.12 and chosen `create_agent` API.
- Whether Phase 1 includes a temporary model probe route, a CLI-only probe, or only an internal application-service test.
- Exact container CPU/memory defaults based on measured VPS headroom.
- Whether PostgreSQL/Redis containers are declared in Phase 1 Compose or referenced as external private services; Phase 1 must not expose either.
- LangSmith policy for input/output capture: safest default is metadata-only, with sanitized summaries rather than full prompts/results.
- Request ID trust policy: accept validated inbound ID for distributed correlation or always generate a server ID and store inbound ID separately.
- Retry policy for model calls. Default recommendation: no automatic retry until idempotency/cost behavior is measured; if enabled, cap attempts and log classification only.
- Whether `/health/ready` should require successful 9router configuration only or also a cheap bounded gateway reachability check.

## Planning Guidance

Plan in small vertical slices: skeleton/config and health; redaction/context logging; 9router adapter and bounded probe; LangSmith trace plumbing; Compose/security smoke tests. Each slice needs a runnable test before moving on. Keep later-phase contracts intentionally narrow so auth and research features can wrap them without moving provider construction or observability policy into routes.

## Sources and Confidence

- Project planning artifacts and design spec: high confidence for scope, boundaries, and security constraints.
- Existing repository: high confidence that service is greenfield; only planning/docs files exist.
- Current external library API details: medium confidence until dependency versions are selected and official docs are checked during planning/execution. `ctx7` lookup did not return usable library records in this environment, so no unverified version-specific signature is treated as locked.

## Research Status

Complete. Ready for Phase 1 planning.
