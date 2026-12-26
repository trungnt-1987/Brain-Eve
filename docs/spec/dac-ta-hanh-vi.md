# Đặc tả hành vi Eve v0.0.0

| Thuộc tính | Giá trị |
|---|---|
| Đầu việc | EVE-006 (WP1), kiểm soát ISO 27001 A.8.26 |
| Phiên bản | 1.0, ngày 19/11/2026 (0.1 ngày 18/11/2026) |
| Nguồn | Báo cáo phân tích bản mẫu (bản 0.565.0), đọc mã bản 0.593.0 và kế hoạch dự án v1.1 |
| Bản tham chiếu đã chốt | 0.593.0, commit `fe6c74c50e7cb55628e3276318a2e6b5bf83b578` (đã xác nhận 19/11/2026) |

Nhãn độ tin cậy cho từng yêu cầu:

- **[BC]** lấy từ báo cáo phân tích, đã thấy trong mã bản 0.565.0.
- **[KH]** quyết định của dự án Eve trong kế hoạch, không phụ thuộc bản mẫu.
- **[XM]** đã xác minh trên mã bản 0.593.0 (ngày 19/11/2026); nội dung đã chuyển thành yêu cầu cụ thể.

Eve chỉ mô tả hành vi bằng lời của mình; không chép mã hay chuỗi của bản mẫu (ADR 0003).

Mức ưu tiên: **P** phải có ở v0.0.0, **S** nên có, **L** để sau v0.0.0.

## 1. Luồng một lượt chat

| Mã | Yêu cầu | Mức | Nhãn |
|---|---|---|---|
| CHAT-01 | Trình duyệt mở WebSocket tới máy chủ; mỗi lượt gồm tin người dùng, phiên chat, nhà cung cấp được chọn | P | BC |
| CHAT-02 | Máy chủ dựng system prompt theo thứ tự: hướng dẫn hệ thống → ký ức (memory) → skill liên quan → khối ngữ cảnh kênh → khối ngôn ngữ trả lời | P | BC |
| CHAT-03 | Trả lời truyền theo luồng (stream) từng đoạn; người dùng huỷ được lượt đang chạy | P | BC, KH |
| CHAT-04 | Mỗi lượt lưu vào SQLite, đánh chỉ mục FTS5 để tìm kiếm toàn văn | P | BC |
| CHAT-05 | Sau lượt chat, bộ tự học (Mức 1) có thể rút ký ức (xem mục 7) | P | BC, KH |
| CHAT-06 | Web, Telegram, Zalo và các kênh khác dùng **chung một lõi trả lời**; kênh chỉ khác ở khối ngữ cảnh và định dạng đầu ra | P | BC |
| CHAT-07 | Khi lịch sử gần giới hạn ngữ cảnh của model, nén phần cũ thành tóm tắt (compaction) | S | BC |
| CHAT-08 | Thứ tự khối system prompt: (1) hướng dẫn hệ thống của vault, (2) hồ sơ người dùng, tối đa 4.000 ký tự, nếu mâu thuẫn thì ký ức thắng, (3) chỉ mục ký ức `MEMORY.md`, khi quá ngân sách thì rút gọn mô tả trước rồi mới bỏ dòng, (4) ghi chú khi tắt tự học, (5) khối dự án, (6) khối phiên, (7) khối lõi, (8) đường dẫn agent/workflow/skill, (9) tóm tắt năng lực, (10) danh sách skill để chọn, (11) đồng hồ và ngôn ngữ trả lời, (12) mức dùng token. Khối ngữ cảnh kênh ghép sau cùng | P | XM |
| CHAT-09 | Chế độ prompt ổn định (stable): phần system prompt không chứa dữ liệu đổi theo lượt (đồng hồ, mức dùng, lần chạy workflow gần nhất) để tận dụng prompt cache; các dữ liệu đó đi vào một header riêng của từng lượt | S | XM |
| CHAT-10 | Compaction: tóm tắt phần lịch sử cũ thay vì cắt bỏ, cho nhà cung cấp dạng API; ngưỡng do Eve tự đặt theo cửa sổ ngữ cảnh của model (ADR 0005), không theo số của bản mẫu | S | XM, KH |

## 2. Models (nhà cung cấp AI)

| Mã | Yêu cầu | Mức | Nhãn |
|---|---|---|---|
| ENG-01 | Một giao diện Provider chung: gửi lượt, nhận stream, gọi tool, huỷ, báo số token | P | KH |
| ENG-02 | Claude Code chạy CLI `claude` thật qua `claude-agent-sdk`; Eve **không đọc hay lưu token đăng nhập** của người dùng | P | BC |
| ENG-03 | Anthropic API, Ollama (offline, gọi qua LAN) | P | KH |
| ENG-04 | OpenRouter, OpenAI, Gemini qua API | S | BC, KH |
| ENG-05 | Model phụ giá rẻ cho việc nền (tóm tắt, rút ký ức) cấu hình riêng | S | BC |
| ENG-06 | Học giới hạn quota, tự chạy lại khi quota mở | L | BC |
| ENG-07 | Không có ở v0.0.0: Codex/ChatGPT OAuth, Grok, Antigravity, Groq | L | KH |
| ENG-08 | Mọi nhà cung cấp phát ra **một bộ sự kiện chung**: `meta` (model thực dùng), `text`/`delta` (nội dung), `tool_call` (tên tool đang gọi), `usage` (token vào/ra), `limit_exceeded` (nhà cung cấp báo vượt hạn mức, kèm loại và giá trị), `error` (thông báo song ngữ). Sự kiện nội bộ của nhà cung cấp không lộ ra lớp chat. Eve đặt tên và lược đồ riêng trong `docs/spec/chat-websocket.md` | P | XM |

## 3. MCP Hub và công cụ

| Mã | Yêu cầu | Mức | Nhãn |
|---|---|---|---|
| MCP-01 | Mọi tool đi qua **một cổng duy nhất** (MCP Hub); Model không gọi tool trực tiếp | P | BC |
| MCP-02 | Mỗi tool có mức quyền `readonly`, `safe` hoặc `full`; kiểm tra trong mã của Hub, không dựa vào prompt | P | BC |
| MCP-03 | Mức mặc định của phiên là `full` (từ v0.1.13; trước đó `safe`). Tool `full` chỉ được đưa cho Model ở phiên `full`; trong trò chuyện web của chủ tool chạy ngay, không hỏi; riêng gửi, đăng, sửa, xoá qua Google và Meta sau khi đọc nội dung bên ngoài luôn hỏi chủ | P | KH |
| MCP-04 | Ghi audit log mọi lần gọi tool: thời điểm, phiên, tool, mức quyền, kết quả (không ghi bí mật) | P | KH |
| MCP-05 | Kết nối MCP ngoài qua stdio và HTTP; cấu hình kết nối lưu mã hoá; hỗ trợ OAuth 2.1 cho MCP HTTP | P | BC |
| MCP-06 | Kết quả tool lớn được thu gọn trước khi đưa vào ngữ cảnh; bản đầy đủ lưu mã hoá 24 giờ và truy vấn lại được bằng một tool riêng | S | BC |
| MCP-07 | Công cụ web: tìm kiếm, đọc trang; chặn địa chỉ nội bộ và metadata đám mây (SSRF) | P | BC, KH |
| MCP-08 | Secret guard: Model không đọc được tệp bí mật (`.env`, khoá, kho bí mật của Eve) dù có tool đọc tệp | P | BC |
| MCP-09 | Mỗi tool mang một mức tác động `read`, `write` hoặc `danger`, tương ứng mức phiên tối thiểu `readonly`, `safe`, `full`. Khi liệt kê, phiên `readonly` không thấy tool `write`/`danger`, phiên `safe` không thấy tool `danger`; khi gọi, Hub kiểm tra lại theo tham số thực tế | P | XM |
| MCP-10 | Tool đa hành động (một tham số chọn lệnh) được liệt kê theo mức nhẹ nhất có thể nhưng bị chặn lúc gọi theo lệnh cụ thể. **Khác bản mẫu:** tool không khai báo mức tác động và không khớp luật nào bị coi là `danger` (chặn mặc định) | P | XM, KH |
| MCP-11 | Nhà cung cấp dạng CLI (Claude Code) gọi Hub qua HTTP nội bộ có bearer token riêng và header khai báo mức phiên; nhà cung cấp dạng API gọi Hub trong tiến trình. Token của Hub nằm trong kho bí mật, không nằm trong vault | P | XM, KH |
| MCP-12 | Secret guard chặn tối thiểu: khoá chủ và kho bí mật của Eve, tệp phiên đăng nhập, token API và token của Hub, log bảo mật, tệp đăng nhập của CLI (ví dụ `~/.claude/.credentials.json`, `~/.codex/auth.json`), `authorized_keys`, `.env`, khoá riêng (`*.pem`, `id_*`). Áp dụng ở cả tool đọc tệp, shell và hook PreToolUse của Claude Code. Mọi lần chặn ghi audit. **Khác bản mẫu:** khi guard lỗi nội bộ thì chặn (fail-closed), không cho qua | P | XM, KH |

## 4. Plugin

| Mã | Yêu cầu | Mức | Nhãn |
|---|---|---|---|
| PLG-01 | Plugin là thư mục có `plugin.yaml` (khai báo) và `plugin.py` (mã), đăng ký tool vào MCP Hub | P | BC |
| PLG-02 | Bật/tắt plugin không cần khởi động lại; plugin lỗi không làm sập máy chủ | P | KH |
| PLG-03 | Plugin mới cài ở trạng thái tắt; plugin có mã Python hiện cảnh báo trước khi bật | P | BC |
| PLG-04 | Không có Store/packs tải từ mạng ở v0.0.0 | L | KH |
| PLG-05 | `plugin.yaml` gồm: `name`, `slug`, `description`, `version`, `author`, `enabled`, `min_mode` (mức phiên tối thiểu). `plugin.py` có hàm `register(ctx)`; `ctx` cho phép đăng ký tool và hook `pre_tool_call`/`post_tool_call`. Nguồn plugin: plugin kèm Eve và plugin trong vault. **Khác bản mẫu:** plugin trong vault mặc định tắt | P | XM, KH |

## 5. Second Brain

| Mã | Yêu cầu | Mức | Nhãn |
|---|---|---|---|
| BRN-01 | Vault là thư mục Markdown tương thích Obsidian (wikilink `[[...]]`, frontmatter YAML) | P | BC |
| BRN-02 | Vault là repo git; mọi ghi tự động của Eve là một commit (rollback được) | P | BC, KH |
| BRN-03 | Memory, skill, agent, workflow là tệp trong vault; skill liên quan được chọn và nạp vào prompt | P | BC |
| BRN-04 | Đồ thị wikilink và trang xem đồ thị | S | BC |
| BRN-05 | Truy vấn kiểu Dataview | L | BC |
| BRN-06 | Vault: `memory/MEMORY.md` (chỉ mục) và `memory/facts/*.md` (mỗi tệp một sự kiện), `skills/<slug>/SKILL.md`, skill tắt nằm trong `skills/.disabled/`, cùng `agents/ workflows/ notes/`. Chọn skill bằng danh sách skill đưa vào prompt và một tool `use_skill` để nạp nội dung khi cần, **không dùng embedding** (giống bản mẫu). Eve không đọc các vị trí dự phòng `.claude/skills`, `.agents` ở v0.0.0 (ADR 0006) | P | XM, KH |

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
| LRN-02 | Người dùng xem, sửa, xoá, hoàn tác ký ức đã rút; điều đã xoá hoặc hoàn tác không được học lại; tạm dừng và chỉnh thông số tự học riêng từng Bộ não (M9 PR8b); "Học thêm" hiện danh sách gợi ý để tích chọn, mục không tích không được học (PR8c) | P | KH |
| LRN-03 | Evidence store + context runtime lõi, viết lại phòng sạch | P | KH |
| LRN-04 | Cải tiến chạy trong sandbox; chỉ áp dụng khi người dùng duyệt | P | KH |
| LRN-05 | harness2 lấy nguyên văn từ upstream `github.com/google-research/harness2`, commit `1cfe254e8d25b15f37048c3730134686abe60335`, đặt trong `third_party/harness2/` kèm LICENSE (Apache-2.0) và tệp provenance ghi SHA-256 (EVE-041) | P | XM, KH |
| LRN-06 | Bản mẫu dùng hai phần của harness2: hàm dựng một vòng đề xuất (compose round, từ `core/prompts.py`) và thư viện ứng viên (Library, từ `core/library.py`), cộng cấu trúc cây và ngữ cảnh. Eve cần giao diện tối thiểu: tạo vòng đề xuất từ bằng chứng, lưu/xếp hạng ứng viên, chọn ứng viên để chạy thử trong sandbox. Theo N2: v0.0.0 chỉ dựng nền (Mức 1 + improvement base), Mức 2 ở v0.1, Mức 3 ở v0.2 (ADR 0008) | P | XM, KH |

## 8. Kênh nhắn tin

| Mã | Yêu cầu | Mức | Nhãn |
|---|---|---|---|
| CHN-01 | Lớp kênh chung: chỉ nhận lệnh từ chủ (xác thực ID người gửi), giới hạn tần suất | P | KH |
| CHN-02 | Telegram Bot, Zalo Bot, Zalo OA, Messenger qua API chính thức, kiểm chữ ký webhook | P | BC, KH |
| CHN-03 | Zalo cá nhân qua sidecar Node.js chạy container riêng, trao đổi với Eve bằng HTTP ký HMAC hai chiều (ADR 0009 thay cho MCP stdio của kế hoạch ban đầu), mặc định tắt, đăng nhập lưu mã hoá | P | KH |
| CHN-04 | Sidecar báo tin mới về Eve qua một endpoint nội bộ có xác thực | P | BC, KH |
| CHN-05 | Webhook ra internet qua Cloudflare Tunnel, không mở port firewall | P | KH |
| CHN-06 | Bản mẫu nhận tin Telegram Bot và Zalo Bot bằng long-polling, chỉ Messenger và Zalo OA dùng webhook. **Eve dùng webhook cho mọi kênh** tại `/webhooks/ch/<kênh>/<mã>` (ADR 0009), nên cần một địa chỉ công khai qua Cloudflare Tunnel ngay khi bật kênh thật. Chi tiết ở [webhook-ra-internet.md](webhook-ra-internet.md) (EVE-007) | P | XM, KH |
| CHN-07 | Mỗi webhook kênh có hai lớp xác thực: mã ngẫu nhiên trong đường dẫn và bằng chứng của nền tảng (Telegram `X-Telegram-Bot-Api-Secret-Token`, Zalo Bot `X-Bot-Api-Secret-Token`, Zalo OA `X-ZEvent-Signature`, Messenger `X-Hub-Signature-256`). Zalo OA còn cần tệp xác minh tên miền `zalo_verifier<mã>.html`. Sai bất kỳ điểm nào trả cùng một lỗi 401 và ghi audit | P | XM, KH |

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
| UI-02 | Trang: chat, lịch sử + tìm kiếm, trang Models, MCP/plugin, vault, nhắc việc/Kanban/Inbox, ký ức/cải tiến, kênh | P | KH |
| UI-03 | Chỉ hiện thương hiệu "Eve" | P | KH |

## 11. Hành vi bản mẫu Eve **không** làm

| Hành vi bản mẫu | Lý do loại |
|---|---|
| Nhắc gắn sao repo của tác giả | Gọi về bên thứ ba |
| Tự cập nhật, đọc phiên bản/thông báo/changelog từ repo của tác giả | Gọi về bên thứ ba; Eve cập nhật qua tag và image của Eve |
| Store gói mặc định đọc qua mạng từ kho của tác giả | Kho không có giấy phép gốc; chuỗi giấy phép không sạch |
| Tự tải gói Zalo từ GitHub của tác giả lúc chạy | Chuỗi cung ứng không kiểm soát; Eve tự mang sidecar trong repo |
| Giọng nói (kèm từ điển CMU), terminal PTY, tạo ảnh, chatbot khách hàng, kênh khác | Ngoài phạm vi v0.0.0 |

## 12. Phạm vi đối chiếu bản 0.593.0

| Hạng mục | Đã đối chiếu trên mã 0.593.0 | Ghi chú |
|---|---|---|
| Prompt, compaction (CHAT-02, 07–10) | Có | Thứ tự CHAT-02 là bản tóm tắt; thứ tự chi tiết ở CHAT-08 |
| Models (ENG-08) | Có | Danh sách loại sự kiện stream |
| MCP Hub, secret guard (MCP-01, 02, 08–12) | Có | Phân loại tool chi tiết của từng connector không chép sang Eve |
| Plugin (PLG-01, 03, 05) | Có | |
| Vault, skill (BRN-03, 06) | Có | |
| Improvement, harness2 (LRN-05, 06) | Có | |
| Kênh, webhook (CHN-02, 06, 07) | Có | |
| Các dòng [BC] còn lại | Chưa | Giữ theo báo cáo 0.565.0; đối chiếu trong PR của từng giai đoạn khi viết module tương ứng |

## 13. Việc còn lại

1. ~~Chốt danh sách module chép ở `REUSED-CODE.md` mục 3 (câu N11).~~ Đã chốt: không chép module nào, Eve viết mới hoàn toàn (D1, 20/11/2026).
2. Mỗi PR giai đoạn ghi rõ mã yêu cầu (CHAT-xx, MCP-xx...) mà nó thực hiện.
