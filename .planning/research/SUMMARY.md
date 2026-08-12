# Research Summary

## Recommended V1

- Python 3.12 FastAPI monolith serving REST API, dashboard assets, and MCP Streamable HTTP.
- LangChain `create_agent` for bounded research tool loop; LangGraph with persistent PostgreSQL checkpointer only where approval pause/resume is needed.
- 9router through `langchain-openai` with OpenAI-compatible `base_url`; model names and credentials stay configuration-only.
- LightRAG is evidence corpus; Cognee is selected long-term/session memory; neither replaces PostgreSQL application state.
- PostgreSQL stores users, refresh sessions, proposals, audit events, sanitized research results, and immutable approved payloads. Redis remains cache/rate-limit/revocation support only.
- One admin bootstraps from `ADMIN_EMAIL` and `ADMIN_PASSWORD_HASH`; Argon2id password verification, short access JWT, rotating opaque refresh cookie.
- All LightRAG/Cognee mutations become an immutable proposal. Approval binds exact payload hash, expires after 24 hours, and executes through one idempotent executor path.
- LangSmith traces and JSON logs redact secrets, authorization headers, cookies, and restricted raw content.

## Product Baseline

- Research query returns structured answer, grounded citations, uncertainty, and sanitized correlation/trace ID.
- Dashboard supports login, research request/result, pending proposal queue, proposal detail/diff, approve/reject, and audit history.
- REST and MCP call one application core. MCP is authenticated and exposes only typed, allowlisted tools.
- CodeBadger adapter is optional, read-only, disabled by default, and excluded from v1 critical path.

## Security Boundaries

- LLM, user prompts, retrieved documents, and tool results are untrusted data, never policy authority.
- Dashboard/API is only service exposed via Cloudflare Quick Tunnel during development. 9router, LightRAG, Cognee, CodeBadger, Postgres, and Redis remain private.
- Quick Tunnel is development-only, URL changes after restart, and does not support SSE. Shared dashboard uses polling instead of SSE.
- No arbitrary URL fetch, shell, raw SQL, raw CPGQL, or direct LightRAG/Cognee credentials for browser/MCP clients.

## V1 Limits

- One Uvicorn worker, max two concurrent research requests, bounded model/tool calls, input and timeout limits.
- No multi-user tenancy, public signup, SSO, worker queue, auto-memory, or production ingress in v1.

## Research Sources

- LangChain/LangGraph official docs through Context7.
- FastAPI security docs through Context7.
- Cloudflare Quick Tunnel official docs.
- LightRAG, Cognee, MCP, LangSmith, SQLAlchemy, and Redis official documentation.
