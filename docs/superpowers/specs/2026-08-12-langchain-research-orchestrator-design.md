# LangChain Research Orchestrator Design

## Purpose

Build one internal research-agent service over existing VPS capabilities:

- 9router supplies model routing.
- LightRAG supplies knowledge-graph retrieval and approved ingestion.
- Cognee supplies approved agent memory.
- CodeBadger remains optional read-only integration, outside v1 critical path.

One admin uses REST, MCP, and browser dashboard. Agent answers include grounded citations. Every LightRAG/Cognee mutation requires explicit admin approval.

## Architecture

```text
Browser dashboard / REST client / MCP client
                  |
            FastAPI monolith
 auth | dashboard | REST | MCP | LangChain core
                  |
      9router | LightRAG | Cognee | optional CodeBadger
                  |
     PostgreSQL durable state | Redis support state
                  |
                LangSmith
```

FastAPI owns transport, authentication, application services, and dashboard assets. REST and MCP call same research/approval services; adapters encapsulate external service contracts.

PostgreSQL is source of truth for users, refresh sessions, research records, proposals, approvals, execution state, and audit events. Redis has only cache, rate-limit, and short-lived revocation/coordination state.

## Authentication

If user storage is empty, startup creates exactly one admin using `ADMIN_EMAIL` and `ADMIN_PASSWORD_HASH`. No signup endpoint exists.

Login verifies Argon2id hash. Browser receives short-lived access JWT and rotating opaque refresh token in `HttpOnly`, `Secure`, `SameSite=Strict` cookies. REST/MCP programmatic clients use short-lived bearer token. Logout revokes refresh session. Login is rate-limited and audit logged.

JWT validates issuer, audience, signature algorithm, expiry, subject, and token ID. Secrets, passwords, cookies, and authorization headers never reach browser responses, logs, or LangSmith.

## Research Flow

1. Authenticated REST or MCP caller submits bounded query.
2. Service assigns `request_id` and `research_run_id`.
3. LangChain `create_agent` calls 9router only.
4. Typed read adapters retrieve LightRAG evidence and selected Cognee memory.
5. Agent creates structured response: answer, uncertainty, citations, correlation ID, trace ID.
6. Citation originates only from adapter output. Model does not generate source IDs.
7. Optional dependency failure returns a clear degraded result, never invented evidence.

Policy, authorization, budgets, timeouts, and tool schemas are deterministic service logic. Prompts, retrieved documents, and tool output are untrusted data and cannot modify policy or approval requirements.

## Write Approval Flow

Only proposal executor may mutate LightRAG or Cognee.

1. Agent/client requests allowlisted mutation.
2. Research/policy service validates schema and creates immutable PostgreSQL proposal with action type, payload snapshot/hash, reason, evidence, creator, expiry, and trace IDs.
3. Proposal status is `pending`; no downstream mutation happens.
4. Dashboard shows redacted target, action, evidence, payload preview, hash, and expiry.
5. Admin approves or rejects. Approval binds exact payload hash and is audit logged.
6. Executor atomically claims approved proposal, performs exact mutation with idempotency key, then records success/failure.
7. Double submits, retries, restarts, rejection, expiry, and altered payload cannot cause duplicate or unauthorized mutation.

Proposal expires after 24 hours. Editing payload requires a new proposal.

## Dashboard

Dashboard includes:

- Login/logout.
- Research form and result view.
- Citation/evidence display and uncertainty status.
- Proposal pending/history list.
- Proposal detail with approve/reject action and reason.
- Audit history for auth, research, decisions, and execution.

Dashboard uses request/response polling, not SSE. It stores no bearer token in local storage.

## Observability

Structured JSON logs use `request_id`, `research_run_id`, `proposal_id`, adapter/tool name, latency, status, and error classification. Sensitive data is redacted before emission.

LangSmith receives sanitized trace metadata for agent/model/tool observability. Do not export secret, raw protected corpus, cookies, authorization headers, or private payloads.

## VPS Development Deployment

Deploy orchestrator as Docker Compose service with explicit memory limit, one application worker, low request concurrency, health/readiness endpoints, and internal dependency URLs.

Cloudflare Quick Tunnel exposes only dashboard/orchestrator during development. It is not production ingress, has an unstable public URL, and does not support SSE. 9router, LightRAG, Cognee, CodeBadger, Postgres, Redis, and persistent state remain private.

Deployment must preserve existing `/opt/codebadger/playground`, `/opt/codebadger/pgdata`, and `/opt/codebadger/logs` state. No destructive Docker cleanup or volume deletion is part of normal deployment.

## Non-Goals

- Multi-user, RBAC, tenancy, SSO, public signup, password reset.
- Automatic memory/knowledge writes.
- Arbitrary shell, URL fetch, SQL, or CPGQL tools.
- Worker queue platform and long-running async workflows.
- Production Cloudflare Tunnel/Access setup.
- CodeBadger as mandatory research flow.

## Verification

- Auth test: empty DB bootstrap, login/refresh/logout, expired/revoked tokens, rate limit.
- Research test: REST and MCP return matching structured result with adapter-derived citations.
- Policy test: prompt injection/retrieved content cannot trigger direct write or unauthorized tool.
- Approval test: no write before approve; double approve/retry/restart executes once; rejected/expired/altered payload does not execute.
- Observability test: seeded secret/cookie/auth values do not appear in logs or traces.
- Deployment test: all dependency services remain private; Quick Tunnel reaches only app; health checks pass.
