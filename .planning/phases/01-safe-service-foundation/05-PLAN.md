---
phase: 1
plan: 5
type: integration
wave: 5
depends_on: [01-PLAN.md, 02-PLAN.md, 03-PLAN.md, 04-PLAN.md]
files_modified:
  - Dockerfile
  - compose.yml
  - .env.example
  - tests/integration/test_compose_security.py
  - tests/integration/test_service.py
  - tests/integration/test_compose_runtime.py
  - README.md
autonomous: true
requirements: [FOUND-01, FOUND-02, FOUND-03, FOUND-04]
---

# Compose and Security Smoke Gate

<objective>Package Phase 1 as one reproducible non-root Python 3.12 Compose service, expose only loopback host port `8000`, and prove health, bounded probe, private dependency networking, and redacted observability end to end.</objective>

<verification>Run `cp .env.example /tmp/orchestrator.env && docker compose --env-file /tmp/orchestrator.env config`; then `python3.12 -m pytest tests/integration/test_compose_security.py tests/integration/test_service.py tests/integration/test_compose_runtime.py -q`. If Docker is available and `orchestrator_dependencies` pre-exists, run Compose up/health/model smoke and down; Phase 1 never creates or deletes that network.</verification>

<success_criteria>
- `Dockerfile` uses exact Python 3.12 slim tag, installs exact locked third-party dependencies, installs the application with `pip install --no-deps .`, runs as non-root, and starts one Uvicorn worker.
- `compose.yml` declares only the `orchestrator` service and publishes only `127.0.0.1:${APP_PORT:-8000}:8000`; it attaches to externally managed network `orchestrator_dependencies` declared as `external: true`. Phase 1 configures only `NINE_ROUTER_BASE_URL` for 9router; LightRAG, Cognee, CodeBadger, PostgreSQL, and Redis variables are not added in this phase. Network must pre-exist and is not created/deleted by Phase 1.
- `.env.example` contains safe placeholders for all Phase 1 variables and no real credential; config uses `NINE_ROUTER_BASE_URL=http://9router:8000/v1` and `LANGSMITH_TRACING=false` by default.
- `/health/live` passes Docker healthcheck, `/health/ready` is safe, model probe is disabled by default, and smoke tests prove secret absence in response/log/trace capture.
</success_criteria>

<must_haves>
 - Finite container CPU/memory limits are present through `${ORCHESTRATOR_CPUS:-1.0}` and `${ORCHESTRATOR_MEM_LIMIT:-512m}`; document both variables and test rendered finite defaults.
 - App listens on container `0.0.0.0:8000`; only host binding is `127.0.0.1:${APP_PORT:-8000}:8000` for local development.
- No Quick Tunnel, public dependency port, destructive volume cleanup, PostgreSQL/Redis schema, auth, retrieval, proposal, or dashboard implementation enters this plan.
- README documents temporary internal probe, required env vars, private service URLs, trace metadata policy, and exact smoke commands.</must_haves>

<threat_model>Compose drift can publish internal services, root containers can widen compromise impact, unbounded resources can exhaust VPS memory, and sample env files can leak credentials. Static config assertions and runtime identity/health checks block these failures.</threat_model>

<tasks>
  <task>
    <files>Dockerfile; compose.yml; tests/integration/test_compose_security.py</files>
    <read_first>Read `.planning/phases/01-safe-service-foundation/01-RESEARCH.md` lines 103-111 and 152-159, plus `AGENTS.md` lines 12-19.</read_first>
    <action>Create exact `python:3.12.11-slim-bookworm` Dockerfile. Copy `requirements.lock` before source, install exact locked third-party dependencies with `pip install --require-hashes -r requirements.lock`, then copy `pyproject.toml` and application source and run `pip install --no-deps .` so package is importable. Create Compose with only `orchestrator`, external pre-existing `orchestrator_dependencies` network, host mapping `127.0.0.1:${APP_PORT:-8000}:8000`, healthcheck, read-only filesystem/tmpfs, dropped capabilities, no-new-privileges, UID 10001, finite resource interpolation, and one worker. Attach only to external network; do not create/delete it or define dependency services/ports.</action>
    <acceptance_criteria>Static and rendered Compose checks prove external network name/flag, exact loopback published port `127.0.0.1:${APP_PORT:-8000}:8000`, no dependency services/ports, finite limits, UID 10001, healthcheck, and exact Dockerfile copy/install ordering. Dockerfile checks require locked third-party install before source copy, followed by `pip install --no-deps .`, with no runtime root/latest tag.</acceptance_criteria>
    <done>`Dockerfile`, `compose.yml`, and static tests exist; rendered config has external `orchestrator_dependencies`, only loopback app port, finite resources, security controls; Dockerfile installs hash-checked lock before source and installs importable package after source.</done>
    <verify>Run `cp .env.example /tmp/orchestrator.env`, `docker compose --env-file /tmp/orchestrator.env config`, and `python3.12 -m pytest tests/integration/test_compose_security.py -q`.</verify>
  </task>
  <task>
    <files>.env.example; compose.yml; README.md; tests/integration/test_compose_security.py</files>
    <read_first>Read `src/orchestrator/config.py`, `src/orchestrator/api/model_probe.py`, `compose.yml`, and `.planning/REQUIREMENTS.md` lines 8-13.</read_first>
    <action>Write `.env.example` with exactly Phase 1 Settings variables `APP_ENV`, `APP_HOST`, `APP_PORT`, `LOG_LEVEL`, `NINE_ROUTER_BASE_URL`, `NINE_ROUTER_API_KEY`, `NINE_ROUTER_MODEL`, `REQUEST_TIMEOUT_SECONDS`, `MODEL_TIMEOUT_SECONDS`, `MAX_CONCURRENT_REQUESTS`, `MAX_INPUT_CHARS`, `MAX_OUTPUT_TOKENS`, `ENABLE_MODEL_PROBE`, `LANGSMITH_TRACING`, `LANGSMITH_ENDPOINT`, `LANGSMITH_API_KEY`, and `LANGSMITH_PROJECT`, plus `ORCHESTRATOR_CPUS`/`ORCHESTRATOR_MEM_LIMIT`; use `http://9router:8000/v1` only for `NINE_ROUTER_BASE_URL`, safe placeholders, and probe false. Map each Settings name explicitly in Compose `environment`; use resource variables only for interpolation. Document network pre-existence/non-ownership, 9router service DNS through `NINE_ROUTER_BASE_URL`, startup, probe, timeout distinction, redaction, and no-live-credential policy in README. Do not add LightRAG, Cognee, CodeBadger, PostgreSQL, Redis, or other downstream URL variables.</action>
    <acceptance_criteria>Static tests assert exact env mapping set, safe placeholders, `ENABLE_MODEL_PROBE=false`, service-DNS URLs, external network policy, resource interpolation, and required README statements.</acceptance_criteria>
    <done>All 17 Settings names are present in `.env.example` and explicit Compose mappings; both resource variables are interpolation-only; README states network lifecycle and no alternate endpoint.</done>
    <verify>Run `python3.12 -m pytest tests/integration/test_compose_security.py -q`; expected PASS.</verify>
  </task>
  <task>
    <files>tests/integration/test_compose_security.py</files>
    <read_first>Read `compose.yml`, `Dockerfile`, `.env.example`, and `src/orchestrator/config.py`.</read_first>
    <action>Build static Compose/security test parser. Assert external network contract, exact Settings environment injection, exact loopback app port, lock usage/order by parsing direct `pyproject.toml` pins, matching hash-bearing `requirements.lock` entries, Dockerfile locked third-party install before source followed by `pip install --no-deps .`, no fallback/default/provider endpoint, no published dependency ports, finite resource interpolation, non-root/security settings, `NINE_ROUTER_BASE_URL` service DNS, and disabled probe default. Do not start or mutate Docker network in this task.</action>
    <acceptance_criteria>Test fails on any missing Settings mapping, internal network creation/deletion, non-loopback/public app binding, added downstream URL variable, hard-coded/public 9router URL, lock omission/hash drift, wrong install ordering, fallback/default endpoint, exposed dependency port, or insecure container setting.</acceptance_criteria>
    <done>Static suite checks all named security invariants and passes against rendered Compose plus Dockerfile text without Docker runtime.</done>
    <verify>Run `python3.12 -m pytest tests/integration/test_compose_security.py -q`.</verify>
  </task>
  <task>
    <files>tests/integration/test_service.py; tests/integration/test_compose_runtime.py; README.md</files>
    <read_first>Read all Phase 1 source modules and tests, then `.planning/phases/01-safe-service-foundation/01-RESEARCH.md` lines 161-173.</read_first>
    <action>Create FastAPI service integration tests with fake adapter/exporter covering health, request ID, bounded prompt, request/model timeout distinction, provider/protocol/saturation safe errors, model result, trace correlation, cancellation release, and secret absence. Create runtime smoke test that is opt-in when Docker and pre-existing `orchestrator_dependencies` exist: start service, verify container identity/one worker/health, set only `NINE_ROUTER_BASE_URL` to the mock/local gateway URL, assert the one adapter construction/base URL, send one bounded probe, verify safe artifacts, then stop service only. Never create/delete external network.</action>
    <acceptance_criteria>Runtime suite skips clearly without Docker/pre-existing network; when enabled it fails on alternate endpoint, DNS failure, unhealthy app, probe bypass, timeout leak, secret artifact, extra worker, or dependency host exposure.</acceptance_criteria>
    <done>Service tests cover all Phase 1 endpoint/error/security contracts; runtime smoke proves network reachability and one model endpoint through service DNS while preserving external network.</done>
    <verify>Run `python3.12 -m pytest tests/integration/test_service.py tests/integration/test_compose_runtime.py -q`; with prerequisites, run Compose up/build, health curl, model smoke, `docker compose ps`, and Compose down.</verify>
  </task>
</tasks>
