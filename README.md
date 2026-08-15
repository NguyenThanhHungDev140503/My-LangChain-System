# LangChain Research Orchestrator

Internal LangChain service that unifies 9router, LightRAG, Cognee, and
CodeBadger for agent-driven research. Phase 1 ships the safe service
foundation: typed settings, redacted observability, and a locked-down
deployment surface.

This README documents how to **start the orchestrator container** and
nothing else — feature work lives in later phases.

## Policy in one paragraph

The orchestrator is a single non-root container reachable only through
loopback on the VPS host. It depends on 9router, LightRAG, Cognee,
CodeBadger, Postgres, and Redis through the pre-existing Docker network
`orchestrator_dependencies` and exposes **no** port to the LAN. Cloudflare
Quick Tunnel reaches the dashboard by binding to the host's loopback
interface, so the tunnel is the only public path during development. There
is no fallback or default 9router endpoint — operators must set
`NINE_ROUTER_BASE_URL` explicitly.

## Prerequisites

* Docker Engine 27+ with Compose v2
* VPS host that already owns the `orchestrator_dependencies` external network
  (managed by VPS ops; this repo never creates or deletes it)
* A populated `.env` file (see [Environment](#environment))

## Startup

```bash
# 1. Copy and fill the env file
cp .env.example .env
$EDITOR .env

# 2. Build and start
docker compose build
docker compose up -d orchestrator

# 3. Verify
curl -fsS http://127.0.0.1:8000/health/live
# → {"status":"ok","service":"langchain-research-orchestrator", ...}
```

The single service in this compose file is `orchestrator`. There are no
`depends_on` entries because dependency services live on the external
network and are owned by VPS ops.

## Endpoints

| Path | Purpose | Auth |
|------|---------|------|
| `GET /health/live` | Process liveness; always 200 when the worker is up | none |
| `GET /health/ready` | Readiness; 200 only after Settings are loaded | none |
| `GET /internal/model-probe` | Probes 9router; 503 when `ENABLE_MODEL_PROBE=false` | internal |

The probe endpoint is **always** registered but disabled by default. Phase 6
verification flips `ENABLE_MODEL_PROBE=true`, runs the probe, and flips it
back to `false`.

## Network: loopback only

The compose file binds `127.0.0.1:${APP_PORT:-8000}:8000`. Three
consequences:

1. The dashboard is unreachable from the LAN. Operators who need local
   access SSH-tunnel to the host or use Cloudflare Quick Tunnel.
2. There is no `0.0.0.0:8000` mapping anywhere in this repo. A
   misconfigured override that publishes to `0.0.0.0` would be caught by
   the static security test (`tests/integration/test_compose_security.py`).
3. Quick Tunnel reaches the dashboard via the host's loopback interface,
   so the loopback binding is the integration point with the tunnel, not
   a separate network surface.

## Secrets: redaction guarantees

* `NINE_ROUTER_API_KEY` and `LANGSMITH_API_KEY` are required by the
  container but never echoed in `/health/*` responses, structured logs,
  or LangSmith traces. The Phase 1 redaction primitives (`redact`,
  `sanitize_trace_metadata`, `log_event`) cover every event category and
  the same sensitive-key set is reused in compose-side assertions.
* `.env` is excluded from version control by `.gitignore`. `.env.example`
  contains only placeholder strings — operators see `replace-with-secret`
  in the diff and never an actual key.
* The runtime test (`tests/integration/test_compose_runtime.py`) probes
  `/health/live` and the container logs and fails if any
  `NINE_ROUTER_API_KEY` / `LANGSMITH_API_KEY` / `Bearer` / `sk-…` pattern
  appears in the response or stdout.

## Tracing: disabled by default

`LANGSMITH_TRACING=false` makes `TracingManager` a strict no-op:

* No `RunTree` is constructed.
* No callback is registered.
* No network call to `api.smith.langchain.com` is possible.

The `/internal/model-probe` response never advertises a fake `trace_id`
when tracing is disabled — the field is omitted from the JSON instead of
echoing a placeholder. Operators who enable tracing must also set
`LANGSMITH_API_KEY`; the redaction primitives still apply.

## No-live-credential policy

* No code path in this repo reads `.env`, `$NINE_ROUTER_API_KEY`, or any
  other secret directly. `Settings` is the single source of truth and the
  container's env mapping is the only injection point.
* No commit history entry in `git log -p` should contain a `sk-…`,
  `Bearer`, or `9router_api_key=` substring. Operators who paste a key
  into a test fixture should rotate the key immediately.
* The static security test greps `compose.yml`, `.env.example`,
  `Dockerfile`, and `README.md` for credential-shaped strings and fails
  the build on a hit.

## Operations cheatsheet

### Phase 4 database upgrade

This repository has no migration runner. Before deploying Phase 4 execution
claim support to an existing PostgreSQL database, an operator must run
`migrations/20260815_phase4_execution_claim.sql` with a trusted PostgreSQL
client, then verify the `proposals.execution_key` and
`proposals.execution_started_at` columns exist. Do not assume ORM metadata
creation applies this upgrade in production.

| Action | Command |
|--------|---------|
| Build only | `docker compose build` |
| Start | `docker compose up -d orchestrator` |
| Stop | `docker compose down` |
| Tail logs | `docker compose logs -f orchestrator` |
| Inspect health | `curl -fsS http://127.0.0.1:8000/health/live` |
| Static security test | `pytest tests/integration/test_compose_security.py -q` |
| Runtime security test | `ORCHESTRATOR_RUNTIME_TESTS=1 pytest tests/integration/test_compose_runtime.py -q` |

The runtime test skips automatically when `ORCHESTRATOR_RUNTIME_TESTS != 1`,
when the Docker daemon is unreachable, or when the
`orchestrator_dependencies` external network is missing. CI without a
Docker daemon can still ship.

## What this README does not cover

* Authentication, research flow, approval flow, dashboard — Phase 2–5.
* Cloudflare Named Tunnel, production ingress — v2 (`OPS-02`).
* Bootstrap admin preparation — Phase 2 (`AUTH-01`).

---
*Phase 1 — Safe Service Foundation*
