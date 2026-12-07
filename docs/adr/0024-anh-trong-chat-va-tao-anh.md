# ADR 0024: Ảnh trong chat cho mọi Model đọc được ảnh, và Tạo ảnh bằng ChatGPT

- Trạng thái: Chấp nhận (07/12/2026)
- Sửa đổi: không
- Căn cứ: v0.0.3 Đợt 5, bảng câu hỏi 1 (G3, G4, G5, K1, K2, K3), chủ dự án trả lời 05/12/2026;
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
2. **Làm sạch ảnh trong tiến trình con giới hạn**: Pillow 13 (MIT-CMU) chỉ được nạp trong
   `python -I -B -m eve.media.image_prep` với RLIMIT_AS 1 GB, CPU 40 giây. Tiến trình kiểm
   chữ ký tệp, `verify()`, coi ảnh quá 60 triệu điểm ảnh là "bom giải nén" (lỗi, không chỉ
   cảnh báo), xoay theo EXIF rồi **ghi lại ảnh mới không còn siêu dữ liệu** (vị trí GPS, máy
   chụp) (K1). Cạnh dài tối đa 1.568 điểm ảnh, tệp tối đa 4,5 MB (quá thì chuyển JPEG), GIF
   lấy khung đầu thành PNG. Tệp gốc bị xoá ngay.
3. **Gửi cho Model**: ảnh chỉ đi kèm **câu hỏi hiện tại** (dạng `data:` base64 theo đúng
   kiểu từng nhà cung cấp); các câu cũ chỉ giữ một dòng ghi mã ảnh đã xem để không gửi lại ảnh
   mỗi lượt.
   Thẻ Model không đọc được ảnh nhận một dòng nói thật "người dùng gửi ảnh mà Model này không
   xem được", không giả vờ đã xem. Không dùng "mắt mượn" (Model khác tả ảnh thay).
4. **Lưu ảnh**: khi gửi, ảnh chuyển vào vault `attachments/YYYY-MM/<id>.<đuôi>` (quyền 600).
   Thư mục tháng này nằm trong `.gitignore` của bộ não (ảnh của ghi chú trong `attachments/`
   vẫn vào git như trước), có trong bản sao lưu, chỉ lên GitHub khi bật "đồng bộ ảnh". Xoá cuộc
   trò chuyện hoặc sửa câu hỏi (cắt các tin sau) thì ảnh của các tin đó bị xoá theo.
5. **Xem ảnh**: `GET /api/chat/conversations/{id}/images/{image}` chỉ phục vụ ảnh có ghi trên
   một tin của cuộc trò chuyện thuộc người hỏi, kiểm đường dẫn trong vault (không theo liên kết
   tượng trưng), trả kèm `Content-Security-Policy: sandbox; default-src 'none'`, `nosniff`,
   `no-store`.
6. **Ảnh là nội dung bên thứ ba**: cuộc trò chuyện có ảnh hoặc tệp đính kèm (kể cả khi sửa hay
   hỏi lại câu có ảnh, và ảnh mẫu của **Tạo ảnh**) bị đánh dấu "đã đọc nguồn ngoài" như sau
   trang web (SR-01): công cụ Toàn quyền và công cụ gửi ra ngoài hỏi lại.
7. **Tạo ảnh** dùng tài khoản ChatGPT đã đăng nhập ở Models AI, công cụ `image_generation` của
   Responses API (Model mặc định `gpt-image-2`, đổi bằng `EVE_IMAGE_MODEL`), khung vuông
   1024x1024, ngang 1536x1024, dọc 1024x1536, chất lượng thấp/vừa/cao, tối đa 4 ảnh mẫu.
   Tài khoản hết lượt thì thử tài khoản kế tiếp. Gói Free có thể bị từ chối: Eve hiện lý do.
   - Công cụ chat `eve_generate_image`, mức **An toàn** (chỉ tạo mới), ảnh mẫu là ảnh của chính
     cuộc trò chuyện đó.
   - Nút **Tạo ảnh** trong menu "+": hộp mô tả, khung, chất lượng, chọn ảnh mẫu đang đính kèm;
     ghi mô tả thành tin của người dùng và ảnh thành câu trả lời của Eve.
   - Ảnh trả về phải là PNG hợp lệ; lưu cùng chỗ ảnh chat, tên `eve-img-<thời gian>-<ngẫu nhiên>.png`.
8. **Giới hạn và nhật ký**: mỗi bộ não tối đa 30 ảnh mỗi ngày (Cài đặt > **Tạo ảnh**, 0 là tắt)
   (K2); lượt bị đếm trước khi gọi và trả lại nếu lỗi. Nhật ký `image.generate` ghi ai, lúc nào,
   khung, chất lượng, số ảnh mẫu, kích thước tệp hoặc lý do lỗi, **không ghi mô tả** (K3).
   `images.settings` ghi mỗi lần đổi cài đặt.

## Hệ quả

- Thêm phụ thuộc Pillow (MIT-CMU, ghi trong `THIRD_PARTY_NOTICES.md`). Pillow chạy trong tiến
  trình con không nhận biến môi trường hay bí mật nào của Eve, không mở CSDL, giới hạn bộ nhớ
  (1 GB), CPU (40 giây), thời gian (60 giây), tối đa 2 tiến trình cùng lúc. Tiến trình con chạy
  cùng người dùng hệ điều hành với máy chủ trong container, nên một lỗ hổng thực thi mã của
  Pillow vẫn đọc được tệp máy chủ đọc được (rủi ro R167, chấp nhận như với các thư viện khác).
- Mỗi tin giữ bản ảnh riêng (tên ngẫu nhiên): xoá một cuộc trò chuyện không làm mất ảnh của
  cuộc khác. Câu hỏi không lưu được thì bản ảnh vừa chép bị xoá ngay.
- Công cụ `eve_generate_image` chỉ chạy trong cuộc trò chuyện với người dùng (không chạy trong
  việc định kỳ hay Team, nơi ảnh sẽ không ai thấy).
- Ảnh gửi đi rời khỏi máy chủ tới nhà cung cấp của Model đã chọn (như chữ của câu hỏi).
- Ảnh chiếm chỗ trong bộ não và bản sao lưu (tối đa 4,5 MB một ảnh); xoá cuộc trò chuyện là
  cách dọn.
- Tạo ảnh phụ thuộc gói ChatGPT của người dùng và đường không chính thức của ChatGPT; hỏng thì
  chỉ tính năng tạo ảnh ngừng, chat vẫn chạy.
- Siêu dữ liệu nguồn gốc C2PA trong ảnh ChatGPT tạo được giữ nguyên (không phải dữ liệu cá nhân).
