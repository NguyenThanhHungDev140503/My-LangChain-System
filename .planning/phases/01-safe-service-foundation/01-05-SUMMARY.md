---
phase: 01-safe-service-foundation
plan: 05
subsystem: infra
tags: [docker, compose, deployment, security, lockdown, ci]

# Dependency graph
requires:
  - phase: 01-safe-service-foundation
    plan: 04
    provides: "TracingManager + redacted observability contract that compose runtime must preserve"
  - phase: 01-safe-service-foundation
    plan: 03
    provides: "Typed Settings + 9router adapter contract that compose env mapping must mirror"
  - phase: 01-safe-service-foundation
    plan: 02
    provides: "Logging/ID/redaction primitives that compose runtime must keep redacted"
provides:
  - "Production-safe Dockerfile with exact-locked hash install before source copy"
  - "Compose file with single orchestrator service on loopback host port"
  - "Hash-pinned runtime lockfile + env example mirroring 17 Settings + 2 resource vars"
  - "Static + opt-in runtime compose security tests"
  - "Operator-facing deployment README"
  - "Health-route fix: GET /health/live and /health/ready now resolve Settings through Depends instead of treating it as a request body"
affects:
  - "Phase 6 deployment work (DEP-01 / DEP-02 / DEP-03)"
  - "VPS deployment of the orchestrator container"

# Tech tracking
tech-stack:
  added:
    - "python:3.12.11-slim-bookworm (Dockerfile base)"
    - "Docker Compose v2 (compose.yml)"
    - "pip --require-hashes install path (hash-pinned lockfile)"
    - "PyYAML in static security tests (compose parsing)"
  patterns:
    - "Single non-root UID 10001 for both image and compose"
    - "Read-only root filesystem with /tmp tmpfs (mode 1777, noexec, nosuid, nodev)"
    - "Loopback-only published port (127.0.0.1:${APP_PORT:-8000}:8000)"
    - "Settings resolved from app.state via FastAPI Depends() so GET routes work over HTTP"
    - "No fallback/default 9router endpoint — env example hardcodes http://9router:8000/v1"

key-files:
  created:
    - Dockerfile
    - compose.yml
    - .env.example
    - README.md
    - tests/integration/test_compose_runtime.py
  modified:
    - requirements.lock
    - src/orchestrator/api/health.py
    - src/orchestrator/main.py
    - tests/integration/test_compose_security.py
    - .planning/REQUIREMENTS.md

key-decisions:
  - "Dockerfile copies requirements.lock before source and installs with pip --require-hashes so source-only changes never re-trigger lockfile install"
  - "compose.yml joins ONLY the pre-existing orchestrator_dependencies external network; no dependency services defined in this file"
  - "Loopback-only published port keeps the orchestrator unreachable from the LAN; Quick Tunnel is the only public path"
  - "Static tests are Docker-free; runtime test is opt-in via ORCHESTRATOR_RUNTIME_TESTS=1 + docker + external network availability so CI without Docker daemon still ships"
  - "Runtime test never creates or deletes the external orchestrator_dependencies network"
  - "Health endpoints now resolve Settings through Depends(_settings_dep) so FastAPI does not interpret the typed model parameter as a request body"

patterns-established:
  - "Static security tests parse compose.yml/Dockerfile as text and assert invariants — no docker daemon required"
  - "Runtime compose tests gated on ORCHESTRATOR_RUNTIME_TESTS=1 + docker + network availability"
  - "Settings exposure: app.state.settings is set in create_app (immediate) and re-asserted by the lifespan (post-startup)"

requirements-completed:
  - FOUND-01
  - FOUND-02
  - DEP-02

# Metrics
duration: 0min
completed: 2026-08-13
---

# Phase 1 Plan 5: Safe Docker Compose Deployment Surface

**Loopback-only Docker Compose service that boots a locked, non-root, read-only orchestrator and proves it with Docker-free static + opt-in runtime tests.**

## Performance

- **Duration:** single session (worktree-agent-plan05)
- **Started:** 2026-08-13 (worktree agent plan 05)
- **Completed:** 2026-08-13
- **Tasks:** 7
- **Files created:** 6 (Dockerfile, compose.yml, .env.example, README.md, requirements.lock, tests/integration/test_compose_runtime.py)
- **Files modified:** 4 (tests/integration/test_compose_security.py, src/orchestrator/api/health.py, src/orchestrator/main.py, requirements.lock)

## Accomplishments

- `Dockerfile` builds `python:3.12.11-slim-bookworm`, installs `requirements.lock` with
  `pip install --no-cache-dir --require-hashes`, copies source last, runs as
  non-root UID 10001.
- `compose.yml` runs exactly one service, joins only the pre-existing
  `orchestrator_dependencies` external network, binds 127.0.0.1:8000,
  drops all Linux capabilities, sets `no-new-privileges`, mounts a 64M tmpfs
  on /tmp, caps CPU and memory, declares every Settings field + the two
  resource vars explicitly, runs `uvicorn --workers 1`.
- `requirements.lock` carries SHA-256 hashes for every wheel and sdist that
  pip-compile produced against `pyproject.toml` under Python 3.12. The
  hand-rolled first draft was rejected by `--require-hashes` for missing
  transitive constraints (starlette, openai, watchfiles, ...) and was
  regenerated.
- `.env.example` mirrors all 17 Settings fields + 2 resource vars; live
  secrets are placeholders (`replace-with-secret`) and the 9router endpoint
  is hardcoded to the in-network hostname.
- `README.md` documents operator-facing startup, endpoint surface,
  loopback-only binding, secret-redaction policy, disabled-trace mode,
  and the no-live-credential rule.
- `tests/integration/test_compose_security.py` — 23 Docker-free assertions
  parsing compose.yml / Dockerfile / .env.example / pyproject.toml /
  requirements.lock and asserting the deployment contract: single
  service, external-only network, loopback-only port, finite resources,
  UID 10001, cap_drop + no-new-privileges, read-only with /tmp tmpfs,
  every Settings field mapped, no env_file, single worker,
  healthcheck targeting /health/live, Dockerfile lock-install order,
  no live credentials, placeholder secrets in env example.
- `tests/integration/test_compose_runtime.py` — 7 opt-in assertions
  building the image, starting the container, hitting /health/live,
  asserting no secret markers in response body or `docker compose logs`,
  reading /proc/1/cmdline for `--workers 1`, asserting UID 10001, and
  confirming the loopback-only published port. Skips automatically when
  ORCHESTRATOR_RUNTIME_TESTS != 1, when Docker daemon is unreachable,
  or when the external network is missing.

## Task Commits

1. **Task 1: lockfile** — `667bf30` chore(01-05): add hash-pinned runtime lockfile
2. **Task 2-5: Dockerfile, compose.yml, env, README** — `f12a31a` feat(01-05): ship dockerfile, compose.yml, env example, readme, static security test
3. **Task 6: static test fixes** — `35982db` fix(01-05): use PyYAML for compose parsing
4. **Task 7: runtime test** — `a2d5f2a` test(01-05): add opt-in runtime test
5. **Lockfile regen** — `bd910cd` fix(01-05): regenerate requirements.lock with transitive pins
6. **Health-route fix** — `e0a98de` fix(01-05): resolve Settings from app.state via Depends

**Plan metadata:** this SUMMARY (commit pending at plan close).

## Files Created/Modified

- `Dockerfile` — locked non-root image, hash-pinned install, source install last.
- `compose.yml` — single orchestrator service on external network, loopback-only port,
  hardened security, explicit env mapping, single-worker command.
- `.env.example` — Settings mirror with safe placeholders, 9router endpoint in-network.
- `README.md` — operator deployment contract (startup, endpoints, loopback binding,
  secret redaction, disabled trace, no-live-credential policy).
- `requirements.lock` — SHA-256 hash-pinned lockfile matching `pyproject.toml`.
- `tests/integration/test_compose_security.py` — 23 Docker-free assertions.
- `tests/integration/test_compose_runtime.py` — 7 opt-in runtime assertions.
- `src/orchestrator/api/health.py` — Settings resolved via `Depends(_settings_dep)`.
- `src/orchestrator/main.py` — `app.state.settings` set at construction time;
  redundant `/health/ready` alias removed.
- `.planning/REQUIREMENTS.md` — FOUND-01, FOUND-02, DEP-02 marked complete.

## Decisions Made

- Used `python:3.12.11-slim-bookworm` exactly (no `latest`, no `slim`) so the image
  hash is reproducible.
- Pinned lockfile regeneration through `pip-compile --generate-hashes` rather than
  hand-rolling hashes from PyPI's JSON API; the hand-rolled first attempt missed
  transitive constraints and was rejected by `pip --require-hashes`.
- Made health endpoints use `Depends(_settings_dep)` instead of relying on the
  router's own `settings: Settings` parameter (which FastAPI treated as a request
  body and rejected GET requests with 422).
- Static tests use `yaml.safe_load` rather than a bespoke navigator — the first
  iteration tried to navigate YAML by indentation level and missed several
  sub-blocks; PyYAML is already a runtime dep so the cost is zero.
- Runtime test uses `container_name: orchestrator` (asserted by the static test)
  to find the running container, since the static contract owns that name.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Lockfile missing transitive constraints**

- **Found during:** Task 1 (initial `docker compose build`).
- **Issue:** The hand-rolled `requirements.lock` only listed direct deps with
  wheel+sdist hashes. `pip install --require-hashes` rejected transitive
  constraints (`starlette`, `openai`, `watchfiles`, ...) whose version
  bounds were not pinned.
- **Fix:** Regenerated the lockfile inside
  `python:3.12.11-slim-bookworm` using
  `pip-compile --generate-hashes --resolver=backtracking`, so every wheel
  and sdist carries a real SHA-256 hash and the install succeeds.
- **Files modified:** `requirements.lock`.
- **Verification:** `docker compose build orchestrator` succeeds; image builds
  end-to-end and the container starts with the uvicorn command.
- **Committed in:** `bd910cd` (separate fix commit).

**2. [Rule 1 - Bug] GET /health/live returned 422 over uvicorn**

- **Found during:** Task 7 (runtime test) — `/health/live` returned 422
  with "missing body field" instead of the liveness JSON. `test_health.py`
  had been failing on the same condition but was not blocking plan 05
  directly.
- **Issue:** `live(settings: Settings)` and `ready(settings: Settings)` in
  `src/orchestrator/api/health.py` declared the typed Pydantic model as a
  request body parameter. FastAPI rejects GET requests with 422 when a
  body parameter is missing.
- **Fix:** Added a `_settings_dep(request)` that reads Settings from
  `request.app.state.settings`, exposed it as
  `SettingsDep = Annotated[Settings, Depends(_settings_dep)]`, and used
  it in both routes. Readiness additionally reads
  `request.app.state.ready` so the lifespan contract (which flips the flag
  after init) stays intact. `create_app` also writes Settings onto
  `app.state` at construction time so tests that introspect
  `app.state.settings` without entering the lifespan see a valid instance.
- **Files modified:** `src/orchestrator/api/health.py`,
  `src/orchestrator/main.py`.
- **Verification:** `pytest tests/integration/test_health.py tests/integration/test_observability.py`
  passes; runtime test reaches `/health/live` and gets 200.
- **Committed in:** `e0a98de` (separate fix commit).

---

**Total deviations:** 2 auto-fixed (1 blocking, 1 bug).
**Impact on plan:** Both fixes were required to ship the plan's deliverables.
Lockfile regen restored the hash-pinned install path that plan 05 explicitly
required; health-route fix unblocked runtime verification. No scope creep.

## Issues Encountered

- Initial static test parser tried to navigate YAML by indentation level and
  miscounted sub-blocks. Switched to `yaml.safe_load` for reliability.
- First runtime test draft referenced the container by
  `{project_name}-orchestrator-1`, but the compose file pins
  `container_name: orchestrator` (verified by the static test). Switched
  to the literal name.
- `docker compose ps --format json` emits one JSON object per line, not
  an array. The runtime test now parses line-delimited JSON.

## User Setup Required

None - no external service configuration required by this plan.

## Next Phase Readiness

- The deployment envelope is ready for Phase 6 (DEP-01 / DEP-03), which
  will introduce Cloudflare Quick Tunnel exposure and the CodeBadger
  disable switch.
- Operators should now:
  1. `cp .env.example .env` and fill the two secret values.
  2. `docker compose build orchestrator`.
  3. `docker compose up -d orchestrator`.
  4. `curl -fsS http://127.0.0.1:8000/health/live`.
- The static security test is suitable for CI without Docker
  (`pytest tests/integration/test_compose_security.py`).
- The runtime test runs only when explicitly opted in
  (`ORCHESTRATOR_RUNTIME_TESTS=1 pytest tests/integration/test_compose_runtime.py`).

---
*Phase: 01-safe-service-foundation*
*Completed: 2026-08-13*
