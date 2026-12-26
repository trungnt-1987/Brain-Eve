# Đặc tả giao thức `/ws/chat` (EVE-022)

Khung JSON dạng văn bản. Bắt tay cần cookie phiên hợp lệ, `Host` và `Origin` được phép.

| Hướng | Khung | Ghi chú |
|---|---|---|
| client → | `{"type":"hello","csrf":"<token>"}` | Bắt buộc là khung đầu, trong 10 giây; sai thì đóng mã 1008 |
| ← server | `{"type":"ready","default_provider":"anthropic"}` | Sẵn sàng |
| client → | `{"type":"send","text":"…","conversation_id"?,"provider"?,"model"?,"tool_mode"?,"replace_from"?,"effort"?,"note"?,"attachments"?}` | Không có `conversation_id` thì tạo hội thoại mới. `tool_mode`: `off`, `readonly`, `safe`, `full` (mặc định từ v0.1.13, `EVE_TOOLS_DEFAULT_MODE`). `replace_from` (M9 PR4): mã một câu hỏi của chính hội thoại này; câu hỏi đó và mọi tin sau nó bị xoá rồi `text` được gửi thay (sửa câu hỏi). Phải đi kèm `conversation_id`; sai thì `invalid_chat`. Nếu bản tóm tắt đã gồm phần bị xoá thì tóm tắt bị bỏ. Nhật ký kiểm toán ghi `chat.truncate` (số tin bị xoá, không ghi nội dung). `effort` (M9 PR4): mức suy nghĩ cho câu trả lời này, một trong `off`, `low`, `medium`, `high`, `xhigh`, `ultra`; nhà cung cấp Claude (Anthropic API, Claude Code) đổi thành `output_config.effort` / `--effort` (`off` = `low`, `ultra` = `max`; model cũ hơn Opus/Sonnet 4.6 không gửi gì), nhà cung cấp khác bỏ qua. Giá trị lạ trả `bad_frame`. `note` (M9 PR5, N7): đường dẫn một ghi chú `.md` trong Second Brain đang mở (nút "Hỏi Eve về ghi chú này"); tối đa 12.000 ký tự đầu của ghi chú được đặt vào system prompt trong khối `<ghi_chu>` và ghi rõ là dữ liệu, không phải chỉ dẫn; sự kiện `context` liệt kê nó đầu tiên với `kind: "note"`. Đường dẫn sai dạng trả `bad_frame`; ghi chú không có trả `invalid_chat` và câu hỏi không được lưu. `attachments` (v0.0.3): tối đa 5 mã tệp đã tải lên bằng `POST /api/chat/attachments?name=` (thân là tệp thô; trả `{id,name,kind,size,chars,truncated}`); chữ của tệp được nối vào câu hỏi trong khối dữ liệu bên thứ ba (câu hỏi đang trả lời tối đa 20.000 ký tự mỗi tệp, câu cũ 6.000, tổng 40.000) và cuộc trò chuyện bị đánh dấu không tin cậy; mã lạ hoặc đã hết hạn (3 ngày) trả `invalid_chat`; mã được lưu trong `meta.attachments` của câu hỏi |
| ← server | `start` (conversation_id, title, user_message_id, provider, model) | Đã lưu tin của chủ |
| ← server | `compacting` | Đang tóm tắt lượt cũ (tuỳ chọn) |
| ← server | `context` (items: `[{kind: note/memory/skill, path, title, learned?}]`) | Ghi chú Second Brain Eve đưa vào câu trả lời này (M9 PR4); chỉ gửi đường dẫn và tiêu đề, không gửi nội dung. Cũng được lưu trong `meta.context` của câu trả lời |
| ← server | `delta` (text) | Từng đoạn câu trả lời |
| ← server | `tool_call` (id, name, level, source) | Model gọi công cụ; MCP Hub chạy (M3) |
| ← server | `tool_confirm` (id, tool, description, level, source, arguments, max_minutes, service, untrusted) | Công cụ chờ chủ cho phép: gửi ra ngoài hoặc để lại việc chạy sau khi phiên đã đọc nội dung bên ngoài, hay dịch vụ tự hỏi (phiên `full` chỉ hỏi với Google và Meta); `arguments` đã che bí mật; `untrusted`: phiên đã đọc nội dung bên ngoài, giao diện nhắc chủ xem kỹ |
| client → | `{"type":"confirm","id":"…","approve":true,"minutes"?:0}` | Trả lời `tool_confirm`; `minutes` > 0 cho phép công cụ này trong cuộc trò chuyện này tối đa `max_minutes` |
| ← server | `tool_result` (id, name, status ok/error/denied/timeout/cancelled/stopped, preview) | Kết quả (300 ký tự đầu). `cancelled`: bấm Dừng trước khi công cụ chạy; `stopped`: bấm Dừng khi nó đang chạy, có thể đã chạy xong |
| ← server | `receipt` (id, tool, label, undo) | Công cụ vừa thay đổi dữ liệu (v0.0.3 B3); cũng lưu trong `meta.receipts` của câu trả lời. Hoàn tác: `POST /api/chat/conversations/{cid}/messages/{mid}/receipts/{index}/undo` (204; 409 khi đã hoàn tác hoặc ghi chú đổi sau đó) |
| ← server | `done` (message_id, status complete/cancelled, stop_reason, model, usage) | Đã lưu câu trả lời. `meta.tools` của câu trả lời giữ tên và trạng thái từng công cụ đã chạy (không giữ tham số hay kết quả) |
| ← server | `error` (code, message) | `provider_unavailable`, `provider_error`, `busy`, `rate_limited`, `invalid_chat`, `bad_frame`, `frame_too_large`, `unauthenticated` |
| client → | `{"type":"cancel"}` | Dừng câu trả lời đang chạy, từ chối mọi xác nhận đang chờ; phần đã nhận được lưu với status `cancelled` |
| client → | `{"type":"ping"}` → `pong` | Giữ kết nối |

Mã đóng: 1008 (bị từ chối khi bắt tay), 4401 (phiên đã hết khi gửi), 1013 (vượt giới hạn tần suất).
