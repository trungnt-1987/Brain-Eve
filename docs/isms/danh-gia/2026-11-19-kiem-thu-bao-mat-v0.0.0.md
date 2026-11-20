# Kiểm thử bảo mật bản ứng viên v0.0.0 (EVE-055)

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 19/11/2026 |
| Đối tượng | Toàn bộ sản phẩm: `server/eve`, `web/src`, `deploy/`, `sidecars/zalo-personal` (commit gốc `319aba9`) |
| Người kiểm thử | Phiên AI rà soát độc lập (chỉ đọc mã, không sửa repo), 3 vòng: rà soát (`319aba9`), kiểm lại bản sửa (`38c467e`), kiểm lại lần 2 (`dca7cff`) |
| Phương pháp | OWASP ASVS 4.0.3 mức 1 (+ một phần mức 2); liệt kê toàn bộ route; probe pytest trên ứng dụng thật; E2E hộp đen qua nginx |
| Kiểm soát | ISO/IEC 27001:2022 A.8.29, A.8.8, A.5.35 |
| Kết quả | 0 Cao; 2 Trung bình, 4 Thấp, 1 hồi quy Thấp (NR-01). **Đã sửa tất cả**, trừ SR-06 (chấp nhận tạm, mã hoá ở v0.1) |

## 1. Kiểm thử tự động bổ sung trong M8

| Nhóm | Nội dung | Kết quả |
|---|---|---|
| E2E bảo mật (`tests/e2e/specs/06-security.spec.ts`) | API từ chối truy cập ẩn danh; header CSP/nosniff/DENY/no-referrer, không lộ banner; chặn Host lạ (DNS rebinding); chặn đăng nhập khác Origin; chặn ghi khi thiếu CSRF token; XSS trong chat và ghi chú hiển thị dạng chữ; path traversal vào vault; webhook kênh sai token; lỗi đăng nhập chung một thông báo | 10/10 đạt, qua `vite preview` và qua nginx |
| E2E phiên | Cookie HttpOnly + SameSite=Strict; đăng xuất huỷ phiên phía máy chủ (dùng lại cookie cũ bị 401) | Đạt |
| Quét phụ thuộc | pip-audit (server), npm audit (web, sidecar) | 0 lỗ hổng |
| SAST | ruff (luật S), bandit, mypy strict; semgrep và gitleaks chạy trong CI | 0 cảnh báo cục bộ |

## 2. Danh sách route đã kiểm

Mọi `/api/*` trừ `POST /api/auth/login`, `GET /api/health` và `GET /api/mcp/oauth/callback` (khớp
`state` dùng một lần + PKCE) đều cần phiên; mọi phương thức ghi cần `X-CSRF-Token`; Origin được
kiểm cho mọi phương thức ghi và WebSocket (trừ `/webhooks/`, nơi dùng chữ ký HMAC hoặc token
đường dẫn). WebSocket `/ws/chat` kiểm Origin, CSRF trong khung `hello` và kiểm lại phiên mỗi lần
gửi.

## 3. Phát hiện và xử lý

| Mã | Mức | Vấn đề | Sửa | Kiểm lại |
|---|---|---|---|---|
| SR-01 | Trung bình | Prompt injection trong trang web có thể khiến model đọc dữ liệu riêng rồi gửi ra địa chỉ kẻ gian qua `web_fetch` (công cụ chỉ đọc, không hỏi) | Cờ `untrusted_output`/`egress` cho công cụ; cuộc chat đã đọc nội dung ngoài hoặc đến từ kênh thì công cụ gửi ra ngoài phải hỏi mỗi lần, không có cấp quyền theo phút; dấu lưu trong CSDL (migration `0007_chat_untrusted`); áp dụng cho `web_fetch`, MCP ngoài, plugin; `tool_result_get` coi là nội dung ngoài | Vòng 2 tìm 4 cách vượt (lỗi không đánh dấu, cấp quyền 15 phút, chat kênh mở trên web, khởi động lại) → sửa ở `dca7cff`; vòng 3 xác nhận 1, 2, 4 đã đóng, cách 3 còn khi lượt kênh không gọi công cụ → đánh dấu ngay đầu lượt kênh (commit cuối M8, có test) |
| SR-02 | Trung bình | Gửi webhook `/webhooks/in/<mã ngẫu nhiên>` vượt giới hạn tần suất và ghi một dòng audit mỗi lần | Mã lạ dùng chung hạn mức theo IP, không ghi audit; nginx `limit_req` 10 req/s | Đạt (300 yêu cầu: 60×401, 240×429, 0 dòng audit) |
| SR-03 | Thấp | Tiêu đề `X-Eve-Timestamp` dài 5000 chữ số hoặc ký tự số Unicode gây lỗi 500 không cần xác thực; so sánh chữ ký/CSRF token với ký tự ngoài ASCII cũng gây 500 | Chỉ nhận chữ số ASCII; so sánh dạng bytes | Đạt (401 / 403) |
| SR-04 | Thấp | Hash duyệt plugin chỉ gồm `plugin.yaml` + `plugin.py`; sửa module phụ không phải duyệt lại | Hash toàn bộ thư mục; bytecode để ngoài (`-X pycache_prefix`) | Đạt |
| NR-01 | Thấp (hồi quy của SR-04) | Symlink được hash theo đường dẫn đích, thay nội dung đích không bị phát hiện | Thư mục plugin có symlink (kể cả `__pycache__`) bị đánh dấu *lỗi* | Vòng 3: đạt |
| SR-05 | Thấp | Đầu ra plugin đọc hết vào RAM rồi mới cắt | Đọc theo khối, kill tiến trình khi vượt 1 MB; stderr bỏ đi có đếm | Đạt (196 MB stderr + 3 MB stdout không làm tăng RAM) |
| SR-06 | Thấp | Bản sao lưu tại chỗ chưa mã hoá; hướng dẫn NFS `sec=sys` truyền rõ | Cảnh báo trong hướng dẫn, khuyến nghị chỉ dùng `crypt` hoặc `krb5p` | Chấp nhận tạm (R58), mã hoá ở v0.1 |

Thông tin (không cần sửa ngay): plugin và MCP stdio chạy cùng UID với Eve (I-1, đã có trong tài
liệu); OAuth MCP theo endpoint do máy chủ MCP khai báo (I-3, chỉ máy chủ anh tự thêm); dòng
`umask 077` lặp (I-4, đã dọn); vùng `limit_req` dùng chung cho `/webhooks/in/` và `/webhooks/ch/`.

## 4. Rủi ro còn lại

| Rủi ro | Mô tả | Mức còn lại |
|---|---|---|
| R55 | Nội dung không đi qua công cụ có cờ (ví dụ anh dán văn bản lạ vào chat, `files_read` tài liệu của bên thứ ba, ghi chú vault chép từ web) vẫn có thể chứa lệnh ẩn; khi đó `web_fetch` đầu tiên không hỏi | 2×3=6 (chấp nhận) |
| R58 | Bản sao lưu tại chỗ chưa mã hoá | 2×3=6 (v0.1) |
| R14 | Bảo vệ nhánh chưa thực thi | 2×3=6 (khi public) |

## 5. Tái hiện

```bash
cd server && pip install -e ".[dev]" && pytest                      # gồm test hồi quy SR-01..SR-05, NR-01
cd tests/e2e && npm ci && npx playwright install chromium && npx playwright test
E2E_BASE_URL=http://127.0.0.1:8080 npx playwright test             # khi container eve-web đang chạy
```
