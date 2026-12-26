# 24. Kết nối Meta: Fanpage Facebook, Instagram và Threads

Cách nối Fanpage Facebook, tài khoản Instagram gắn với Fanpage và tài khoản Threads với Eve: một lần kết nối dùng cho trò chuyện, Chatbot trả lời khách và kênh Messenger của chủ. Phiên bản áp dụng: từ v0.1.3. Từ khoá: Kết nối Meta, Fanpage, Facebook Page, Instagram, Threads, Meta App, App ID, App secret, webhook, bình luận, đăng bài.

Lưu ý khi hướng dẫn: đi từng bước một, chờ người dùng báo xong mới sang bước sau. Không yêu cầu gửi App secret, mã truy cập hay ảnh chụp màn hình có các giá trị đó. Meta hay đổi tên mục trên trang quản lý ứng dụng: nếu tên không khớp, hỏi người dùng đang thấy những mục nào. Phần Instagram của khách ngoài nhóm ứng dụng và toàn bộ phần Threads chưa được thử với tài khoản thật: nói rõ điều này khi được hỏi.

## Trước khi kết nối

### Kết nối Meta là gì, dùng để làm gì?
Từ khoá: Kết nối Meta là gì, Fanpage, quản lý Trang Facebook, hẹn giờ bài, số liệu Fanpage, công cụ Fanpage.
Có từ v0.1.3. Fanpage được kết nối một lần ở thẻ Kết nối Meta và dùng cho hai việc: (1) trong Trò chuyện cùng Eve: xem danh sách bài, bình luận, số liệu, bài đã hẹn giờ, bài Instagram; đăng bài chữ, ảnh, nhiều ảnh, video hoặc Reel; hẹn giờ; sửa, xoá bài; trả lời bình luận; (2) Chatbot trả lời tin nhắn Messenger, tin nhắn Instagram và bình luận của khách. Từ v0.1.14 không còn kênh Messenger riêng của chủ. Kết nối được nhiều Trang; một Trang chỉ gán cho một Chatbot. Eve chưa đăng bài lên Instagram hay Threads.

### Cần chuẩn bị gì để kết nối Fanpage?
Từ khoá: chuẩn bị Meta App, tài khoản nhà phát triển, Development, Live, App Review, Business Verification, xác minh doanh nghiệp.
Cần: (1) tài khoản Facebook có toàn quyền trên Trang; (2) tài khoản nhà phát triển tại developers.facebook.com (miễn phí); (3) Eve có địa chỉ HTTPS công khai: Cài đặt > Hệ thống > Truy cập từ xa (tệp 05), nên dùng kiểu Tên miền riêng vì địa chỉ của kiểu Nhanh hay đổi. Mỗi bản cài Eve dùng một ứng dụng Meta (Meta App) của chính chủ sở hữu. Khi ứng dụng còn ở chế độ Development, chỉ người có vai trò trong ứng dụng (Admin, Developer, Tester) nhắn và bình luận mới tới được Eve. Muốn trả lời mọi khách hàng thì ứng dụng phải chuyển sang Live và được Meta duyệt quyền (App Review, thường kèm xác minh doanh nghiệp). Đăng bài và xem số liệu cho Trang của chính mình thì không cần chờ duyệt.

## Kết nối Fanpage từng bước

### Cách kết nối Fanpage Facebook với Eve?
Từ khoá: cách kết nối Fanpage, hướng dẫn kết nối Meta, Create App, App ID, App secret, Valid OAuth Redirect URIs, Đăng nhập Facebook.
Bước 1: trên Eve mở Kết nối > Kết nối MCP > Thư viện MCP, ở thẻ Kết nối Meta bấm Kết nối. Khung này hiện hai địa chỉ cần dán.
Bước 2: bấm Mở trang ứng dụng của Meta > Create App. Chọn các trường hợp sử dụng Messenger, quản lý Trang và Instagram nếu cần.
Bước 3: trong ứng dụng, vào App settings > Basic: dán Địa chỉ chính sách quyền riêng tư vào Privacy Policy URL và lưu; chép App ID và App secret vào hai ô trên Eve.
Bước 4: vào Facebook Login > Settings, dán Địa chỉ chuyển về vào Valid OAuth Redirect URIs và lưu.
Bước 5: trên Eve bấm Đăng nhập Facebook, nhập mật khẩu hoặc mã PIN của Eve. Trên trang Facebook chọn Trang và giữ nguyên các quyền.
Bước 6: trang tự quay về Eve. Chọn Trang rồi bấm Lưu kết nối. Eve tự đăng ký webhook, không phải nhập tay.
Xong thì Trang hiện ở tab Đang kết nối. Bấm Kiểm tra để xem còn thiếu gì.

### Sau khi kết nối thì chọn việc cho Trang thế nào?
Từ khoá: Dùng cho Chatbot, Trang chưa dùng, Thêm Fanpage đã kết nối, chọn việc cho Fanpage.
Ở Kết nối MCP > Đang kết nối > Kết nối Meta, mỗi Trang có nút Dùng cho Chatbot (Trang trở thành một kênh trong Chatbot > Kênh, sau đó gán bot cho kênh). Không bấm nút thì Trang chỉ dùng trong trò chuyện với Eve. Trang cho Chatbot cũng thêm được tại Chatbot > Kênh > Thêm Fanpage đã kết nối. Trang đã kết nối từ bản trước v0.1.3 tự xuất hiện trong thẻ này và tiếp tục chạy; nên đăng nhập Facebook lại một lần để Eve tự quản lý webhook.

## Bình luận, Instagram, đăng bài

### Chatbot có trả lời bình luận dưới bài viết không?
Từ khoá: trả lời bình luận, comment Facebook, Bình luận dưới bài viết, tự trả lời comment, nhắn riêng người bình luận, inbox.
Có từ v0.1.3. Ở thẻ Kết nối Meta, mỗi Trang dùng cho Chatbot có mục Bình luận dưới bài viết với ba lựa chọn: Không nhận; Chỉ hiện trong Hộp thư (mặc định, chủ tự trả lời); Chatbot trả lời công khai. Khi bật trả lời công khai, có thêm ô Cho phép Chatbot gửi thêm một tin nhắn riêng cho người bình luận (mặc định tắt). Meta chỉ cho gửi một tin riêng cho mỗi bình luận, trong 7 ngày. Câu trả lời bình luận ai cũng đọc được, nên bot được dặn không nêu số điện thoại, địa chỉ hay đơn hàng. Nên để bot ở chế độ soạn cho chủ duyệt vài ngày trước khi cho tự trả lời.

### Kết nối Instagram thế nào?
Từ khoá: Instagram, kết nối Instagram, tin nhắn Instagram, bình luận Instagram, Instagram Business, tài khoản chuyên nghiệp.
Instagram đi cùng Trang Facebook, không đăng nhập riêng. Điều kiện: tài khoản Instagram là loại Doanh nghiệp hoặc Nhà sáng tạo và đã liên kết với Trang; trong ứng dụng Instagram, phần cài đặt tin nhắn cho phép truy cập tin nhắn từ công cụ khác. Khi đăng nhập Facebook trên Eve, để trống ô Chỉ Facebook, không xin quyền Instagram và số liệu. Sau đó thẻ Kết nối Meta hiện tên Instagram cạnh tên Trang; ô Nhận tin nhắn và bình luận Instagram bật hoặc tắt phần này. Bình luận Instagram theo cùng lựa chọn Bình luận dưới bài viết của Trang. Meta chỉ gửi bình luận Instagram về Eve khi ứng dụng đã Live và có quyền nâng cao.

### Nhờ Eve đăng bài lên Fanpage thế nào, Eve có tự đăng không?
Từ khoá: đăng bài Fanpage, hẹn giờ đăng, đăng Reel, sửa bài, xoá bài, Eve tự đăng bài, hỏi trước khi đăng.
Nói trong Trò chuyện cùng Eve, ví dụ: "Đăng lên Trang A nội dung này lúc 20 giờ tối mai". Ảnh và video lấy từ bộ não (nói đường dẫn tệp) hoặc địa chỉ https. Hẹn giờ phải cách hiện tại từ 10 phút trở lên và theo múi giờ của Eve. Đăng, sửa, xoá bài và trả lời công khai chỉ làm được ở cuộc trò chuyện hoặc tác vụ tự động mức Toàn quyền (mức mặc định của cuộc trò chuyện mới), Eve làm ngay không hỏi lại; chọn An toàn thì Eve chỉ xem số liệu. Riêng khi cuộc trò chuyện vừa đọc nội dung từ bên ngoài (bình luận, trang web, thư), Eve vẫn hỏi chủ cả ở mức Toàn quyền, để lệnh ẩn trong bình luận không làm Trang đăng bài. Vì vậy tác vụ tự động có đọc nội dung bên ngoài không tự đăng bài được; nên tách riêng việc đọc và việc đăng. Xoá bài là xoá hẳn trên Facebook, không có hoàn tác.

## Threads

### Kết nối Threads với Eve thế nào?
Từ khoá: Threads, kết nối Threads, Threads App ID, Threads App secret, bình luận Threads, Đăng nhập Threads, trường replies.
Có từ v0.1.3, chưa thử với tài khoản thật. Threads dùng App ID và App secret riêng, khác của ứng dụng Meta.
Bước 1: trong ứng dụng Meta, thêm trường hợp sử dụng Access the Threads API.
Bước 2: trên Eve mở Thư viện MCP > thẻ Threads > Kết nối. Trong Settings của trường hợp sử dụng đó, dán ba địa chỉ Eve đưa ra (chuyển về, gỡ ứng dụng, xoá dữ liệu), rồi chép Threads App ID và Threads App secret vào Eve.
Bước 3: trong phần Webhooks của Threads, dán Địa chỉ webhook và Mã xác minh, đăng ký trường replies.
Bước 4: bấm Đăng nhập Threads, cho phép, quay về Eve bấm Lưu kết nối.
Tài khoản tự xuất hiện trong Chatbot > Kênh. Bình luận dưới bài Threads mặc định chỉ hiện trong Hộp thư; đổi sang Chatbot trả lời công khai ở thẻ Threads. Threads không cho ứng dụng gửi tin nhắn riêng. Mã truy cập có hạn 60 ngày và Eve tự gia hạn khi đang chạy.

## Kiểm tra và lỗi thường gặp

### Nút Kiểm tra ở thẻ Kết nối Meta báo "Còn thiếu" hoặc "Lỗi" thì làm gì?
Từ khoá: Kiểm tra Trang, Còn thiếu quyền, Sửa webhook, webhook Facebook lỗi, pages_manage_posts, kiểm tra kết nối Meta.
Dòng Đạt là ổn. Dòng Còn thiếu kèm tên quyền: thêm quyền đó vào ứng dụng Meta (trường hợp sử dụng tương ứng > thêm quyền) rồi đăng nhập Facebook lại. Dòng Lỗi ở webhook: bấm Sửa webhook, Eve đăng ký lại địa chỉ. Nếu Eve báo Trang được thêm bằng cách nhập tay thì bấm nút Đăng nhập lại (biểu tượng mũi tên vòng tròn cạnh nút Thêm Trang). Mã truy cập hết hiệu lực (đổi mật khẩu Facebook, gỡ ứng dụng, mất quyền trên Trang) cũng sửa bằng cách đăng nhập lại; các lựa chọn của Trang được giữ nguyên.

### Facebook báo Invalid Scopes khi đăng nhập?
Từ khoá: Invalid Scopes, quyền không hợp lệ, lỗi đăng nhập Facebook, Chỉ Facebook không xin quyền Instagram.
Ứng dụng Meta chưa thêm quyền Instagram hoặc quyền số liệu. Có hai cách: thêm trường hợp sử dụng Instagram và quyền read_insights vào ứng dụng rồi đăng nhập lại; hoặc tích ô Chỉ Facebook, không xin quyền Instagram và số liệu rồi bấm Đăng nhập Facebook. Cách thứ hai vẫn dùng đủ tin nhắn, bình luận và đăng bài của Trang.

### Facebook báo URL Blocked hoặc địa chỉ chuyển về không hợp lệ?
Từ khoá: URL Blocked, redirect URI không nằm trong danh sách, Valid OAuth Redirect URIs, địa chỉ chuyển về Facebook.
Địa chỉ chuyển về chưa có trong ứng dụng. Trên Eve sao chép lại Địa chỉ chuyển về, dán nguyên vào Facebook Login > Settings > Valid OAuth Redirect URIs, lưu rồi thử lại. Nếu Eve vừa đổi địa chỉ công khai thì phải dán lại địa chỉ mới, sau đó bấm Kiểm tra và Sửa webhook ở từng Trang.

### Khách nhắn tin hoặc bình luận mà Eve không nhận được?
Từ khoá: không nhận tin nhắn Fanpage, khách nhắn không trả lời, bình luận không hiện trong Hộp thư, webhook không nhận, ứng dụng chưa Live.
Kiểm tra lần lượt: (1) thẻ Kết nối Meta, bấm Kiểm tra, sửa các dòng Lỗi; (2) Trang đã bấm Dùng cho Chatbot và kênh đã gán bot đang bật; (3) ứng dụng còn ở chế độ Development thì chỉ người có vai trò trong ứng dụng nhắn mới tới, nên thử bằng tài khoản đó; (4) bình luận đang đặt Không nhận hay không; (5) bot có đang ngoài Giờ trực hoặc đã nhường cho người. Tin nhắn riêng chỉ trả lời được trong 24 giờ sau tin cuối của khách, theo quy định của Meta.

### Ngắt kết nối Fanpage hoặc Threads thế nào?
Từ khoá: ngắt kết nối Fanpage, gỡ Trang Facebook, gỡ Threads, xoá kết nối Meta, đổi ứng dụng Meta.
Fanpage: trước hết gỡ Trang khỏi Chatbot > Kênh, rồi ở thẻ Kết nối Meta bấm Ngắt kết nối và nhập mật khẩu hoặc mã PIN. Eve xoá mã truy cập và báo Meta ngừng gửi tin. Threads: bấm Ngắt kết nối ở thẻ Threads; kênh Threads và các bình luận đã lưu của kênh cũng bị xoá. Muốn gỡ hẳn phía Facebook: Cài đặt tài khoản Facebook > Tiện ích tích hợp cho doanh nghiệp, gỡ ứng dụng.
