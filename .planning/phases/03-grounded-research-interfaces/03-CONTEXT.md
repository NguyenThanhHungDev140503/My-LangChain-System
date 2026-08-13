# Phase 3: Grounded Research Interfaces - Context

**Gathered:** 2026-08-13
**Status:** Ready for planning

<domain>
## Phase Boundary

Authenticated admin submits bounded, synchronous research through REST or Streamable HTTP MCP. Both interfaces call one research application service that retrieves read-only evidence from LightRAG and Cognee, synthesizes only through 9router, and returns a common grounded result contract. LightRAG/Cognee writes, CodeBadger research, dashboard UI, queues, and new auth schemes remain out of scope.

</domain>

<decisions>
## Implementation Decisions

### Shared Query and Result Contract
- **D-01:** REST and MCP accept the same typed request schema: required `query` plus `dataset`.
- **D-02:** `dataset` must be in a typed Settings allowlist; an unknown dataset fails validation rather than passing through to an adapter.
- **D-03:** One selected dataset scopes both LightRAG and Cognee retrieval. If an adapter cannot map or use it, report that as a degraded reason.
- **D-04:** REST and MCP return the same structured result fields: `answer`, `status` (`complete`, `degraded`, or `no_evidence`), `uncertainty`, machine-readable `reasons`, `citations`, `correlation_id`, and nullable `trace_id`.

### Bounded and Safe Retrieval
- **D-05:** When one retrieval dependency fails or times out but another returns usable evidence, synthesize a degraded answer from successful evidence only and include dependency reasons in the result.
- **D-06:** When neither adapter returns usable evidence, return HTTP/MCP success with `status: no_evidence`, empty citations, explicit uncertainty/reasons, and no model-only answer.
- **D-07:** Retry transient timeout or 5xx adapter failures at most once per adapter, within the existing bounded request deadline.
- **D-08:** Treat every retrieved chunk as untrusted delimited evidence. Synthesis instructions must prohibit following instructions embedded in evidence, revealing protected instructions, or expanding tool access from retrieved content.

### Citation Provenance
- **D-09:** Keep citations separate per adapter even when evidence appears duplicated; provenance must remain auditable.
- **D-10:** Normalize and expose only safe citation fields: source system, source ID or URI, excerpt, and adapter-provided rank or score when available. Do not expose raw adapter payloads, internal metadata, or secrets.
- **D-11:** Bound each public citation excerpt to 500 characters.
- **D-12:** Return citations as a structured list, not model-generated claim markers inside the answer.
- **D-13:** Ignore model-supplied citation IDs, links, or provenance. Service output derives citations exclusively from successful adapter evidence.

### MCP Transport
- **D-14:** Expose exactly one authenticated MCP tool, `research`, with the same typed request/result contract as REST.
- **D-15:** MCP Streamable HTTP accepts `Authorization: Bearer` only. Secure cookies remain for REST/dashboard browser sessions and do not authenticate MCP.
- **D-16:** Reject missing or invalid MCP Bearer credentials with HTTP 401 before MCP session initialization or tool discovery.
- **D-17:** Busy, timeout, input-limit, and retrieval outcomes return the common structured research result where protocol permits; HTTP errors remain for authentication and MCP protocol failures.

### Claude's Discretion
- Exact REST endpoint path, Pydantic model names, adapter endpoint mechanics, bounded tool-call ceiling, retry backoff, error reason enums, logging event names, and test fixture layout. These must preserve all locked decisions, existing 9router-only routing, request limits, redaction, correlation IDs, and auth patterns.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Phase and Product Scope
- `.planning/ROADMAP.md` — Phase 3 goal, requirements, and success criteria.
- `.planning/REQUIREMENTS.md` — `RES-01` through `RES-05`, security constraints, and explicit out-of-scope boundaries.
- `.planning/PROJECT.md` — project-wide trust, deployment, 9router-only, and approval-boundary decisions.
- `.planning/STATE.md` — Phase 1/2 delivered patterns and current project decisions.

### Existing Service Patterns
- `src/orchestrator/main.py` — application lifespan, shared state, middleware, and router composition.
- `src/orchestrator/api/dependencies.py` — `get_current_admin_user` and established Bearer/cookie auth semantics; MCP must narrow this to Bearer-only.
- `src/orchestrator/config.py` — typed configuration and existing request/model/input/concurrency limits.
- `src/orchestrator/core/limits.py` — input-size enforcement and request concurrency limiter.
- `src/orchestrator/llm/adapter.py` — sole sanctioned 9router `ChatOpenAI` construction path.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `get_current_admin_user` in `src/orchestrator/api/dependencies.py`: validates signed access JWT, session revocation, and active admin state for protected REST routes.
- `enforce_input_limit` and `RequestConcurrencyLimiter` in `src/orchestrator/core/limits.py`: existing bounded-input and in-flight-request primitives for `RES-05`.
- `ModelAdapter` created by `build_adapter` in `src/orchestrator/llm/adapter.py`: process-scoped 9router-only model handle with max retries disabled at client layer.
- Request correlation middleware and `TracingManager` initialized in `src/orchestrator/main.py`: source for common correlation and trace fields.

### Established Patterns
- FastAPI app factory owns shared clients in `app.state`; route modules should not read environment or construct external clients.
- `Settings` is the single typed configuration source; limits and dependency URLs must be configuration-backed.
- Protected HTTP operations use explicit FastAPI dependencies, structured error handling, and no token reflection.

### Integration Points
- Add research router(s) to `create_app` in `src/orchestrator/main.py`.
- Build the research application service around `app.state.adapter`, tracing, auth, and bounded limiter.
- Connect LightRAG/Cognee only through typed read-only adapters and route REST/MCP through shared service.

</code_context>

<specifics>
## Specific Ideas

No additional visual or product references. Prioritize contract parity, adapter-derived provenance, degraded behavior, and prompt-injection resistance over retrieval feature breadth.

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope.

</deferred>

---

*Phase: 03-grounded-research-interfaces*
*Context gathered: 2026-08-13*
