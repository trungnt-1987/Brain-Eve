# 14. Chatbot trả lời khách (Telegram, Zalo cá nhân, Messenger, Instagram và Threads)

Chatbot là bot trả lời người ngoài (khách hàng, nhóm đại lý, học viên) bằng giọng của một Cộng sự, trên Telegram, Zalo cá nhân và Messenger (Page Facebook). Phiên bản áp dụng: v0.1.5. Từ khoá: Chatbot, bot trả lời khách, Hội thoại, Bot, Kênh, Thống kê, Giờ trực, Bot bí, Chờ cho phép, tiếp quản, A.I. soạn tôi duyệt, Bộ phán xử, Được ghi, Toàn quyền, chatbot/<tên-bot>.

QUAN TRỌNG: Chatbot (bot trả lời khách) hỗ trợ Telegram, Zalo cá nhân và Messenger (từ v0.1.0); từ v0.1.3 thêm bình luận dưới bài viết Facebook, tin nhắn và bình luận Instagram, bình luận Threads (tệp 24). Zalo OA, Zalo Bot và WhatsApp trong Eve chỉ là kênh để chủ sở hữu trò chuyện với Eve (tệp 15), chưa là kênh chatbot cho khách. Kênh Messenger cho khách mới có từ v0.1.0 và chưa được thử với một Page thật: khi người dùng hỏi, nói rõ điều này.

## Tổng quan

### Chatbot của Eve là gì, dùng cho ai?
Từ khoá: Chatbot là gì, bot cho khách, trả lời khách tự động, chăm sóc khách hàng, đại lý, học viên, Chatbot Eve.
Chatbot là bot trả lời người ngoài (khách hàng, nhóm đại lý, học viên) trên Telegram, Zalo cá nhân và Messenger, nói bằng vai trò của một Cộng sự. Bot chỉ đọc tài liệu của Cộng sự đó cùng thư mục riêng của bot, không đọc ghi chú khác trong bộ não. Mở ở thanh bên > Công việc & học tập > Chatbot (chỉ chủ sở hữu). Trang có bốn thẻ: Hội thoại, Bot, Kênh, Thống kê. Đây không phải dịch vụ tổng đài: bot trả lời dựa trên tài liệu bạn cung cấp và Model bạn kết nối.

### Cần chuẩn bị gì trước khi tạo chatbot?
Từ khoá: chuẩn bị chatbot, tạo Cộng sự cho bot, @BotFather, token Telegram, Group Privacy, đăng nhập Zalo cho chatbot.
Năm bước: (1) Tạo hoặc chọn một Cộng sự (vai trò, cách nói chuyện) và thêm tài liệu khách cần biết (bảng giá, chính sách). (2) Telegram: tạo một bot mới ở @BotFather (khác bot dùng để nói chuyện với Eve); muốn bot đọc tin trong nhóm thì Bot Settings > Group Privacy > Turn off. (3) Thẻ Kênh > Thêm bot Telegram: dán token, bấm Thêm (Eve kiểm tra và cất vào kho bí mật). (4) Zalo: đăng nhập tài khoản Zalo ở Kênh nhắn tin > Zalo cá nhân trước, rồi thẻ Kênh > Thêm tài khoản Zalo cá nhân. (5) Messenger: xem mục "Tôi muốn dùng chatbot trên Messenger..." ở cuối tệp này. Một tài khoản chỉ phục vụ một bot. Một bot Telegram chỉ dùng cho một việc: bot đã là kênh Telegram của chủ ở bất kỳ Bộ não nào thì không thêm làm bot khách được, và ngược lại (từ v0.1.1 Eve kiểm tra cả hai chiều và báo bot đang dùng ở đâu).

### Tạo bot và các tuỳ chọn quan trọng?
Từ khoá: Tạo bot, Tên bot, Ai được bot trả lời, Giờ trực, Bật bot, Chờ khách gõ xong, hồ sơ khách, Nhường khi chủ tự nhắn.
Thẻ Bot > Tạo bot: Tên bot (khách thấy), Cộng sự (bot nói theo vai của Cộng sự này), Trả lời trên kênh, Ai được bot trả lời (mặc định: mọi chat riêng và các nhóm được cho phép; hoặc chỉ người và nhóm được cho phép; hoặc mọi cuộc chat kể cả nhóm, cần xác nhận rủi ro), Trong nhóm bot nói khi (được gọi tên hoặc tag; mọi tin; hoặc Tự đánh giá), Giờ trực (ngoài giờ bot im), Nhường khi chủ tài khoản tự nhắn tay (Zalo, mặc định 10 phút; ở Messenger bot nhường khi nhân viên tự trả lời trong hộp thư của Page), Chờ khách gõ xong, Ghi hồ sơ ngắn cho mỗi khách. Bot mới luôn tắt; thử xong mới bấm Bật bot. Ô "Dùng tài liệu hướng dẫn Eve để trả lời" tắt mặc định: bot khách không đọc tài liệu hướng dẫn này; chủ chỉ nên bật cho chatbot hỗ trợ khách hàng của chính sản phẩm Eve, vì tài liệu có nội dung cài đặt và quản trị.

### Các mức quyền của chatbot khác nhau thế nào, nên chọn mức nào?
Từ khoá: mức quyền bot, Chỉ đọc, Đọc tài liệu, Được ghi, Toàn quyền, xác nhận rủi ro, ghi chép đơn hàng.
Chỉ đọc: bot trả lời bằng đoạn tài liệu Eve tra sẵn. Đọc tài liệu: bot tự tìm và mở tài liệu của bot. Được ghi: như trên, thêm lưu ghi chép cho chủ (đơn hàng, yêu cầu khách để lại) vào chatbot/<tên-bot>/ghi-chep/. Toàn quyền: mọi công cụ khác (tạo việc, lời nhắc, ghi chú ngoài thư mục bot, gửi ra ngoài, MCP) đều chờ duyệt ở nút Phê duyệt (tối đa 20 việc chờ cùng lúc mỗi bot, quá 3 ngày tự hết hạn). Gợi ý: bắt đầu bằng Đọc tài liệu cho bot hỏi đáp; chỉ nâng quyền khi thật cần, vì bot trả lời người ngoài thay mặt chủ. Người dùng tự quyết.

## Tài liệu và vận hành

### Tài liệu cho bot đặt ở đâu và ai thấy?
Từ khoá: tài liệu của bot, thư mục chatbot, rieng-theo-nhom, ghi-chep, README, tài liệu của Cộng sự, mã chat, /id.
Có các nguồn: tài liệu của Cộng sự (mọi khách của bot thấy), thư mục chatbot/<tên-bot>/ (Eve tạo sẵn, có README.md; mọi khách thấy), chatbot/<tên-bot>/rieng-theo-nhom/<mã chat>/ (chỉ cuộc chat có mã đó, ví dụ bảng giá sỉ cho nhóm đại lý; tên thư mục phải viết đúng), chatbot/<tên-bot>/ghi-chep/ (ghi chép bot lưu cho chủ, không dùng để trả lời). Mã chat nhóm Telegram: gõ /id trong nhóm; mã chat Zalo xem ở mục Chờ cho phép. Tệp .md hoặc .txt nên chia thành khối ngắn, mỗi khối có tiêu đề rõ để bot tra cứu chính xác.

### Mỗi ngày cần làm gì để bot trả lời tốt hơn?
Từ khoá: Bot bí, Chờ cho phép, Thử bot, Đã xử lý, bổ sung tài liệu, câu khách hỏi mà bot không biết.
Trên thẻ bot có ba mục: Chờ cho phép (nhóm hoặc người vừa gọi bot: Cho phép hoặc Bỏ qua), Bot bí (câu khách hỏi mà tài liệu chưa có: bổ sung vào thư mục bot rồi bấm Đã xử lý), Thử (gõ câu khách có thể hỏi để xem bot trả lời và tài liệu đã dùng, không gửi gì cho ai). Kiểm tra Thống kê (hôm nay, 7 hoặc 30 ngày) để xem lượng tin, thời gian khách chờ và số chat đang cần người.

### Tôi có thể can thiệp vào cuộc chat của khách thế nào?
Từ khoá: Hội thoại, Cần bạn, tiếp quản, A.I. soạn tôi duyệt, Tôi trả lời, Chặn, Bot học câu này, Chỉ dặn cho khách này.
Thẻ Hội thoại gom mọi cuộc chat: Tất cả, Cần bạn (khách đang chờ mà chưa ai trả lời), A.I. xử lý, Bạn xử lý; nút Phân loại lọc theo thẻ phân loại (giống Zalo, quản lý thẻ ở cuối menu Phân loại). Từ v0.1.5 nhóm Zalo hiện tên nhóm thay vì số id, và danh sách hiện ảnh đại diện thật của nhóm và của khách trên Zalo. Trong một cuộc chat chọn A.I. tự trả lời, A.I. soạn tôi duyệt (A.I. viết sẵn, bạn Gửi, Bỏ hoặc Viết lại) hoặc Tôi trả lời. Gõ tay gửi ở chat bot đang tự trả lời là tiếp quản: bot im ở đó tới khi bạn chọn lại A.I. Nút thẻ dưới tên cuộc chat gắn thẻ phân loại; menu "⋯" có Ghim, Ẩn, Chặn, Xuất JSON, Xoá mọi dữ liệu của khách. Tin đã ghim hiện ở đầu khung hội thoại. Bảng bên phải (nút ẩn/hiện ở góc) có tab Ghi chú (ghi chú riêng, Bàn với Cộng sự) và tab Thông tin: Tên lấy từ Zalo; rê chuột vào vùng Xưng hô đến Hồ sơ rồi bấm biểu tượng bút để sửa Xưng hô, số điện thoại, email và Hồ sơ của khách (chat riêng). Bot đọc Tên, Xưng hô và Hồ sơ khi trả lời khách đó; Xưng hô do chủ đặt thì bot không ghi đè. Khi gửi câu A.I. soạn, dấu "Bot học câu này" lưu câu đó để bot dùng sau.

### Bộ phán xử nhóm là gì?
Từ khoá: Bộ phán xử, Tự đánh giá, bot im hay nói trong nhóm, ngưỡng, độ hăng hái, Đúng Sai, chủ bot.
Khi bot ở chế độ Tự đánh giá trong nhóm, mỗi tin qua Bộ phán xử để quyết bot nên nói hay im (câu trả lời vẫn do Cộng sự viết). Tin gọi tên hoặc tag bot là chắc chắn gọi; tin quá ngắn hoặc chuyện riêng thì bot im; tin đáng cân nhắc được Model nền cho điểm 0 đến 1, đạt ngưỡng (mặc định 0,60) thì bot nói sau 20 giây nếu chưa ai nói. Lỗi gì thì bot im cho an toàn. Bot học dần từ phản ứng trong nhóm và nút Đúng/Sai của chủ; bảng Bộ phán xử cho xem từng lần cân nhắc, đổi hoặc Hoàn lại. Mỗi lần cân nhắc dùng thêm lượt Model nền.

## An toàn và dữ liệu khách

### Chatbot có an toàn không, cần lưu ý gì khi dùng cho khách?
Từ khoá: an toàn chatbot, người ngoài lừa bot, Zalo cá nhân rủi ro, tài khoản phụ, báo khách là bot, dữ liệu khách mã hoá, xoá dữ liệu khách.
Bot trả lời người ngoài thay mặt tài khoản của bạn, người ngoài có thể cố lừa bot; vì vậy bot không đọc ghi chú khác, không tự gửi ra ngoài, mọi việc ngoài phạm vi phải qua Phê duyệt, lời nhắn trong chat không bao giờ duyệt thay chủ. Tin nhắn, hồ sơ khách, ghi chú được mã hoá trong cơ sở dữ liệu của bộ não. Xoá bot thì hội thoại vẫn còn (chỉ ghi lại); xoá kênh là xoá mọi hội thoại và hồ sơ khách của kênh đó. Zalo cá nhân dùng API không chính thức: nên dùng tài khoản phụ, không spam, và báo cho khách biết đang nói chuyện với bot. Một chat nhận quá 60 câu trả lời của bot trong một giờ thì bot tạm dừng ở chat đó. Cần tuân thủ quy định bảo vệ dữ liệu cá nhân nơi bạn hoạt động.

### Chatbot dùng Model nào và chi phí ra sao?
Từ khoá: Model chatbot, chi phí chatbot, nhiều khách cùng lúc, hạn mức, Model nền cho bot.
Bot dùng Model theo cấu hình của Cộng sự được chọn (hoặc theo Thứ tự dùng ở Models AI). Mỗi câu khách hỏi là một lượt gọi Model nên chi phí tăng theo lượng khách. Với nhiều khách, khoá API (tính theo lượng dùng, tách bạch) thường hợp lý hơn gói thuê bao cá nhân; Model nhẹ đủ cho câu hỏi đơn giản. Chỉ là gợi ý; người dùng tự quyết theo ngân sách và điều khoản của nhà cung cấp (xem tệp 06).

### Tôi muốn dùng chatbot trên Messenger hoặc Zalo OA thì sao?
Từ khoá: chatbot Messenger, chatbot Zalo OA, bot khách Facebook, Zalo OA cho khách, kênh chatbot hỗ trợ.
Messenger dùng được cho chatbot khách từ v0.1.0: một Page Facebook trả lời tin nhắn riêng qua webhook của Meta. Từ v0.1.3 nên kết nối bằng nút: Kết nối MCP > Thư viện MCP > Kết nối Meta > Đăng nhập Facebook, rồi Chatbot > Kênh > Thêm Fanpage đã kết nối; Eve tự đăng ký webhook (các bước ở tệp 24). Cách nhập tay vẫn dùng được: (1) Eve phải truy cập được từ internet (ví dụ bật Truy cập từ xa), dùng một Page khác Page đang nói chuyện với Eve; (2) thẻ Kênh > Thêm Page Messenger hiện Địa chỉ gọi lại (Callback URL) và Mã xác minh (Verify token); (3) trong Meta for Developers, ứng dụng của người dùng, mục Messenger > Webhooks: dán hai giá trị đó và đăng ký các sự kiện messages, messaging_postbacks, message_echoes, feed; (4) quay lại form, dán Page access token và App secret (chỉ ghi, không hiện lại) rồi bấm Thêm. Giới hạn: bot chỉ trả lời tin nhắn riêng bằng chữ thường (không định dạng) trong 24 giờ sau tin cuối của khách (quy định của Meta); bình luận dưới bài viết và Instagram có từ v0.1.3; chưa hỗ trợ nút bấm hay mẫu tin, và bot không gửi tệp. Khi ứng dụng Meta chưa được duyệt quyền pages_messaging, chỉ người trong nhóm của ứng dụng nhận được trả lời. Khi nhân viên tự trả lời trong hộp thư của Page, bot nhường cuộc chat đó. Chưa thử với Page thật: nên nói rõ với người dùng. Zalo OA, Zalo Bot và WhatsApp trong Eve vẫn chỉ là kênh để chủ sở hữu nhắn với Eve (Eve chỉ trả lời tài khoản chủ đã ghép), chưa là kênh chatbot cho khách; không hứa ngày, người dùng có thể theo dõi bản phát hành mới ở mục Sắp có (tệp 20) hoặc báo nhu cầu ở mục Issues của kho GitHub.
