# Phase 3: Grounded Research Interfaces - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves alternatives considered.

**Date:** 2026-08-13
**Phase:** 3-Grounded Research Interfaces
**Areas discussed:** Query contract, Retrieval failure policy, Citations, MCP auth

---

## Query Contract

| Option | Description | Selected |
|--------|-------------|----------|
| `query` only | Small fixed contract; default scope only. | |
| Query + dataset | Admin selects retrieval dataset. | ✓ |
| Query + dataset + top_k | Expose retrieval breadth. | |

**User's choice:** Query + dataset, allowlisted in typed configuration and applied to both adapters.
**Notes:** Shared response uses status, uncertainty/reasons, citations, correlation ID, and nullable trace ID.

---

## Retrieval Failure Policy

| Option | Description | Selected |
|--------|-------------|----------|
| Degraded answer | Synthesize only successful evidence and report dependency failure. | ✓ |
| Fail entire request | No answer when either source fails. | |
| Raw evidence fallback | Return unsynthesized source output. | |

**User's choice:** Degraded answer; both sources unavailable produce structured `no_evidence`, never model-only answer.
**Notes:** Retry transient adapter failure once at most. Delimit all retrieved material as untrusted evidence and prohibit acting on its instructions.

---

## Citations

| Option | Description | Selected |
|--------|-------------|----------|
| Keep each source | Preserve per-adapter provenance. | ✓ |
| Dedupe by source ID | Merge matching source IDs. | |
| Dedupe by excerpt | Merge similar text. | |

**User's choice:** Keep each source. Expose normalized safe provenance, bounded 500-character excerpts, and citations list only.
**Notes:** Ignore all model-generated citations; service derives citations from adapter evidence only.

---

## MCP Auth

| Option | Description | Selected |
|--------|-------------|----------|
| Bearer only | MCP client sends `Authorization: Bearer`; no cookie auth. | ✓ |
| Bearer or cookie | Reuse REST browser auth. | |
| Separate MCP API token | Create new credential lifecycle. | |

**User's choice:** Bearer-only transport; HTTP 401 before MCP session/tool discovery if authentication fails.
**Notes:** One `research` tool, same typed REST schema and result. Limits/retrieval failures use structured result semantics.

---

## Claude's Discretion

- Exact endpoints, internal model names, adapter protocol details, bounded tool-call limit, retry delay, reason enums, logging events, and tests.

## Deferred Ideas

None.
