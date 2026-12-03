# Rà soát bảo mật độc lập M12: kênh WhatsApp (03/12/2026)

- Phạm vi: D2-19 phần 2, kênh WhatsApp qua WhatsApp Business Cloud API chính thức của Meta:
  - `eve.channels.whatsapp` (mới): xác minh webhook, kiểm chữ ký, đọc tin, gửi tin, Kiểm tra token;
  - `eve.channels.service`: đăng ký kênh;
  - hướng dẫn trên giao diện (`web/src/features/channels/i18n.ts`) và `docs/channels/huong-dan-kenh.md`.
- Căn cứ: ISO/IEC 27001:2022 A.5.15, A.8.20, A.8.24, A.8.26, A.8.28.
- Cách làm: một tác tử riêng, chỉ đọc, so với `messenger.py` (cùng nền tảng Meta). Kẻ tấn công
  giả định biết địa chỉ webhook nhưng không có App Secret. Các đường tấn công được rà: giả chữ ký,
  chèn đường dẫn qua Phone number ID, lộ token trong URL, lỗi hoặc log, phát lại tin, tin nhóm,
  tin tới số khác cùng ứng dụng Meta, thân yêu cầu dị dạng.

## Kết quả

Không có phát hiện mức cao hoặc trung bình. Chữ ký HMAC-SHA256 trên thân thô, so sánh thời gian
hằng; `hub.challenge` qua regex chặt; token chỉ ở header `Authorization`, không theo chuyển hướng;
Phone number ID chỉ nhận chữ số (5 đến 32) nên không chèn được đường dẫn; số người nhận nằm
trong thân JSON. Giới hạn kích thước thân và số yêu cầu mỗi IP dùng chung với các kênh khác.

| # | Mức | Phát hiện | Xử lý |
|---|-----|-----------|-------|
| 1 | Thấp | Bộ lọc số điện thoại mở khi xoá Phone number ID lúc kênh đang bật | Đã sửa: thiếu Phone number ID thì không đọc tin nào |
| 2 | Thấp | Tin nhóm (Cloud API Groups) không bị lọc | Đã sửa: bỏ tin có `group_id` |
| 3 | Thấp | Chống phát lại chỉ trong bộ nhớ, tin không có mã thì không kiểm trùng | Đã sửa: bỏ tin không có mã, không có hoặc sai `timestamp`, cũ hơn 24 giờ (bằng thời gian nhớ mã tin), nên khởi động lại không mở đường phát lại |
| 4 | Thông tin | Thân dị dạng (`entry`, `changes`, `messages` không phải danh sách) gây lỗi 500 | Đã sửa: bỏ qua phần không phải danh sách |
| 5 | Thông tin | Hướng dẫn ghi "3 giá trị" trong khi cần 4 | Đã sửa |
| 6 | Thông tin | Khoá định danh là Phone number ID: hai bộ não dùng chung một ứng dụng Meta với hai số khác nhau | Chấp nhận: mỗi bộ não kiểm đường dẫn riêng và lọc theo số của mình |

Rủi ro còn lại: R71 (token), R72, R73, R74 giữ nguyên đánh giá. Luật 24 giờ của WhatsApp: Eve chỉ
trả lời, không chủ động nhắn, nên không cần mẫu tin (template) đã duyệt.
