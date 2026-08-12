# LangChain Research Orchestrator

## What This Is

Internal LangChain service that unifies 9router, LightRAG, Cognee, and CodeBadger for agent-driven research. It exposes a REST API, MCP interface, and admin dashboard so one administrator can research, inspect cited evidence, and approve controlled writes to knowledge and memory systems.

## Core Value

One trustworthy research-agent workflow that can retrieve evidence, retain approved knowledge, and make every write reviewable before execution.

## Requirements

### Validated

(None yet - ship to validate)

### Active

- [ ] Admin can submit research queries through REST and MCP and receive answers with citations.
- [ ] Agent uses 9router for model access, LightRAG for knowledge retrieval, and Cognee for memory retrieval.
- [ ] Agent creates, but never directly executes, proposals to write LightRAG or Cognee data.
- [ ] Authenticated admin can review, approve, or reject write proposals from a web dashboard.
- [ ] Service records auditable structured logs and LangSmith traces without storing secrets or unredacted sensitive payloads.
- [ ] Service deploys safely on the existing VPS without exposing internal dependency services.

### Out of Scope

- Public multi-user signup, tenancy, and role management - v1 serves one internal administrator.
- Automatic write execution without admin approval - approval is core trust boundary.
- CodeBadger analysis as required research flow - tool can be registered but is not a v1 acceptance requirement.
- Cloudflare Named Tunnel, SSO, and production public hosting - v1 uses Cloudflare Quick Tunnel only for development.
- Background worker queue - synchronous research flow is sufficient for v1.

## Context

- Existing VPS services: 9router as LLM proxy; LightRAG as RAG knowledge graph; Cognee as agent memory; CodeBadger as code-analysis MCP.
- Existing services remain private. Only orchestrator/dashboard is exposed temporarily through Cloudflare Quick Tunnel during development.
- CodeBadger stack includes Postgres and Redis. VPS has limited spare RAM, so orchestration needs explicit resource limits and bounded request concurrency.
- Research so far confirms LangChain `create_agent` supplies a LangGraph-backed agent/tool loop. LangGraph checkpointing supports durable approval interruption/resume.

## Constraints

- **Runtime**: Python/LangChain service in Docker Compose - aligns with existing VPS containers and LangChain ecosystem.
- **LLM**: 9router only - centralizes provider/model routing and credentials.
- **Data writes**: LightRAG/Cognee only after explicit admin approval - prevents agent-initiated data poisoning or unwanted memory retention.
- **Authentication**: Bootstrap one admin from `ADMIN_EMAIL` and `ADMIN_PASSWORD_HASH` in VPS `.env` when auth DB is empty - no public signup.
- **Session security**: Short-lived JWT access token plus rotating refresh token in `HttpOnly`, `Secure`, `SameSite=Strict` cookies - prevents browser JavaScript token access.
- **Deployment**: Preserve `/opt/codebadger/playground`, `/opt/codebadger/pgdata`, and `/opt/codebadger/logs` - persistent CodeBadger state must not be replaced.
- **Network**: Internal services stay Docker-private or loopback-only - Quick Tunnel must only expose orchestrator/dashboard.
- **Observability**: LangSmith and structured JSON logs with correlation IDs - trace agent calls without logging secrets or raw protected data.

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| REST API and MCP interfaces | Supports browser/API consumers and MCP clients through one orchestration core | - Pending |
| Monolithic FastAPI service plus dashboard | Smallest deployable v1; avoids separate frontend/API operational overhead | - Pending |
| Research agent first | Validates useful retrieval/memory workflow before adding long-running agents or CodeBadger routing | - Pending |
| Proposal approval for all writes | Human is required to approve LightRAG/Cognee mutations | - Pending |
| Dashboard login with JWT | Admin login replaces static token while retaining API authorization | - Pending |
| Cloudflare Quick Tunnel for dev | Temporary HTTPS exposure during development; not production ingress | - Pending |
| LangSmith plus structured logs | Gives agent/tool traces and operational correlation without metrics stack scope | - Pending |

## Evolution

This document evolves at phase transitions and milestone boundaries.

**After each phase transition** (via `$gsd-transition`):
1. Requirements invalidated? Move to Out of Scope with reason.
2. Requirements validated? Move to Validated with phase reference.
3. New requirements emerged? Add to Active.
4. Decisions to log? Add to Key Decisions.
5. "What This Is" still accurate? Update if drifted.

**After each milestone** (via `$gsd-complete-milestone`):
1. Full review of all sections.
2. Core Value check - still the right priority?
3. Audit Out of Scope - reasons still valid?
4. Update Context with current state.

---
*Last updated: 2026-08-12 after initialization*
