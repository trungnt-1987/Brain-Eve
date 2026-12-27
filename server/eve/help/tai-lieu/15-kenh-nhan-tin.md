# 15. Kênh nhắn tin: Telegram, Zalo, WhatsApp

Cách nối Eve với các ứng dụng nhắn tin để trò chuyện với Eve bên ngoài trình duyệt (cho chủ sở hữu): Telegram, Zalo cá nhân, Zalo OA, Zalo Bot, Messenger, WhatsApp, cùng mã ghép và những giới hạn. Phiên bản áp dụng: v0.1.35. Từ khoá: Kênh nhắn tin, Telegram, Zalo cá nhân, Zalo OA, Zalo Bot, Messenger, WhatsApp, mã ghép, /pair, Kết nối nhanh, webhook, polling, tài khoản chủ.

## Nguyên tắc chung

### Kênh nhắn tin của Eve là gì, ai nhắn được?
Từ khoá: Kênh nhắn tin, nhắn Eve qua Telegram, tài khoản chủ, mã ghép, người lạ nhắn bot, kênh nào hỗ trợ.
Kết nối > Kênh nhắn tin cho nói chuyện với Eve qua Telegram, Zalo cá nhân, Zalo OA, Zalo Bot và WhatsApp. Mỗi kênh có một thẻ (chấm màu là trạng thái). Eve chỉ trả lời chủ tài khoản đã ghép đôi: bấm Lấy mã ghép, rồi gửi /pair <mã> cho bot trong 10 phút; gửi sai mã thì bot im lặng, người lạ nhắn bot không được trả lời. Token dán vào ô chỉ-ghi, lưu mã hoá, chỉ hiện 4 ký tự cuối, cần mật khẩu hoặc PIN. Qua kênh, Eve chỉ dùng công cụ mức Chỉ đọc (kênh không có hộp xác nhận). Muốn bot trả lời khách (Telegram, Zalo cá nhân, Messenger) thì xem Chatbot (tệp 14).

### Kênh nào cần địa chỉ công khai, kênh nào không?
Từ khoá: webhook, polling, EVE_PUBLIC_URL, kênh nào cần HTTPS, Telegram không cần tên miền, Zalo OA cần HTTPS.
Telegram luôn tự hỏi Telegram xem có tin mới (polling, chỉ gọi ra ngoài), có hay không có địa chỉ công khai cũng vậy, không cần webhook (từ v0.1.22, giống cách bot Telegram phổ biến vẫn làm). Từ v0.1.34, tin gửi trong lúc Eve khởi động lại hoặc cập nhật vẫn được trả lời khi Eve chạy lại; tin cũ hơn 6 giờ thì Eve chỉ báo số tin, không làm theo từng tin. Tin gửi lúc kênh đang tắt thì bỏ. Zalo Bot tự hỏi tin mới khi chưa có địa chỉ công khai. Mỗi token bot Telegram chỉ một chương trình được lấy tin: nếu chương trình khác cũng dùng token đó thì Telegram báo lỗi 409, hãy tạo bot riêng cho Eve. Zalo OA, Messenger và WhatsApp chỉ nhận tin qua webhook nên cần địa chỉ HTTPS công khai (dùng Truy cập từ xa, tệp 05; kiểu Tên miền riêng ổn định hơn vì địa chỉ ngẫu nhiên đổi khi khởi động lại). Zalo cá nhân dùng cách riêng (QR). Từ v0.1.0 Eve tự dùng địa chỉ của Truy cập từ xa cho các kênh, không cần đặt EVE_PUBLIC_URL.

## Từng kênh

### Cách kết nối Telegram?
Từ khoá: Telegram, @BotFather, newbot, token bot, Lưu và bật kênh, /pair, /new, /help, mã bot sai định dạng, thiếu phần số trước dấu hai chấm, bot chưa kết nối.
Trên Telegram chat với @BotFather > /newbot > đặt tên > nhận token (dạng 123456789:AAxxxx, gồm cả phần số trước dấu hai chấm). Từ v0.1.24 Eve kiểm tra dạng này khi lưu: mã thiếu phần số bị từ chối, nút Lấy mã ghép không cấp mã khi bot chưa kết nối được Telegram và thẻ kênh hiện lý do khi bot không nhận được tin. Ở Eve: Kết nối > Kênh nhắn tin > thẻ Telegram > dán token vào ô Mã bot > Lưu và bật kênh. Bấm Lấy mã ghép rồi gửi /pair <mã> cho bot trong 10 phút; bot trả lời "Đã ghép tài khoản này với Eve". Thử nhắn "Xin chào"; /new bắt đầu hội thoại mới, /help xem hướng dẫn. Đây là kênh dễ nhất và nên thử trước. Muốn dùng làm chatbot cho khách thì tạo một bot Telegram khác (tệp 14). Từ v0.1.1, Eve từ chối lưu token của một bot đang được Chatbot dùng (ở bất kỳ Bộ não nào) và báo bot đó đang dùng ở đâu.

### Cách kết nối Zalo cá nhân và rủi ro?
Từ khoá: Zalo cá nhân, mã QR, tài khoản Zalo phụ, rủi ro, sidecar, API chưa chính thức, khoá tài khoản.
Từ v0.1.0 không cần cài gì thêm: bật kênh Zalo cá nhân, Eve hiện ngay mã QR (nếu chưa có tài khoản nào đang đăng nhập), quét bằng Zalo trên điện thoại. Đóng mã QR khi chưa quét, hoặc xoá tài khoản cuối cùng, thì kênh tự tắt. Có thể thêm nhiều tài khoản (Thêm tài khoản, đặt Tên gợi nhớ, bấm "Tôi hiểu rủi ro, hiện mã QR"); một tài khoản mang nhãn "Chat với Eve" (Dùng để chat với Eve). Rủi ro: Eve dùng thư viện chưa chính thức, Zalo có thể khoá tài khoản; chỉ dùng tài khoản Zalo phụ, không spam hay vi phạm điều khoản. Eve đọc được tin các tài khoản trong 30 ngày (mã hoá, tự xoá) và có công cụ gửi tin, tìm kiếm; chỉ gửi được trong chat web ở cuộc trò chuyện đặt Toàn quyền và chạy ngay không hỏi lại. Phiên hết hạn thì bấm Đăng nhập lại trên dòng tài khoản. Mất mạng hoặc kết nối tới Zalo bị đứt (từ v0.1.34) thì Eve tự nối lại bằng phiên đã lưu, giãn dần từ 10 giây đến 15 phút một lần, không cần quét lại mã.

### Cách kết nối Zalo OA (Official Account)?
Từ khoá: Zalo OA, Official Account, Zalo for Developers, Kết nối với Zalo, App ID, OA secret key, Callback URL.
Cần OA đã xác thực và ứng dụng trên Zalo for Developers liên kết với OA, cùng địa chỉ HTTPS công khai. Từ v0.1.0 dùng nút đăng nhập: Kênh nhắn tin > Zalo OA > Kết nối nhanh: chép Địa chỉ quay lại dán vào ứng dụng Zalo (Official Account Callback URL); dán Địa chỉ webhook vào mục Webhook của ứng dụng Zalo, bật sự kiện user_send_text và chép OA Secret Key; nhập App ID, App secret key, OA secret key, bấm Kết nối với Zalo, nhập mật khẩu hoặc PIN, cho phép trên trang Zalo, rồi Lưu kết nối. Eve tự làm mới token. Cuối cùng Lấy mã ghép và nhắn /pair <mã> vào OA. Chưa kiểm chứng với tài khoản OA thật trong quá trình thử nghiệm.

### Messenger có còn là kênh của chủ không?
Từ khoá: Messenger kênh của chủ, Dùng làm kênh của chủ, gỡ kênh Messenger, Fanpage chỉ cho Chatbot.
Không. Từ v0.1.14 Eve không còn kênh Messenger riêng để chủ nhắn với Eve; Fanpage Facebook chỉ dùng cho Chatbot trả lời khách (kết nối ở Kết nối MCP > Thư viện MCP > Kết nối Meta, tệp 24) và cho công cụ Fanpage trong Trò chuyện cùng Eve. Muốn nhắn với Eve ngoài trình duyệt, dùng Telegram, Zalo cá nhân, Zalo OA, Zalo Bot hoặc WhatsApp.

### Cách kết nối WhatsApp và Zalo Bot?
Từ khoá: WhatsApp Business Cloud, Phone number ID, verify token, Zalo Bot Platform, Bot Token, 24 giờ, chưa thử.
WhatsApp dùng API chính thức WhatsApp Business Cloud của Meta: cần Meta App có sản phẩm WhatsApp và một số WhatsApp Business (số thử nghiệm Meta cấp cũng được); cấu hình verify token, Phone number ID, access token vĩnh viễn, App Secret, bật kênh, kiểm tra token và đăng ký webhook; chỉ đọc tin chữ trong chat riêng và chỉ được trả lời tự do trong 24 giờ sau tin cuối của chủ. Zalo Bot: tạo bot ở Zalo Bot Platform lấy Bot Token, dán vào thẻ Zalo Bot, Lưu và bật kênh, lấy mã ghép. Cả hai chưa được thử nghiệm với tài khoản thật nên có thể cần điều chỉnh; không nên hứa là hoạt động hoàn hảo. Chi tiết từng bước nằm trong tài liệu kênh của kho GitHub.

### Cho một Trợ lý trả lời kênh thay Eve thì làm sao?
Từ khoá: Trợ lý trả lời kênh này, trợ lý trả lời Telegram, trợ lý trả lời Zalo, đổi người trả lời kênh.
Mở thẻ kênh, ô "Trợ lý trả lời kênh này" chọn một Trợ lý của bộ não đang dùng (mặc định là Eve). Tin của chủ qua kênh đó chạy với vai, tài liệu, bài học và Model của Trợ lý, có hiệu lực từ tin kế tiếp và mở cuộc trò chuyện mới. Lịch sử nằm ở trang Trợ lý, tiêu đề ghi tên kênh. Công cụ vẫn theo mức quyền của kênh, không rộng hơn. Trợ lý bị xoá thì Eve trả lời lại và báo một lần. Đây là kênh của chủ; bot trả lời khách nằm ở trang Chatbot. Nếu Model của Trợ lý không hỗ trợ công cụ, Eve tự tìm các đoạn wiki khớp với câu hỏi và đưa sẵn cho Trợ lý đọc. Lời dặn kiểu "từ giờ hãy..." gửi qua kênh không được Trợ lý ghi nhớ (tin qua kênh được coi là nội dung từ ngoài); muốn dặn lâu dài thì dặn ở trang Trợ lý.

## Vận hành và sự cố

### Kênh không trả lời hoặc cần đổi, tạm tắt, gỡ ghép thì làm sao?
Từ khoá: kênh không trả lời, tạm tắt kênh, gỡ ghép tài khoản, Đổi đường dẫn webhook, mất điện thoại, đổi token bot, Kiểm tra token, Gửi tin thử.
Mở thẻ kênh: dòng trạng thái cho biết việc cần làm tiếp (thiếu token, chưa ghép...); bấm Kiểm tra token hoặc Gửi tin thử. Tắt bằng công tắc Bật kênh. Mất điện thoại hoặc nghi bị chiếm: xoá tài khoản chủ đã ghép rồi ghép lại. Nghi lộ địa chỉ webhook: Đổi đường dẫn rồi đăng ký lại. Đổi token: nhập token mới. Nhiều tin từ người lạ gửi tới bot thì kiểm tra xem token có bị lộ không. Mặc định tối đa 20 tin mỗi phút mỗi kênh, trả lời quá 180 giây thì dừng. Người quản trị còn lệnh eve channel list và eve channel enable/disable/pair/unpair (tệp 21).

### Máy chủ MCP (Kết nối > Kết nối MCP) khác kênh nhắn tin thế nào?
Từ khoá: Kết nối MCP, Thư viện MCP, GitHub MCP, Notion, Google Drive MCP, Nhập token key, Đăng nhập OAuth.
Kết nối MCP thêm công cụ và nguồn dữ liệu cho Eve (GitHub, Google Drive, Notion...), khác kênh nhắn tin vốn là nơi người dùng trò chuyện với Eve. Màn có hai thẻ: Đang kết nối (trạng thái sẵn sàng, chưa kết nối, lỗi, cần đăng nhập) và Thư viện MCP (danh mục dựng sẵn theo nhóm, cách đăng nhập: không cần, nhập token key hoặc OAuth) kèm Tự thêm máy chủ. Thêm kết nối có token cần mật khẩu hoặc PIN; mỗi công cụ MCP có mức quyền riêng (xem tệp 11).

### Khung GitHub ở trang Kết nối dùng để làm gì, kết nối thế nào?
Từ khoá: Kết nối GitHub, Đăng nhập GitHub bằng mã, Eve Brain, Repository GitHub, token GitHub, Chọn repository cho Eve Brain, mã ngắn.
Kết nối GitHub một lần dùng chung cho Sao lưu lên GitHub và cho dòng Repository GitHub trong menu "+" của chat (Eve tải một bản sao chỉ-đọc rồi đọc; không ghi gì lên GitHub). Có hai cách: dán một token (nên là Fine-grained token chỉ quyền đọc Contents, có hạn dùng), hoặc bấm Đăng nhập GitHub bằng mã: nhập mật khẩu hoặc PIN, Eve hiện một mã ngắn, mở trang github.com/login/device, nhập mã và cho phép ứng dụng GitHub "Eve Brain"; sau đó bấm liên kết Chọn repository cho Eve Brain để chọn repository ứng dụng được thấy. Lưu, thay hay ngắt token đều hỏi mật khẩu hoặc PIN và token không bao giờ hiện lại.
