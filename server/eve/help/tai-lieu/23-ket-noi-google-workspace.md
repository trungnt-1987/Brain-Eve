# 23. Kết nối Google Workspace

Cách nối Eve với Gmail, Google Calendar, Drive, Docs, Sheets, Slides, Tasks, Chat và Danh bạ bằng một lần đăng nhập, dùng máy chủ MCP chính thức của Google. Phiên bản áp dụng: từ v0.1.3. Từ khoá: Google Workspace, Gmail, Google Calendar, Lịch Google, Google Drive, Google Docs, Google Sheets, Client ID, Client secret, redirect URI.

Lưu ý khi hướng dẫn: đi từng bước một, chờ người dùng báo xong mới sang bước sau. Không yêu cầu gửi Client secret hay ảnh chụp màn hình có Client secret.

## Trước khi kết nối

### Kết nối Google Workspace là gì, Eve làm được gì với nó?
Từ khoá: Google Workspace, Gmail, Lịch Google, Drive, Docs, Sheets, Slides, Google Tasks, Google Chat, Danh bạ, kết nối Google để làm gì.
Có từ v0.1.3. Sau khi kết nối, người dùng nhờ Eve ngay trong Trò chuyện cùng Eve: tìm và đọc thư Gmail, soạn thư nháp, trả lời thư; xem và tạo sự kiện trên Lịch; tìm, đọc, tạo tệp trên Drive; đọc và sửa Docs, Sheets, Slides; quản lý Google Tasks; đọc Google Chat; tra Danh bạ. Eve dùng máy chủ MCP chính thức của Google nên không qua bên thứ ba nào. Nối được nhiều tài khoản Google; khi cần, nói rõ dùng tài khoản nào. Đây là tính năng tuỳ chọn, không kết nối thì Eve vẫn chạy bình thường.

### Cần chuẩn bị gì để kết nối Google Workspace?
Từ khoá: chuẩn bị kết nối Google, Google Cloud, project, HTTPS, Truy cập từ xa, tài khoản Gmail cá nhân.
Cần ba thứ: (1) Một tài khoản Google. Gmail cá nhân dùng được; riêng gửi tin Google Chat cần tài khoản Google Workspace của tổ chức. (2) Eve có địa chỉ HTTPS công khai: bật ở Cài đặt > Hệ thống > Truy cập từ xa (tệp 05). Nên dùng kiểu Tên miền riêng, vì địa chỉ của kiểu Nhanh đổi sau mỗi lần khởi động lại và phải dán lại vào Google. (3) Một project trên Google Cloud để tạo OAuth client. Mỗi bản cài Eve dùng OAuth client của chính chủ sở hữu, nên không ai khác thấy dữ liệu.

## Kết nối từng bước

### Cách kết nối Google Workspace với Eve?
Từ khoá: cách kết nối Google, hướng dẫn kết nối Gmail, Đăng nhập Google, OAuth client, Thư viện MCP, Authorized redirect URIs.
Bước 1: mở Kết nối > Kết nối MCP > Thư viện MCP, ở thẻ Google Workspace bấm Kết nối.
Bước 2: bấm Mở trang tạo OAuth client. Trang này của Google tự bật các API cần thiết. Chọn project có sẵn hoặc tạo project mới, đặt tên client, giữ loại Web application.
Bước 3: trên Eve bấm sao chép Địa chỉ chuyển về (redirect URI). Trên trang Google, ở Authorized redirect URIs bấm Add URI rồi dán đúng địa chỉ đó.
Bước 4: bấm Continue (hoặc Create), chép Client ID và Client secret vào hai ô trên Eve.
Bước 5: bỏ tích dịch vụ không cần, bấm Đăng nhập Google, nhập mật khẩu hoặc mã PIN của Eve.
Bước 6: trên trang của Google chọn tài khoản và tích hết các ô quyền. Trang tự quay về Eve, bấm Lưu kết nối.
Xong thì thẻ hiện địa chỉ email ở tab Đang kết nối. Thử bằng câu: "Hôm nay lịch của tôi có gì?".

### Google báo "ứng dụng chưa được xác minh" khi đăng nhập thì làm gì?
Từ khoá: ứng dụng chưa xác minh, Google hasn't verified this app, unverified app, Advanced, test users, Access blocked.
Đây là cảnh báo bình thường, vì OAuth client do chính người dùng vừa tạo và chưa gửi Google xét duyệt. Nếu chắc chắn đây là client của mình: bấm Advanced (Nâng cao) rồi chọn đi tiếp tới tên ứng dụng. Nếu Google báo Access blocked: mở Google Cloud > Google Auth Platform > Audience, thêm địa chỉ email của mình vào Test users rồi đăng nhập lại. Tài khoản của công ty có thể bị quản trị viên chặn ứng dụng ngoài; khi đó cần nhờ quản trị viên cho phép Client ID này.

## Dùng và quyền

### Eve có tự gửi thư hay xoá tệp Google không?
Từ khoá: tự gửi thư, xoá tệp Google, quyền Google, hỏi trước khi gửi, Toàn quyền, an toàn Gmail.
Ở mức mặc định (Toàn quyền) Eve tự làm, không hỏi lại; chọn mức An toàn để được hỏi trước các việc gửi đi và xoá. Đọc, tìm, soạn nháp, tạo và sửa chạy luôn ở cả hai mức. Gửi thư, trả lời, chuyển tiếp, tạo bộ lọc thư, chuyển vào thùng rác, xoá sự kiện, xin quyền mở tệp và gửi tin Google Chat thì Eve hỏi trước, trừ cuộc trò chuyện ở mức Toàn quyền (mức mặc định của cuộc trò chuyện mới; chọn An toàn để được hỏi). Khi cuộc trò chuyện đã đọc nội dung từ bên ngoài (thư, tệp, trang web), các việc đó luôn phải được chủ đồng ý, kể cả ở mức Toàn quyền và trong tác vụ tự động; ở mức An toàn, Eve cũng hỏi lại trước khi ghi vào Lịch, Drive, Docs, Sheets, Slides. Soạn nháp, gắn nhãn và Google Tasks vẫn chạy luôn. Với việc nhạy cảm, Google còn gửi câu hỏi riêng: câu hỏi này luôn chuyển tới chủ sở hữu, kể cả ở mức Toàn quyền và tác vụ tự động không trả lời thay được. Muốn chặt hơn: đặt mức quyền từng công cụ ở Cài đặt > Hệ thống > Công cụ, hoặc bỏ tích dịch vụ khi đăng nhập. Nội dung thư và tệp là dữ liệu từ bên ngoài, Eve không làm theo lệnh ẩn trong đó.

### Chatbot trả lời khách có đọc được Gmail hay Drive của chủ không?
Từ khoá: chatbot đọc Gmail, khách hàng xem Drive, riêng tư Google, bot khách dùng Google.
Không. Các công cụ Google chỉ dành cho cuộc trò chuyện của chủ sở hữu. Chatbot trả lời khách không được dùng, dù bot được đặt mức quyền nào.

### Làm sao thêm tài khoản Google thứ hai hoặc đổi dịch vụ đã chọn?
Từ khoá: nhiều tài khoản Google, Thêm tài khoản Google, Đăng nhập lại hoặc đổi dịch vụ, còn thiếu quyền.
Mở Kết nối MCP > Đang kết nối, thẻ Google Workspace. Thêm tài khoản: bấm Thêm tài khoản Google, để trống Client ID và Client secret để dùng lại giá trị đã lưu. Đổi dịch vụ: bấm Đăng nhập lại hoặc đổi dịch vụ ở tài khoản đó, tích hoặc bỏ tích rồi đăng nhập lại. Nếu thẻ báo còn thiếu quyền ở dịch vụ nào, đăng nhập lại và tích hết các ô trên trang của Google.

### Ngắt kết nối Google thế nào?
Từ khoá: ngắt kết nối Google, gỡ Google, thu hồi quyền Google, huỷ quyền truy cập.
Mở Kết nối MCP > Đang kết nối, ở tài khoản cần gỡ bấm Ngắt kết nối và nhập mật khẩu hoặc mã PIN. Eve xoá đăng nhập đã lưu và báo Google huỷ quyền. Có thể kiểm tra thêm tại trang Tài khoản Google > Bảo mật > Kết nối với ứng dụng của bên thứ ba.

## Lỗi thường gặp

### Lỗi redirect_uri_mismatch khi đăng nhập Google?
Từ khoá: redirect_uri_mismatch, địa chỉ chuyển về chưa khớp, lỗi đăng nhập Google, Error 400.
Địa chỉ chuyển về trong OAuth client khác địa chỉ của Eve. Trên Eve mở lại khung Kết nối và sao chép Địa chỉ chuyển về; trên Google Cloud mở OAuth client, dán đúng nguyên địa chỉ đó vào Authorized redirect URIs (không thêm dấu / ở cuối), lưu rồi chờ vài phút. Lỗi này hay gặp khi Truy cập từ xa kiểu Nhanh vừa đổi địa chỉ.

### Kết nối Google cứ vài ngày lại hết hiệu lực?
Từ khoá: hết hạn sau 7 ngày, đăng nhập Google hết hiệu lực, Testing, Publish app, In production.
Khi ứng dụng trên Google Cloud đang ở trạng thái Testing, Google cho đăng nhập hết hạn sau 7 ngày. Mở Google Cloud > Google Auth Platform > Audience, bấm Publish app để chuyển sang In production, rồi đăng nhập lại trên Eve. Ứng dụng chỉ dùng cho chính mình thì vẫn dùng được dù chưa gửi xét duyệt, chỉ hiện cảnh báo chưa xác minh lúc đăng nhập. Đổi mật khẩu Google hoặc tự huỷ quyền cũng làm đăng nhập mất hiệu lực.

### Gửi tin Google Chat báo lỗi?
Từ khoá: Google Chat không gửi được, Chat app, Google Workspace tổ chức.
Gửi tin Google Chat cần tài khoản Google Workspace của tổ chức và một Chat app đã cấu hình trong project trên Google Cloud. Gmail cá nhân không dùng được phần này; các dịch vụ khác không bị ảnh hưởng. Nếu không cần, bỏ tích Google Chat khi đăng nhập.
