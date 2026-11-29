# ADR 0014: Đổi "Engine" thành "Models"

- Trạng thái: Chấp nhận (29/11/2026)
- Căn cứ: yêu cầu của chủ dự án ngày 29/11/2026 trong luồng M10 (đổi cụm từ "Engine" thành
  "Models" ở mọi giao diện và tên gọi, chọn đổi cả tên kỹ thuật); ISO/IEC 27001:2022 A.8.32
  (quản lý thay đổi)

## Bối cảnh

Từ M2, Eve gọi lớp nối với nhà cung cấp AI là "engine" (ADR 0005), và giao diện có mục
"Engine AI". Chủ dự án thấy từ này dễ gây nhầm cho người dùng và muốn dùng "Models" như mã
nguồn mẫu. Ngày 29/11/2026, chủ dự án chọn đổi cả tên kỹ thuật (đường API, cột CSDL, tên khoá,
biến môi trường), không chỉ chữ trên giao diện.

## Quyết định

1. **Chữ trên giao diện.** Nói về nhiều AI thì dùng "Models", nói về một AI thì dùng "Model"
   (chủ dự án, 29/11/2026). Trang và mục menu tên "Models", địa chỉ `/models`. Mỗi thẻ trên trang
   là một "nhà cung cấp" (Anthropic API, Claude Code, OpenAI, DeepSeek...).
2. **Tên kỹ thuật.** Một "model" không chỉ được một thẻ, nên thẻ gọi là `provider`, giống mã
   nguồn mẫu:

   | Trước | Sau |
   |---|---|
   | Gói mã `eve/engines`, lớp `Engine`, `EngineRegistry`... | `eve/providers`, `Provider`, `ProviderRegistry`... |
   | Đường API `/api/engines...` | `/api/models...` |
   | Cột `engine` (conversations, chat_messages, projects, scheduled_jobs, learning_runs) | `provider` (migration Brain `0015_provider_names`) |
   | Tên khoá `engine.<nhà cung cấp>.*` | `models.<nhà cung cấp>.*` (migration lõi `c0004_models_names`) |
   | `EVE_ENGINE_DEFAULT`, `EVE_ENGINE_TIMEOUT_SECONDS`, `EVE_LEARNING_ENGINE` | `EVE_MODELS_DEFAULT`, `EVE_MODELS_TIMEOUT_SECONDS`, `EVE_LEARNING_PROVIDER` |
   | Mã lỗi `engine_unavailable`, `engine_error`, `unknown_engine`, `no_engine` | `provider_unavailable`, `provider_error`, `unknown_provider`, `no_provider` |
   | Sự kiện kiểm toán `chat.engine_error` | `chat.provider_error` (bản ghi cũ giữ tên cũ) |
   | Thư mục `engine-workspace` của Claude Code | `provider-workspace` |

3. **Chuyển dữ liệu.** Hai migration chỉ đổi tên cột và tên khoá, không đụng dữ liệu. Giá trị
   khoá được mã hoá độc lập với tên nên vẫn dùng được. Khoá `models.*` đã có thì giữ, không ghi
   đè. Cả hai migration có bước hạ cấp đổi tên ngược lại.
4. **Tương thích.** Tên biến cũ trong `.env` không còn được đọc (anh Trung chọn ngày 29/11, bảng
   tính năng phần (a) câu C2); máy chủ chỉ ghi cảnh báo nếu còn thấy tên cũ. Lệnh
   `eve secret set engine.*` bị từ chối và chỉ tên mới. Cơ sở dữ liệu từ trước khi tách Brain
   (ADR 0012) vẫn tách được: khoá `engine.*` được chuyển sang lõi với tên mới.
5. **Không đổi.** Tài liệu lịch sử (ADR cũ, biên bản rà soát, nhật ký thay đổi của bản đã phát
   hành, migration cũ) giữ chữ "engine" vì ghi lại đúng lúc đó.

## Hệ quả

- Ứng dụng web và máy chủ phải cập nhật cùng lúc (đường API và trường dữ liệu đổi tên).
- Trên VM thử nghiệm: sao lưu, rồi đổi tên biến trong `deploy/.env` theo bảng trên **trước khi**
  cập nhật, vì tên cũ không còn được đọc.
- Rollback: `eve db downgrade 0014_learning_settings --brain <id>` cho từng Brain và
  `eve db downgrade c0003_notify_prefs --core`, rồi chạy ảnh cũ.
