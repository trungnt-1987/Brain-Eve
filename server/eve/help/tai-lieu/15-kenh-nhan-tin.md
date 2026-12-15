# 15. Kênh nhắn tin: Telegram, Zalo, Messenger, WhatsApp

Cách nối Eve với các ứng dụng nhắn tin để trò chuyện với Eve bên ngoài trình duyệt (cho chủ sở hữu): Telegram, Zalo cá nhân, Zalo OA, Zalo Bot, Messenger, WhatsApp, cùng mã ghép và những giới hạn. Phiên bản áp dụng: v0.1.11. Từ khoá: Kênh nhắn tin, Telegram, Zalo cá nhân, Zalo OA, Zalo Bot, Messenger, WhatsApp, mã ghép, /pair, Kết nối nhanh, webhook, polling, tài khoản chủ.

## Nguyên tắc chung

### Kênh nhắn tin của Eve là gì, ai nhắn được?
Từ khoá: Kênh nhắn tin, nhắn Eve qua Telegram, tài khoản chủ, mã ghép, người lạ nhắn bot, kênh nào hỗ trợ.
Kết nối > Kênh nhắn tin cho nói chuyện với Eve qua Telegram, Zalo cá nhân, Zalo OA, Zalo Bot, Messenger và WhatsApp. Mỗi kênh có một thẻ (chấm màu là trạng thái). Eve chỉ trả lời chủ tài khoản đã ghép đôi: bấm Lấy mã ghép, rồi gửi /pair <mã> cho bot trong 10 phút; gửi sai mã thì bot im lặng, người lạ nhắn bot không được trả lời. Token dán vào ô chỉ-ghi, lưu mã hoá, chỉ hiện 4 ký tự cuối, cần mật khẩu hoặc PIN. Qua kênh, Eve chỉ dùng công cụ mức Chỉ đọc (kênh không có hộp xác nhận). Muốn bot trả lời khách (Telegram, Zalo cá nhân, Messenger) thì xem Chatbot (tệp 14).

### Kênh nào cần địa chỉ công khai, kênh nào không?
Từ khoá: webhook, polling, EVE_PUBLIC_URL, kênh nào cần HTTPS, Telegram không cần tên miền, Messenger cần HTTPS.
Telegram và Zalo Bot dùng được khi chưa có địa chỉ công khai: Eve tự hỏi nền tảng xem có tin mới (polling, chỉ gọi ra ngoài). Zalo OA, Messenger và WhatsApp chỉ nhận tin qua webhook nên cần địa chỉ HTTPS công khai (dùng Truy cập từ xa, tệp 05; kiểu Tên miền riêng ổn định hơn vì địa chỉ ngẫu nhiên đổi khi khởi động lại). Zalo cá nhân dùng cách riêng (QR). Từ v0.1.0 Eve tự dùng địa chỉ của Truy cập từ xa cho các kênh, không cần đặt EVE_PUBLIC_URL.

## Từng kênh

### Cách kết nối Telegram?
Từ khoá: Telegram, @BotFather, newbot, token bot, Lưu và bật kênh, /pair, /new, /help.
Trên Telegram chat với @BotFather > /newbot > đặt tên > nhận token. Ở Eve: Kết nối > Kênh nhắn tin > thẻ Telegram > dán token vào ô Mã bot > Lưu và bật kênh. Bấm Lấy mã ghép rồi gửi /pair <mã> cho bot trong 10 phút; bot trả lời "Đã ghép tài khoản này với Eve". Thử nhắn "Xin chào"; /new bắt đầu hội thoại mới, /help xem hướng dẫn. Đây là kênh dễ nhất và nên thử trước. Muốn dùng làm chatbot cho khách thì tạo một bot Telegram khác (tệp 14). Từ v0.1.1, Eve từ chối lưu token của một bot đang được Chatbot dùng (ở bất kỳ Bộ não nào) và báo bot đó đang dùng ở đâu.

### Cách kết nối Zalo cá nhân và rủi ro?
Từ khoá: Zalo cá nhân, mã QR, tài khoản Zalo phụ, rủi ro, sidecar, API không chính thức, khoá tài khoản.
Từ v0.1.0 không cần cài gì thêm: bật kênh Zalo cá nhân, Eve hiện ngay mã QR (nếu chưa có tài khoản nào đang đăng nhập), quét bằng Zalo trên điện thoại. Đóng mã QR khi chưa quét, hoặc xoá tài khoản cuối cùng, thì kênh tự tắt. Có thể thêm nhiều tài khoản (Thêm tài khoản, đặt Tên gợi nhớ, bấm "Tôi hiểu rủi ro, hiện mã QR"); một tài khoản mang nhãn "Chat với Eve" (Dùng để chat với Eve). Rủi ro: Eve dùng thư viện không chính thức, Zalo có thể khoá tài khoản; chỉ dùng tài khoản Zalo phụ, không spam hay vi phạm điều khoản. Eve đọc được tin các tài khoản trong 30 ngày (mã hoá, tự xoá) và có công cụ gửi tin, tìm kiếm; mỗi lần gửi đều chờ chủ xác nhận trong chat web. Phiên hết hạn thì bấm Đăng nhập lại trên dòng tài khoản.

### Cách kết nối Zalo OA (Official Account)?
Từ khoá: Zalo OA, Official Account, Zalo for Developers, Kết nối với Zalo, App ID, OA secret key, Callback URL.
Cần OA đã xác thực và ứng dụng trên Zalo for Developers liên kết với OA, cùng địa chỉ HTTPS công khai. Từ v0.1.0 dùng nút đăng nhập: Kênh nhắn tin > Zalo OA > Kết nối nhanh: chép Địa chỉ quay lại dán vào ứng dụng Zalo (Official Account Callback URL); dán Địa chỉ webhook vào mục Webhook của ứng dụng Zalo, bật sự kiện user_send_text và chép OA Secret Key; nhập App ID, App secret key, OA secret key, bấm Kết nối với Zalo, nhập mật khẩu hoặc PIN, cho phép trên trang Zalo, rồi Lưu kết nối. Eve tự làm mới token. Cuối cùng Lấy mã ghép và nhắn /pair <mã> vào OA. Chưa kiểm chứng với tài khoản OA thật trong quá trình thử nghiệm.

### Cách kết nối Messenger (Facebook Page)?
Từ khoá: Messenger, Facebook Page, Meta App, Đăng nhập Facebook, Kết nối Page, Valid OAuth Redirect URIs, chế độ Development.
Cần Facebook Page, Meta App (loại Business) có sản phẩm Messenger và Facebook Login, và địa chỉ HTTPS công khai. Từ v0.1.0: Kênh nhắn tin > Messenger > Kết nối nhanh: chép Địa chỉ quay lại dán vào Meta App > Facebook Login > Settings > Valid OAuth Redirect URIs; nhập App ID và App secret, bấm Đăng nhập Facebook, nhập mật khẩu hoặc PIN, cho phép Page; trang quay về Eve thì chọn Page và bấm Kết nối Page (Eve tự tạo verify token và đăng ký webhook). Lấy mã ghép rồi gửi /pair <mã> cho Page. Khi App còn ở chế độ Development, chỉ tài khoản có vai trò trong App mới nhắn được, đủ cho nhu cầu của chủ sở hữu. Kết nối ở đây là kênh để chủ sở hữu nhắn với Eve. Từ v0.1.0 Messenger còn là kênh chatbot trả lời khách, cài riêng với một Page khác (tệp 14). Từ v0.1.3 có thể kết nối nhiều Page một lần ở Kết nối MCP > Thư viện MCP > Kết nối Meta rồi bấm Dùng làm kênh của chủ ở Page muốn dùng (tệp 24); chưa kiểm chứng với tài khoản thật đầy đủ.

### Cách kết nối WhatsApp và Zalo Bot?
Từ khoá: WhatsApp Business Cloud, Phone number ID, verify token, Zalo Bot Platform, Bot Token, 24 giờ, chưa thử.
WhatsApp dùng API chính thức WhatsApp Business Cloud của Meta: cần Meta App có sản phẩm WhatsApp và một số WhatsApp Business (số thử nghiệm Meta cấp cũng được); cấu hình verify token, Phone number ID, access token vĩnh viễn, App Secret, bật kênh, kiểm tra token và đăng ký webhook; chỉ đọc tin chữ trong chat riêng và chỉ được trả lời tự do trong 24 giờ sau tin cuối của chủ. Zalo Bot: tạo bot ở Zalo Bot Platform lấy Bot Token, dán vào thẻ Zalo Bot, Lưu và bật kênh, lấy mã ghép. Cả hai chưa được thử nghiệm với tài khoản thật nên có thể cần điều chỉnh; không nên hứa là hoạt động hoàn hảo. Chi tiết từng bước nằm trong tài liệu kênh của kho GitHub.

### Cho một Cộng sự trả lời kênh thay Eve thì làm sao?
Từ khoá: Cộng sự trả lời kênh này, trợ lý trả lời Telegram, trợ lý trả lời Zalo, đổi người trả lời kênh.
Mở thẻ kênh, ô "Cộng sự trả lời kênh này" chọn một Cộng sự của bộ não đang dùng (mặc định là Eve). Tin của chủ qua kênh đó chạy với vai, tài liệu, bài học và Model của Cộng sự, có hiệu lực từ tin kế tiếp và mở cuộc trò chuyện mới. Lịch sử nằm ở trang Cộng sự, tiêu đề ghi tên kênh. Công cụ vẫn theo mức quyền của kênh, không rộng hơn. Cộng sự bị xoá thì Eve trả lời lại và báo một lần. Đây là kênh của chủ; bot trả lời khách nằm ở trang Chatbot. Nếu Model của Cộng sự không hỗ trợ công cụ, Eve tự tìm các đoạn wiki khớp với câu hỏi và đưa sẵn cho Cộng sự đọc. Lời dặn kiểu "từ giờ hãy..." gửi qua kênh không được Cộng sự ghi nhớ (tin qua kênh được coi là nội dung từ ngoài); muốn dặn lâu dài thì dặn ở trang Cộng sự.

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
