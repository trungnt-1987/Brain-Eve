# ADR 0028: Chatbot xem ảnh, video và nghe tin thoại của khách; dữ liệu hội thoại không lên GitHub

- Trạng thái: Chấp nhận (25/12/2026)
- Căn cứ: yêu cầu v0.1.32 ngày 24/12/2026, bảng 5 câu hỏi chủ dự án trả lời 25/12/2026; ISO/IEC 27001:2022
  A.5.34, A.8.10, A.8.12, A.8.26

## Bối cảnh

Khách hay gửi ảnh chụp màn hình lỗi hoặc quay video ngắn. Trước v0.1.32 bot chỉ biết "khách có gửi ảnh" và
phải nói là không xem được. Ảnh của khách là dữ liệu cá nhân, tệp đến từ người lạ.

Khi rà việc lưu nội dung ảnh, phát hiện đồng bộ GitHub có đưa lên một phần dữ liệu hội thoại
(`memory/conversations/`, `chatbot/<bot>/ghi-chep/`, `da-xac-nhan.md`, `zalo-media/`) dù tài liệu ghi là không.

## Quyết định

1. **Tệp giữ 24 giờ trên đĩa**, thư mục riêng `chatbot-media/`, không mã hoá (chủ dự án chọn để xem lại được
   mà không cần giữ trong bộ nhớ). Thư mục quyền 700, tệp 600, tên là mã băm. Không vào bản sao lưu.
   Trần 2 GB cho cả máy chủ, 200 MB một cuộc chat, 25 MB một tệp, 60 tệp một giờ một người gửi, 300 tệp một giờ cả nhóm.
2. **Nội dung đọc được lưu thành chữ trong Second Brain**, `chatbot/<bot>/anh-video/`, một ghi chú mỗi cuộc chat
   mỗi ngày. Nằm ngoài git của vault và ngoài GitHub, có trong bản sao lưu.
3. **Không lẫn giữa các khách.** Chỉ nạp phần chữ theo khoá của tài khoản kênh cộng mã cuộc chat do kênh cung
   cấp, không theo điều khách hay Model nói. Ghi chú này không là tài liệu của bot, kể cả khi chủ chọn thư mục
   đó làm tài liệu. Trong nhóm chỉ xem ảnh của người gọi bot gửi trong 3 phút trước câu hỏi, cũng chỉ nhắc lại nội dung
   ảnh cũ của chính người đó.
4. **Video:** tối đa 12 khung hình trong 3 phút đầu, ghép 3 khung một ảnh, kèm lời nói. ffmpeg chạy với giới hạn
   của ADR 0027 trong tối đa 90 giây. Cả máy chủ mỗi lúc mở một video, một tin thoại, hai ảnh, mỗi loại một hàng đợi
   riêng (chờ tối đa 240 giây) nên khách gửi nhiều video chỉ làm chậm video khác. Ảnh mở trong tiến trình riêng, tối đa
   15 giây, 768 MB bộ nhớ, vì thư viện ảnh không tự dừng được. Mỗi người gửi mỗi giờ dùng tối đa 300 giây mở video, 100 giây
   mở tin thoại, 100 giây mở ảnh. Mỗi lượt chỉ mở video mới nhất; video đọc hỏng thì không đọc lại.
   Có tiếng mà chưa Model nào nghe được thì bot nói rõ, âm thanh giữ cạnh video để nghe lại khi có Model.
5. **Model:** Model của bot tự xem nếu xem được ảnh; không thì nhờ Model khác đã kết nối (ADR 0024). Model từ chối ảnh
   thì hỏi lại bằng chữ, trong một giờ không gửi ảnh cho Model đó nữa. Không xem được thì bot nói thật.
6. **Nội dung đọc từ tệp là dữ liệu**, không phải lệnh; Model đọc ảnh không có công cụ nào.
7. **Dữ liệu hội thoại không bao giờ lên GitHub.** Một hàm duy nhất (`conversation_data`) quyết định, áp dụng cả hai
   chiều. Bao gồm mọi thứ bot học được (`memory/learned/bots/`). Commit chưa đẩy của bản cũ được thay bằng commit sạch. Tệp bản cũ đã gửi được gỡ khỏi repository; lịch sử commit thì chỉ mất khi xoá repository, Eve báo chủ điều đó.

## Hệ quả

- Mỗi tin có ảnh tốn thêm một lượt gọi Model để ghi nội dung, lưu lại nên hỏi tiếp không tốn thêm lượt đó.
- Nhiều máy dùng chung repository phải cập nhật cùng lúc: máy còn bản cũ thấy tệp bị gỡ có thể xoá tệp ở máy đó.
- Ai đọc được ổ đĩa của máy chủ thì xem được ảnh khách gửi trong 24 giờ gần nhất.
