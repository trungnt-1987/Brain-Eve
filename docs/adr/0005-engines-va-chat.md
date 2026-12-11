# ADR 0005: Lớp engine AI và kênh chat

- Trạng thái: Chấp nhận (18/11/2026)
- Căn cứ: EVE-017..EVE-024 (mốc M2)

## Bối cảnh

Eve cần nói chuyện với nhiều nhà cung cấp AI (Claude Code, Anthropic API, OpenAI, OpenRouter,
Gemini, Ollama offline) qua một giao diện chung, trả lời theo luồng trên web, lưu lịch sử có
tìm kiếm và không vượt giới hạn ngữ cảnh khi trò chuyện dài.

## Quyết định

1. **Một lớp `Engine` chung** (`eve.engines.base`): mỗi nhà cung cấp chỉ viết `_stream()`,
   còn `run()` lo huỷ ngay khi chủ bấm Dừng (đóng kết nối HTTP), giới hạn thời gian, gói lỗi
   thành thông báo an toàn và ước lượng token khi nhà cung cấp không báo.
2. **SDK chính thức cho Claude**: Anthropic API dùng gói `anthropic` (luồng, refusal fallback
   phía máy chủ cho model hỗ trợ, mặc định `claude-opus-5-5`). Claude Code dùng
   `claude-agent-sdk` (tuỳ chọn cài thêm `[claude-code]`, khoảng 360 MB; từ v0.1.0 luôn cài sẵn
   như bản mẫu, xem CHANGELOG).
   OpenAI/OpenRouter/Gemini/Ollama gọi thẳng HTTP bằng `httpx` để ít phụ thuộc.
3. **Công cụ (tool) chưa được chạy ở M2.** Engine báo yêu cầu gọi công cụ, giao diện hiển thị,
   nhưng việc thực thi chờ MCP Hub ở M3 (có kiểm quyền và xác nhận). Claude Code tắt toàn bộ
   công cụ có sẵn (Bash, Read, Write…), không nạp settings/CLAUDE.md, chạy trong thư mục cô lập
   `data/engine-workspace`.
4. **Khoá API nằm trong kho bí mật Fernet**, đặt bằng `eve secret set <tên>` trên máy chủ.
   API `/api/engines` chỉ trả cờ "đã cấu hình", không bao giờ trả khoá.
5. **Chat qua WebSocket `/ws/chat`**: kiểm Host/Origin ở middleware, cookie phiên khi bắt tay,
   khung đầu tiên phải chứa CSRF token; kiểm lại phiên mỗi lần gửi; mỗi kết nối chỉ chạy một câu
   trả lời; giới hạn 20 tin/phút; khung tối đa theo `EVE_CHAT_MAX_MESSAGE_CHARS`.
6. **Lịch sử trong SQLite + FTS5** (bảng ảo `chat_messages_fts`, trigger đồng bộ,
   `remove_diacritics 2` để gõ không dấu vẫn tìm được). Truy vấn người dùng được tách từ và đặt
   trong ngoặc kép nên không thể chèn cú pháp FTS5. Kết quả trả về dạng mảng đoạn
   (text, match), giao diện hiển thị như văn bản, không dùng HTML.
7. **Nén lịch sử**: khi lịch sử vượt 75% ngân sách (`min(cửa sổ ngữ cảnh − đầu ra,
   EVE_CHAT_CONTEXT_BUDGET_TOKENS)`), các lượt cũ được tóm tắt bằng chính engine đang dùng
   (lỗi thì trích đoạn đầu mỗi lượt), lưu vào hội thoại. Tin gốc vẫn còn và vẫn tìm được.
8. **Mạng Docker**: `eve-server` có thêm mạng `egress` để gọi nhà cung cấp và Ollama trong LAN;
   vẫn không mở cổng ra ngoài.
9. **Không ghi nội dung tin nhắn vào log**; log chỉ có id hội thoại, engine, model, số token.

## Hệ quả

- Thêm engine mới chỉ cần một lớp con và một dòng trong `SPECS` của registry.
- Phần Second Brain (M4) nạp ký ức vào prompt qua `ChatService.context_hook`.
- Model mặc định của OpenAI/Gemini/OpenRouter/Ollama đặt bằng biến môi trường, cần anh kiểm tra
  tên model còn hiệu lực trước khi dùng.
