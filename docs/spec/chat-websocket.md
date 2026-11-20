# Đặc tả giao thức `/ws/chat` (EVE-022)

Khung JSON dạng văn bản. Bắt tay cần cookie phiên hợp lệ, `Host` và `Origin` được phép.

| Hướng | Khung | Ghi chú |
|---|---|---|
| client → | `{"type":"hello","csrf":"<token>"}` | Bắt buộc là khung đầu, trong 10 giây; sai thì đóng mã 1008 |
| ← server | `{"type":"ready","default_engine":"anthropic"}` | Sẵn sàng |
| client → | `{"type":"send","text":"…","conversation_id"?,"engine"?,"model"?,"tool_mode"?}` | Không có `conversation_id` thì tạo hội thoại mới. `tool_mode`: `off`, `readonly`, `safe` (mặc định), `full` |
| ← server | `start` (conversation_id, title, user_message_id, engine, model) | Đã lưu tin của chủ |
| ← server | `compacting` | Đang tóm tắt lượt cũ (tuỳ chọn) |
| ← server | `delta` (text) | Từng đoạn câu trả lời |
| ← server | `tool_call` (id, name, level, source) | Model gọi công cụ; MCP Hub chạy (M3) |
| ← server | `tool_confirm` (id, tool, description, level, source, arguments, max_minutes) | Công cụ `full` chờ chủ cho phép; `arguments` đã che bí mật |
| client → | `{"type":"confirm","id":"…","approve":true,"minutes"?:0}` | Trả lời `tool_confirm`; `minutes` > 0 cho phép công cụ này trong cuộc trò chuyện này tối đa `max_minutes` |
| ← server | `tool_result` (id, name, status ok/error/denied/timeout/cancelled, preview) | Kết quả (300 ký tự đầu) |
| ← server | `done` (message_id, status complete/cancelled, stop_reason, model, usage) | Đã lưu câu trả lời |
| ← server | `error` (code, message) | `engine_unavailable`, `engine_error`, `busy`, `rate_limited`, `invalid_chat`, `bad_frame`, `frame_too_large`, `unauthenticated` |
| client → | `{"type":"cancel"}` | Dừng câu trả lời đang chạy, từ chối mọi xác nhận đang chờ; phần đã nhận được lưu với status `cancelled` |
| client → | `{"type":"ping"}` → `pong` | Giữ kết nối |

Mã đóng: 1008 (bị từ chối khi bắt tay), 4401 (phiên đã hết khi gửi), 1013 (vượt giới hạn tần suất).
