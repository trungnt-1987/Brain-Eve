# Đặc tả giao thức `/ws/chat` (EVE-022)

Khung JSON dạng văn bản. Bắt tay cần cookie phiên hợp lệ, `Host` và `Origin` được phép.

| Hướng | Khung | Ghi chú |
|---|---|---|
| client → | `{"type":"hello","csrf":"<token>"}` | Bắt buộc là khung đầu, trong 10 giây; sai thì đóng mã 1008 |
| ← server | `{"type":"ready","default_engine":"anthropic"}` | Sẵn sàng |
| client → | `{"type":"send","text":"…","conversation_id"?,"engine"?,"model"?}` | Không có `conversation_id` thì tạo hội thoại mới |
| ← server | `start` (conversation_id, title, user_message_id, engine, model) | Đã lưu tin của chủ |
| ← server | `compacting` | Đang tóm tắt lượt cũ (tuỳ chọn) |
| ← server | `delta` (text) | Từng đoạn câu trả lời |
| ← server | `tool_call` (name) | Model muốn dùng công cụ; M2 chưa chạy |
| ← server | `done` (message_id, status complete/cancelled, stop_reason, model, usage) | Đã lưu câu trả lời |
| ← server | `error` (code, message) | `engine_unavailable`, `engine_error`, `busy`, `rate_limited`, `invalid_chat`, `bad_frame`, `frame_too_large`, `unauthenticated` |
| client → | `{"type":"cancel"}` | Dừng câu trả lời đang chạy; phần đã nhận được lưu với status `cancelled` |
| client → | `{"type":"ping"}` → `pong` | Giữ kết nối |

Mã đóng: 1008 (bị từ chối khi bắt tay), 4401 (phiên đã hết khi gửi), 1013 (vượt giới hạn tần suất).
