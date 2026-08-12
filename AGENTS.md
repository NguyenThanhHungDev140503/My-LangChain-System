<!-- GSD:project-start source:PROJECT.md -->
## Project

**LangChain Research Orchestrator**

Internal LangChain service that unifies 9router, LightRAG, Cognee, and CodeBadger for agent-driven research. It exposes a REST API, MCP interface, and admin dashboard so one administrator can research, inspect cited evidence, and approve controlled writes to knowledge and memory systems.

**Core Value:** One trustworthy research-agent workflow that can retrieve evidence, retain approved knowledge, and make every write reviewable before execution.

### Constraints

- **Runtime**: Python/LangChain service in Docker Compose - aligns with existing VPS containers and LangChain ecosystem.
- **LLM**: 9router only - centralizes provider/model routing and credentials.
- **Data writes**: LightRAG/Cognee only after explicit admin approval - prevents agent-initiated data poisoning or unwanted memory retention.
- **Authentication**: Bootstrap one admin from `ADMIN_EMAIL` and `ADMIN_PASSWORD_HASH` in VPS `.env` when auth DB is empty - no public signup.
- **Session security**: Short-lived JWT access token plus rotating refresh token in `HttpOnly`, `Secure`, `SameSite=Strict` cookies - prevents browser JavaScript token access.
- **Deployment**: Preserve `/opt/codebadger/playground`, `/opt/codebadger/pgdata`, and `/opt/codebadger/logs` - persistent CodeBadger state must not be replaced.
- **Network**: Internal services stay Docker-private or loopback-only - Quick Tunnel must only expose orchestrator/dashboard.
- **Observability**: LangSmith and structured JSON logs with correlation IDs - trace agent calls without logging secrets or raw protected data.
<!-- GSD:project-end -->

<!-- GSD:stack-start source:research/STACK.md -->
## Technology Stack

| Concern | Choice | Reason |
|---|---|---|
| Runtime | Python 3.12 | Stable support across integration stack. |
| API/dashboard | FastAPI + Uvicorn | One async service and typed API contracts. |
| Agent | LangChain `create_agent` | Tool loop and provider abstraction. |
| Durable interrupt | LangGraph + Postgres checkpointer | Approval survives restart. |
| LLM | `langchain-openai` through 9router | Keeps routing and provider credentials centralized. |
| DB | PostgreSQL + SQLAlchemy async + Alembic | Durable auth, proposal, audit, and checkpoint data. |
| Cache/rate limit | Redis | Ephemeral cache, rate limits, token/session revocation. |
| Passwords | `pwdlib[argon2]` | Argon2id password hashing. |
| JWT | PyJWT | Short-lived signed access tokens. |
| Observability | LangSmith + JSON logs | Trace agent/tool activity with redaction. |
| MCP | Official `mcp` Python SDK | Streamable HTTP transport at `/mcp`. |
<!-- GSD:stack-end -->

<!-- GSD:conventions-start source:CONVENTIONS.md -->
## Conventions

Conventions not yet established. Will populate as patterns emerge during development.
<!-- GSD:conventions-end -->

<!-- GSD:architecture-start source:ARCHITECTURE.md -->
## Architecture

Architecture not yet mapped. Follow existing patterns found in the codebase.
<!-- GSD:architecture-end -->

<!-- GSD:skills-start source:skills/ -->
## Project Skills

No project skills found. Add skills to any of: `.claude/skills/`, `.agents/skills/`, `.cursor/skills/`, `.github/skills/`, or `.codex/skills/` with a `SKILL.md` index file.
<!-- GSD:skills-end -->

<!-- GSD:workflow-start source:GSD defaults -->
## GSD Workflow Enforcement

Before using Edit, Write, or other file-changing tools, start work through a GSD command so planning artifacts and execution context stay in sync.

Use these entry points:
- `/gsd-quick` for small fixes, doc updates, and ad-hoc tasks
- `/gsd-debug` for investigation and bug fixing
- `/gsd-execute-phase` for planned phase work

Do not make direct repo edits outside a GSD workflow unless the user explicitly asks to bypass it.
<!-- GSD:workflow-end -->



<!-- GSD:profile-start -->
## Developer Profile

> Profile not yet configured. Run `/gsd-profile-user` to generate your developer profile.
> This section is managed by `generate-claude-profile` -- do not edit manually.
<!-- GSD:profile-end -->
