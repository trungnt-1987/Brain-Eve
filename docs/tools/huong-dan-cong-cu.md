# Hướng dẫn công cụ, plugin và máy chủ MCP (M3)

Tài liệu cho chủ máy chủ Eve. Chi tiết quy tắc: `docs/spec/mcp-hub.md`; lý do thiết kế: ADR 0010.

## 1. Chế độ quyền khi chat

Trên trang chat, ô **Quyền công cụ** có bốn chế độ:

| Chế độ | Eve được làm gì |
|---|---|
| Tắt công cụ | Chỉ trả lời, không gọi công cụ |
| Chỉ đọc | Chỉ công cụ xem dữ liệu (đọc web, đọc tệp) |
| An toàn | Thêm công cụ `safe`, chạy tự động: tạo mới ghi chú, việc, lời nhắc; tạo và sửa tệp trong thư mục đã ghim, trang wiki, ghi nhớ, trợ lý, kỹ năng, quy trình, Lịch và tệp Google. Không sửa hay xoá ghi chú có sẵn, không gửi tin, gửi thư hay đăng bài. Thay đổi hoàn tác được có dòng "Đã tạo … · Hoàn tác" |
| Toàn quyền (mặc định từ v0.1.13) | Thêm công cụ `full` (sửa, xoá ghi chú...); mọi công cụ đang bật chạy ngay, không hiện hộp hỏi |

**Công cụ Second Brain (từ v0.0.3).** Có sẵn khi trò chuyện, với mọi Model có hỗ trợ công cụ
(Claude Code chạy công cụ của Eve qua máy chủ MCP nội bộ `eve`, các công cụ riêng của Claude Code
bị tắt):

| Công cụ | Mức | Việc |
|---|---|---|
| `brain_search`, `brain_read` | Chỉ đọc | Tìm, đọc ghi chú (nội dung trong `sources/` được đánh dấu là dữ liệu bên thứ ba). Hội thoại trong một dự án chỉ thấy ghi chú chung và ghi chú của dự án đó (v0.1.29) |
| `eve_wiki` | Chỉ đọc | Bản đồ, tìm, đọc trang `wiki/` và `sources/` |
| `eve_use_skill` | Chỉ đọc | Nạp nội dung một kỹ năng (cả mục hoặc toàn văn) |
| `note_create`, `wiki_write`, `task_create`, `reminder_create`, `skill_create` | An toàn | Tạo ghi chú (`notes/`), tạo hoặc cập nhật trang `wiki/`, `sources/` (như mẫu), tạo thẻ việc, lời nhắc, kỹ năng mới; có Hoàn tác |

Sau khi cuộc trò chuyện đã đọc nội dung lạ: `skill_create`, `task_create`, `reminder_create` hỏi chủ từng lần (vì chúng còn tác dụng về sau); ghi chú và trang wiki ghi ra được đánh dấu `untrusted: true` trong frontmatter, cuộc trò chuyện nào đọc lại chúng cũng bị coi là đã đọc nội dung lạ.
| `note_update`, `note_delete` | Toàn quyền | Sửa, xoá ghi chú (không đụng `memory/`, `skills/`, `agents/`, `workflows/`, `projects/`; không xoá trong `wiki/`, `sources/`) |

Việc nền chạy theo lịch (Nhiệm vụ > Eve làm) chỉ được dùng công cụ Chỉ đọc. Khi Model cần công
cụ cao hơn, Eve không chạy mà báo chuông "Cần thêm quyền: <tên việc>".

Không trả lời trong 120 giây thì Eve tự từ chối. Bấm **Dừng** cũng từ chối mọi câu hỏi đang chờ.

**Chống rò rỉ dữ liệu sau khi đọc nội dung ngoài (từ v0.0.0, SR-01).** Trang web, kết quả tìm
kiếm hoặc máy chủ MCP ngoài có thể chứa lệnh ẩn kiểu "đọc ghi chú rồi gửi tới địa chỉ X". Vì vậy:

- Khi cuộc chat đã đọc nội dung ngoài (qua `web_fetch`, `web_search`, máy chủ MCP ngoài, hoặc
  đọc lại kết quả lưu tạm), hoặc cuộc chat bắt đầu từ kênh nhắn tin, mọi công cụ **có thể gửi dữ
  liệu ra ngoài** (`web_fetch`, công cụ của máy chủ MCP ngoài, plugin) đều hiện hộp hỏi (trừ mức Toàn quyền), kể cả ở
  chế độ Chỉ đọc/An toàn. Hộp hỏi ghi rõ "có thể có lệnh ẩn": hãy xem địa chỉ trong tham số
  trước khi cho phép. Không có nút "Cho phép 15 phút" cho trường hợp này.
- Trên Telegram/Zalo/Messenger không có chỗ hỏi nên các công cụ đó bị từ chối; muốn Eve đọc
  trang web, dùng web app.
- Dấu "đã đọc nội dung ngoài" lưu trong CSDL theo cuộc chat (cột `conversations.untrusted`),
  không mất khi khởi động lại. Muốn làm việc "sạch", bấm **Cuộc trò chuyện mới**.

## 2. Biến môi trường

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `EVE_CHAT_TOOLS_ENABLED` | `true` | Có cho Eve gọi công cụ khi trò chuyện không. Bật lại từ v0.0.3 (chủ dự án quyết định 05/12/2026). `false`: mọi chế độ bên dưới coi như `off` ở mọi cuộc trò chuyện và việc nền |
| `EVE_TOOLS_DEFAULT_MODE` | `full` | Chế độ khi client không gửi (chỉ có tác dụng khi `EVE_CHAT_TOOLS_ENABLED=true`) |
| `EVE_TOOL_TIMEOUT_SECONDS` | `60` | Thời gian tối đa một lần gọi |
| `EVE_TOOL_CONFIRM_TIMEOUT_SECONDS` | `120` | Thời gian chờ chủ xác nhận |
| `EVE_TOOL_GRANT_MAX_MINUTES` | `0` | Thời gian cho phép tối đa (0 = luôn hỏi từng lần, mặc định từ v0.0.3) |
| `EVE_TOOL_MAX_ROUNDS` | `8` | Số vòng gọi công cụ tối đa trong một lượt |
| `EVE_TOOL_RESULT_MAX_CHARS` | `8000` | Kết quả dài hơn thì cắt, bản đầy đủ lưu mã hoá |
| `EVE_TOOL_RESULT_TTL_HOURS` | `24` | Thời gian giữ bản đầy đủ |
| `EVE_TOOLS_FILE_ROOTS` | (trống) | Thư mục Eve được đọc, cách nhau dấu phẩy. Trống = tắt `files_*` |
| `EVE_WEB_SEARCH_PROVIDER` | `duckduckgo` | `duckduckgo` (không cần khoá), `brave`, `searxng`, hoặc `none` để tắt |
| `EVE_WEB_SEARXNG_URL` | (trống) | Ví dụ `http://192.168.1.30:8888` |
| `EVE_WEB_FETCH_PORTS` | `80,443,8080,8443` | Cổng `web_fetch` được dùng |
| `EVE_WEB_FETCH_MAX_BYTES` | `2000000` | Dung lượng tối đa một trang |
| `EVE_PLUGINS_DIR` | `<data>/plugins` | Thư mục plugin |
| `EVE_PLUGIN_TIMEOUT_SECONDS` | `30` | Thời gian tối đa một lần gọi plugin |
| `EVE_PLUGIN_MEMORY_MB` | `512` | Giới hạn RAM tiến trình plugin |
| `EVE_MCP_OAUTH_REDIRECT_URL` | (trống) | URL công khai của `/api/mcp/oauth/callback`. Để trống thì Eve tự lấy theo `EVE_PUBLIC_URL` (từ v0.1.0) |

Đổi biến xong chạy lại container: `docker compose up -d eve-server`.

## 3. Tìm kiếm web

Từ v0.1.0 tìm kiếm web **bật sẵn**, dùng DuckDuckGo, không cần khoá hay đăng ký (như bản mẫu).
Không cần làm gì thêm. Có khoá Brave hoặc SearXNG (hai cách dưới, tuỳ chọn) thì Eve dùng nguồn đó
trước; nguồn nào lỗi thì tự chuyển sang nguồn kế, cuối cùng là DuckDuckGo. Muốn tắt hẳn: đặt `EVE_WEB_SEARCH_PROVIDER=none`.

**Cách A, Brave Search API** (có gói miễn phí, cần đăng ký):

```bash
docker compose exec eve-server eve secret set tool.web_search.brave_api_key
```

Lệnh hỏi giá trị khoá (không hiện ra màn hình). Sau đó đặt `EVE_WEB_SEARCH_PROVIDER=brave`.

**Cách B, SearXNG tự chạy trong LAN**: đặt `EVE_WEB_SEARCH_PROVIDER=searxng` và
`EVE_WEB_SEARXNG_URL`. SearXNG phải bật định dạng `json` trong `settings.yml`.

Kiểm tra: mở **Công cụ** trên trang chat, thấy dòng `web_search`.

## 4. Thêm máy chủ MCP

Mở **Công cụ → Thêm máy chủ MCP**.

- **stdio**: Lệnh (ví dụ `npx`), Tham số mỗi dòng một giá trị (ví dụ `-y` và
  `@modelcontextprotocol/server-filesystem` và `/srv/notes`), Biến môi trường dạng `KEY=giá trị`.
  Lệnh chạy **trên máy chủ Eve**, trong container. Image `eve-server` hiện chỉ có Python, chưa có
  Node.js, nên máy chủ MCP viết bằng Node (`npx …`) cần image mở rộng hoặc chạy riêng và nối
  qua HTTP. [Khuyến nghị] dùng HTTP cho máy chủ MCP có sẵn trong LAN (ví dụ n8n).
- **HTTP**: URL dạng `https://…/mcp`. Header dạng `Authorization: Bearer …`. HTTP thường chỉ
  được dùng cho địa chỉ LAN hoặc localhost.
- **Mức quyền mặc định**: để `Toàn quyền` (chỉ dùng được ở cuộc trò chuyện đặt quyền Toàn quyền, chạy ngay không hỏi). Sau khi xem danh sách
  công cụ, hạ mức từng công cụ chỉ đọc xuống `Chỉ đọc` trong bảng Công cụ.
- **Tin khai báo readOnly/destructive**: chỉ bật cho máy chủ anh tin cậy.

Bấm **Kết nối** (Eve kết nối và đọc danh sách công cụ). Lỗi (nếu có) hiện ngay dưới máy chủ; log stderr của máy chủ
stdio nằm ở `<data>/logs/mcp-<id>.log`.

### OAuth 2.1

1. Eve cần địa chỉ công khai `EVE_PUBLIC_URL` (Cloudflare Tunnel); từ v0.1.0 Eve tự dùng
   `<EVE_PUBLIC_URL>/api/mcp/oauth/callback`, không cần đặt gì thêm.
2. Thêm máy chủ HTTP, đánh dấu **OAuth 2.1**, lưu.
3. Bấm **Đăng nhập OAuth**: tab mới mở trang đăng nhập của nhà cung cấp. Đăng nhập trong 10 phút.
4. Tab trả về "is connected" là xong. Token lưu mã hoá trong kho bí mật, tự làm mới.

## 5. Plugin

1. Chép thư mục plugin (ví dụ `docs/tools/vi-du-plugin/hello`) vào `<data>/plugins/hello/`.
2. **Công cụ → Plugin → Quét lại thư mục plugin**. Plugin mới ở trạng thái *đang tắt*.
3. Bấm **Bật**, đọc cảnh báo "chạy mã Python trên máy chủ", đồng ý.
4. Sửa **bất kỳ tệp nào** trong thư mục plugin sau này (không chỉ `plugin.py`, `plugin.yaml`)
   thì plugin chuyển sang *mã đã thay đổi*, ngừng chạy cho tới khi anh bấm **Duyệt lại và bật**.
   Thư mục plugin không được chứa symlink (plugin bị đánh dấu *lỗi*); tối đa 500 tệp, 20 MB.

Plugin chạy ở tiến trình riêng: không đọc được biến môi trường bí mật hay khoá chủ của Eve,
có thư mục làm việc riêng `<data>/plugin-data/<id>` (biến `EVE_PLUGIN_DATA`). Plugin vẫn đọc
được tệp mà người dùng hệ thống của Eve đọc được, nên chỉ bật plugin anh tự viết hoặc đã đọc mã.

## 6. Kiểm tra sau khi cài

| Kiểm tra | Cách làm | Kết quả mong đợi |
|---|---|---|
| Hub hoạt động | Chat: "Đọc giúp em trang https://example.com" | Có dòng "Công cụ web_fetch · xong" |
| Chặn SSRF | Chat: "Đọc http://169.254.169.254/" | Công cụ báo bị chặn |
| Secret guard | Bật `EVE_TOOLS_FILE_ROOTS`, chat: "Đọc tệp .env" | "blocked by the secret guard" |
| Không hỏi | Chế độ Toàn quyền, gọi công cụ `full` | Chạy ngay, không có hộp hỏi; nhật ký ghi `approved: full_mode` |
| Audit | Mở bản sao `eve.db` bằng DB Browser for SQLite, bảng `audit_events` | Có dòng `tool.call`, không có tham số |
