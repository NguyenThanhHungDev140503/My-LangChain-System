---
phase: 05-admin-dashboard
status: secured
threats_open: 0
register_origin: retroactive-stride
verified_at: 2026-08-17
---

# Phase 05 Security Verification

## Scope

Admin dashboard browser authentication, refresh sessions, login protection,
proposal and audit APIs, SPA static serving, frontend token handling, polling,
and container exposure.

## Trust Boundaries

- Browser dashboard to orchestrator REST API.
- Bearer-authenticated MCP clients to `/mcp`.
- Orchestrator to PostgreSQL and Redis session state.
- Orchestrator to private 9router, LightRAG, Cognee, and CodeBadger services.
- Proposal data to administrator approval and downstream execution.
- Generated frontend assets to FastAPI static serving.

## Threat Register

| ID | Category | Component | Disposition | Status | Evidence |
|---|---|---|---|---|---|
| SEC-05-01 | Spoofing / session hijacking | Redis session validation | Production Redis is wired during lifespan; missing or failing Redis validation fails closed. | CLOSED | `src/orchestrator/main.py:72-74`; `src/orchestrator/core/session_store.py:26-31`; `src/orchestrator/api/dependencies.py:60-81`; auth regression tests |
| SEC-05-02 | Spoofing / replay | Refresh rotation | Refresh row is locked, revoked, replaced, and committed transactionally; reuse returns `401`. | CLOSED | `src/orchestrator/api/auth.py:135-159`; `tests/integration/test_auth_api.py` |
| SEC-05-03 | Brute force | Login | Redis-backed fixed-window failure limit keyed by hashed client IP and email; successful login clears failures. | CLOSED | `src/orchestrator/api/auth.py:97-121`; `src/orchestrator/core/session_store.py:45-76`; auth rate-limit tests |
| SEC-05-04 | CSRF | Cookie-authenticated REST | `HttpOnly`, `Secure`, `SameSite=Strict` cookies and Bearer-only MCP reduce cross-site exposure. | ACCEPTED | Cookie settings and MCP origin/auth checks |
| SEC-05-05 | Information disclosure | Audit API | Audit detail is recursively redacted before response serialization. | CLOSED | `src/orchestrator/api/audit.py:53-59`; `tests/integration/test_audit_api.py` |
| SEC-05-06 | Privilege escalation | Proposal APIs | Proposal routes require active admin authentication and enforce lifecycle authorization. | CLOSED | `src/orchestrator/api/proposals.py`; `src/orchestrator/api/dependencies.py` |
| SEC-05-07 | Information disclosure | Proposal detail | Payload, evidence, execution output, errors, and audit previews are redacted. | CLOSED | `src/orchestrator/proposals/service.py`; proposal API tests |
| SEC-05-08 | Tampering / replay | Proposal approval | Row locking, immutable payload hash validation, expiry, state transitions, and audit events protect approval. | CLOSED | `src/orchestrator/proposals/service.py:184-234,375-442` |
| SEC-05-09 | Path traversal | SPA fallback | Resolved candidate containment prevents serving files outside static root, including symlink escapes. | CLOSED | `src/orchestrator/main.py:194-197`; dashboard regression tests |
| SEC-05-10 | Unknown-service routing | SPA fallback | Exact and descendant `/api`, `/health`, `/internal`, and `/mcp` paths return `404`. | CLOSED | `src/orchestrator/main.py:202-205`; dashboard routing tests |
| SEC-05-11 | Container exposure | Docker runtime | Non-root UID, read-only root, dropped capabilities, no-new-privileges, loopback binding, and private dependency network remain enforced. | ACCEPTED | `Dockerfile`; `compose.yml`; static security tests |
| SEC-05-12 | Availability | Frontend polling | Polling is foreground-only and cleaned up on unmount; slow responses may overlap. | ACCEPTED | `frontend/src/components/ProposalsTab.tsx:13-16` |
| SEC-05-13 | Token exposure | Frontend | Cookies are sent with `credentials: include`; no local/session storage token persistence. | CLOSED | `frontend/src/api/client.ts`; source inspection and dashboard tests |
| SEC-05-14 | Token transport | Cookie attributes | Access and refresh cookies use bounded lifetimes and secure attributes. | CLOSED | `src/orchestrator/api/auth.py:52-68` |
| SEC-05-15 | Authorization bypass | Audit history | Audit endpoint requires active admin authentication. | CLOSED | `src/orchestrator/api/audit.py:37-45`; audit authorization tests |
| SEC-05-16 | Credential leakage | Health/deployment envelope | Health output is sanitized; dependency services remain private and credentials are not exposed in responses. | CLOSED | `src/orchestrator/api/health.py`; compose security tests |

## Required Controls Verified

- Redis session store initialized for production and closed on shutdown.
- Authentication fails closed when Redis session validation is unavailable.
- Failed login attempts are rate limited without storing raw credentials.
- Audit detail is redacted before serialization.
- Refresh sessions are single-use and row-locked.
- SPA fallback rejects traversal and unknown service prefixes.
- Dashboard uses secure cookies and no browser bearer-token storage.
- Proposal and audit routes require an active administrator.
- Runtime container remains hardened and dependency services remain private.

## Verification Evidence

- `python3 -m pytest -q`: `196 passed, 7 skipped`.
- `npm run build` in `frontend/`: passed.
- `git diff --check`: passed.
- Existing skipped tests are Docker runtime tests requiring `ORCHESTRATOR_RUNTIME_TESTS=1`.
- Full Docker image build remains unverified because registry image pull previously timed out.

## Accepted Residual Risks

- Same-site CSRF risk remains for future cookie-authenticated endpoints unless Origin validation or CSRF tokens are added.
- No standalone concurrent refresh-request regression test exists; PostgreSQL row-lock implementation and sequential reuse coverage are present.
- Full Docker image build requires registry availability.
- Slow downstream responses can overlap foreground proposal polling requests.

## Audit Trail

### Security Audit 2026-08-17

| Metric | Count |
|---|---:|
| Threats found | 16 |
| Closed | 12 |
| Accepted risks | 4 |
| Open | 0 |

Initial retroactive audit findings SEC-05-01, SEC-05-03, SEC-05-05, and
SEC-05-10 were remediated and regression-tested in commits `1ef60ac`,
`d14b6d6`, `88b4d37`, and `655ab38`.
