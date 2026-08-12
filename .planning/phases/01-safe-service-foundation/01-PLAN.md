---
phase: 1
plan: 1
type: implementation
wave: 1
depends_on: []
files_modified:
  - pyproject.toml
  - requirements.lock
  - src/orchestrator/__init__.py
  - src/orchestrator/config.py
  - src/orchestrator/main.py
  - src/orchestrator/api/health.py
  - tests/unit/test_config.py
  - tests/integration/test_health.py
autonomous: true
requirements: [FOUND-01, FOUND-02, FOUND-03, FOUND-04]
---

# Safe Service Skeleton and Configuration

<objective>Build first runnable FastAPI slice: typed startup configuration, one-worker app factory, liveness/readiness endpoints, and bounded request settings. Keep all downstream dependencies private by representing their URLs as configuration values only.</objective>

<verification>Run `python3.12 -m pip install --dry-run .`, `python3.12 -m pytest tests/unit/test_config.py tests/integration/test_health.py -q`, `python3.12 -m compileall -q src`, and run lock consistency checks proving every direct dependency is pinned in `requirements.lock`.</verification>

<success_criteria>
- `Settings` validates `APP_ENV`, `APP_HOST`, `APP_PORT`, `LOG_LEVEL`, `NINE_ROUTER_BASE_URL`, `NINE_ROUTER_API_KEY`, `NINE_ROUTER_MODEL`, `REQUEST_TIMEOUT_SECONDS`, `MODEL_TIMEOUT_SECONDS`, `MAX_CONCURRENT_REQUESTS`, `MAX_INPUT_CHARS`, `MAX_OUTPUT_TOKENS`, `ENABLE_MODEL_PROBE`, and LangSmith variables without echoing secret values.
- `pyproject.toml` records concrete Phase 1 compatibility pins selected for this plan: `langchain==0.3.27`, `langchain-core==0.3.72`, `langchain-openai==0.3.28`, and `langsmith==0.3.45`; `requirements.lock` contains the fully resolved third-party dependency graph with hashes. If package metadata rejects this set, revise pins together before execution rather than mixing unresolved ranges.
- `GET /health/live` returns `200 {"status":"ok"}` without dependency calls.
- `GET /health/ready` returns `200` only after valid settings and model-client initialization state; invalid startup configuration fails closed or returns `503` without config values.
- No route accepts provider URL, API key, or model override from request data.
</success_criteria>

<must_haves>
- Python 3.12-compatible package layout under `src/orchestrator/`.
- `main.py` owns composition; route modules do not read `os.environ` or construct clients.
- Default `MAX_CONCURRENT_REQUESTS=2`, finite timeout/token/input bounds, and one Uvicorn worker are documented for later Compose wiring.
- Logs and trace context hooks expose only `request_id`, optional `research_run_id`, operation, status, and safe error class; raw prompts/results remain absent by default.
</must_haves>

<threat_model>Malformed or hostile environment values must not silently select a public model endpoint or unbounded resource setting. Readiness must not become an expensive 9router probe. Request input cannot override credentials, base URL, or model. Startup and health responses must not disclose secret values.</threat_model>

<tasks>
  <task>
    <files>pyproject.toml; requirements.lock; src/orchestrator/__init__.py; src/orchestrator/config.py; src/orchestrator/main.py</files>
    <read_first>Read `.planning/phases/01-safe-service-foundation/01-RESEARCH.md` lines 42-111 and `docs/superpowers/specs/2026-08-12-langchain-research-orchestrator-design.md` lines 14-31.</read_first>
    <action>Create `pyproject.toml`, `requirements.lock`, `src/orchestrator/__init__.py`, `src/orchestrator/config.py`, and `src/orchestrator/main.py`. Define typed `Settings` fields including `ENABLE_MODEL_PROBE`, defaulting it to false with strict boolean parsing and validation. Require `NINE_ROUTER_BASE_URL` to be an `http` or `https` URL with no credentials/query string, require non-empty API key/model, reject non-positive or non-finite bounds, and expose `get_settings()` as sole environment entry point. Pin `langchain==0.3.27`, `langchain-core==0.3.72`, `langchain-openai==0.3.28`, and `langsmith==0.3.45`. Define exact lock workflow from `pyproject.toml` dependency input: run `python3.12 -m pip install pip-tools==7.4.1`, then `pip-compile --generate-hashes --output-file=requirements.lock pyproject.toml`; commit generated lock, regenerate without `--upgrade`, and fail checks when regeneration changes it or direct pins are absent/mismatched. Make package installable. Define `create_app(settings: Settings | None = None) -> FastAPI`; register health routes; store readiness as initialized configuration/client state, not network call. Document Uvicorn command `uvicorn orchestrator.main:create_app --factory --host ${APP_HOST} --port ${APP_PORT} --workers 1`.</action>
    <acceptance_criteria>`Settings` reports variable names/reasons only on failure; `ENABLE_MODEL_PROBE` defaults false and rejects invalid values; `create_app()` has both health routes; no source file outside `config.py` calls `os.environ`; health responses contain no secret/config values.</acceptance_criteria>
    <done>All listed files exist; settings exposes 17 required application/provider/trace fields including probe flag; invalid URL, secret/model, bounds, and probe values fail; app factory and two routes import successfully.</done>
    <verify>Run `python3.12 -m pip install --dry-run .`, `python3.12 -m pytest tests/unit/test_config.py -q`, and `python3.12 -m compileall -q src`; expected PASS.</verify>
  </task>
  <task>
    <files>tests/unit/test_config.py; tests/integration/test_health.py</files>
    <read_first>Read `src/orchestrator/config.py`, `src/orchestrator/main.py`, and `.planning/REQUIREMENTS.md` lines 8-13.</read_first>
    <action>Create configuration and health tests using fixed valid environment including `ENABLE_MODEL_PROBE=false`, `NINE_ROUTER_API_KEY=unit-secret`, `NINE_ROUTER_BASE_URL=http://9router:8000/v1`, `NINE_ROUTER_MODEL=orchestrator-test`, finite bounds, and all LangSmith fields. Test live is dependency-free, readiness reflects initialization, validation never echoes secrets, and no non-config module reads environment. Verify direct dependency pins match `requirements.lock` and deterministic lock regeneration.</action>
    <acceptance_criteria>Tests fail on missing probe mapping/validation, secret echo, readiness network call, direct environment access outside `config.py`, or lock pin drift. Lock checks use `pip-tools==7.4.1`, regenerate with `pip-compile --generate-hashes --output-file=requirements.lock pyproject.toml`, and require a clean diff.</acceptance_criteria>
    <done>Test files assert all Settings fields, probe default/invalid values, both health statuses, secret absence, no-live-network behavior, and exact direct pin matches in `requirements.lock`.</done>
    <verify>Run `python3.12 -m pytest tests/unit/test_config.py tests/integration/test_health.py -q`; expected PASS with no live network access.</verify>
  </task>
</tasks>
