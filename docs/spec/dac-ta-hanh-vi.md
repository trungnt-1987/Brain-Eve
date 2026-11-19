# Đặc tả hành vi Eve v0.0.0

| Thuộc tính | Giá trị |
|---|---|
| Đầu việc | EVE-006 (WP1), kiểm soát ISO 27001 A.8.26 |
| Phiên bản | 0.1, ngày 18/11/2026 |
| Nguồn | Báo cáo phân tích bản mẫu (đọc bản 0.565.0) và kế hoạch dự án v1.0 |
| Bản tham chiếu đã chốt | 0.593.0, commit `fe6c74c5` (chưa đối chiếu, xem mục 12) |

Nhãn độ tin cậy cho từng yêu cầu:

- **[BC]** lấy từ báo cáo phân tích, đã thấy trong mã bản 0.565.0.
- **[KH]** quyết định của dự án Eve trong kế hoạch, không phụ thuộc bản mẫu.
- **[XM]** cần xác minh khi đọc mã bản 0.593.0 (EVE-060 cấp quyền đọc).

Mức ưu tiên: **P** phải có ở v0.0.0, **S** nên có, **L** để sau v0.0.0.

## 1. Luồng một lượt chat

| Mã | Yêu cầu | Mức | Nhãn |
|---|---|---|---|
| CHAT-01 | Trình duyệt mở WebSocket tới máy chủ; mỗi lượt gồm tin người dùng, phiên chat, engine được chọn | P | BC |
| CHAT-02 | Máy chủ dựng system prompt theo thứ tự: hướng dẫn hệ thống → ký ức (memory) → skill liên quan → khối ngữ cảnh kênh → khối ngôn ngữ trả lời | P | BC |
| CHAT-03 | Trả lời truyền theo luồng (stream) từng đoạn; người dùng huỷ được lượt đang chạy | P | BC, KH |
| CHAT-04 | Mỗi lượt lưu vào SQLite, đánh chỉ mục FTS5 để tìm kiếm toàn văn | P | BC |
| CHAT-05 | Sau lượt chat, bộ tự học (Mức 1) có thể rút ký ức (xem mục 7) | P | BC, KH |
| CHAT-06 | Web, Telegram, Zalo và các kênh khác dùng **chung một lõi trả lời**; kênh chỉ khác ở khối ngữ cảnh và định dạng đầu ra | P | BC |
| CHAT-07 | Khi lịch sử gần giới hạn ngữ cảnh của model, nén phần cũ thành tóm tắt (compaction) | S | BC |
| CHAT-08 | Thứ tự, định dạng chính xác của các khối prompt và ngưỡng compaction | - | XM |

## 2. Engines (bộ não)

| Mã | Yêu cầu | Mức | Nhãn |
|---|---|---|---|
| ENG-01 | Một giao diện Engine chung: gửi lượt, nhận stream, gọi tool, huỷ, báo số token | P | KH |
| ENG-02 | Engine Claude Code chạy CLI `claude` thật qua `claude-agent-sdk`; Eve **không đọc hay lưu token đăng nhập** của người dùng | P | BC |
| ENG-03 | Engine Anthropic API, Ollama (offline, gọi qua LAN) | P | KH |
| ENG-04 | Engine OpenRouter, OpenAI, Gemini qua API | S | BC, KH |
| ENG-05 | Engine phụ giá rẻ cho việc nền (tóm tắt, rút ký ức) cấu hình riêng | S | BC |
| ENG-06 | Học giới hạn quota, tự chạy lại khi quota mở | L | BC |
| ENG-07 | Không có ở v0.0.0: Codex/ChatGPT OAuth, Grok, Antigravity, Groq | L | KH |
| ENG-08 | Cách bản mẫu ánh xạ sự kiện stream và tool call của từng nhà cung cấp về một định dạng chung | - | XM |

## 3. MCP Hub và công cụ

| Mã | Yêu cầu | Mức | Nhãn |
|---|---|---|---|
| MCP-01 | Mọi tool đi qua **một cổng duy nhất** (MCP Hub); engine không gọi tool trực tiếp | P | BC |
| MCP-02 | Mỗi tool có mức quyền `readonly`, `safe` hoặc `full`; kiểm tra trong mã của Hub, không dựa vào prompt | P | BC |
| MCP-03 | Mức mặc định của phiên là `safe`; tool `full` phải được người dùng xác nhận từng lần (hoặc theo phạm vi thời gian ngắn) | P | KH |
| MCP-04 | Ghi audit log mọi lần gọi tool: thời điểm, phiên, tool, mức quyền, kết quả (không ghi bí mật) | P | KH |
| MCP-05 | Kết nối MCP ngoài qua stdio và HTTP; cấu hình kết nối lưu mã hoá; hỗ trợ OAuth 2.1 cho MCP HTTP | P | BC |
| MCP-06 | Kết quả tool lớn được thu gọn trước khi đưa vào ngữ cảnh; bản đầy đủ lưu mã hoá 24 giờ và truy vấn lại được bằng một tool riêng | S | BC |
| MCP-07 | Công cụ web: tìm kiếm, đọc trang; chặn địa chỉ nội bộ và metadata đám mây (SSRF) | P | BC, KH |
| MCP-08 | Secret guard: engine không đọc được tệp bí mật (`.env`, khoá, kho bí mật của Eve) dù có tool đọc tệp | P | BC |
| MCP-09 | Danh sách đầy đủ mẫu tệp bí mật của secret guard; cách Hub phân loại tool không khai báo quyền | - | XM |

## 4. Plugin

| Mã | Yêu cầu | Mức | Nhãn |
|---|---|---|---|
| PLG-01 | Plugin là thư mục có `plugin.yaml` (khai báo) và `plugin.py` (mã), đăng ký tool vào MCP Hub | P | BC |
| PLG-02 | Bật/tắt plugin không cần khởi động lại; plugin lỗi không làm sập máy chủ | P | KH |
| PLG-03 | Plugin mới cài ở trạng thái tắt; plugin có mã Python hiện cảnh báo trước khi bật | P | BC |
| PLG-04 | Không có Store/packs tải từ mạng ở v0.0.0 | L | KH |
| PLG-05 | Lược đồ đầy đủ của `plugin.yaml` trong bản mẫu | - | XM |

## 5. Second Brain

| Mã | Yêu cầu | Mức | Nhãn |
|---|---|---|---|
| BRN-01 | Vault là thư mục Markdown tương thích Obsidian (wikilink `[[...]]`, frontmatter YAML) | P | BC |
| BRN-02 | Vault là repo git; mọi ghi tự động của Eve là một commit (rollback được) | P | BC, KH |
| BRN-03 | Memory, skill, agent, workflow là tệp trong vault; skill liên quan được chọn và nạp vào prompt | P | BC |
| BRN-04 | Đồ thị wikilink và trang xem đồ thị | S | BC |
| BRN-05 | Truy vấn kiểu Dataview | L | BC |
| BRN-06 | Cấu trúc thư mục vault và cách chọn skill (từ khoá hay nhúng) của bản mẫu | - | XM. Eve v0.0.0 chọn: thư mục `memory/ skills/ agents/ workflows/ notes/`, chọn skill theo từ khoá (ADR 0006) |

## 6. Việc nền

| Mã | Yêu cầu | Mức | Nhãn |
|---|---|---|---|
| JOB-01 | Nhắc hẹn theo biểu thức cron, múi giờ mặc định Asia/Ho_Chi_Minh | P | BC, KH |
| JOB-02 | Kanban công việc (cột, thẻ, kéo thả) | P | BC |
| JOB-03 | Inbox kết quả của việc nền + thông báo đẩy trình duyệt | P | BC |
| JOB-04 | Webhook vào, xác thực chữ ký HMAC | S | BC, KH |
| JOB-05 | Không có ở v0.0.0: incident desk, sentinel, vòng lặp tự chạy | L | KH |

## 7. Tự học và improvement

| Mã | Yêu cầu | Mức | Nhãn |
|---|---|---|---|
| LRN-01 | Mức 1: sau hội thoại, rút ký ức đáng nhớ, ghi vào vault **chỉ khi vault là git** | P | BC |
| LRN-02 | Người dùng xem, sửa, xoá, hoàn tác ký ức đã rút | P | KH |
| LRN-03 | Evidence store + context runtime lõi, viết lại phòng sạch | P | KH |
| LRN-04 | Cải tiến chạy trong sandbox; chỉ áp dụng khi người dùng duyệt | P | KH |
| LRN-05 | harness2 dùng nguyên văn từ `third_party/harness2/` | P | KH |
| LRN-06 | Phạm vi theo N2 (đã chốt): v0.0.0 Mức 1 + nền improvement; Mức 2 ở v0.1, Mức 3 ở v0.2 (ADR 0008) | P | KH |

## 8. Kênh nhắn tin

| Mã | Yêu cầu | Mức | Nhãn |
|---|---|---|---|
| CHN-01 | Lớp kênh chung: chỉ nhận lệnh từ chủ (xác thực ID người gửi), giới hạn tần suất | P | KH |
| CHN-02 | Telegram Bot, Zalo Bot, Zalo OA, Messenger qua API chính thức, kiểm chữ ký webhook | P | BC, KH |
| CHN-03 | Zalo cá nhân qua sidecar Node.js (MCP stdio), mặc định tắt, đăng nhập lưu mã hoá | P | KH |
| CHN-04 | Sidecar báo tin mới về Eve qua một endpoint nội bộ có xác thực | P | BC, KH |
| CHN-05 | Webhook ra internet qua Cloudflare Tunnel, không mở port firewall | P | KH |
| CHN-06 | Bản mẫu đưa webhook ra internet bằng cách nào (EVE-007) | - | XM |

## 9. Bảo mật

| Mã | Yêu cầu | Mức | Nhãn |
|---|---|---|---|
| SEC-01 | Đăng nhập local, mật khẩu băm argon2, khoá tạm khi sai nhiều lần | P | KH |
| SEC-02 | TOTP 2FA (RFC 6238) | P | BC |
| SEC-03 | Kho bí mật mã hoá Fernet, khoá chủ tách khỏi dữ liệu | P | BC |
| SEC-04 | Chống CSRF, chống DNS-rebinding (kiểm Host/Origin), header bảo mật | P | BC |
| SEC-05 | Chặn crawler/bot không mong muốn ở giao diện công khai | S | BC |
| SEC-06 | Log JSON, không chứa bí mật | P | KH |

## 10. Giao diện và ngôn ngữ

| Mã | Yêu cầu | Mức | Nhãn |
|---|---|---|---|
| UI-01 | Giao diện React song ngữ Việt/Anh; ngôn ngữ trả lời của AI theo cài đặt người dùng | P | BC, KH |
| UI-02 | Trang: chat, lịch sử + tìm kiếm, cài đặt engine, MCP/plugin, vault, nhắc việc/Kanban/Inbox, ký ức/cải tiến, kênh | P | KH |
| UI-03 | Chỉ hiện thương hiệu "Eve" | P | KH |

## 11. Hành vi bản mẫu Eve **không** làm

| Hành vi bản mẫu | Lý do loại |
|---|---|
| Nhắc gắn sao repo của tác giả | Gọi về bên thứ ba |
| Tự cập nhật, đọc phiên bản/thông báo/changelog từ repo của tác giả | Gọi về bên thứ ba; Eve cập nhật qua tag và image của Eve |
| Store gói mặc định đọc qua mạng từ kho của tác giả | Kho không có giấy phép gốc; chuỗi giấy phép không sạch |
| Tự tải gói Zalo từ GitHub của tác giả lúc chạy | Chuỗi cung ứng không kiểm soát; Eve tự mang sidecar trong repo |
| Giọng nói (kèm từ điển CMU), terminal PTY, tạo ảnh, chatbot khách hàng, kênh khác | Ngoài phạm vi v0.0.0 |

## 12. Việc còn lại để hoàn tất đặc tả

1. Chủ dự án cấp quyền đọc thư mục bản mẫu 0.593.0 (EVE-060).
2. Đối chiếu từng dòng **[BC]** với mã 0.593.0, chuyển các dòng **[XM]** thành yêu cầu cụ thể.
3. Hoàn thành EVE-007 (dòng CHN-06).
4. Chốt danh sách module chép ở `REUSED-CODE.md` mục 3 (câu N11).
5. Nâng phiên bản đặc tả lên 1.0 và ghi vào bảng tiến độ.
