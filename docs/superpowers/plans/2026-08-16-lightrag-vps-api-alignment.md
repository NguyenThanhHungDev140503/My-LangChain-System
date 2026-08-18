# LightRAG VPS API Alignment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Align the LightRAG adapter with the API exposed by the deployed VPS LightRAG server.

**Architecture:** Keep `LightRAGReadAdapter` as the single integration boundary. Change retrieval to `POST /query/data`, normalize `data.chunks` into existing citations, and map approved mutation methods to the VPS document and graph endpoints. Cognee integration and public dataset mapping remain unchanged.

**Tech Stack:** Python 3.12, httpx, Pydantic, pytest, pytest-asyncio.

## Global Constraints

- LightRAG VPS base URL is configured separately from the default and must remain internal.
- All LightRAG requests send `x-api-key`.
- Retrieval must preserve `RetrievalOutcome`, `NormalizedEvidence`, and `ResearchCitation` contracts.
- Mutation calls remain proposal-gated through `ProposalExecutor`; no new direct write route is added.
- Existing timeout, upstream error, and rejected response semantics remain intact.

---

### Task 1: Lock VPS request and response behavior in tests

**Files:**
- Modify: `tests/unit/test_retrieval_lightrag.py`

**Interfaces:**
- Consumes: `LightRAGReadAdapter.retrieve`, `ingest_text`, `create_relation`, and `delete_document`.
- Produces: Regression coverage for VPS endpoint paths, payloads, auth, and response normalization.

- [ ] **Step 1: Replace old retrieval fixture response with VPS `/query/data` response**

Assert `POST /query/data`, payload keys `query`, `mode`, and `include_chunk_content`, then return `data.chunks` with `content`, `file_path`, and `chunk_id`.

- [ ] **Step 2: Add mutation endpoint contract tests**

Assert:

```text
POST /documents/text       {text, file_source}
POST /graph/relation/create {source_entity, target_entity, relation_data}
POST /documents/delete_document {doc_ids: [doc_id]}
```

- [ ] **Step 3: Run focused tests and verify they fail against current adapter**

Run: `pytest tests/unit/test_retrieval_lightrag.py -q`

Expected: failures show old `/context` retrieval and old mutation paths/payloads.

### Task 2: Update LightRAG adapter for VPS API

**Files:**
- Modify: `src/orchestrator/retrieval/lightrag.py:26-148`

**Interfaces:**
- Consumes: VPS LightRAG OpenAPI contract inspected on `160.250.4.40`.
- Produces: Existing adapter methods with VPS-compatible HTTP requests and normalized citations.

- [ ] **Step 1: Change retrieval request**

Use `POST /query/data` with:

```python
payload = {
    "query": request.query,
    "mode": self._settings.lightrag_mode,
    "include_chunk_content": True,
}
```

- [ ] **Step 2: Normalize VPS chunk results**

Read `body["data"]["chunks"]`. For each valid chunk, use `chunk_id`, then `reference_id`, then `file_path` as citation ID. Use `content` as excerpt and `file_path` as fallback source identifier when needed. Ignore entities/relationships because the existing contract requires text excerpts.

- [ ] **Step 3: Change text ingestion**

Call `POST /documents/text` with `{"text": text, "file_source": description}`. Preserve uncertain outcome behavior for timeout, request errors, and HTTP 5xx.

- [ ] **Step 4: Change relation creation**

Call `POST /graph/relation/create` with source and target entity names and a relation data object containing the existing relation name as `description`.

- [ ] **Step 5: Change document deletion**

Call `POST /documents/delete_document` with `{"doc_ids": [doc_id]}`. Preserve proposal executor method signature and response/error behavior.

- [ ] **Step 6: Run focused tests**

Run: `pytest tests/unit/test_retrieval_lightrag.py -q`

Expected: PASS.

### Task 3: Verify integration contracts and full test suite

**Files:**
- No source changes expected.

**Interfaces:**
- Consumes: Updated LightRAG adapter and existing proposal/research services.
- Produces: Verified compatibility without regressions in Cognee, research, or proposal flows.

- [ ] **Step 1: Run retrieval and proposal tests**

Run: `pytest tests/unit/test_retrieval_lightrag.py tests/unit/test_retrieval_cognee.py tests/integration/test_proposals_api.py -q`

- [ ] **Step 2: Run full test suite**

Run: `pytest -q`

- [ ] **Step 3: Review final diff and verify no Cognee behavior changed**

Run: `git diff --check` and `git diff -- src/orchestrator/retrieval/lightrag.py tests/unit/test_retrieval_lightrag.py`.

- [ ] **Step 4: Commit the implementation**

```bash
git add src/orchestrator/retrieval/lightrag.py tests/unit/test_retrieval_lightrag.py
git commit -m "fix: align lightrag adapter with vps api"
```
