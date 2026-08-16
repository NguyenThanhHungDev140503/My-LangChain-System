# Phase 4 — Governed Memory and Knowledge Writes

## 1. Vấn đề: Vì sao không cho Agent ghi thẳng vào LightRAG/Cognee?

Phase 4 giải quyết một ranh giới tin cậy quan trọng:

> Agent có thể đề xuất thay đổi, nhưng không được tự ý làm thay đổi dữ liệu lâu dài.

Nếu Agent gọi trực tiếp các API ghi của LightRAG hoặc Cognee, những rủi ro sau có thể xảy ra:

- Nội dung sai hoặc bị prompt injection được lưu vào knowledge graph/memory.
- Một thao tác xoá chạy nhầm trên dataset hoặc document.
- Hai request approve chạy đồng thời, tạo cùng một mutation hai lần.
- Process chết sau khi upstream đã nhận mutation nhưng trước khi PostgreSQL ghi trạng thái thành công.
- Payload bị sửa giữa lúc tạo proposal và lúc admin approve.
- Audit log không đủ để biết ai tạo, ai duyệt, và downstream trả kết quả gì.

Giải pháp là **Proposal State Machine**. Mọi mutation phải đi qua các bước:

1. Tạo proposal ở trạng thái `pending`.
2. Lưu payload chuẩn hoá cùng SHA-256 hash.
3. Admin đọc proposal, evidence và lịch sử audit.
4. Admin approve hoặc reject.
5. Nếu approve, hệ thống claim execution bền vững trước khi gọi downstream.
6. Ghi kết quả `executed`, `failed`, hoặc `execution_uncertain`.

Phạm vi Phase 4 nằm trong `.planning/phases/04-governed-memory-and-knowledge-writes/04-CONTEXT.md:6-11`. Dashboard và background worker không thuộc phase này.

## 2. Các action được phép

`action_type` là allowlist, không phải tên endpoint tuỳ ý do client truyền vào.

| Action | Downstream | Payload chính | Ý nghĩa |
|---|---|---|---|
| `lightrag_text_ingest` | LightRAG | `text`, `description` | Thêm text/document vào knowledge graph |
| `cognee_memory_ingest` | Cognee | `data`, `dataset` | Thêm dữ liệu vào memory dataset |
| `lightrag_graph_entity_relation` | LightRAG | `src_id`, `tgt_id`, `relation_name` | Tạo relation giữa hai entity |
| `lightrag_delete` | LightRAG | `doc_id` | Xoá một document |
| `cognee_delete` | Cognee | `dataset_name` | Xoá một dataset |

Allowlist được định nghĩa tại `src/orchestrator/proposals/schemas.py:11-17`.

## 3. Bước 1 — Validate request và payload theo action

### 3.1 Request tạo proposal

REST endpoint đọc raw JSON request, sau đó tạo `ProposalCreateRequest`.

```python
# src/orchestrator/api/proposals.py:35-61
async def create_proposal(
    request: Request,
    admin_user: Annotated[User, Depends(get_current_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    x_correlation_id: Annotated[str | None, Header(alias="X-Correlation-ID")] = None,
) -> ProposalResponse:
    """Create a new pending proposal for LightRAG/Cognee mutation."""
    data = await request.json()
    try:
        req = ProposalCreateRequest.model_validate(data)
    except ValidationError as exc:
        fields = sorted({".".join(str(part) for part in error.get("loc", ())) for error in exc.errors()})
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "invalid_proposal", "fields": fields},
        )
```

Điểm quan trọng:

- `get_current_admin_user` chạy trước khi proposal được tạo.
- Validation error chỉ trả `code` và `fields`, không trả raw `input` từ Pydantic.
- Payload sai không tạo `Proposal` hoặc `AuditLog`.

### 3.2 Strict payload model

Mỗi action có một Pydantic model riêng. `_StrictPayload` cấm field ngoài schema.

```python
# src/orchestrator/proposals/schemas.py:56-69
class _StrictPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LightRAGTextIngestPayload(_StrictPayload):
    text: str = Field(..., min_length=1, max_length=100_000)
    description: str = Field(default="", max_length=4_000)

    @field_validator("text")
    @classmethod
    def text_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value
```

Ví dụ mapping:

| Input | Kết quả |
|---|---|
| `{"text": "docs", "description": "manual"}` | Hợp lệ |
| `{"text": "   "}` | Bị reject vì blank |
| `{"text": "docs", "admin": true}` | Bị reject vì `extra="forbid"` |
| `{"text": "..."}` dài hơn 100.000 ký tự | Bị reject |


```python
# src/orchestrator/proposals/schemas.py:119-135
ACTION_PAYLOAD_MODELS = {
    "lightrag_text_ingest": LightRAGTextIngestPayload,
    "cognee_memory_ingest": CogneeMemoryIngestPayload,
    "lightrag_graph_entity_relation": LightRAGRelationPayload,
    "lightrag_delete": LightRAGDeletePayload,
    "cognee_delete": CogneeDeletePayload,
}


def parse_action_payload(action_type: str, payload: dict[str, Any]) -> BaseModel:
    model = ACTION_PAYLOAD_MODELS.get(action_type)
    if model is None:
        raise ValueError(f"Unsupported action type: {action_type}")
    try:
        return model.model_validate(payload)
    except Exception as exc:
        raise ValueError(f"Invalid proposal payload for '{action_type}'") from exc
```

`ProposalCreateRequest` gọi `parse_action_payload` ở `schemas.py:50-53`, sau đó lưu payload đã được normalize bằng `model_dump()`.

## 4. Bước 2 — Canonicalize payload và tạo hash

Hash giúp phát hiện payload bị sửa sau khi proposal được tạo.

```python
# src/orchestrator/proposals/canonical.py:10-23
def canonicalize_payload(payload: dict[str, Any]) -> tuple[bytes, str]:
    """Convert payload dictionary to canonical JSON bytes and SHA-256 hex digest.

    Sorting keys recursively ensures deterministic hashing regardless of key order.
    """
    canonical_json_str = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    payload_bytes = canonical_json_str.encode("utf-8")
    payload_hash = hashlib.sha256(payload_bytes).hexdigest()
    return payload_bytes, payload_hash
```

Hai dictionary có thứ tự key khác nhau vẫn tạo cùng canonical bytes và cùng hash:

| Payload A | Payload B | Kết quả |
|---|---|---|
| `{"b": 2, "a": 1}` | `{"a": 1, "b": 2}` | Cùng hash |
| `{"text": "old"}` | `{"text": "new"}` | Hash khác |

Proposal service lưu hash tại `src/orchestrator/proposals/service.py:425-431`.

Khi approve, hash được kiểm tra lại trước khi claim execution:

```python
# src/orchestrator/proposals/service.py:227-232
if not verify_payload_hash(proposal.payload, proposal.payload_hash):
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Payload SHA-256 hash verification failed: payload has been tampered with",
    )
```

## 5. Bước 3 — Persist proposal và audit event

`ProposalService.create_proposal` là application service tạo snapshot bền vững.

```python
# src/orchestrator/proposals/service.py:425-469
proposal = Proposal(
    id=uuid.uuid4(),
    action_type=req.action_type,
    payload=req.payload,
    payload_hash=payload_hash,
    reason=req.reason,
    evidence=req.evidence,
    status="pending",
    created_by_user_id=user.id if user else None,
    created_by_actor=actor,
    correlation_id=correlation_id,
    trace_id=trace_id,
    created_at=now,
    expires_at=expires_at,
    updated_at=now,
)
db.add(proposal)
```

Proposal chứa hai nhóm dữ liệu:

| Nhóm | Field | Mục đích |
|---|---|---|
| Intent | `action_type`, `payload`, `reason`, `evidence` | Admin biết mutation nào sẽ xảy ra và vì sao |
| Governance | `status`, `created_by_actor`, `approved_by_user_id`, `expires_at` | Kiểm soát ai tạo, ai duyệt, và thời hạn |
| Integrity | `payload_hash`, `correlation_id`, `trace_id` | Phát hiện sửa đổi và trace request |
| Outcome | `execution_result`, `error_detail`, `execution_key`, `execution_started_at` | Ghi kết quả hoặc trạng thái không chắc chắn |

Schema nằm tại `src/orchestrator/db/models.py:131-195`.

Đồng thời service ghi `proposal_created` vào `AuditLog` với payload đã redacted. Audit detail được redacted tiếp khi trả về detail API tại `service.py:141-149`.

## 6. Bước 4 — Admin review, list và lazy expiry

Admin có thể:

- `GET /api/v1/proposals`: xem danh sách, filter theo status, pagination.
- `GET /api/v1/proposals/{proposal_id}`: xem detail, payload preview và audit history.

`list_proposals` chỉ đưa payload qua `redact()` trước khi tạo `ProposalSummaryResponse` tại `src/orchestrator/proposals/service.py:38-81`.

Proposal pending quá 24 giờ được expire khi có request đọc hoặc action:

```python
# src/orchestrator/proposals/service.py:96-120
now = datetime.now(timezone.utc)
exp_time = proposal.expires_at
if exp_time.tzinfo is None:
    exp_time = exp_time.replace(tzinfo=timezone.utc)

if proposal.status == "pending" and exp_time < now:
    proposal.status = "expired"
    audit_log = AuditLog(
        id=uuid.uuid4(),
        event_type="proposal_expired",
        user_id=None,
        correlation_id=proposal.correlation_id,
        detail={
            "proposal_id": str(proposal.id),
            "action_type": proposal.action_type,
            "reason": "Proposal expired lazily upon access",
        },
        created_at=now,
    )
    db.add(audit_log)
    await db.commit()
```

Đây là **lazy expiry**: không cần background worker, nhưng proposal chỉ chuyển trạng thái khi có người fetch hoặc action lên nó.

## 7. Bước 5 — Approve/reject với row lock

Approval và rejection đều lấy row bằng `SELECT FOR UPDATE`:

```python
# src/orchestrator/proposals/service.py:184-188
stmt = select(Proposal).where(Proposal.id == proposal_id).with_for_update()
res = await db.execute(stmt)
proposal = res.scalar_one_or_none()
```

Cơ chế này xử lý double-click:

1. Request A lock row.
2. Request B chờ lock.
3. A kiểm tra `pending`, đổi trạng thái và commit.
4. B lấy lock sau đó, thấy status không còn `pending`, trả lỗi 400.

Approval cần hash hợp lệ. Nếu có executor, status được claim thành `executing` và tạo execution key:

```python
# src/orchestrator/proposals/service.py:234-253
proposal.status = "executing" if self.executor else "approved"
proposal.approved_by_user_id = user.id
if self.executor:
    proposal.execution_key = str(uuid.uuid4())
    proposal.execution_started_at = now

audit_log = AuditLog(
    id=uuid.uuid4(),
    event_type="proposal_approved",
    user_id=user.id,
    correlation_id=correlation_id or proposal.correlation_id,
    detail={
        "proposal_id": str(proposal.id),
        "action_type": proposal.action_type,
        "approved_by_user_id": str(user.id),
        "reason": reason,
    },
    created_at=now,
)
db.add(audit_log)
```

Reject không gọi downstream. Nó chỉ đổi status thành `rejected`, lưu `rejection_reason`, rồi ghi audit event. Endpoint nằm tại `src/orchestrator/api/proposals.py:144-186`.

## 8. Bước 6 — Durable execution claim trước mutation

Đây là điểm bảo vệ crash quan trọng nhất.

```python
# src/orchestrator/proposals/service.py:255-260
if self.executor:
    await db.commit()
    await db.refresh(proposal)
    try:
        exec_result = await self.executor.execute(proposal)
```

Thứ tự thực thi:

| Thời điểm | DB status | Ý nghĩa |
|---|---|---|
| Trước approve | `pending` | Chưa có quyền mutation |
| Sau claim commit | `executing` | Proposal đã được duyệt và có execution claim bền vững |
| Upstream trả 2xx | `executed` | Mutation thành công |
| Upstream reject rõ ràng | `failed` | Downstream từ chối trước khi có success |
| Timeout/request exception/ambiguous | `execution_uncertain` | Không biết upstream đã nhận hay chưa; không retry tự động |

`execution_key` và `execution_started_at` nằm trong `Proposal` tại `src/orchestrator/db/models.py:164-167`. Migration triển khai nằm tại `migrations/20260815_phase4_execution_claim.sql`.

Chính sách `execution_uncertain` cố ý **fail safe**: không tự retry mutation có thể đã thành công, đặc biệt với thao tác delete.

## 9. Bước 7 — ProposalExecutor dispatch đúng adapter

Executor là dispatcher duy nhất từ `action_type` sang write adapter.

```python
# src/orchestrator/proposals/executor.py:25-55
async def execute(self, proposal: Proposal) -> dict[str, Any]:
    """Dispatch an approved proposal payload to the corresponding adapter write method."""
    action_type = proposal.action_type
    try:
        payload = parse_action_payload(action_type, proposal.payload or {}).model_dump()
    except ValueError as exc:
        raise InvalidProposalPayloadError(f"Invalid proposal payload for '{action_type}'") from exc

    if action_type == "lightrag_text_ingest":
        return await self.lightrag.ingest_text(payload["text"], payload["description"])
    elif action_type == "cognee_memory_ingest":
        return await self.cognee.add_memory(payload["data"], payload["dataset"])
```

Các action còn lại:

| `action_type` | Executor call |
|---|---|
| `lightrag_graph_entity_relation` | `lightrag.create_relation(src_id, tgt_id, relation_name)` |
| `lightrag_delete` | `lightrag.delete_document(doc_id)` |
| `cognee_delete` | `cognee.delete_dataset(dataset_name)` |

Executor revalidate payload lấy từ DB. Điều này bảo vệ cả các proposal cũ hoặc record bị sửa ngoài API.

## 10. Bước 8 — Gọi LightRAG/Cognee và phân loại lỗi

Lifespan tạo client riêng cho từng upstream:

```python
# src/orchestrator/main.py:66-73
lightrag_client = httpx.AsyncClient(base_url=str(settings.lightrag_base_url))
cognee_client = httpx.AsyncClient(base_url=str(settings.cognee_base_url))
app.state.lightrag_client = lightrag_client
app.state.cognee_client = cognee_client

lightrag_adapter = LightRAGReadAdapter(client=lightrag_client, settings=settings)
cognee_adapter = CogneeReadAdapter(client=cognee_client, settings=settings)
```

Ví dụ LightRAG write:

```python
# src/orchestrator/retrieval/lightrag.py:107-115
async def ingest_text(self, text: str, description: str = "") -> dict[str, Any]:
    """Ingest text into LightRAG knowledge graph (POST /insert)."""
    headers = {"x-api-key": self._settings.lightrag_api_key}
    payload = {"text": text, "description": description}
    resp = await self._client.post("/insert", json=payload, headers=headers, timeout=15.0)
    if resp.status_code >= 400:
        raise DownstreamRejectedError("LightRAG rejected text ingestion")
    return resp.json() if resp.content else {"status": "ok"}
```

Adapter không đưa raw upstream body vào exception. Service chuyển exception thành kết quả governance:

- `DownstreamRejectedError` → `failed`, HTTP 502.
- `InvalidProposalPayloadError` → `failed`, HTTP 400.
- `ExecutionUncertainError` → `execution_uncertain`, HTTP 502.
- Exception ngoài dự kiến → `execution_uncertain`, HTTP 502 và ghi type exception, không ghi raw message.

## 11. Flowchart — Toàn bộ proposal flow

```mermaid
flowchart TD
    Start((Client or Agent)) --> Auth{Authenticated admin?}
    Auth -->|No| Return401[Return 401/403]
    Auth -->|Yes| Input[Read JSON request]
    Input --> Validate[[ProposalCreateRequest validation]]
    Validate --> Valid{Action and payload valid?}
    Valid -->|No| Return422[Return safe validation error]
    Valid -->|Yes| Canonical[[Canonical JSON + SHA-256]]
    Canonical --> CreateDB[(INSERT Proposal pending)]
    CreateDB --> AuditCreate[(INSERT proposal_created audit)]
    AuditCreate --> Review[Admin list/detail review]
    Review --> Expired{Past 24-hour expiry?}
    Expired -->|Yes| ExpireDB[(UPDATE expired + audit)]
    Expired -->|No| Decision{Admin decision}
    Decision -->|Reject| RejectDB[(UPDATE rejected + reason + audit)]
    Decision -->|Approve| Lock[[SELECT FOR UPDATE]]
    Lock --> Pending{Still pending and hash valid?}
    Pending -->|No| RejectApproval[Return 400]
    Pending -->|Yes| ClaimDB[(UPDATE executing + execution_key + commit)]
    ClaimDB --> ValidateStored[[Revalidate persisted payload]]
    ValidateStored --> Dispatch[[ProposalExecutor]]
    Dispatch --> Adapter[[LightRAG/Cognee write adapter]]
    Adapter --> Result{Downstream outcome}
    Result -->|2xx| ExecutedDB[(UPDATE executed + result + audit)]
    Result -->|Known rejection| FailedDB[(UPDATE failed + sanitized error + audit)]
    Result -->|Timeout/ambiguous| UncertainDB[(UPDATE execution_uncertain + audit)]
    ExecutedDB --> End((Response))
    FailedDB --> End
    UncertainDB --> End
    RejectDB --> End
    ExpireDB --> End
    Return401 --> End
    Return422 --> End
    RejectApproval --> End
```

## 12. CallGraph — Quan hệ giữa các layer

```mermaid
graph TD
    subgraph Interface[Interface Layer]
        RestCreate[REST create_proposal]
        RestApprove[REST approve_proposal]
        RestReject[REST reject_proposal]
        McpCreate[MCP create_proposal_tool]
    end

    subgraph Governance[Governance Layer]
        Auth[get_current_admin_user / get_current_mcp_admin_user]
        ServiceCreate[ProposalService.create_proposal]
        ServiceApprove[ProposalService.approve_proposal]
        ServiceReject[ProposalService.reject_proposal]
        Executor[ProposalExecutor.execute]
    end

    subgraph Validation[Validation and Integrity]
        Parse[parse_action_payload]
        Canonical[canonicalize_payload]
        Verify[verify_payload_hash]
        Redact[redact]
    end

    subgraph Persistence[Persistence Layer]
        ProposalDB[(Proposal table)]
        AuditDB[(AuditLog table)]
        RowLock[SELECT FOR UPDATE]
    end

    subgraph Downstream[Mutation Adapters]
        LightRAG[LightRAGReadAdapter write methods]
        Cognee[CogneeReadAdapter write methods]
    end

    RestCreate --> Auth
    RestApprove --> Auth
    RestReject --> Auth
    McpCreate --> Auth
    RestCreate --> ServiceCreate
    McpCreate --> ServiceCreate
    RestApprove --> ServiceApprove
    RestReject --> ServiceReject
    ServiceCreate --> Parse
    ServiceCreate --> Canonical
    Canonical --> ProposalDB
    ServiceCreate --> AuditDB
    ServiceCreate --> Redact
    ServiceApprove --> RowLock
    RowLock --> Verify
    ServiceApprove --> Executor
    Executor --> Parse
    Executor --> LightRAG
    Executor --> Cognee
    ServiceApprove --> ProposalDB
    ServiceApprove --> AuditDB
    ServiceReject --> RowLock
    ServiceReject --> ProposalDB
    ServiceReject --> AuditDB
```

## 13. Analogy: Kho hàng cần phê duyệt trước khi xuất

Hãy xem LightRAG/Cognee như kho dữ liệu quan trọng:

| Trong hệ thống | Trong kho hàng |
|---|---|
| Agent/client | Nhân viên đề xuất xuất kho |
| Proposal | Phiếu yêu cầu xuất kho |
| `payload_hash` | Niêm phong trên phiếu; sửa hàng sau khi lập phiếu sẽ bị phát hiện |
| Admin | Người có quyền duyệt phiếu |
| `SELECT FOR UPDATE` | Một nhân viên giữ phiếu trên bàn; người thứ hai phải chờ |
| `execution_key` | Mã chuyến xuất kho duy nhất |
| `executing` | Phiếu đã được duyệt và kho đang xử lý |
| LightRAG/Cognee adapter | Nhân viên kho thực hiện xuất hàng |
| `executed` | Kho xác nhận xuất thành công |
| `failed` | Kho từ chối trước khi xuất |
| `execution_uncertain` | Xe có thể đã rời kho nhưng hệ thống mất kết nối; không gửi xe thứ hai |
| `AuditLog` | Sổ giao nhận có người lập, người duyệt và kết quả |

Đặc biệt, `execution_uncertain` giống trường hợp mất tín hiệu sau khi xe rời kho. Không thể kết luận “chưa giao”, nên hệ thống không tự gửi thêm chuyến thứ hai.

## 14. Trace một request cụ thể

Ví dụ request:

```http
POST /api/v1/proposals/{proposal_id}/approve
Authorization: Bearer <admin-access-token>
Content-Type: application/json

{"reason":"Approved after reviewing evidence"}
```

Trace theo thứ tự:

1. `src/orchestrator/api/proposals.py:115-141` — parse UUID, lấy admin, gọi service.
2. `src/orchestrator/proposals/service.py:184-188` — lấy proposal bằng row lock.
3. `src/orchestrator/proposals/service.py:196-232` — kiểm tra expiry và payload hash.
4. `src/orchestrator/proposals/service.py:234-258` — tạo `execution_key`, chuyển `executing`, commit claim.
5. `src/orchestrator/proposals/executor.py:25-31` — revalidate payload trong DB.
6. `src/orchestrator/proposals/executor.py:33-55` — dispatch theo action.
7. `src/orchestrator/retrieval/lightrag.py:107-132` hoặc `src/orchestrator/retrieval/cognee.py:109-145` — gọi upstream.
8. `src/orchestrator/proposals/service.py:260-365` — ghi `executed`, `failed`, hoặc `execution_uncertain`.
9. `src/orchestrator/db/models.py:102-128` — cấu trúc `AuditLog` lưu lịch sử.

## 15. Test coverage

| Test file | Nội dung |
|---|---|
| `tests/unit/test_proposals.py` | Canonical hash, allowlist, strict payload validation |
| `tests/unit/test_proposal_executor.py` | Adapter request path, headers, payload và errors |
| `tests/integration/test_proposals_api.py` | REST create/list/detail/approve/reject/validation |
| `tests/integration/test_proposals_mcp.py` | Proposal creation path qua MCP/service |
| `tests/integration/test_proposals_execution.py` | Success, rejection, uncertain outcome, no duplicate retry |
| `tests/integration/test_research_mcp.py` | MCP bearer auth, DB-backed admin và origin gate |
| `tests/unit/test_phase4_migration.py` | Contract của SQL migration execution columns |

Phase security audit ghi nhận full suite cuối cùng: `180 passed, 7 skipped, 6 warnings`; migration execution trên PostgreSQL thật vẫn là bước operator phải chạy trước deployment. Xem `.planning/phases/04-governed-memory-and-knowledge-writes/04-SECURITY.md:49-83`.

## 16. Source code mapping

| File | Vai trò |
|---|---|
| `src/orchestrator/api/proposals.py:29-186` | REST endpoints tạo, list, detail, approve, reject |
| `src/orchestrator/mcp/research.py:26-165` | MCP app, origin gate, bearer auth, `research`, `create_proposal` tools |
| `src/orchestrator/api/dependencies.py` | Xác thực JWT, Redis session và persisted admin |
| `src/orchestrator/proposals/schemas.py:20-135` | Allowlist và strict action payload validation |
| `src/orchestrator/proposals/canonical.py:10-29` | Canonical JSON và SHA-256 hash |
| `src/orchestrator/proposals/service.py:38-524` | Proposal lifecycle, lock, expiry, claim, execution outcome, audit |
| `src/orchestrator/proposals/executor.py:14-58` | Dispatcher duy nhất đến mutation adapter |
| `src/orchestrator/db/models.py:102-195` | `AuditLog` và `Proposal` SQLAlchemy models |
| `src/orchestrator/retrieval/lightrag.py:107-132` | LightRAG mutation methods |
| `src/orchestrator/retrieval/cognee.py:109-145` | Cognee mutation methods |
| `src/orchestrator/main.py:54-118` | Lifespan wiring, separate upstream clients, executor setup/teardown |
| `migrations/20260815_phase4_execution_claim.sql` | PostgreSQL columns/index cho durable execution claim |
| `.planning/phases/04-governed-memory-and-knowledge-writes/04-CONTEXT.md` | Quyết định thiết kế đã khoá |
| `.planning/phases/04-governed-memory-and-knowledge-writes/04-RESEARCH.md` | Research và trade-off ban đầu |
| `.planning/phases/04-governed-memory-and-knowledge-writes/04-VERIFICATION.md` | Requirement verification APR-01..APR-06 |
| `.planning/phases/04-governed-memory-and-knowledge-writes/04-SECURITY.md` | STRIDE/ASVS audit và accepted risk |

## 17. Kết luận

Phase 4 biến mutation từ một lời gọi API trực tiếp thành một quy trình có kiểm soát:

```text
Untrusted request
  -> validated proposal
  -> canonical snapshot + hash
  -> admin decision
  -> durable execution claim
  -> one downstream dispatch
  -> explicit outcome + audit trail
```

Điểm cần nhớ khi mở rộng module:

- Không thêm action mới chỉ bằng cách thêm một `if` trong `ProposalExecutor`; phải thêm schema strict, test, adapter và audit behavior.
- Không gọi LightRAG/Cognee mutation ngoài `ProposalExecutor`.
- Không retry tự động trạng thái `execution_uncertain` khi downstream chưa có idempotency guarantee.
- Mọi field đưa vào log, audit response hoặc proposal detail phải đi qua redaction policy.
- Phải apply migration execution claim trước khi deploy schema mới lên PostgreSQL.
