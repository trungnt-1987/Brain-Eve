# ADR 0024: Ảnh trong chat cho mọi Model đọc được ảnh, và Tạo ảnh bằng ChatGPT

- Trạng thái: Chấp nhận (07/12/2026)
- Sửa đổi: không
- Căn cứ: v0.0.3 Đợt 5, bảng câu hỏi 1 (G3, G4, G5, K1, K2, K3), chủ dự án trả lời 05/12/2026;
  bảng giữ/bỏ 5D (D1-D6), trả lời 07/12/2026 (D1, D2, D3, D4, D6 như mẫu, D5 giữ);
  mã nguồn mẫu 0.692.0 (ảnh gửi kèm cho Model, tạo ảnh qua công cụ `image_generation` của
  ChatGPT); ISO/IEC 27001:2022 A.5.12, A.5.33, A.5.34, A.8.10, A.8.12, A.8.15, A.8.28

## Bối cảnh

Trước 5D, ô chat chỉ nhận tệp đọc ra chữ (PDF, Word, Excel, TXT, MD, CSV). Chủ dự án chọn (G3)
gửi được **ảnh** cho mọi Model nhìn được ảnh (ChatGPT qua Codex, Claude API, Claude Code, Gemini,
OpenAI hoặc máy chủ tương thích OpenAI có thị giác, Ollama), lưu ảnh trong bộ não theo tháng (G4),
và **tạo ảnh** bằng cả công cụ chat lẫn nút trong menu "+" (G5). Bảng 1 giữ ba kiểm soát Eve tự
thêm: bỏ siêu dữ liệu EXIF (K1), giới hạn 30 ảnh mỗi ngày cho mỗi bộ não (K2), nhật ký tạo ảnh
không ghi nội dung (K3).

## Quyết định

1. **Nhận ảnh**: JPG, PNG, WebP, GIF; tối đa 4 ảnh và 5 tệp khác cho một câu hỏi; tệp vào tối
   đa 25 MB. Ảnh đi qua cùng đường tải lên của tệp đính kèm (`POST /api/chat/attachments`),
   chờ 3 ngày như tệp khác.
2. **Làm sạch ảnh** bằng Pillow 13 (MIT-CMU) ngay trong máy chủ, ở luồng phụ, như mẫu (D4).
   Kiểm chữ ký tệp, `verify()`, từ chối ảnh quá 60 triệu điểm ảnh trước khi giải mã ("bom giải
   nén"), xoay theo EXIF rồi **ghi lại ảnh mới không còn siêu dữ liệu** (vị trí GPS, máy
   chụp) (K1). Cạnh dài tối đa 1.568 điểm ảnh, tệp tối đa 4,5 MB (quá thì chuyển JPEG), GIF
   lấy khung đầu thành PNG. Tệp gốc bị xoá ngay.
3. **Gửi cho Model**: ảnh chỉ đi kèm **câu hỏi hiện tại** (dạng `data:` base64 theo đúng
   kiểu từng nhà cung cấp); các câu cũ chỉ giữ một dòng ghi mã ảnh đã xem để không gửi lại ảnh
   mỗi lượt.
   **Mắt mượn** (D2, như mẫu): thẻ Model không xem được ảnh nhận mô tả do một thẻ khác đã kết
   nối viết (thứ tự: thẻ CHÍNH ở Models AI, ChatGPT, Claude Code; không bao giờ là thẻ đang trả
   lời), chép nguyên văn chữ và số trong ảnh, đóng khung `<mo_ta_anh>` là dữ liệu. Mỗi lần xem
   tối đa 75 giây; mô tả được nhớ trong bộ nhớ (300 bộ ảnh) cho các lần hỏi lại. Không thẻ nào
   xem được thì thẻ trả lời nhận một dòng nói thật là không xem được ảnh, không giả vờ đã xem.
4. **Lưu ảnh**: khi gửi, ảnh chuyển vào vault `attachments/YYYY-MM/<id>.<đuôi>` (quyền 600).
   Thư mục tháng này nằm trong `.gitignore` của bộ não (ảnh của ghi chú trong `attachments/`
   vẫn vào git như trước), có trong bản sao lưu, chỉ lên GitHub khi bật "đồng bộ ảnh". Xoá cuộc
   trò chuyện hoặc sửa câu hỏi (cắt các tin sau) thì ảnh của các tin đó bị xoá theo. Mỗi tin
   giữ bản ảnh riêng (tên ngẫu nhiên); câu hỏi không lưu được thì bản vừa chép bị xoá ngay.
   **Dọn như bộ nhớ đệm** (D1, như mẫu): ảnh trong các thư mục tháng quá 30 ngày bị xoá, và khi
   ảnh của một bộ não vượt 300 MB thì xoá ảnh cũ nhất trước (`EVE_MEDIA_MAX_AGE_DAYS`,
   `EVE_MEDIA_MAX_MB`, 0 là tắt). Dọn tối đa 6 giờ một lần, khi có ảnh mới. Bật đồng bộ ảnh lên
   GitHub thì không dọn (như mẫu). Ảnh của ghi chú ngoài thư mục tháng không bao giờ bị đụng.
   Tin có ảnh đã dọn hiện "Ảnh cũ đã được dọn khỏi bộ não"; hỏi lại câu đó thì Model được báo.
5. **Xem ảnh**: `GET /api/chat/conversations/{id}/images/{image}` chỉ phục vụ ảnh có ghi trên
   một tin của cuộc trò chuyện thuộc người hỏi, kiểm đường dẫn trong vault (không theo liên kết
   tượng trưng), trả kèm `Content-Security-Policy: sandbox; default-src 'none'`, `nosniff`,
   `no-store`.
6. **Ảnh của người dùng không đánh dấu nguồn ngoài** (D3, như mẫu): ảnh người dùng gửi trong
   chat của mình được tin như lời của người dùng. Tệp đính kèm (PDF, Word...) vẫn đánh dấu cuộc
   trò chuyện "đã đọc nguồn ngoài" (SR-01), kể cả khi sửa hay hỏi lại câu có tệp.
7. **Tạo ảnh** dùng tài khoản ChatGPT đã đăng nhập ở Models AI, công cụ `image_generation` của
   Responses API (Model mặc định `gpt-image-2`, đổi bằng `EVE_IMAGE_MODEL`), khung vuông
   1024x1024, ngang 1536x1024, dọc 1024x1536, chất lượng thấp/vừa/cao, tối đa 4 ảnh mẫu.
   Tài khoản hết lượt thì thử tài khoản kế tiếp. Gói Free có thể bị từ chối: Eve hiện lý do.
   - Công cụ `eve_generate_image`, mức **An toàn** (chỉ tạo mới), không hỏi lại (D5, như mẫu),
     chạy ở mọi nơi có công cụ (D6, như mẫu): trong chat ảnh hiện dưới câu trả lời; ở việc lặp,
     Team, câu trả lời ghi đường dẫn tệp ảnh trong bộ não. Ảnh mẫu chỉ có trong chat (ảnh của
     chính cuộc trò chuyện đó).
   - Nút **Tạo ảnh** trong menu "+": hộp mô tả, khung, chất lượng, chọn ảnh mẫu đang đính kèm;
     ghi mô tả thành tin của người dùng và ảnh thành câu trả lời của Eve.
   - Ảnh trả về phải là PNG hợp lệ; lưu cùng chỗ ảnh chat, tên `eve-img-<thời gian>-<ngẫu nhiên>.png`.
8. **Giới hạn và nhật ký**: mỗi bộ não tối đa 30 ảnh mỗi ngày (Cài đặt > **Tạo ảnh**, 0 là tắt)
   (K2); lượt bị đếm trước khi gọi và trả lại nếu lỗi. Nhật ký `image.generate` ghi ai, lúc nào,
   khung, chất lượng, số ảnh mẫu, kích thước tệp hoặc lý do lỗi, **không ghi mô tả** (K3).
   `images.settings` ghi mỗi lần đổi cài đặt.

## Hệ quả

- Thêm phụ thuộc Pillow (MIT-CMU, ghi trong `THIRD_PARTY_NOTICES.md`), chạy trong máy chủ như
  mẫu: một lỗ hổng giải mã ảnh của Pillow ảnh hưởng thẳng tới máy chủ (R167); cập nhật Pillow
  qua Dependabot là biện pháp chính.
- Ảnh không được đánh dấu nguồn ngoài: chữ trong ảnh chụp màn hình có thể điều khiển công cụ
  như lời người dùng (R169, chấp nhận theo D3).
- Ảnh gửi đi rời khỏi máy chủ tới nhà cung cấp của Model đã chọn (như chữ của câu hỏi); mắt
  mượn gửi ảnh sang một thẻ khác người dùng đã kết nối (thẻ CHÍNH, ChatGPT hoặc Claude Code).
- Ảnh cũ hơn 30 ngày biến mất khỏi cuộc trò chuyện và khỏi các bản sao lưu sau đó.
- Tạo ảnh phụ thuộc gói ChatGPT của người dùng và đường không chính thức của ChatGPT; hỏng thì
  chỉ tính năng tạo ảnh ngừng, chat vẫn chạy.
- Siêu dữ liệu nguồn gốc C2PA trong ảnh ChatGPT tạo được giữ nguyên (không phải dữ liệu cá nhân).
