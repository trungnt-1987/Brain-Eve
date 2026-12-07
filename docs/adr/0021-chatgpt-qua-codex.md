# ADR 0021: Thẻ ChatGPT chạy qua chương trình Codex, chỉ làm "bộ não"

- Trạng thái: Chấp nhận (07/12/2026)
- Sửa đổi: không. Bổ sung ADR 0010 (MCP Hub) bằng một cổng MCP nội bộ cho từng câu trả lời
- Căn cứ: v0.0.3 Đợt 5, bảng câu hỏi 1 (G1, G2) và bảng 2 (X1, X2, X3), chủ dự án trả lời
  05-06/12/2026; mã nguồn mẫu 0.692.0 (`claude_cli.py`, `codex_steer.py`, `warm_pool.py`);
  ISO/IEC 27001:2022 A.5.23, A.8.2, A.8.19, A.8.25, A.8.28

## Bối cảnh

Đến Đợt 4, thẻ ChatGPT (đăng nhập gói ChatGPT, M12) chỉ trả lời bằng chữ: không gọi công cụ, không
ghi nhớ dự án được. Mã nguồn mẫu cho chat của chủ chạy qua chương trình Codex CLI của OpenAI
(app-server, nói thêm khi đang trả lời, giữ sẵn tiến trình), còn bot gọi công cụ kiểu hàm của
Responses API. Chủ dự án chọn làm như mẫu (G1), với hai điều kiện riêng: Codex chỉ là "bộ não",
mọi công cụ đi qua MCP Hub của Eve (X1); chương trình Codex chính thức, ghim phiên bản và SHA-256,
luôn có trong image máy chủ (X2). Owner, Cộng sự, Team, Việc lặp, Quy trình đi qua Codex; bot dùng
công cụ kiểu hàm; Codex không chạy được thì trả lời chỉ bằng chữ (X3).

## Quyết định

1. **Chương trình**: Codex CLI 0.174.0 (Apache-2.0) tải từ gói npm `@openai/codex` lúc dựng image
   (`deploy/docker/fetch-codex.py`), kiểm SHA-256 của gói **và** của chương trình theo từng kiến
   trúc (x64, arm64), chỉ giữ tệp `codex`, chủ sở hữu root, quyền 0755. Không nằm trong kho mã. Đổi
   phiên bản = sửa giá trị ghim trong `fetch-codex.py` qua PR. CI kiểm phiên bản và quyền tệp.
2. **Khoá chặt** (`config.toml` Eve ghi lại mỗi lần khởi động, kiểm bằng `--strict-config`):
   `approval_policy = never`, `sandbox_mode = read-only`, tắt tìm web, công cụ shell, unified exec,
   xem ảnh, tạo ảnh, trình duyệt, computer use, plugin, app, kỹ năng có sẵn, tác tử con, bộ nhớ của
   Codex, hook, phân tích và phản hồi gửi về OpenAI, lịch sử, OTEL; môi trường shell không kế thừa
   gì. Codex còn đưa `apply_patch` cho một số Model: lệnh này bị chặn vì hộp cát chỉ đọc và không có
   bước duyệt (đã thử với Codex thật, cả trong và ngoài thư mục làm việc). Thư mục làm việc là một
   thư mục rỗng riêng.
3. **Công cụ chỉ qua MCP Hub**: mỗi câu trả lời có một khoá ngẫu nhiên; máy chủ Eve mở cổng MCP
   HTTP chỉ trên `127.0.0.1` (cổng ngẫu nhiên, đường `/mcp`), chỉ nhận đúng Host loopback và khoá
   Bearer của câu trả lời đang chạy, chỉ liệt kê và chạy các công cụ Hub đã cho câu trả lời đó
   (cùng mức quyền, cùng hộp hỏi Toàn quyền, cùng dấu "đã đọc dữ liệu ngoài", cùng giới hạn số
   lượt công cụ; gọi quá giới hạn bị từ chối, cố gọi tiếp thì câu trả lời bị dừng). Ngoài lúc câu
   trả lời chạy, gọi công cụ bị từ chối. Khoá đi vào Codex qua biến môi trường, không ghi ra tệp.
   Codex tự duyệt lời gọi tới máy chủ MCP này (`default_tools_approval_mode = approve`) vì Hub của Eve đã
   hỏi chủ khi cần.
4. **Đăng nhập**: mỗi tài khoản ChatGPT (theo workspace và e-mail) có thư mục Codex riêng
   (`<data>/codex/accounts/<mã>/`, quyền 0700, tệp 0600). `auth.json` chỉ chứa access token; **refresh token không bao giờ đưa cho
   Codex**, Eve là bên duy nhất làm mới đăng nhập (OpenAI huỷ refresh token ngay khi dùng, hai bên
   cùng làm mới sẽ làm mất đăng nhập). Token sắp hết hạn trong 30 phút thì Eve làm mới trước; Codex
   báo hết phiên thì Eve làm mới và chạy lại một lần nếu chưa gửi chữ nào.
5. **App-server và nói thêm**: chạy `codex app-server` (JSON-RPC qua stdin/stdout). Khi câu trả
   lời đang chạy, chủ gõ thêm trong đúng cuộc chat đó thì tin đi vào bằng `turn/steer` (tối đa
   4000 ký tự); không đưa được thì gửi thành câu hỏi kế tiếp. Mọi yêu cầu Codex gửi ngược (xin duyệt, xin quyền, hỏi người dùng)
   đều bị từ chối. App-server không chạy được thì dùng `codex exec` (lời nhắc qua stdin); cả hai
   không chạy được thì trả lời chỉ bằng chữ qua HTTP.
6. **Giữ sẵn tiến trình**: tiến trình rảnh giữ 300 giây (`EVE_CODEX_IDLE_SECONDS`), sống tối đa 1
   giờ; số tiến trình giữ sẵn = min(`EVE_CODEX_POOL_MB` 1200 MB, 25% RAM trống) chia 80 MB. Tiến
   trình chỉ dùng lại cho cùng tài khoản, cùng token, cùng bộ công cụ.
7. **Đường truyền**: WebSocket như Codex; hỏng (lỗi kết nối WebSocket) thì dùng HTTPS 3 ngày rồi
   thử lại WebSocket (`EVE_CODEX_TRANSPORT=auto|http|ws`). Ô chat hiện dòng "Đang kết nối lại".
8. **Bot** (Chatbot nhắn riêng và nhóm) không qua Codex: gọi Responses API với công cụ kiểu hàm.
   `EVE_CODEX_MODE=off` tắt Codex cho mọi nơi.

## Hệ quả

- Thẻ ChatGPT dùng được công cụ, ghi nhớ dự án, Cộng sự, Team, Việc lặp như Model khác.
- Image máy chủ nặng thêm khoảng 290 MB; mỗi tiến trình Codex rảnh chiếm khoảng 80 MB RAM.
- Codex là chương trình bên thứ ba chạy cùng container với quyền người dùng `eve`. Hàng rào chính
  là cấu hình khoá chặt, thư mục làm việc rỗng, môi trường tối thiểu và việc công cụ chỉ đến từ
  Hub. Codex vẫn đọc được tệp mà người dùng `eve` đọc được nếu Model tự tìm cách (không có công cụ
  shell hay đọc tệp được bật); ghi nhận ở sổ rủi ro.
- Cách đăng nhập gói ChatGPT là không chính thức (M12); OpenAI có thể đổi giao thức. Phiên bản
  Codex được ghim nên đổi giao thức chỉ ảnh hưởng khi chủ dự án nâng bản ghim.
- Khác mẫu: mẫu đưa cả refresh token cho Codex và tắt hộp cát trong Docker; Eve giữ refresh token
  và giữ hộp cát chỉ đọc cùng danh sách tắt tính năng.
