# ADR 0010: MCP Hub, plugin và công cụ

- Trạng thái: Chấp nhận (18/11/2026)
- Căn cứ: EVE-025..EVE-030 (mốc M3), yêu cầu MCP-01..09, PLG-01..05 trong `docs/spec/dac-ta-hanh-vi.md`

## Bối cảnh

Từ M2, engine đã báo khi model muốn gọi công cụ nhưng Eve chưa chạy. M3 cần cho Eve dùng công cụ
thật (đọc web, đọc tệp, máy chủ MCP ngoài như GitHub/n8n, plugin tự viết) mà không để model tự
ý làm việc nguy hiểm: nội dung web hay tệp có thể chứa lệnh chèn (prompt injection), máy chủ MCP
ngoài có thể khai báo sai, plugin là mã Python chạy trên máy chủ.

## Quyết định

1. **Một cổng duy nhất `McpHub`** (`eve.mcp.hub`). Engine chỉ thấy danh sách công cụ Hub đưa
   ra; mọi lần gọi đi qua `McpHub.call()` theo thứ tự: tồn tại và đang bật → mức quyền hợp với
   chế độ của lượt chat → secret guard → xác nhận nếu `full` → chạy có giới hạn thời gian →
   che bí mật trong kết quả → thu gọn kết quả lớn → ghi audit. Kiểm tra nằm trong mã, không dựa
   vào prompt.
2. **Ba mức quyền cho công cụ, bốn chế độ cho lượt chat.** Công cụ: `readonly`, `safe`, `full`.
   Chế độ: `off`, `readonly`, `safe` (mặc định), `full`. Chế độ `safe` không đưa công cụ `full`
   cho model. Chế độ `full` đưa ra, nhưng **mỗi lần** gọi công cụ `full` phải chờ chủ bấm cho
   phép trên web (hoặc cho phép tối đa 15 phút cho đúng công cụ đó trong đúng cuộc trò chuyện
   đó). Hết 120 giây không trả lời, hoặc kênh không hỏi được (Telegram… trước M7), thì từ chối.
3. **Phân loại công cụ không khai báo quyền (MCP-09):** công cụ của máy chủ MCP ngoài mặc định
   `full`. Chỉ khi chủ bật "tin khai báo" cho máy chủ đó mới dùng `readOnlyHint` → `readonly`,
   `destructiveHint=false` → `safe`, còn lại `full`. Plugin không ghi `level` cũng là `full`.
   Chủ đổi mức từng công cụ trong bảng Công cụ (bảng `tool_settings`).
4. **MCP ngoài dùng SDK chính thức `mcp` (MIT)**, stdio và Streamable HTTP. Cấu hình (lệnh,
   tham số, biến môi trường, URL, header) mã hoá Fernet trong `mcp_servers.config`; API chỉ trả
   tên biến/header, không trả giá trị. OAuth 2.1 (PKCE, đăng ký client động, refresh) do SDK
   làm; token lưu trong kho bí mật `mcp.<id>.oauth_tokens`. Callback `/api/mcp/oauth/callback`
   khớp bằng `state` dùng một lần, hết hạn 10 phút. HTTP thường chỉ cho địa chỉ LAN/localhost.
   Mỗi máy chủ một kết nối sống do một task nền giữ; lỗi thì đóng và mở lại ở lần gọi sau.
5. **Plugin chạy ở tiến trình con riêng** (`python -I eve/plugins/runner.py`): môi trường tối
   thiểu (không có biến `EVE_*` bí mật, không có khoá chủ trong bộ nhớ), giới hạn RAM/CPU, hết
   giờ thì kill. Plugin mới cài ở trạng thái tắt; bật cần xác nhận "plugin chạy mã Python"; Eve
   lưu SHA-256 của `plugin.yaml` + `plugin.py`, tệp đổi thì plugin tự ngừng đến khi duyệt lại.
   Bật/tắt có hiệu lực ngay. Không có kho tải plugin từ mạng ở v0.0.0 (PLG-04).
6. **Kết quả lớn (MCP-06):** quá `EVE_TOOL_RESULT_MAX_CHARS` (8 000) thì cắt, bản đầy đủ mã hoá
   Fernet trong `tool_results` 24 giờ; model đọc tiếp bằng công cụ `tool_result_get` (chỉ trong
   cùng cuộc trò chuyện).
7. **Công cụ web (MCP-07):** `web_fetch` chặn SSRF bằng cách phân giải tên một lần, mọi địa chỉ
   phải là địa chỉ công cộng, kết nối thẳng tới IP đã kiểm (giữ Host và SNI, vẫn kiểm chứng chỉ),
   bỏ qua proxy môi trường, tự theo chuyển hướng và kiểm lại từng bước, chỉ cổng 80/443/8080/8443.
   `web_search` dùng Brave Search API (khoá trong kho bí mật) hoặc SearXNG tự chạy. Nội dung web
   được đánh dấu là dữ liệu không tin cậy.
8. **Secret guard (MCP-08):** kiểm mọi tham số là (hoặc trông như) đường dẫn, cả trước và sau
   khi giải symlink: chặn `.env`, khoá riêng, khoá SSH, thông tin đăng nhập đám mây,
   `rclone.conf`, `master.key`, `eve.db`, thư mục dữ liệu và khoá của Eve, `/proc`, `/etc/ssl/private`.
   Kết quả công cụ được che khối khoá riêng và chuỗi giống token.
9. **Tool chỉ sống trong một lượt chat.** Chỉ câu trả lời cuối được lưu vào lịch sử; mọi lần
   gọi có trong audit (`tool.call`), không ghi tham số. Tối đa `EVE_TOOL_MAX_ROUNDS` (8) vòng.

## Hệ quả

- Thêm phụ thuộc `mcp` (MIT; kéo theo `httpx2` BSD-3, `pyjwt` MIT, `opentelemetry-api`
  Apache-2.0, `sse-starlette` BSD-3) và `pyyaml` (MIT).
- Engine Claude Code vẫn chưa dùng công cụ của Hub (để sau, cần cầu nối MCP trong tiến trình).
- Kênh Telegram/Zalo (M7) cần cách hỏi xác nhận riêng; trước đó công cụ `full` chỉ dùng được
  trên web.
- Lệnh stdio của máy chủ MCP và plugin chạy với cùng người dùng hệ thống của Eve (UID 10001),
  nên về kỹ thuật vẫn đọc được tệp Eve đọc được (kể cả `data/` và `keys/`). Biện pháp hiện tại:
  chỉ chủ thêm được, mặc định tắt, cảnh báo, duyệt theo hash, audit. [Khuyến nghị] sau v0.0.0
  chạy chúng bằng UID riêng hoặc container riêng (sandbox mạnh hơn).

## Bổ sung 26/11/2026 (M11, EVE-103/104, vòng câu hỏi 6)

- **Xác nhận TOTP cho thay đổi nới quyền.** Các thay đổi sau cần mã TOTP mới, kiểm tra trên máy
  chủ: để một công cụ ở trạng thái bật với mức `full` khi trước đó chưa phải; bật hoặc duyệt lại
  plugin; thêm hoặc sửa máy chủ MCP stdio; đặt mức mặc định `full` cho máy chủ; bật "tin khai báo"
  (`trust_annotations`). Thiếu mã trả 400 `totp_required` và không tính vào lần khoá; mã sai đi qua
  `AuthService.confirm_totp` (có tính, chống dùng lại).
- **Danh mục máy chủ chính thức** (`eve/mcp/catalog.py`): Microsoft Learn, GitHub, Cloudflare,
  Notion, đều là Streamable HTTP. URL, tên header và mức quyền lấy từ danh mục, không lấy từ yêu
  cầu. Mục stdio (khi có) phải ghim đúng phiên bản gói, không dùng `@latest`; image hiện chưa có
  Node.js/uv nên chưa có mục stdio.
- **Sửa máy chủ không mang bí mật đi chỗ khác.** Giá trị header/env để trống chỉ được giữ khi
  origin URL (http) hoặc lệnh (stdio) không đổi. Máy chủ "chuyển chỗ" phải nhập lại bí mật, và mất
  đăng nhập OAuth cùng các thiết lập công cụ `m__<id>__*`. Xoá máy chủ cũng xoá các thiết lập đó.
