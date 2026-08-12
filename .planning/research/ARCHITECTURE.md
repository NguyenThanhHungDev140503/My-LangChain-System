# Architecture Research

```text
Browser / REST client / MCP client
              |
        FastAPI service
  auth | dashboard | REST | MCP
              |
  LangChain research + proposal policy
       |         |          |
    9router  LightRAG    Cognee
              |
       PostgreSQL + Redis
              |
        LangSmith traces
```

- Routers authenticate and validate transport only.
- Research service coordinates read-only adapters and creates proposals.
- Approval service atomically changes proposal state and verifies payload hash/expiry.
- Proposal executor is only component allowed to mutate LightRAG/Cognee.
- PostgreSQL is source of truth; Redis is non-authoritative support state.
- Dashboard uses polling while dev sharing through Quick Tunnel.
