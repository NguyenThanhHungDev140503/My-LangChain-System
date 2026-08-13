# Tài liệu Giải thích Kỹ thuật: Luồng Xử lý Request trong LangChain Research Orchestrator (Phase 1)

## 1. Mở đầu — Vấn đề (Problem Statement)

### Vấn đề cần giải quyết là gì?
Khi xây dựng một service AI Orchestration làm trung gian điều hướng giữa client (Browser, REST API, MCP) và các mô hình LLM thông qua gateway (9router), chúng ta phải đối mặt với 4 rủi ro an ninh và vận hành lớn:

1. **Lộ Secret (Secret Disclosure):** API key của 9router hay LangSmith có thể bị ghi lọt vào log, trace payload, hoặc response trả về cho client.
2. **Quá tải tài nguyên (Resource Exhaustion):** Không giới hạn số request đồng thời, thời gian chờ (timeout), hoặc độ dài prompt làm ứng dụng bị treo/cạn RAM VPS.
3. **Mất dấu vết (Loss of Observability):** Không thể trace một request từ lúc vào HTTP endpoint, qua mô hình LLM, cho tới khi ra log/trace vì thiếu Request Correlation ID xuyên suốt.
4. **Trực tiếp gọi LLM ngoài quy chuẩn (Bypass Gateway):** Developer hoặc thư viện tự khởi tạo client LLM tùy tiện, bypass qua policy an toàn hoặc endpoint tập trung 9router.

### Giải pháp của Phase 1 (Safe Service Foundation)
Phase 1 xây dựng một **FastAPI service monolith** nhỏ gọn, đóng vai trò "vùng đệm an toàn" (Safe Service Boundary) với các cơ chế:
- **Typed Settings Centralization:** Chỉ load config một lần từ môi trường, che giấu hoàn toàn API key khỏi client.
- **Request-ID Correlation Middleware:** Tự động gán hoặc validate `X-Request-ID` cho từng HTTP request, đưa vào `contextvars` để log/trace tự động nhặt.
- **Fail-Closed Redaction Engine:** Lọc bỏ tất cả key nhạy cảm (`api_key`, `password`, `authorization`, `cookie`) và chuỗi dạng token (`sk-...`, `Bearer ...`) trước khi log ra stdout hoặc gửi tới LangSmith.
- **Single-Endpoint 9router Adapter:** Chỉ có duy nhất một factory `build_adapter()` khởi tạo client `ChatOpenAI`, cấu hình cố định `base_url`, `api_key`, `max_retries=0` và `timeout`.
- **Bounded Controls:** Giới hạn request timeout (30s), model timeout (20s), max concurrency semaphore (2 requests), max input chars (4000) và max output tokens (512).

---

## 2. Nội dung chính — Từng bước xử lý Request

Luồng xử lý một HTTP Request đi qua 5 bước chính:

```text
HTTP Request ---> [1. Middleware Context & Logging]
             ---> [2. Health / Probe Gate Check]
             ---> [3. Tracing & Limiter Setup]
             ---> [4. 9router LLM Adapter Execution]
             ---> [5. Fail-Closed Redaction & Output Stream]
```

### Bước 1: Tiếp nhận Request & Thiết lập Context Identification

Khi HTTP Request chạm vào server, middleware `_request_id_middleware` bắt lấy header `X-Request-ID`. Nếu hợp lệ (ASCII, <= 128 ký tự) thì giữ nguyên, nếu không sẽ tự tạo `req_<uuid4_hex>`. Mã này được nạp vào `contextvars` thông qua `set_request_context()`.

```python
# src/orchestrator/main.py:78-97
@app.middleware("http")
async def _request_id_middleware(request: Request, call_next):
    inbound = request.headers.get("X-Request-ID")
    request_id = _valid_inbound_request_id(inbound or "") or new_request_id()
    token = set_request_context(request_id)
    try:
        log_event(
            "request.start",
            detail={"method": request.method, "path": request.url.path},
        )
        response: Response = await call_next(request)
    except BaseException:
        log_event(
            "request.error",
            detail={"method": request.method, "path": request.url.path},
        )
        raise
    finally:
        clear_request_context(token)
    response.headers["X-Request-ID"] = request_id
    log_event(
        "request.end",
        detail={
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
        },
    )
    return response
```

**Giải thích:**
- `set_request_context(request_id)` (`src/orchestrator/core/ids.py:46-51`) ghi `request_id` vào `ContextVar`. Do đó, bất kỳ hàm log hay trace nào chạy trong cùng async task đều lấy được `request_id` mà không cần truyền parameter.
- `finally: clear_request_context(token)` đảm bảo xoá contextvar ngay cả khi request bị cancel hoặc ném exception, chống rò rỉ ID giữa các request.

---

### Bước 2: Kiểm tra Cấu hình & Trạng thái Probe Gate

Các request đi vào route `/internal/model-probe` sẽ được kiểm tra cờ `ENABLE_MODEL_PROBE`. Nếu cờ này là `False` (mặc định), hệ thống lập tức ngắt luồng và trả về status `503` mà không hề khởi tạo hay gọi tới 9router adapter.

```python
# src/orchestrator/api/model_probe.py:100-118
if not settings.enable_model_probe:
    log_event(
        "model",
        status="skipped",
        request_id=request_id,
        detail={"reason": _DISABLED_DETAIL, "endpoint": "/internal/model-probe"},
    )
    outcome = "skipped"
    response = JSONResponse(
        status_code=_DISABLED_STATUS_CODE,
        content={
            "status": "disabled",
            "detail": _DISABLED_DETAIL,
            "model": settings.nine_router_model,
        },
    )
    if trace is not None and trace.enabled:
        response.headers["X-Trace-Id"] = trace.trace_id or ""
    return response
```

**Giải thích:**
- `_DISABLED_STATUS_CODE` là `503` và `_DISABLED_DETAIL` là `"model_probe_disabled"`.
- Giúp ứng dụng an toàn mặc định (Fail-Safe Default): khi deploy dev/prod, cờ probe tắt thì không ai có thể spam endpoint này để làm tốn tiền LLM quota.

---

### Bước 3: Bọc Tracing & Enforce Request Timeout

Nếu Probe được bật (`ENABLE_MODEL_PROBE=true`), request sẽ được bọc trong 2 lớp bảo vệ:
1. `TracingManager.start_run()` mở một trace span (nếu LangSmith được bật).
2. `asyncio.timeout(settings.request_timeout_seconds)` áp thời gian chờ tối đa (30 giây) cho toàn bộ thao tác xử lý request.

```python
# src/orchestrator/api/model_probe.py:91-97
if tracing is not None:
    trace = tracing.start_run(
        operation="model_probe",
        request_id=(request_id or "req_unknown"),
        inputs={"endpoint": "/internal/model-probe"},
        tags=["model_probe"],
    )

# src/orchestrator/api/model_probe.py:134-152
try:
    async with asyncio.timeout(settings.request_timeout_seconds):
        probe = await _invoke_probe_chat(adapter)
except TimeoutError as exc:
    log_event(
        "error",
        status="fail",
        request_id=request_id,
        detail={
            "error": "request_timeout",
            "timeout_seconds": settings.request_timeout_seconds,
            "endpoint": "/internal/model-probe",
        },
    )
    outcome = "error"
    error_exc = exc
    raise RequestTimeoutError(
        timeout_seconds=settings.request_timeout_seconds
    ) from exc
```

**Giải thích:**
- `request_timeout_seconds` (30s) là timeout tổng cho cả HTTP request envelope.
- Khác với `model_timeout_seconds` (20s) nằm bên trong adapter 9router. Việc tách biệt 2 cấp timeout giúp ứng dụng hủy task gọn gàng nếu network bị treo.

---

### Bước 4: Khởi tạo & Thực thi 9router Model Adapter

Thao tác gọi LLM được thực thi duy nhất thông qua client `ChatOpenAI` đã được đóng gói trong `ModelAdapter` (`src/orchestrator/llm/adapter.py:33-39`).

```python
# src/orchestrator/llm/adapter.py:41-56
def _construct_chat(cfg: NineRouterConfig) -> ChatOpenAI:
    try:
        return ChatOpenAI(
            base_url=str(cfg.base_url),
            api_key=cfg.api_key,
            model=cfg.model,
            max_tokens=cfg.max_output_tokens,
            timeout=cfg.request_timeout,
            max_retries=0,
        )
    except Exception as exc:
        raise AdapterConstructionError(str(exc)) from exc
```

```python
# src/orchestrator/api/model_probe.py:50-67
async def _invoke_probe_chat(adapter) -> Any:
    from langchain_core.messages import HumanMessage

    response = await adapter.chat.ainvoke([HumanMessage(content="ping")])
    content = getattr(response, "content", None)
    if isinstance(content, list):
        text = "".join(str(part) for part in content)
    else:
        text = str(content) if content is not None else ""
    return {"model": adapter.config.model, "tokens": len(text)}
```

**Giải thích:**
- **Single-Endpoint Invariant:** `base_url` bắt buộc lấy từ `settings.nine_router_base_url` (ví dụ `http://9router:8000/v1`). Không có tham số nào từ client có thể đè `base_url` hay `api_key`.
- `max_retries=0`: vô hiệu hóa cơ chế retry ngầm của LangChain để Orchestrator giữ quyền kiểm soát concurrency & timeout.

---

### Bước 5: Fail-Closed Redaction & Ghi Log / Trace

Mọi dữ liệu log trước khi in ra `sys.stdout` (JSON format) hay đẩy sang LangSmith đều phải chạy qua hàm `redact()` trong `src/orchestrator/core/redaction.py`.

```python
# src/orchestrator/core/redaction.py:80-103
def redact(value: Any) -> Any:
    if isinstance(value, Mapping):
        result: dict[Any, Any] = {}
        for key, inner in value.items():
            if isinstance(key, str) and key.lower() in _SENSITIVE_KEYS:
                result[key] = REDACTED
            else:
                result[key] = redact(inner)
        return result
    if isinstance(value, str):
        return _scrub_string(value)
    if isinstance(value, (list, tuple)):
        scrubbed = [redact(item) for item in value]
        return type(value)(scrubbed) if isinstance(value, tuple) else scrubbed
    return value
```

Bảng ví dụ minh hoạ quy trình Redaction:

| Dữ liệu đầu vào (Input) | Quy tắc Redaction áp dụng | Dữ liệu đầu ra (Output) |
|---|---|---|
| `{"nine_router_api_key": "sk-1234567890abcdef"}` | `_SENSITIVE_KEYS` match `nine_router_api_key` | `{"nine_router_api_key": "[REDACTED]"}` |
| `{"headers": {"Authorization": "Bearer secret_token_123"}}` | `_SENSITIVE_KEYS` match `Authorization` | `{"headers": {"Authorization": "[REDACTED]"}}` |
| `"Lỗi kết nối tới sk-proj-1234567890abcdef1234"` | Regex match `sk-...` (độ dài >= 20) | `"[REDACTED]"` |
| `"Cookie: session=xyz123; user=admin"` | Scrub cookie format `key=val;` | `"Cookie: session=[REDACTED]; user=[REDACTED]"` |

---

## 3. Flowchart — Sơ đồ xử lý logic (Mermaid Flowchart)

```mermaid
flowchart TD
    Start((Client Request)) --> MW_ID[Middleware: Extract/Generate X-Request-ID]
    MW_ID --> SetCtx[Set Request ContextVar]
    SetCtx --> LogStart[Log request.start]
    LogStart --> CheckRoute{Route is /internal/model-probe?}
    
    CheckRoute -->|No: /health/live| LiveHandler[Return 200 status: ok]
    CheckRoute -->|No: /health/ready| ReadyHandler[Return 200 status: ok if Settings loaded]
    
    CheckRoute -->|Yes| TracingStart[[TracingManager.start_run]]
    TracingStart --> CheckFlag{ENABLE_MODEL_PROBE == true?}
    
    CheckFlag -->|No| LogSkip[Log model status: skipped]
    LogSkip --> Return503[Return 503 model_probe_disabled]
    
    CheckFlag -->|Yes| TimeoutWrap[["asyncio.timeout(request_timeout_seconds)"]]
    TimeoutWrap --> AcquireLimiter[Acquire Concurrency Semaphore]
    
    AcquireLimiter --> InvokeLLM[[NineRouterModelAdapter.chat.ainvoke]]
    InvokeLLM -->|Success| FormatSuccess[Format Probe Result]
    
    InvokeLLM -->|Model Timeout| ErrModelTimeout[Catch ModelCallTimeoutError]
    TimeoutWrap -->|Request Timeout| ErrReqTimeout[Catch RequestTimeoutError]
    
    FormatSuccess --> LogOK[Log model status: ok]
    ErrModelTimeout --> LogErr[Log error status: fail]
    ErrReqTimeout --> LogErr
    
    LogOK --> FinishTrace[[TracingManager.finish_run]]
    LogErr --> FinishTrace
    Return503 --> FinishTrace
    
    FinishTrace --> MW_End[Middleware: Attach X-Request-ID to Response Header]
    MW_End --> LogEnd[Log request.end]
    LogEnd --> ClearCtx[Clear Request ContextVar]
    ClearCtx --> End((HTTP Response Returned))

    style Start fill:#f9f,stroke:#333,stroke-width:2px
    style End fill:#f9f,stroke:#333,stroke-width:2px
    style InvokeLLM fill:#bbf,stroke:#333,stroke-width:2px
    style SetCtx fill:#dfd,stroke:#333,stroke-width:1px
    style ClearCtx fill:#ffd,stroke:#333,stroke-width:1px
```

---

## 4. CallGraph — Sơ đồ quan hệ hàm (Mermaid Graph)

```mermaid
graph TD
    subgraph Transport_Layer["Transport Layer (FastAPI)"]
        CreateApp["main.create_app()"]
        MW["main._request_id_middleware()"]
        HealthLive["health.live()"]
        HealthReady["health.ready()"]
        ProbeRoute["model_probe.model_probe()"]
    end

    subgraph Core_Services["Core & Utility Services"]
        IDS_Set["ids.set_request_context()"]
        IDS_Clear["ids.clear_request_context()"]
        IDS_Get["ids.current_request_id()"]
        Limiter["limits.RequestConcurrencyLimiter.acquire()"]
        RedactEngine["redaction.redact()"]
    end

    subgraph LLM_Adapter["LLM Adapter Layer"]
        BuildAdapter["adapter.build_adapter()"]
        NineRouterConfig["nine_router.build_nine_router_config()"]
        ChatOpenAI["langchain_openai.ChatOpenAI"]
        InvokeChat["model_probe._invoke_probe_chat()"]
    end

    subgraph Observability_Layer["Observability Layer"]
        LogEvent["logging.log_event()"]
        JsonFormatter["logging._JsonFormatter.format()"]
        TraceStart["tracing.TracingManager.start_run()"]
        TraceFinish["tracing.TracingManager.finish_run()"]
    end

    CreateApp --> MW
    CreateApp --> BuildAdapter
    BuildAdapter --> NineRouterConfig
    BuildAdapter --> ChatOpenAI

    MW --> IDS_Set
    MW --> LogEvent
    MW --> ProbeRoute
    MW --> HealthLive
    MW --> HealthReady
    MW --> IDS_Clear

    ProbeRoute --> TraceStart
    ProbeRoute --> Limiter
    ProbeRoute --> InvokeChat
    InvokeChat --> ChatOpenAI
    ProbeRoute --> LogEvent
    ProbeRoute --> TraceFinish

    LogEvent --> IDS_Get
    LogEvent --> JsonFormatter
    JsonFormatter --> RedactEngine
    TraceStart --> RedactEngine
    TraceFinish --> RedactEngine

    classDef transport fill:#e1f5fe,stroke:#0288d1;
    classDef core fill:#fff3e0,stroke:#f57c00;
    classDef llm fill:#e8f5e9,stroke:#388e3c;
    classDef obs fill:#f3e5f5,stroke:#7b1fa2;

    class CreateApp,MW,HealthLive,HealthReady,ProbeRoute transport;
    class IDS_Set,IDS_Clear,IDS_Get,Limiter,RedactEngine core;
    class BuildAdapter,NineRouterConfig,ChatOpenAI,InvokeChat llm;
    class LogEvent,JsonFormatter,TraceStart,TraceFinish obs;
```

---

## 5. Ví dụ hình dung (Analogy)

Hãy tưởng tượng luồng xử lý request này giống như **Quy trình kiểm soát an ninh tại Cổng Đại sứ quán (Orchestrator)** trước khi cho khách vào phỏng vấn với **Vị Đại sứ (Mô hình LLM 9router)**:

```text
[Khách đến cổng] ──> 1. Dán thẻ định danh (Request ID)
                 ──> 2. Kiểm tra danh sách cửa mở (Probe Gate)
                 ──> 3. Đặt đồng hồ báo giờ & Giới hạn người vào (Timeout & Limiter)
                 ──> 4. Gặp Vị Đại sứ qua vách kính bảo vệ (9router Adapter)
                 ──> 5. Tẩy xóa thông tin nhạy cảm trước khi ghi sổ nhật ký (Redaction)
```

1. **Bước 1 — Dán thẻ định danh (Request ID):**
   - Khách bước vào cổng, bảo vệ cấp ngay một chiếc thẻ có mã số `req_xyz123`.
   - Mọi hoạt động của khách trong khuôn viên đều được gọi kèm theo mã thẻ này. Khách rời đi thì thu hồi thẻ.

2. **Bước 2 — Kiểm tra cửa mở (Probe Gate):**
   - Khách muốn xin gặp Đại sứ ở phòng thử nghiệm (`/internal/model-probe`). Bảo vệ kiểm tra bảng quy định: nếu phòng đang đóng (`ENABLE_MODEL_PROBE=false`), bảo vệ trả khách về ngay từ cửa với thông báo 503.

3. **Bước 3 — Hẹn giờ & Bốt xếp hàng (Timeout & Limiter):**
   - Khách chỉ được ở trong bốt phỏng vấn tối đa 30 giây (`request_timeout_seconds`).
   - Phòng phỏng vấn chỉ có 2 ghế (`max_concurrent_requests=2`). Nếu đã có 2 người đang ngồi, người thứ 3 phải chờ ở hàng ghế đợi.

4. **Bước 4 — Phỏng vấn qua vách kính (9router Adapter):**
   - Khách trao đổi với Đại sứ qua một vách kính cố định (`NineRouterModelClient`).
   - Khách không thể hỏi số điện thoại riêng hay địa chỉ nhà của Đại sứ (`api_key` & `base_url` giấu kín). Vị Đại sứ cũng chỉ trả lời tối đa 512 từ (`max_output_tokens`).

5. **Bước 5 — Kiểm duyệt sổ nhật ký (Redaction Engine):**
   - Thư ký ghi lại biên bản cuộc họp. Trước khi đem sổ nhật ký lưu trữ public, thư ký dùng bút xóa đen bôi đen toàn bộ số CMND, mật khẩu, chìa khóa bí mật xuất hiện trong lời nói (`[REDACTED]`).

---

## 6. Bảng mapping Source Code

| File | Dòng Code | Vai trò & Trách nhiệm trong Luồng |
|---|---|---|
| `src/orchestrator/config.py` | `17-140` | Khai báo & validate toàn bộ tham số cấu hình typed (`Settings`). |
| `src/orchestrator/main.py` | `41-60` | Lifespan manager: Khởi tạo logging, adapter, tracing khi app startup. |
| `src/orchestrator/main.py` | `78-106` | HTTP Middleware: Bắt/tạo `X-Request-ID`, ghi log start/end/error, dọn dẹp contextvar. |
| `src/orchestrator/core/ids.py` | `28-79` | Quản lý `ContextVar` lưu `request_id`, `research_run_id`, `proposal_id` theo từng request task. |
| `src/orchestrator/core/redaction.py` | `20-103` | Core Redaction Engine: Bôi đen `_SENSITIVE_KEYS` và `_SENSITIVE_SUBSTRINGS` (`sk-...`, `Bearer`). |
| `src/orchestrator/core/limits.py` | `25-84` | Quản lý Semaphore giới hạn concurrency (`RequestConcurrencyLimiter`) & validate độ dài prompt input. |
| `src/orchestrator/core/errors.py` | `12-51` | Phân loại Exception chuẩn (`InputTooLargeError`, `RequestTimeoutError`, `ModelCallTimeoutError`). |
| `src/orchestrator/llm/nine_router.py` | `19-55` | Định nghĩa `NineRouterConfig` không thể thay đổi sau khi tạo. |
| `src/orchestrator/llm/adapter.py` | `33-66` | Factory `build_adapter()` khởi tạo client `ChatOpenAI` duy nhất kết nối 9router (`max_retries=0`). |
| `src/orchestrator/api/health.py` | `52-64` | Liveness (`/health/live`) & Readiness (`/health/ready`) endpoints không phụ thuộc network. |
| `src/orchestrator/api/model_probe.py` | `70-186` | Endpoint `/internal/model-probe`: Kiểm tra cờ gate, áp timeout envelope, gọi adapter & nạp trace ID. |
| `src/orchestrator/observability/logging.py` | `45-115` | Format log JSON chuẩn ra `stdout`, tích hợp tự động Redaction & lấy Correlation ID từ `contextvars`. |
| `src/orchestrator/observability/tracing.py` | `308-495` | `TracingManager`: Quản lý lifecycle của LangSmith `RunTree`, lọc tag/metadata theo allowlist & truncate. |
