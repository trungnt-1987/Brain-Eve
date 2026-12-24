# ADR 0027: Ghi âm cuộc họp: giữ có thời hạn, mã hoá, tách theo dự án

- Trạng thái: Chấp nhận (24/12/2026)
- Sửa đổi: ADR 0022 (Giọng nói), điểm 2 "bản ghi âm không ghi đĩa": quy tắc đó vẫn đúng cho nút micro
  của ô chat; ghi âm cuộc họp theo ADR này
- Căn cứ: yêu cầu v0.1.30 ngày 23/12/2026, hai bảng câu hỏi (H1-H5) và kế hoạch viết mã được chủ dự
  án duyệt cùng ngày; ISO/IEC 27001:2022 A.5.12, A.5.34, A.8.3, A.8.10, A.8.12, A.8.24

## Bối cảnh

Muốn có lời họp và biên bản thì phải giữ ghi âm ít nhất tới khi chuyển xong thành chữ, đủ lâu để nghe
lại chỗ còn ngờ. Một cuộc họp dài tới ba giờ, ghi bằng điện thoại, mạng có thể mất giữa chừng. Ghi âm
là dữ liệu cá nhân của nhiều người, trong đó có người không dùng Eve.

## Quyết định

1. **Đồng ý trước khi ghi.** Không tạo được cuộc họp khi chưa đánh dấu ô xác nhận mọi người đã đồng ý.
   Giờ xác nhận và tài khoản xác nhận lưu cùng cuộc họp. Máy chủ kiểm điều này, không chỉ giao diện.
2. **Gửi từng đoạn.** Trình duyệt giao một đoạn mỗi 5 giây; mỗi đoạn vào IndexedDB của trình duyệt rồi
   mới gửi, nhận xong thì xoá khỏi trình duyệt. Mất mạng vẫn ghi tiếp. Mỗi đoạn có số lần chạy và số
   thứ tự: gửi lại cùng một đoạn không tạo bản thứ hai, đoạn khác nội dung dưới cùng số bị từ chối.
   Tệp tải lên cũng đi theo đoạn 4 MB, chọn lại đúng tệp thì chỉ gửi phần thiếu.
3. **Mã hoá trên đĩa.** Mỗi cuộc họp có một khoá riêng (AES-256-GCM), khoá đó mã hoá bằng khoá của Bộ não
   trong cột `meetings.audio_key_enc`. Âm thanh nằm ở `brains/<mã>/meetings/`, ngoài vault và git. Không có
   bước nào ghi âm thanh chưa mã hoá ra đĩa: ffmpeg đọc qua ống dẫn hoặc tệp trong bộ nhớ (memfd) và trả
   kết quả qua ống dẫn. Giới hạn đã biết: máy chủ có swap thì hệ điều hành có thể đưa bộ nhớ ra swap.
4. **Tự xoá sau 30 ngày** (`EVE_MEETING_AUDIO_DAYS`), trừ cuộc họp chủ bấm "Giữ lại". Xoá là xoá cả tệp
   lẫn khoá. **Ghi âm không bao giờ có trong bản sao lưu**, nên bản sao lưu cũ không giữ lại thứ đã xoá.
   Cuộc họp trong thùng rác 30 ngày rồi xoá hẳn.
5. **Tách theo dự án.** Cuộc họp nằm ở "Họp chung" (mọi trợ lý dùng được) hoặc ở đúng một dự án. Chuyển nơi
   lưu là chuyển, không để lại bản sao. Xoá hẳn dự án thì cuộc họp của dự án cũng bị xoá.
6. **ffmpeg** (gói của Debian trong image) đổi mọi định dạng sang MP3 đơn kênh 64 kbit/s: phát được trên
   mọi trình duyệt, tua theo byte vì các khung bằng nhau. ffmpeg chạy như chương trình riêng, không nhận biến
   môi trường của Eve, chỉ mở giao thức `pipe`/`fd`, bị giới hạn 1 GB bộ nhớ, 30 phút CPU, không được ghi
   tệp, ưu tiên thấp. Cả máy chủ chỉ đổi một ghi âm một lúc. Loại tệp nhận biết bằng byte đầu, không theo đuôi.
7. **Màn hình khoá** không làm dừng ghi: phiên đã đăng nhập nhưng đang khoá chỉ được **gửi đoạn ghi âm**,
   không đọc được gì.
8. **Danh bạ thành viên** dùng chung, không phải tài khoản Eve. Email mã hoá trong `contact_enc`.
9. **Nhật ký bảo mật** ghi tạo, kết thúc, sửa, chuyển, xoá, khôi phục, tự xoá; không ghi tên cuộc họp, tên
   người hay nội dung.

## Hệ quả

- Image máy chủ lớn thêm do ffmpeg của Debian và thư viện của gói đó.
- Khôi phục từ bản sao lưu có lại danh sách cuộc họp nhưng không có ghi âm.
- Một cuộc họp 180 phút chiếm khoảng 86 MB sau khi đổi định dạng. Khi ổ dữ liệu còn dưới
  `EVE_MEETING_MIN_FREE_MB`, Eve từ chối cuộc họp mới; trang đang ghi giữ đoạn mới trong trình duyệt.
- Đóng trang giữa lúc ghi có thể mất tối đa vài giây cuối chưa kịp giao.
- Ghi âm cần HTTPS (hoặc localhost) và trình duyệt giữ trang mở; điện thoại nên để màn hình sáng.
