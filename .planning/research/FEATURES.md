# Features Research

## V1 Table Stakes

- Authenticated admin login and logout.
- REST and MCP research query interfaces.
- LightRAG and Cognee read adapters with source provenance.
- Structured answer with citations and uncertainty.
- Pending proposal creation for every LightRAG/Cognee mutation.
- Dashboard approval/rejection and append-only audit trail.
- Idempotent approved execution, expiry, timeout, bounded retry, health endpoints.
- JSON logs and LangSmith tracing with redaction.

## V1 Differentiators

- Evidence cards and evidence-linked proposal previews.
- Explicit distinction between RAG evidence and memory context.
- Exact approved payload hash and execution idempotency key.
- Feature-flagged read-only CodeBadger connector.

## Anti-Features

- Automatic mutation, public signup, tenant/RBAC system, arbitrary network/shell/SQL tools, SSE through Quick Tunnel, and production Quick Tunnel ingress.
