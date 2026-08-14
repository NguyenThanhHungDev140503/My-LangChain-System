---
phase: 03
slug: grounded-research-interfaces
status: verified
threats_open: 0
asvs_level: 1
created: 2026-08-13
---

# Phase 03 — Security

> Per-phase security contract: threat register, accepted risks, and audit trail.

---

## Trust Boundaries

| Boundary | Description | Data Crossing |
|----------|-------------|---------------|
| Client to API / MCP | REST browser/client & MCP JSON-RPC client to Orchestrator | Auth Bearer tokens, query, research parameters |
| Settings to Adapters | Internal Settings config to LightRAG and Cognee adapters | Fixed HTTP endpoints, timeout/retry limits, allowed operations |
| Adapters to Upstreams | Read-only retrieval adapters to private LightRAG & Cognee APIs | Query string, dataset name |
| Service to LLM Prompt | Normalized evidence to 9router / LCEL prompt chain | Untrusted evidence text, system instructions |

---

## Threat Register

| Threat ID | Category | Component | Disposition | Mitigation | Status |
|-----------|----------|-----------|-------------|------------|--------|
| T-03-01 | Tampering / Elevation | Settings & Adapters | mitigate | Fixed adapter methods/paths (`POST /context`, `POST /api/v1/search`), no write pathways, typed Settings reject userinfo | closed |
| T-03-02 | Information Disclosure | Retrieval & Contracts | mitigate | Excerpt capped at 500 chars, extra="forbid" Pydantic contracts, credentials/raw errors stripped | closed |
| T-03-03 | Elevation of Privilege | Service Prompt Chain | mitigate | Delimited evidence tags in fixed LCEL prompt, model-generated citations ignored, strict citation derivation from code | closed |
| T-03-04 | Denial of Service | Service Concurrency | mitigate | Absolute monotonic deadline, rate/concurrency limiter, 1-retry cap for transient upstream errors | closed |
| T-03-05 | CSRF / Auth Bypass | MCP Transport | mitigate | Authorization: Bearer required, cookies ignored for MCP, strict allowed_origins check before JSON-RPC/session discovery | closed |
| T-03-06 | Information Disclosure | Observability & Logging | mitigate | Redacted credentials, 9router keys, and raw evidence in tracing telemetry and log messages | closed |

*Status: open · closed*
*Disposition: mitigate (implementation required) · accept (documented risk) · transfer (third-party)*

---

## Accepted Risks Log

No accepted risks.

---

## Security Audit Trail

| Audit Date | Threats Total | Closed | Open | Run By |
|------------|---------------|--------|------|--------|
| 2026-08-13 | 6 | 6 | 0 | gsd-secure-phase |

---

## Sign-Off

- [x] All threats have a disposition (mitigate / accept / transfer)
- [x] Accepted risks documented in Accepted Risks Log
- [x] `threats_open: 0` confirmed
- [x] `status: verified` set in frontmatter

**Approval:** verified 2026-08-13
