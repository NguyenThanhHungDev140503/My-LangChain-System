# Pitfalls Research

| Pitfall | Prevention | Phase |
|---|---|---|
| Agent directly mutates downstream data | One proposal/executor path; exact payload hash; idempotency key | Approval workflow |
| Approval replay after restart/double click | PostgreSQL compare-and-set state transitions and audit ledger | Approval workflow |
| Prompt injection via RAG/tool output | Treat retrieved content as untrusted; typed allowlisted tools and policy outside prompts | Research core |
| JWT/cookie misuse | Argon2id, short access JWT, rotating hashed refresh tokens, CSRF/origin checks | Authentication |
| Secrets leak in traces/logs | Redaction before logging/LangSmith export; no raw credentials in DB | Observability |
| Quick Tunnel used as production ingress | Dev only; no SSE; keep dependencies private | Deployment |
| VPS memory exhaustion | One worker, low concurrency, time/token/input bounds, container memory limit | Deployment |
| Internal service exposure | Private Docker network/loopback; do not publish dependency ports | Deployment |
