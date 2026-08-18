# Technical Explainer: Toàn Bộ Luồng Xử Lý Phase 5 (Admin Dashboard)

## 1. Mở đầu — Vấn đề (Problem statement)

### Tại sao hệ thống cần Phase 5 (Admin Dashboard)?
Trong các phase trước, hệ thống nghiên cứu LangChain đã có REST API, MCP tool và cơ chế duyệt mutation cho LightRAG/Cognee. Tuy nhiên, người quản trị duy nhất (Single Admin) vẫn phải dùng CLI/cURL để:
- Đăng nhập và quản lý token.
- Gửi câu hỏi nghiên cứu và đọc citation.
- Duyệt hoặc từ chối các proposal thay đổi tri thức.
- Xem lịch sử audit log.

### Thách thức bảo mật và kiến trúc là gì?
1. **Không dùng localStorage**: Không được lưu Bearer token trong browser storage để chống XSS đánh cắp session.
2. **Tương thích Cloudflare Quick Tunnel**: Dashboard phải chạy ổn định qua HTTP request-response/polling thông thường, **không phụ thuộc Server-Sent Events (SSE)**.
3. **Chống Path Traversal & Leak Route**: Phục vụ SPA React trên cùng FastAPI worker nhưng không được để lộ file hệ thống hoặc trả HTML 200 cho API 404.
4. **An toàn vòng đời session**: Ngăn chặn race-condition khi rotate refresh token và giới hạn brute-force đăng nhập bằng Redis.

---

## 2. Nội dung chính — Từng bước xử lý trong Phase 5

---

### Bước 1: Khởi tạo Application Lifespan & Wire Session Security
Khi FastAPI khởi động, `_lifespan` nạp cấu hình, cấu hình logging/tracing, khởi tạo HTTP client nội bộ, và khởi tạo kết nối **Redis** cho `SessionStore`.

```python
// src/orchestrator/main.py:69-75
    app.state.settings = settings
    app.state.adapter = build_adapter(settings)
    app.state.tracing = TracingManager.from_settings(settings)
    if not hasattr(app.state, "session_store"):
        app.state.redis = Redis.from_url(settings.redis_url, decode_responses=True)
        app.state.session_store = SessionStore(app.state.redis)
```

Giải thích:
- `app.state.redis`: Kết nối Redis bất đồng bộ phục vụ lưu trạng thái session và đếm lượt đăng nhập thất bại.
- `app.state.session_store`: Wrapper chứa các hàm thao tác session dạng fail-closed.
- Nếu Redis gặp sự cố, tầng xác thực sẽ chủ động trả về `503 Authentication service unavailable` thay vì chấp nhận session không an toàn.

---

### Bước 2: Đăng nhập an toàn & Cấp phát HttpOnly Cookie (`POST /api/v1/auth/login`)
Frontend gửi thông tin đăng nhập (`email`, `password`). Backend kiểm tra **Rate Limit** trên Redis trước, sau đó xác thực mật khẩu qua **Argon2id**, tạo session mới và ghi cookie bảo mật.

```python
// src/orchestrator/api/auth.py:97-122
    client_ip = request.client.host if request.client is not None else "unknown"
    settings = _settings(request)
    try:
        if await store.login_is_rate_limited(client_ip, str(body.email), settings.login_rate_limit_attempts):
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many login attempts")
    except HTTPException:
        raise
    except Exception as exc:
        log_event("auth.login_rate_limit", status="failed", detail={"error": type(exc).__name__})
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Authentication service unavailable") from exc
    result = await db.execute(select(User).where(User.email == str(body.email).lower()))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active or not user.is_admin or not verify_password(body.password, user.password_hash):
        try:
            await store.record_login_failure(client_ip, str(body.email), settings.login_rate_limit_window_seconds)
        except Exception as exc:
            log_event("auth.login_rate_limit", status="failed", detail={"error": type(exc).__name__})
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Authentication service unavailable") from exc
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    access_token, refresh_token = await _create_session(db, store, user, _settings(request))
    _set_auth_cookies(response, access_token, refresh_token, _settings(request))
    await _audit(db, "login", user.id, request)
    await db.commit()
    await store.clear_login_failures(client_ip, str(body.email))
```

Bảng cấu hình Cookie được trả về trình duyệt:

| Tên Cookie | Giá trị | Thuộc tính bảo mật | Thời hạn |
|---|---|---|---|
| `access_token` | JWT ngắn hạn (User ID, Email, Session ID) | `HttpOnly`, `Secure`, `SameSite=Strict`, `Path=/` | 15 phút |
| `refresh_token` | `<session_id>.<random_secret>` | `HttpOnly`, `Secure`, `SameSite=Strict`, `Path=/` | 7 ngày |

---

### Bước 3: Tự động xoay vòng Refresh Token có khóa dòng DB (`POST /api/v1/auth/refresh`)
Khi `access_token` hết hạn (API trả `401`), frontend fetch interceptor tự động gọi `/api/v1/auth/refresh`. Backend dùng **PostgreSQL `SELECT ... FOR UPDATE`** để khóa record `RefreshSession`, vô hiệu hóa token cũ và cấp cặp token mới.

```python
// src/orchestrator/api/auth.py:135-160
    result = await db.execute(
        select(RefreshSession)
        .where(
            RefreshSession.id == session_uuid,
            RefreshSession.session_token_hash == _token_hash(raw_token),
        )
        .with_for_update()
    )
    session = result.scalar_one_or_none()
    now = datetime.now(timezone.utc)
    expires_at = session.expires_at if session is not None else None
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if session is None or session.is_revoked or expires_at is None or expires_at <= now or not await store.is_session_active(session_id):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh session")
    session.is_revoked = True
    await store.revoke_session(session_id)
    user_result = await db.execute(select(User).where(User.id == session.user_id))
    user = user_result.scalar_one_or_none()
    if user is None or not user.is_active or not user.is_admin:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is unavailable")
    access_token, refresh_token = await _create_session(db, store, user, _settings(request))
    _set_auth_cookies(response, access_token, refresh_token, _settings(request))
    await _audit(db, "refresh", user.id, request)
    await db.commit()
```

Giải thích:
- `with_for_update()`: Tránh race-condition khi có 2 request refresh gửi đồng thời bằng cùng một refresh_token.
- Chỉ request đầu tiên đọc được `is_revoked=False`, các request sau sẽ nhận ngay `401 Unauthorized`.

---

### Bước 4: Tự động retry và quản lý trạng thái trên Frontend Client
Frontend (`frontend/src/api/client.ts`) sử dụng native `fetch` với cờ `credentials: "include"`, kèm hàng đợi Promise lock để tránh gọi refresh trùng lặp.

```typescript
// frontend/src/api/client.ts:53-78
let refreshInFlight: Promise<boolean> | null = null;

async function refreshSession(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = fetch("/api/v1/auth/refresh", {
      method: "POST",
      credentials: "include",
    }).then((response) => response.ok).catch(() => false).finally(() => { refreshInFlight = null; });
  }
  return refreshInFlight;
}

async function request<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const response = await fetch(path, { ...init, credentials: "include", headers: { "Content-Type": "application/json", ...init.headers } });
  if (response.status === 401 && retry && !path.endsWith("/auth/refresh")) {
    if (await refreshSession()) return request<T>(path, init, false);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: unknown } | null;
    const error = new Error(typeof body?.detail === "string" ? body.detail : `Request failed (${response.status})`) as ApiError;
    error.status = response.status;
    throw error;
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
```

---

### Bước 5: Truy vấn Audit Log có lọc và che giấu thông tin nhạy cảm (`GET /api/v1/audit`)
Endpoint audit hỗ trợ phân trang (`limit`, `offset`) và lọc theo `event_type` hoặc `action`. Toàn bộ dữ liệu chi tiết (`detail`) được lọc qua hàm `redact()` trước khi gửi ra JSON.

```python
// src/orchestrator/api/audit.py:46-61
    conditions = []
    if event_type:
        conditions.append(AuditLog.event_type == event_type)
    if action:
        conditions.append(AuditLog.detail["action"].as_string() == action)
    total = await db.scalar(select(func.count(AuditLog.id)).where(*conditions)) or 0
    result = await db.execute(select(AuditLog).where(*conditions).order_by(AuditLog.created_at.desc()).limit(limit).offset(offset))
    events = [
        AuditEventResponse(
            id=str(event.id), user_id=str(event.user_id) if event.user_id else None,
            event_type=event.event_type, correlation_id=event.correlation_id,
            detail=redact(event.detail), created_at=event.created_at.isoformat(),
        )
        for event in result.scalars().all()
    ]
    return AuditListResponse(events=events, total=total, limit=limit, offset=offset)
```

Bảng ví dụ Redaction trong Audit Log:

| Trường Dữ Liệu Gốc | Sau Khi Qua `redact()` | Lý do |
|---|---|---|
| `detail: {"action": "login", "password": "MySecretPassword123"}` | `detail: {"action": "login", "password": "[REDACTED]"}` | Tránh lộ mật khẩu trong log |
| `detail: {"token": "Bearer eyJhbGciOi..."}` | `detail: {"token": "[REDACTED]"}` | Khóa nhạy cảm bị ẩn |
| `detail: {"query": "Search graph", "dataset": "default"}` | `detail: {"query": "Search graph", "dataset": "default"}` | Giữ nguyên dữ liệu an toàn |

---

### Bước 6: Phục vụ Static SPA an toàn & Chặn Path Traversal
FastAPI mount thư mục `static/dist/assets` tại `/assets`, đồng thời xử lý fallback cho SPA routing nhưng chặn đứng các đường dẫn service nội bộ và các đoạn mã path traversal.

```python
// src/orchestrator/main.py:190-210
    static_dist = (Path(__file__).parent / "static" / "dist").resolve()
    static_assets = static_dist / "assets"
    if static_dist.is_dir() and static_assets.is_dir():
        app.mount("/assets", StaticFiles(directory=static_assets), name="dashboard-assets")

        @app.get("/", include_in_schema=False)
        async def dashboard_index() -> FileResponse:
            return FileResponse(static_dist / "index.html")

        @app.get("/{path:path}", include_in_schema=False)
        async def dashboard_fallback(path: str) -> FileResponse:
            requested_path = f"/{path}"
            if requested_path in ("/api", "/health", "/internal") or requested_path.startswith(
                ("/api/", "/health/", "/internal/", "/mcp/")
            ):
                raise HTTPException(status_code=404, detail="Not found")
            requested = (static_dist / path).resolve()
            if requested.is_file() and (requested == static_dist or static_dist in requested.parents):
                return FileResponse(requested)
            return FileResponse(static_dist / "index.html")
```

---

## 3. Flowchart — Sơ đồ xử lý logic toàn bộ Dashboard

```mermaid
flowchart TD
    Start((Người dùng mở Dashboard)) --> CheckCookie{Có access_token cookie?}
    
    CheckCookie -->|Không| ShowLogin[Hiển thị LoginModal]
    CheckCookie -->|Có| CallMe[[GET /api/v1/auth/me]]
    
    ShowLogin --> SubmitLogin[Nhập Email & Password]
    SubmitLogin --> CheckRateLimit{Redis: Quá 5 lần lỗi / 300s?}
    CheckRateLimit -->|Có| Return429[Trả về 429 Too Many Requests]
    CheckRateLimit -->|Không| VerifyUser{Argon2id khớp & is_admin?}
    VerifyUser -->|Sai| IncFailure[Tăng bộ đếm lỗi Redis & trả 401]
    VerifyUser -->|Đúng| GenSession[[Tạo Access JWT + Refresh Token]]
    GenSession --> SetCookie[Set-Cookie HttpOnly + Reset Rate Limit]
    SetCookie --> RenderUI[Vào giao diện chính: Header, Tabs]
    
    CallMe -->|401 Hết hạn| RefreshFlow[[POST /api/v1/auth/refresh]]
    CallMe -->|200 Hợp lệ| RenderUI
    
    subgraph "Xoay vòng Refresh Token (Race-condition safe)"
        RefreshFlow --> LockDB[(SELECT RefreshSession FOR UPDATE)]
        LockDB --> CheckRevoked{Đã revoke hoặc hết hạn?}
        CheckRevoked -->|Có| ForceLogout[Xóa Cookie & Chuyển về LoginModal]
        CheckRevoked -->|Không| RevokeOld[Gán is_revoked=True & Xóa Redis cũ]
        RevokeOld --> IssueNewTokens[Tạo cặp Token mới & Ghi DB/Redis]
        IssueNewTokens --> UpdateCookie[Set-Cookie mới & Retry Request]
        UpdateCookie --> RenderUI
    end

    subgraph "Các chức năng chính"
        RenderUI --> TabResearch[Tab Research: Gửi Query -> Hiển thị Markdown + Citation + Uncertainty]
        RenderUI --> TabProposals[Tab Proposals: Polling 5s -> Xem chi tiết / Duyệt / Từ chối kèm lý do]
        RenderUI --> TabAudit[Tab Audit: Xem lịch sử sự kiện đã qua Redaction]
        RenderUI --> ActionLogout[Nút Logout -> POST /api/v1/auth/logout -> Xóa Cookie & Redis]
    end
```

---

## 4. CallGraph — Sơ đồ quan hệ giữa các hàm và module

```mermaid
graph TD
    subgraph "Frontend UI Layer"
        App[App.tsx] --> LoginModal[LoginModal.tsx]
        App --> ResearchTab[ResearchTab.tsx]
        App --> ProposalsTab[ProposalsTab.tsx]
        App --> AuditTab[AuditTab.tsx]
        App --> Header[Header.tsx]
        LoginModal --> ApiClient[api/client.ts]
        ResearchTab --> ApiClient
        ProposalsTab --> ApiClient
        AuditTab --> ApiClient
        Header --> ApiClient
    end

    subgraph "FastAPI Routing Layer"
        ApiClient --> AuthRouter[api/auth.py: login / refresh / logout / me]
        ApiClient --> ResearchRouter[api/research.py: research]
        ApiClient --> ProposalsRouter[api/proposals.py: list / approve / reject]
        ApiClient --> AuditRouter[api/audit.py: list_audit_events]
        ApiClient --> StaticFallback[main.py: dashboard_fallback]
    end

    subgraph "Core & Security Layer"
        AuthRouter --> SecDep[api/dependencies.py: get_current_admin_user]
        AuditRouter --> SecDep
        ProposalsRouter --> SecDep
        ResearchRouter --> SecDep
        
        AuthRouter --> SessionStore[core/session_store.py: SessionStore]
        SecDep --> SessionStore
        AuthRouter --> CoreSec[core/security.py: verify_password / create_access_token]
        AuditRouter --> RedactUtil[core/redaction.py: redact]
    end

    subgraph "Data Storage Layer"
        SessionStore --> Redis[(Redis: Rate limit & Session Revocation)]
        AuthRouter --> Postgres[(PostgreSQL: Users, RefreshSessions, AuditLogs)]
        AuditRouter --> Postgres
        ProposalsRouter --> Postgres
        StaticFallback --> DiskFS[(File System: static/dist)]
    end
```

---

## 5. Ví dụ hình dung (Analogy)

Hãy tưởng tượng luồng của Phase 5 giống như **Thủ tục vào Khu vực Điều hành VIP của một Tòa nhà An ninh Cao**:

```text
1. Cửa Bảo Vệ (Login & Rate Limit):
   ── Bạn xuất trình Thẻ căn cước (Email/Password).
   ── Bảo vệ ghi nhận nếu bạn nhập sai quá 5 lần sẽ khóa cửa tạm thời 5 phút (Redis Rate Limit).
   ── Khi đúng, bạn được phát 2 loại vé:
        • Vé vào cổng (Access Token - 15 phút): dùng đi lại nhanh giữa các phòng.
        • Thẻ gửi đồ VIP (Refresh Token - 7 ngày): giữ trong túi kín (HttpOnly Cookie), không ai nhìn trộm được.

2. Quầy Đổi Vé Tự Động (Refresh Token Rotation):
   ── Khi vé 15 phút hết hạn, bạn đến quầy chìa Thẻ gửi đồ.
   ── Nhân viên đóng dấu hủy ngay thẻ cũ, cất vào két sắt đã khóa (SELECT FOR UPDATE) và đưa bạn 1 thẻ mới toanh.
   ── Kẻ gian nếu nhặt được bản sao thẻ cũ đem đến sẽ bị bắt ngay (401 Unauthorized).

3. Bảng Điều Khiển Trung Tâm (SPA Dashboard):
   ── Phòng Nghiên Cứu (Research Tab): Nhận báo cáo chi tiết kèm tài liệu dẫn chứng và cảnh báo mức độ tin cậy.
   ── Phòng Phê Duyệt (Proposals Tab): Xem hàng đợi đề xuất, kiểm tra mã niêm phong (SHA-256) rồi ký duyệt hoặc từ chối kèm lý do.
   ── Phòng Nhật Ký (Audit Tab): Xem biên bản ghi chép mọi hoạt động, các thông tin mật đã được bôi đen bằng mực bảo mật (Redaction).

4. Cửa Khóa Thông Minh (Static SPA Fallback):
   ── Khách hỏi đường đến các phòng chức năng hợp lệ sẽ được dẫn đến sảnh chính (index.html).
   ── Kẻ tò mò cố ý đi vào ngõ cụt bí mật hoặc trèo tường (Path Traversal / Unknown API) sẽ bị chặn ngay tại cửa (404 Not Found).
```

---

## 6. Bảng mapping source code

| File Path | Vai trò trong Phase 5 |
|---|---|
| `src/orchestrator/main.py:69-75, 181-210` | Khởi tạo Redis trong Lifespan, mount `/assets`, phục vụ SPA fallback và chặn path traversal. |
| `src/orchestrator/api/auth.py:91-187` | Triển khai các API auth: `/login` (rate limited), `/refresh` (row locked), `/logout`, `/me`. |
| `src/orchestrator/api/audit.py:37-62` | Triển khai API `/api/v1/audit` có phân trang, lọc theo action và tự động `redact(detail)`. |
| `src/orchestrator/api/dependencies.py:27-108` | Dependency `get_current_admin_user` kiểm tra access token từ Cookie/Bearer và xác thực trạng thái Redis. |
| `src/orchestrator/core/session_store.py:11-81` | Quản lý active session, revocation và logic đếm lượt đăng nhập thất bại trên Redis. |
| `src/orchestrator/core/redaction.py:90-121` | Hàm đệ quy che giấu secret/password/token trong payload và audit log. |
| `src/orchestrator/config.py:140-165` | Cấu hình thời gian sống của token, Redis URL, và giới hạn rate limit. |
| `frontend/src/api/client.ts:53-91` | Client fetch trung tâm: quản lý `credentials: "include"`, refresh lock và typed API methods. |
| `frontend/src/App.tsx:11-17` | Root component quản lý authentication state, tab navigation và health check. |
| `frontend/src/components/ResearchTab.tsx` | UI gửi query nghiên cứu, render Markdown câu trả lời, box cảnh báo độ tin cậy và danh sách citation. |
| `frontend/src/components/ProposalsTab.tsx` | UI danh sách đề xuất thay đổi tri thức, polling 5s, modal chi tiết và form duyệt/từ chối kèm lý do. |
| `frontend/src/components/AuditTab.tsx` | UI bảng lịch sử audit log, hỗ trợ lọc theo loại sự kiện và mở rộng xem JSON detail. |
| `frontend/src/components/LoginModal.tsx` | Form đăng nhập quản trị viên hiển thị khi chưa có session. |
| `frontend/src/components/Header.tsx` | Thanh điều hướng hiển thị trạng thái kết nối backend, model LLM đang dùng và nút đăng xuất. |
| `tests/integration/test_dashboard_flow.py` | Integration test kiểm tra toàn bộ luồng Dashboard từ login, research, proposal, audit đến logout. |
| `tests/integration/test_auth_api.py` | Integration test kiểm tra lifecycle của cookie auth, xoay vòng refresh token và chống dùng lại token cũ. |
| `.planning/phases/05-admin-dashboard/05-SECURITY.md` | Tài liệu audit an ninh và threat register của Phase 5 với `threats_open: 0`. |
