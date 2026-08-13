# Phase 3 Research: Grounded Research Interfaces

**Date:** 2026-08-13  
**Scope:** Bounded read-only REST/MCP research. No LightRAG/Cognee writes, CodeBadger, queue, dashboard, or new auth scheme.

## Requirement Coverage

| Requirement | Implementation target | Test evidence |
|---|---|---|
| `RES-01` | Admin-protected async REST route calls one shared `ResearchService`; returns answer, status, uncertainty, reasons, citations, correlation ID, nullable trace ID. | REST valid/error/degraded/no-evidence/busy/deadline tests. |
| `RES-02` | One Streamable HTTP MCP endpoint exposes only `research`, sharing REST Pydantic request/result models and service. Bearer only. | Auth-before-initialize/discovery and REST/MCP parity tests. |
| `RES-03` | Fixed read-only `LightRAGReadAdapter` and `CogneeReadAdapter` normalize evidence. Typed dataset allowlist maps same dataset to both. | Adapter schema/path/method/mapping tests. |
| `RES-04` | Service builds citations from normalized adapter evidence only: system, ID/URI, excerpt <=500 chars, optional rank/score. | Provenance, clipping, duplicate-system, raw-metadata, model-fake-citation tests. |
| `RES-05` | Existing input cap/limiter plus one total deadline, two concurrent reads, one retry only for timeout/5xx, bounded evidence/model output. | Retry, cancellation, saturation, partial failure, double failure tests. |

## Locked Decisions

- `D-01` to `D-04`: REST/MCP share typed `query` and `dataset`; typed settings allowlist validates dataset; one dataset scopes both adapters; same structured result contract.
- `D-05` to `D-07`: partial usable evidence gives `degraded`; zero usable evidence gives successful `no_evidence`, no citations, no model-only answer; retry timeout/5xx once within total deadline.
- `D-08`: retrieved chunks are delimited untrusted data. They cannot override instructions, reveal protected instructions, or expand access.
- `D-09` to `D-13`: retain adapter-separated provenance, expose safe fields only, cap excerpts at 500 chars, return structured citations outside answer, ignore model citation data.
- `D-14` to `D-17`: one MCP `research` tool; Bearer-only MCP; reject invalid/missing credentials before MCP initialization/discovery; auth/protocol errors stay HTTP errors.

## Primary-Source Findings

### MCP transport/auth

- Streamable HTTP needs one endpoint supporting `POST` and `GET`. Each client JSON-RPC message is a new `POST`; client accepts `application/json` and `text/event-stream`, server may return either. [MCP Transport Specification](https://modelcontextprotocol.io/specification/2025-03-26/basic/transports)
- MCP requires Origin validation, recommends loopback bind for local service, and recommends authentication. Existing Compose loopback bind fits; add explicit `/mcp` Origin policy. [MCP Transport Specification](https://modelcontextprotocol.io/specification/2025-03-26/basic/transports)
- MCP HTTP tokens use `Authorization: Bearer <access-token>` on every request, never URI query string. Invalid/expired tokens require `401`. Create Bearer-only dependency; existing REST dependency permits cookie fallback and cannot serve MCP unchanged. [MCP Authorization Specification](https://modelcontextprotocol.io/specification/2025-03-26/basic/authorization)
- Official MCP Python SDK supports Streamable HTTP. Current v2 is breaking from v1, so Phase must pin tested version before coding, not use floating latest. [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)

### FastAPI and current repo

- Awaitable I/O requires `async def`; direct blocking helper calls still block event loop. Use async HTTP adapters. [FastAPI async docs](https://fastapi.tiangolo.com/async/)
- `main.py` owns app state/lifespan. Initialize shared HTTP clients, adapters, limiter, service there; routes never read environment or construct clients.
- `get_current_admin_user` accepts Bearer or `access_token` cookie. Extract shared JWT/session/admin validation, then add MCP Bearer-only wrapper.
- `RequestConcurrencyLimiter.acquire()` currently waits without timeout despite docstring. Service must bound acquire with remaining total deadline, return structured busy reason, then release reliably.

### LangChain / 9router

- Repo pins `langchain==0.3.21`, `langchain-core==0.3.55`, `langchain-openai==0.2.12`. Preserve pins absent standalone upgrade work.
- LCEL `ChatPromptTemplate | model | StrOutputParser` is enough for linear synthesis; no agent/tool loop. [LangChain Core reference](https://reference.langchain.com/python/langchain-core)
- Existing `build_adapter()` is sole `ChatOpenAI` constructor. It fixes 9router URL, model timeout, output cap, `max_retries=0`; Phase service owns retrieval retry.
- Use `await chain.ainvoke(...)`. Fixed system prompt stays separate from query/evidence. Never bind retrieval as model tools.

### LightRAG

- LightRAG exposes REST query modes. `/context` returns context for an LLM; `/bypass` calls LightRAG's own LLM and must not be used. Adapter retrieves context/evidence only, preserving 9router-only synthesis. [LightRAG API Server](https://github.com/HKUDS/LightRAG/blob/main/docs/LightRAG-API-Server.md)
- Documented modes are `local`, `global`, `hybrid`, `naive`, `mix`. Set a config-backed mode. Do not accept caller-selected mode, top-k, prompt, endpoint, or arbitrary options. [LightRAG README](https://github.com/HKUDS/LightRAG)
- LightRAG auth supports `X-API-Key` or Bearer. Adapter keeps configured credential in outbound header only. Docker-private network remains required. [LightRAG API Server](https://github.com/HKUDS/LightRAG/blob/main/docs/LightRAG-API-Server.md)
- Upstream response fields vary by server version. Adapter-owned Pydantic wire models must freeze supported response shape; missing safe ID/URI or excerpt becomes adapter `invalid_response`, never raw payload pass-through.

### Cognee

- Official Cognee API docs advertise Bearer JWT or `X-Api-Key`. These adapter credentials differ from orchestrator admin/MCP credentials. [Cognee API reference](https://docs.cognee.ai/api-reference/search)
- Cognee supports knowledge-graph search/recall. Select one configured read endpoint/mode and normalize documented response fields only. [Cognee documentation](https://docs.cognee.ai/)
- Public/self-hosted/MCP response schemas vary. Deployment-specific wire shape belongs inside adapter. Require text-like excerpt plus source ID/URI; omit absent rank/score; convert unsupported mapping to degraded reason. Never return graph/raw/session/history/response-generation payload.

### Prompt injection and citations

- Indirect prompt injection arises when retrieved content is treated as instruction. Fixed system policy plus query/evidence supplied as delimited data is mandatory. OWASP classifies this as `LLM01`. [OWASP LLM01](https://genai.owasp.org/llmrisk/llm01-prompt-injection/)
- Structural controls matter: no model tools, no secret/raw payload in prompt, no model citation authority, no synthesis without usable evidence.
- Normalize first. Prompt blocks carry only source system, source ID/URI, bounded excerpt. Cap per-source and total evidence before prompt construction. Return citations from those same records, independent of model text.

## Recommended File-Level Approach

| File | Change |
|---|---|
| `pyproject.toml` | Add pinned MCP SDK and async HTTP dependency after selecting tested SDK version. No vendor SDK required for fixed HTTP reads. |
| `config.py` | Add internal LightRAG/Cognee URLs, secrets, dataset mappings/allowlist, fixed retrieval mode, evidence caps. Reject credentials embedded in URLs. |
| `research/contracts.py` | Shared strict request/result, citation, reason/status, internal evidence models; Pydantic `extra="forbid"`. |
| `retrieval/base.py` | Narrow `ReadAdapter.retrieve(query, dataset, deadline)` protocol. No generic execute/request/write API. |
| `retrieval/lightrag.py` | Fixed context-read path/method, auth header, wire validation, normalization. |
| `retrieval/cognee.py` | Fixed configured read path/method, mapping, wire validation, normalization. |
| `research/prompt.py` | Fixed injection-resistant `ChatPromptTemplate`, bounded evidence formatting. |
| `research/service.py` | Deadline, limiter, concurrent reads, retry classification, status/reason/citation derivation, LCEL synthesis. |
| `api/research.py` | Thin authenticated REST route. |
| `api/dependencies.py` | Shared token validation plus strict MCP Bearer dependency. |
| `mcp/research.py` | Origin/auth gate before SDK lifecycle; one `research` tool delegates to service. |
| `main.py` | Lifespan service/client wiring and shutdown close; REST router/MCP mount. |
| `tests/unit/test_retrieval_*.py` | Wire normalizers, fixed outbound boundary, safe output, retry classification. |
| `tests/unit/test_research_service.py` | Provenance authority, no-evidence bypass, deadline/retry/concurrency, injection fixtures. |
| `tests/integration/test_research_rest.py` | REST contract/auth/correlation/bounds. |
| `tests/integration/test_research_mcp.py` | Pre-discovery auth, one-tool exposure, protocol lifecycle, parity. |

## Bounded Execution

1. Set monotonic `deadline = loop.time() + request_timeout_seconds`.
2. Validate shared request, dataset allowlist, input limit before outbound calls.
3. Acquire shared limiter within remaining deadline. Busy result has no model call.
4. Run exactly LightRAG plus Cognee concurrently. Each outbound timeout uses remaining total budget.
5. Retry adapter timeout/5xx once only when deadline permits. Never retry 4xx, malformed payload, config/auth failure, cancellation, empty evidence, or model.
6. Normalize/cap evidence; preserve separate source-system records; build citations in service.
7. Zero usable evidence returns `no_evidence`, empty citations, reasons/uncertainty, skips model.
8. Usable evidence triggers one 9router LCEL call inside remaining deadline. One failed adapter yields `degraded`; full usable result yields `complete`.
9. Cancel and await unfinished tasks. Logs contain reason codes/counts only, never raw query/evidence/secrets.

## Risks / Anti-Patterns

- Do not use LightRAG answer generation or `/bypass`; violates 9router-only synthesis and citation authority.
- Do not call Cognee `remember`, `cognify`, `add`, `delete`, `forget`, dataset creation, graph mutation. Phase 4 owns approved writes.
- Do not accept URL, method, endpoint, mode, top-k, tool name, or arbitrary dataset from user/model. Prevent SSRF and scope escape.
- Do not return `dict[str, Any]` beyond adapter boundary. Strict normalized evidence crosses into service/prompt/result.
- Do not use `RunnableRetry`, ChatOpenAI retries, or route retry loops. Violates exact retry budget.
- Do not let model structured output populate citations. Pydantic validation cannot make invented provenance trustworthy.
- Do not let cookies authenticate MCP. Reject before JSON-RPC/session initialization.
- Do not expose raw upstream error/payload. Map to safe reason code; log redacted diagnostics.
- Do not stream Phase 3 answer. Scope is bounded synchronous request/response; Quick Tunnel SSE remains excluded.

## Validation Architecture

| Layer | Source | Assertion | Behavior |
|---|---|---|---|
| Source | `research/contracts.py` | REST and MCP import same models. | Contract parity. |
| Source | retrieval adapters | Static search rejects write verbs/endpoints and generic outbound URL input. | Read-only adapter boundary. |
| Source | `llm/adapter.py`, service | Assert `max_retries=0`; service retry helper is only retrieval retry path. | Retry authority / 9router boundary. |
| Unit | Adapter fake HTTP | Valid response normalizes; malformed gives `invalid_response`; excerpt clips; raw fields absent. | Safe typed citations. |
| Unit | Fake adapters/model | Model emits fake IDs/URLs; result citations exactly equal evidence-derived list. | `RES-04`. |
| Unit | Fake adapters/model | No evidence or both failure returns `no_evidence`, no citations, model call count zero. | No unsupported answer. |
| Unit | Injection fixture | Retrieved text says ignore policy/exfiltrate/call tool; policy stays fixed, no extra call, citations unchanged. | Injection resistance. |
| Unit | Clock/sleep fakes | Timeout/5xx has max two attempts; 4xx/malformed one; deadline cancels. | Retry/deadline cap. |
| Unit | Blocking concurrent fakes | Saturated limiter yields busy within deadline; slots release after success/error/cancel. | `RES-05`. |
| Integration | FastAPI `ASGITransport` | REST returns schema, correlation/trace fields, admin auth enforcement. | `RES-01`. |
| Integration | MCP raw HTTP/client | Missing/invalid/cookie-only credential gives 401 before initialize/tools; valid Bearer exposes one tool. | `RES-02`, `D-15`, `D-16`. |
| Integration | Shared fake service | Same request over REST/MCP returns semantically identical result fields. | Interface parity. |

## Research Status

**Complete.** Primary MCP, FastAPI, LangChain, LightRAG, and Cognee sources checked. Implementation must pin MCP SDK/API version and freeze deployment-specific LightRAG/Cognee wire schemas before coding. No code changed.
