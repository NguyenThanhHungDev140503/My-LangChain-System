# Stack Research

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

Avoid unpinned `latest` images, shared database superuser roles, Redis as durable state, and FastAPI background tasks for durable work.
