# 20. Giới hạn, tính năng sắp có và chưa có

Những điều Eve chưa làm được hoặc chưa kiểm chứng, những thay đổi của bản v0.4.0 so với v0.0.3, và cách nói về tính năng chưa phát hành. Phiên bản áp dụng: v0.4.0. Từ khoá: sắp có, chưa có, giới hạn, hạn chế, v0.4.0, v0.5.0, giao diện mới, lộ trình, roadmap, chưa kiểm chứng, thử nghiệm, tính năng mới.

NGUYÊN TẮC: không hứa ngày phát hành. Chỉ nói điều đã có trong bản người dùng đang chạy. Với tính năng "sắp có", nói rõ là chưa có và không có ngày cụ thể. Nếu người dùng cần gấp, gợi ý mở Issue trên kho GitHub để nêu nhu cầu.

## Giới hạn hiện tại

### Những gì Eve chưa làm được hoặc chưa kiểm chứng thật?
Từ khoá: giới hạn, chưa làm được, chưa kiểm thử, OneDrive, Synology, WhatsApp, Zalo OA, Zalo Bot, Messenger chatbot, đa người dùng.
Một số điểm cần nói rõ: (1) Eve là một chủ sở hữu mỗi bản cài, không phải hệ thống nhiều người dùng. (2) Chatbot cho khách chỉ có Telegram và Zalo cá nhân; Messenger, Zalo OA, Zalo Bot, WhatsApp hiện chỉ là kênh để chủ nhắn với Eve. (3) OneDrive đang ẩn và chưa thử nghiệm thật; Synology ghi là đang phát triển. (4) WhatsApp, Zalo Bot, Zalo OA, Messenger viết theo tài liệu nền tảng nhưng chưa được thử với tài khoản thật đầy đủ, nên có thể phát sinh lỗi. (5) Zalo cá nhân dùng API không chính thức, có rủi ro khoá tài khoản. (6) Đăng nhập ChatGPT và Claude bằng gói là cách phụ thuộc chính sách của nhà cung cấp, có thể thay đổi. (7) Chưa có ứng dụng điện thoại gốc; dùng web hoặc cài PWA. (8) Chưa có bản cài cho Windows hay macOS chạy trực tiếp: cần Ubuntu (có thể trong máy ảo).

### Eve đang ở giai đoạn thử nghiệm nghĩa là gì?
Từ khoá: thử nghiệm, beta, ổn định, dữ liệu quan trọng, báo lỗi, Issues.
Eve ở các bản 0.x: giao diện, cách cài và một số dữ liệu vẫn có thể thay đổi giữa các bản. Nên dùng cho thử nghiệm và việc không quá nhạy cảm, luôn có sao lưu và Tệp khoá khôi phục. Gặp lỗi: mô tả bước làm, bản đang chạy, thông báo nguyên văn (không kèm mật khẩu, khoá, token, ảnh chụp có thông tin riêng) và mở Issue tại kho GitHub trungnt-1987/Brain-Eve; lỗ hổng bảo mật thì báo riêng qua mục Security > Report a vulnerability.

## Bản v0.4.0 so với v0.0.3

### Bản v0.4.0 có gì mới so với v0.0.3?
Từ khoá: v0.4.0 có gì mới, thay đổi, nâng cấp, so sánh v0.0.3, tính năng mới v0.4.0.
Các thay đổi chính: Truy cập từ xa bật trên giao diện (kiểu Nhanh hoặc Tên miền riêng); Claude Code luôn có sẵn, không cần EVE_EXTRAS; Zalo cá nhân không cần cài tập lệnh, chỉ bật, tích rủi ro và quét QR; Zalo OA và Messenger kết nối bằng nút đăng nhập; tìm kiếm web DuckDuckGo bật sẵn; trình cập nhật tự cập nhật sau mỗi lần cập nhật thành công; nút Cập nhật ngay cạnh Kiểm tra lại; Lịch sử phiên bản dạng dòng thời gian; nút Phê duyệt cạnh chuông; bộ cài một lệnh ghim khoá ký bản phát hành; bỏ lời nhắc "chưa có token dự phòng"; sao lưu thủ công không bị cảnh báo giả. Máy cài từ v0.0.3 trở về trước cần chép trình cập nhật một lần cuối (xem tệp 04).

### Phần nào của v0.4.0 người dùng cần chú ý khi nâng cấp?
Từ khoá: nâng cấp v0.0.3 lên v0.4.0, build lâu hơn, dung lượng, container tunnel, zalo-personal, tự chép đăng nhập Zalo.
Lần build đầu lâu hơn và nặng hơn vì ảnh Eve có thêm Claude Code (khoảng 430 MB), build thêm container zalo-personal và container tunnel (khoảng 80 MB, nằm chờ khi chưa bật Truy cập từ xa). Máy đã cài Zalo cá nhân bằng tập lệnh cũ thì lần chạy đầu Eve tự chép đăng nhập cũ sang nơi mới, không phải quét QR lại. Nên kiểm tra đĩa trống và RAM trước, và sao lưu. Chi tiết ở tệp 04.

## Sắp có và chưa có

### Giao diện mới (redesign) bao giờ có?
Từ khoá: giao diện mới, redesign, UI/UX, thiết kế lại, v0.5.0, khi nào ra, giao diện đẹp hơn.
Giao diện mới (thiết kế lại toàn bộ bằng công cụ UI/UX) được dự kiến ở bản v0.5.0, sau v0.4.0. Không có ngày cụ thể và chatbot không được hứa ngày. Giao diện hiện tại vẫn đầy đủ chức năng; nội dung hướng dẫn sẽ được cập nhật khi giao diện mới ra.

### Những dòng "Sắp có" trong menu "+" của ô chat là gì?
Từ khoá: Sắp có, menu cộng, tính năng chưa có, dòng mờ, coming soon.
Menu "+" cạnh ô nhắn có vài dòng mờ ghi "Sắp có": đó là tính năng của các bản sau, bấm vào chưa dùng được. Nếu bản người dùng đang chạy đã bỏ chữ "Sắp có" ở dòng nào thì dòng đó đã dùng được. Chatbot không nên mô tả chi tiết tính năng chưa có trên giao diện; chỉ nói là chưa có và không có ngày.

### Còn những việc nào đang làm thêm cho Eve?
Từ khoá: lộ trình, đang phát triển, kế hoạch, roadmap, sẽ có, tính năng tới.
Tại thời điểm viết, các hạng mục đang được hoàn thiện hoặc cân nhắc (không cam kết ngày): lệnh cập nhật một chạm cho máy cài cũ, mặc định RAM thân thiện với máy nhỏ, nhập Client ID Google ngay trên giao diện sao lưu, thêm một số mục của Team (emoji chủ trợ lý, chia sẻ, GitHub, thống kê dùng), hoàn thiện các dòng "Sắp có" trong menu "+", giao diện mới ở v0.5.0. Người dùng nên xem CHANGELOG.md và trang Phát hành trên GitHub để biết điều gì đã thực sự có trong bản mình đang chạy.

### Làm sao biết một tính năng mình hỏi đã có trong bản mình chưa?
Từ khoá: có tính năng này chưa, kiểm tra tính năng, CHANGELOG, Releases GitHub, Cập nhật, Có gì mới.
Cách kiểm tra: mở Cài đặt hệ thống > Cập nhật > Lịch sử phiên bản (mỗi bản có phần thay đổi); xem dòng phiên bản ở chân thanh bên; đọc CHANGELOG.md hoặc trang Releases trong kho GitHub trungnt-1987/Brain-Eve. Nếu tính năng không có trong tài liệu này, trả lời "mình không chắc tính năng này đã có chưa" thay vì đoán.
