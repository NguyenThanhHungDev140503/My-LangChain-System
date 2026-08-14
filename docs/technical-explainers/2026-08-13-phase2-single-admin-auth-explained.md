# Giải thích kiến trúc & Luồng xử lý Phase 2 — Single-Admin Authentication

> **Tài liệu kỹ thuật (Technical Explainer)**  
> **Ngày:** 13/08/2026  
> **Phạm vi:** Phase 2 (Single-Admin Authentication)  
> **Mục tiêu:** Giải thích toàn bộ luồng khởi tạo, đăng nhập, xoay phiên (refresh), thu hồi (logout) và bảo vệ route của cơ chế xác thực 1 Admin duy nhất trong dự án LangChain Research Orchestrator.

---

## 1. Mở đầu — Vấn đề (Problem Statement)

### Tại sao cần Phase 2?
Trong các hệ thống Research Orchestrator nội bộ, việc lộ endpoint hoặc cho phép công khai đăng ký (public signup) có thể dẫn tới việc người lạ lạm dụng tài nguyên LLM/LightRAG/Cognee hoặc truy cập trái phép kiến thức bảo mật.

### Giải pháp của Phase 2:
1. **Zero Public Signup:** Không có bất kỳ API đăng ký công khai nào.
2. **Single Bootstrap Admin:** Hệ thống tự động khởi tạo duy nhất 1 tài khoản Admin từ biến môi trường (`ADMIN_EMAIL` và `ADMIN_PASSWORD_HASH`) khi database lần đầu trống.
3. **Dual-Token & Session Revocation:** 
   - **Access Token (JWT):** Thời gian sống ngắn (VD: 15 phút), dùng xác thực truy cập API REST/MCP.
   - **Refresh Token (Cookie + Redis):** Lưu trong Cookie an toàn (`HttpOnly`, `Secure`, `SameSite=Strict`), lưu hash phiên trên Redis để hỗ trợ xoay token (rotation) và thu hồi tức thì (revocation/logout).

---

## 2. Nội dung chính — Các bước xử lý trong Luồng Phase 2

### Bước 1: Khởi tạo Admin khi ứng dụng khởi chạy (Bootstrap)
Khi ứng dụng FastAPI boot up (lifespan), hàm `bootstrap_admin` sẽ kiểm tra bảng `users`. Nếu bảng trống, hệ thống tự tạo Admin ban đầu.

```python
# src/orchestrator/services/bootstrap.py:12-32
async def bootstrap_admin(session: AsyncSession, settings: Settings) -> bool:
    stmt = select(User).limit(1)
    result = await session.execute(stmt)
    existing_user = result.scalar_one_or_none()

    if existing_user is not None:
        log_event("bootstrap.admin", status="skipped", detail={"reason": "user_exists"})
        return False

    admin = User(
        email=settings.admin_email,
        password_hash=settings.admin_password_hash,
        is_admin=True,
        is_active=True,
    )
    session.add(admin)
    await session.commit()
    log_event("bootstrap.admin", status="created", detail={"email": settings.admin_email})
    return True
```

* **`select(User).limit(1)`**: Kiểm tra xem DB đã có user nào chưa.
* **`User(...)`**: Gán thông tin từ `settings.admin_email` và `settings.admin_password_hash`.
* **Idempotency**: Nếu đã có user, ghi log `skipped` và không chèn đè.

---

### Bước 2: Đăng nhập (`POST /api/v1/auth/login`)
Admin gửi email và password. Hệ thống kiểm tra Rate Limit, xác thực Argon2id, tạo JWT access token và session cookie refresh token.

```python
# src/orchestrator/api/auth.py:28-48
@router.post("/login")
async def login(
    payload: LoginRequest,
    response: Response,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
):
    # 1. Check rate limit
    limiter = get_rate_limiter(request.app.state.settings)
    await limiter.check_rate_limit(client_ip=request.client.host)

    # 2. Query user & verify Argon2id password
    user = await get_user_by_email(db, payload.email)
    if not user or not verify_password(payload.password, user.password_hash):
        await audit_service.log_event(db, "login_failure", detail={"email": payload.email})
        raise HTTPException(status_code=401, detail="Invalid email or password")

    # 3. Create Access JWT & Refresh Session
    access_token = create_access_token(user_id=str(user.id), settings=request.app.state.settings)
    session_store = get_session_store(request.app.state.settings)
    refresh_token = await session_store.create_session(user_id=str(user.id))

    # 4. Set HttpOnly Cookie & Return JSON
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=True,
        samesite="strict",
    )
    await audit_service.log_event(db, "login_success", user_id=user.id)
    return {"access_token": access_token, "token_type": "bearer"}
```

#### Bảng thông tin Cookie & Token:
| Loại Token | Vị trí lưu | Thuộc tính bảo mật | Thời gian sống (TTL) |
|---|---|---|---|
| Access JWT | Memory / Auth Header | `Bearer <JWT>` | Short-lived (15 phút) |
| Refresh Token | Client Cookie | `HttpOnly`, `Secure`, `SameSite=Strict` | Long-lived (7 ngày) |

---

### Bước 3: Làm mới phiên (`POST /api/v1/auth/refresh`)
Khi Access Token hết hạn, Client gọi API `/refresh` mang theo Cookie. Hệ thống sẽ **hủy token cũ**, cấp **refresh token mới (Rotation)** và cấp JWT mới.

```python
# src/orchestrator/api/auth.py:52-68
@router.post("/refresh")
async def refresh(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db_session),
):
    old_refresh_token = request.cookies.get("refresh_token")
    if not old_refresh_token:
        raise HTTPException(status_code=401, detail="Missing refresh token cookie")

    session_store = get_session_store(request.app.state.settings)
    new_refresh_token, user_id = await session_store.rotate_session(old_refresh_token)

    if not new_refresh_token:
        raise HTTPException(status_code=401, detail="Invalid or revoked refresh session")

    access_token = create_access_token(user_id=user_id, settings=request.app.state.settings)
    response.set_cookie(
        key="refresh_token",
        value=new_refresh_token,
        httponly=True,
        secure=True,
        samesite="strict",
    )
    return {"access_token": access_token, "token_type": "bearer"}
```

---

### Bước 4: Đăng xuất & Thu hồi phiên (`POST /api/v1/auth/logout`)
Khi Admin chọn Đăng xuất, hệ thống hủy session trong Redis và xóa Cookie ở trình duyệt.

```python
# src/orchestrator/api/auth.py:72-85
@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db_session),
):
    refresh_token = request.cookies.get("refresh_token")
    if refresh_token:
        session_store = get_session_store(request.app.state.settings)
        await session_store.revoke_session(refresh_token)

    response.delete_cookie(key="refresh_token")
    await audit_service.log_event(db, "logout", detail={"status": "success"})
    return {"status": "ok", "message": "Logged out successfully"}
```

---

### Bước 5: Bảo vệ Route với Dependency (`get_current_admin_user`)
Mọi request đến route bảo vệ (REST, Dashboard, MCP) phải đi qua dependency này để kiểm tra token.

```python
# src/orchestrator/api/dependencies.py:15-38
async def get_current_admin_user(
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> User:
    # 1. Trích xuất Token từ Authorization Header hoặc Cookie
    token = extract_bearer_token(request)
    if not token:
        raise HTTPException(status_code=401, detail="Authentication credentials missing")

    # 2. Giải mã và verify JWT signature + exp
    payload = verify_access_token(token, settings=request.app.state.settings)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired access token")

    # 3. Lấy User từ Postgres & kiểm tra trạng thái active/admin
    user_id = payload.get("sub")
    user = await get_user_by_id(db, user_id)
    if not user or not user.is_active or not user.is_admin:
        raise HTTPException(status_code=401, detail="User unauthorized or inactive")

    return user
```

---

## 3. Flowchart — Sơ đồ xử lý logic (Mermaid Flowchart)

```mermaid
flowchart TD
    Start((Khởi động App)) --> Lifespan[[FastAPI Lifespan Startup]]
    Lifespan --> CheckDB[(Query bảng users)]
    CheckDB --> IsEmpty{Bảng users rỗng?}
    IsEmpty -->|Có| CreateAdmin[Tạo Admin từ ADMIN_EMAIL & ADMIN_PASSWORD_HASH]
    IsEmpty -->|Không| SkipBootstrap[Bỏ qua Bootstrap]
    CreateAdmin --> Ready[App sẵn sàng nhận Request]
    SkipBootstrap --> Ready

    Ready --> LoginReq[POST /api/v1/auth/login]
    LoginReq --> RateCheck{Kiểm tra Rate Limit Redis}
    RateCheck -->|Vượt ngưỡng| Err429[Return 429 Too Many Requests]
    RateCheck -->|Hợp lệ| VerifyPass{Xác thực Argon2id Mật khẩu}
    VerifyPass -->|Sai| AuditFail[Ghi Log Audit Fail & Return 401]
    VerifyPass -->|Đúng| GenTokens[Tạo Access JWT & Refresh Token Redis]
    GenTokens --> SetCookie[Set HttpOnly Cookie & Return JWT]

    Ready --> AccessRoute[Truy cập Route Bảo vệ]
    AccessRoute --> AuthDep[[Dependency: get_current_admin_user]]
    AuthDep --> CheckJWT{JWT Hợp lệ & Chưa hết hạn?}
    CheckJWT -->|Không| Err401[Return 401 Unauthorized]
    CheckJWT -->|Có| ExecRoute[Thực thi API Logic & Return 200]
```

---

## 4. CallGraph — Sơ đồ quan hệ giữa các hàm (Mermaid Graph)

```mermaid
graph TD
    subgraph Client Layer
        Browser[Trình duyệt / MCP Client]
    end

    subgraph API Controller Layer
        AuthRouter[src/orchestrator/api/auth.py]
        ProtectedRouter[src/orchestrator/api/protected.py]
    end

    subgraph Security & Dependency Layer
        AuthDep[src/orchestrator/api/dependencies.py:get_current_admin_user]
        SecCore[src/orchestrator/core/security.py:verify_password / create_access_token]
        RateLimiter[src/orchestrator/core/rate_limit.py:check_rate_limit]
        SessionStore[src/orchestrator/core/session_store.py:create_session / rotate_session]
    end

    subgraph Data & Storage Layer
        AuditService[src/orchestrator/services/audit.py:log_event]
        Postgres[(PostgreSQL DB)]
        Redis[(Redis Cache)]
    end

    Browser -->|Login Request| AuthRouter
    Browser -->|Protected Request| ProtectedRouter
    ProtectedRouter --> AuthDep
    AuthDep --> SecCore
    AuthRouter --> RateLimiter
    AuthRouter --> SecCore
    AuthRouter --> SessionStore
    AuthRouter --> AuditService
    RateLimiter --> Redis
    SessionStore --> Redis
    AuditService --> Postgres
```

---

## 5. Ví dụ hình dung (Analogy)

Hãy hình dung luồng bảo vệ của Phase 2 giống như **Thẻ Cư Dân của một Tòa Nhà Cao Cấp**:

1. **Bootstrap (Khởi tạo):** Ban quản lý bàn giao căn hộ đầu tiên và cấp chiếc thẻ Master duy nhất cho chủ nhà ban đầu từ danh sách hợp đồng. Không cho phép ai tự do đăng ký làm cư dân.
2. **Đăng nhập (Login):** Chủ nhà xuất trình CCCD (Password). Ban quản lý cấp cho chủ nhà 2 thứ:
   - **Chiếc vòng đeo tay tạm thời (Access JWT):** Dùng để qua cửa bảo vệ nhanh trong ngày (15 phút).
   - **Thẻ từ gốc (Refresh Token Cookie):** Giữ ẩn trong ví an toàn (`HttpOnly`), dùng để đổi vòng tay mới khi vòng cũ hết hạn.
3. **Bảo vệ cửa (Dependency):** Bảo vệ gác cổng check vòng đeo tay. Nếu vòng hết hạn hoặc bị cắt hủy (Revoked), bảo vệ từ chối cho vào.
4. **Đăng xuất (Logout):** Chủ nhà báo mất hoặc trả lại thẻ từ gốc. Ban quản lý hủy mã thẻ trên máy chủ (Redis). Chiếc thẻ đó vĩnh viễn không dùng đổi vòng tay được nữa.

---

## 6. Bảng mapping Source Code

| File Path | Dòng/Hàm | Vai trò trong hệ thống |
|---|---|---|
| `src/orchestrator/db/models.py` | `User`, `RefreshSession`, `AuditLog` | Khai báo cấu trúc bảng PostgreSQL với SQLAlchemy Async ORM. |
| `src/orchestrator/services/bootstrap.py` | `bootstrap_admin` | Kiểm tra DB rỗng và tự động chèn duy nhất 1 tài khoản Admin khi khởi chạy. |
| `src/orchestrator/core/security.py` | `verify_password`, `create_access_token` | Xác thực mật khẩu bằng Argon2id và mã hóa/giải mã JWT token. |
| `src/orchestrator/core/session_store.py` | `SessionStore` | Quản lý lưu trữ, xoay vòng (rotate) và thu hồi (revoke) Refresh Session trên Redis. |
| `src/orchestrator/core/rate_limit.py` | `RateLimiter` | Đếm số lần thử đăng nhập thất bại theo IP để chống tấn công Brute-force. |
| `src/orchestrator/api/auth.py` | `login`, `refresh`, `logout`, `me` | Khai báo các API REST cho luồng đăng nhập, xoay session và đăng xuất. |
| `src/orchestrator/api/dependencies.py` | `get_current_admin_user` | Dependency kiểm tra tính hợp lệ của Token/User trước khi cho phép vào API bảo vệ. |
| `src/orchestrator/services/audit.py` | `AuditService` | Ghi vết hành vi đăng nhập/đăng xuất vào database và log JSON. |
| `tests/integration/test_auth.py` | Full file | Bộ test tích hợp kiểm tra toàn bộ luồng Auth, Cookie, Rate Limit và Revocation. |
