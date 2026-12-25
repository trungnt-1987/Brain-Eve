# 05. Truy cập từ xa, HTTPS, điện thoại và ứng dụng PWA

Cách mở Eve từ máy khác hoặc từ ngoài nhà: dùng trong mạng LAN, đường hầm SSH, Truy cập từ xa (Cloudflare Tunnel) bật ngay trên giao diện, tên miền riêng và dùng Eve trên điện thoại như một ứng dụng. Phiên bản áp dụng: v0.1.33. Từ khoá: truy cập từ xa, remote access, HTTPS, Cloudflare Tunnel, trycloudflare, tên miền, điện thoại, PWA, cài ứng dụng, micro, thông báo đẩy, LAN, SSH tunnel.

## Chọn cách truy cập

### Eve mới cài xong thì mở từ máy khác bằng cách nào?
Từ khoá: mở Eve từ máy khác, truy cập LAN, 127.0.0.1, chỉ máy này, địa chỉ Eve, không vào được.
Mặc định bộ cài một lệnh chọn "Mạng LAN": Eve mở ở 0.0.0.0 (cổng mặc định 8080), máy khác trong mạng nội bộ vào được bằng http://<IP máy>:<cổng>; Eve luôn đòi đăng nhập, tự nhận địa chỉ IP của máy cho Host/Origin nên không phải sửa .env. Muốn Eve chỉ mở ở 127.0.0.1 (không máy nào khác vào được), chọn "Chỉ máy này" khi cài (tuỳ chọn --mang may-nay) hoặc đặt EVE_WEB_BIND=127.0.0.1 trong tệp .env của thư mục triển khai. Muốn vào từ ngoài internet, dùng Truy cập từ xa (mục dưới). Khi mở Eve từ địa chỉ không phải localhost mà chưa có HTTPS, trình duyệt sẽ chặn micro, thông báo đẩy và cài PWA.

### Có những cách nào để dùng Eve từ xa, nên chọn cách nào?
Từ khoá: so sánh cách truy cập, LAN hay tunnel, SSH, VPN, Cloudflare, chọn cách truy cập, nên dùng cách nào.
Bốn cách, chọn theo nhu cầu và hạ tầng sẵn có (người dùng tự quyết):
1) Chỉ máy này + đường hầm SSH: an toàn nhất, không mở gì ra ngoài, nhưng mỗi lần dùng phải mở SSH, không dùng được trên điện thoại dễ dàng.
2) Mạng nội bộ (LAN, mặc định của bộ cài): tiện trong nhà hoặc văn phòng; không có HTTPS nên micro, thông báo đẩy, PWA bị hạn chế; không tự ra ngoài internet.
3) Truy cập từ xa kiểu Nhanh (trycloudflare): bật một nút, có HTTPS ngay, không cần tài khoản hay tên miền; địa chỉ ngẫu nhiên và đổi mỗi lần đường hầm khởi động lại.
4) Truy cập từ xa kiểu Tên miền riêng (token Cloudflare): địa chỉ cố định dạng https://eve.<tên miền của bạn>, cần tài khoản Cloudflare và một tên miền; phù hợp khi dùng lâu dài, cần webhook ổn định cho Messenger, Zalo OA, WhatsApp.
Câu hỏi nên hỏi ngược người dùng: Bạn chỉ dùng ở nhà hay cần cả khi ra ngoài? Có dùng điện thoại, micro, thông báo đẩy không? Có tên miền chưa? Có kết nối Fanpage Meta hoặc Zalo OA cần địa chỉ cố định không?

## Truy cập từ xa (từ v0.1.0)

### Truy cập từ xa là gì và bật ở đâu?
Từ khoá: Truy cập từ xa, bật truy cập từ xa, remote access, Cài đặt Hệ thống, Bật truy cập từ xa, tunnel.
Từ v0.1.0, Cài đặt > Hệ thống > Truy cập từ xa (chỉ chủ sở hữu) cho bật đường hầm Cloudflare ngay trên giao diện, không cần sửa tệp nào trên máy chủ. Container "tunnel" có sẵn trong bộ Docker và nằm chờ, chỉ kết nối khi bật. Đường hầm tự kết nối ra ngoài nên không phải mở cổng trên router hay tường lửa. Mọi người truy cập qua địa chỉ này vẫn phải đăng nhập tài khoản Eve.

### Cách "Nhanh (không cần tài khoản)" hoạt động thế nào?
Từ khoá: trycloudflare, kiểu Nhanh, địa chỉ ngẫu nhiên, không cần tài khoản, địa chỉ đổi.
Chọn "Nhanh (không cần tài khoản)", bấm Bật truy cập từ xa, nhập mật khẩu hoặc mã PIN. Vài giây sau trang hiện địa chỉ dạng https://<chữ-ngẫu-nhiên>.trycloudflare.com. Địa chỉ đổi mỗi khi đường hầm khởi động lại; Zalo Bot tự đăng ký lại webhook theo địa chỉ mới; Telegram tự lấy tin nên không cần webhook (từ v0.1.22). Các kênh phải dán địa chỉ bằng tay (Messenger, Zalo OA, WhatsApp) không hợp với kiểu này, nên dùng Tên miền riêng. Đây là dịch vụ thử nhanh của Cloudflare, không cam kết độ ổn định.

### Cách "Tên miền riêng (token Cloudflare)" làm thế nào?
Từ khoá: tên miền riêng, token Cloudflare, Zero Trust, Public hostname, eve-web 8080, tunnel cố định.
Cần tài khoản Cloudflare và tên miền đã trỏ nameserver về Cloudflare. Ở Cloudflare Zero Trust > Networks > Tunnels, tạo một tunnel, thêm Public hostname trỏ tới http://eve-web:8080, rồi copy token (hoặc cả dòng lệnh cài đặt mà Cloudflare hiện ra). Trong Eve, chọn "Tên miền riêng (token Cloudflare)", dán token, bấm Bật truy cập từ xa và nhập mật khẩu hoặc PIN. Eve tự đọc tên miền; chỉ nhập tay khi Eve không đọc được. Token được mã hoá trong kho bí mật của Eve, chỉ nằm trong cấu hình đường hầm khi đang bật.

### Sau khi bật Truy cập từ xa, có cần sửa .env nữa không?
Từ khoá: EVE_PUBLIC_URL, EVE_ALLOWED_HOSTS, EVE_ALLOWED_ORIGINS, invalid_host, cấu hình sau khi bật tunnel.
Không. Eve tự chấp nhận địa chỉ đó (Host và Origin) và dùng nó cho webhook của các kênh, nút đăng nhập Zalo OA và Meta, máy chủ MCP có OAuth. Không cần đặt EVE_PUBLIC_URL, EVE_ALLOWED_HOSTS, EVE_ALLOWED_ORIGINS. Ngoại lệ: nếu người quản trị đã tự đặt EVE_PUBLIC_URL từ trước (cách cũ), Eve dùng địa chỉ đó và màn hình báo như vậy.

### Làm sao tắt Truy cập từ xa?
Từ khoá: tắt truy cập từ xa, ngắt tunnel, ngừng chia sẻ, đóng đường hầm.
Vào Cài đặt > Hệ thống > Truy cập từ xa và bấm Tắt truy cập từ xa. Địa chỉ ngoài internet ngừng hoạt động ngay. Nên tắt khi không dùng nếu chỉ cần truy cập tạm thời.

### Đưa Eve ra internet có an toàn không, cần lưu ý gì?
Từ khoá: an toàn khi ra internet, bảo mật truy cập từ xa, xác thực 2 lớp, mật khẩu mạnh, lộ Eve.
Eve luôn yêu cầu đăng nhập, nhưng khi mở ra internet nên: đặt mật khẩu dài, có thể bật Xác thực 2 lớp (tuỳ chọn, ở Cài đặt hệ thống > Tài khoản và bảo mật), cất mã khôi phục, đặt PIN riêng, bật Tự động khoá và xem Nhật ký bảo mật định kỳ. Khi chạy ở chế độ có địa chỉ ngoài loopback, Eve buộc phải đăng nhập. Không dùng chung địa chỉ cho người lạ. Cách chỉ mở webhook (không mở giao diện web) là cấu hình thủ công ở phần Phụ lục quản trị / tài liệu Cloudflare Tunnel; chỉ nên dùng khi người quản trị hiểu rõ.

### Cách cũ: tự cấu hình Cloudflare Tunnel bằng .env còn dùng được không?
Từ khoá: cloudflared.env, profile tunnel, cách cũ, EVE_COOKIE_SECURE, EVE_ENV prod, cấu hình thủ công.
Còn dùng được cho người quản trị muốn kiểm soát: tạo tunnel ở Cloudflare, lưu token vào deploy/cloudflared.env (quyền 600), đặt EVE_PUBLIC_URL, EVE_ALLOWED_HOSTS (và EVE_ENV=prod, EVE_COOKIE_SECURE=true, EVE_WEB_BIND=127.0.0.1, EVE_ALLOWED_ORIGINS nếu đưa cả giao diện web ra), rồi chạy docker compose --profile tunnel up -d. Cảnh báo: sau khi đặt EVE_WEB_BIND=127.0.0.1, không mở được Eve bằng http://<IP-máy>:8080 nữa. Người dùng thường nên dùng nút trong giao diện.

## HTTPS, điện thoại và PWA

### Vì sao micro, thông báo đẩy hoặc nút Cài Eve không hoạt động?
Từ khoá: micro không hoạt động, thông báo đẩy không có, không cài được PWA, cần HTTPS, secure context.
Trình duyệt chỉ cho dùng micro, thông báo đẩy (push) và cài ứng dụng (service worker, PWA) trên trang HTTPS hoặc trên localhost. Nếu mở Eve bằng http://<IP-LAN>:8080 thì các tính năng này bị chặn dù Eve không lỗi. Cách khắc phục: dùng Truy cập từ xa (có HTTPS), hoặc đặt một reverse proxy có chứng chỉ, hoặc mở bằng địa chỉ localhost (ví dụ qua đường hầm SSH).

### Làm sao dùng Eve trên điện thoại?
Từ khoá: Eve trên điện thoại, mobile, Android, iPhone, cài Eve lên máy, thêm vào màn hình chính, PWA.
Mở địa chỉ HTTPS của Eve trong Chrome (Android) hoặc Safari (iPhone), đăng nhập. Android: chạm Thêm ở thanh dưới rồi chạm "Cài Eve lên máy", hoặc menu ⋮ của Chrome > Cài đặt ứng dụng / Thêm vào màn hình chính. iPhone: Chia sẻ > Thêm vào Màn hình chính. Màn hình chính sẽ có biểu tượng "Eve Brain" và mở toàn màn hình. Chưa có HTTPS thì vẫn xem được bằng trình duyệt qua LAN nhưng không cài được ứng dụng.

### Giao diện trên điện thoại bố trí thế nào, các nút nằm ở đâu?
Từ khoá: giao diện điện thoại, giao diện mobile, nút ba chấm, dấu ba chấm, menu Thêm, giữ tin nhắn, không thấy nút, tìm nút ở đâu, phần giải thích.
Có từ v0.1.29, chỉ áp dụng cho màn hình hẹp như điện thoại; máy tính và máy tính bảng giữ nguyên.
- Thanh trên: tên màn hình, dòng nhỏ bên dưới là tên Bộ não đang mở (chạm để đổi Bộ não). Bên phải là biểu tượng tìm kiếm, dấu cộng (tạo mới), nút Phê duyệt (hình khiên, từ v0.1.31), chuông, dấu ba chấm "⋯". Màn hình con có mũi tên quay lại ở bên trái.
- Dấu ba chấm "⋯" ở thanh trên chứa các thao tác ít dùng của màn hình và dòng "Giải thích trang này" (phần chữ giải thích trước đây nằm ngay trên trang).
- Dấu ba chấm ở cuối một dòng chứa các thao tác của dòng đó; thao tác xoá luôn nằm cuối, màu đỏ. Với tin nhắn và cuộc chat có thể chạm giữ để mở cùng menu.
- Chuông mở bảng Thông báo; nút hình khiên bên cạnh mở bảng Phê duyệt. Mỗi nút có số riêng.
- Trang Trợ lý mở ra danh sách đầy đủ (tìm, lọc, Tạo trợ lý, Nhập); chạm một dòng để vào chat, mũi tên quay lại để về danh sách.
- Trang có nhiều thẻ, ví dụ Team, chia thẻ thành từng trang. Ba mũi tên nhấp nháy ở mép phải báo còn thẻ phía sau: vuốt sang trái hoặc chạm mũi tên.
- Thanh dưới: Thêm, Dự án, Nhiệm vụ, Trò chuyện, Tổng quan. Thêm mở menu gồm mọi màn hình còn lại; hàng cuối có nút sáng hoặc tối, ngôn ngữ, Khoá và Cài đặt hệ thống.
- Trong cuộc chat với khách (Chatbot > Hội thoại) thanh dưới ẩn đi để nhường chỗ; chạm mũi tên quay lại để hiện lại.

### Ứng dụng đã cài (PWA) có thêm gì và hoạt động ra sao khi mất mạng?
Từ khoá: PWA, mất kết nối, bản cập nhật, Tải lại, chế độ ngoại tuyến, màn chờ.
Khi mất kết nối với máy chủ, Eve hiện dải "Mất kết nối với máy chủ Eve. Đang thử lại…" và nút "Thử lại ngay"; khi mở Eve mà máy chủ không trả lời, hiện màn chờ và tự vào khi có mạng. Dữ liệu vẫn nằm trên máy chủ của bạn, ứng dụng chỉ lưu khung giao diện, không mở được dữ liệu khi không có phiên đăng nhập. Khi máy chủ lên bản mới, ứng dụng hiện dải "Eve có bản cập nhật mới" với nút Tải lại và Để sau; Eve không tự tải lại.

### Bật thông báo đẩy trên điện thoại hoặc trình duyệt thế nào?
Từ khoá: thông báo đẩy, push notification, Gửi thử, bật thông báo trình duyệt, nhắc hẹn tới điện thoại.
Cần HTTPS. Vào Cài đặt hệ thống > Thông báo, mục thiết bị này, chọn "Bật thông báo trình duyệt", cho phép khi trình duyệt hỏi, rồi bấm Gửi thử. Bật riêng từng trình duyệt hoặc thiết bị. Tắt bằng "Tắt thông báo trên trình duyệt này". Nhắc hẹn và thông báo của Eve sẽ hiện trên thiết bị đó. Mức báo từng nhóm chỉnh ở Bộ lọc thông báo.

### Mất điện thoại hoặc cần đăng xuất một thiết bị thì làm gì?
Từ khoá: mất điện thoại, đăng xuất thiết bị, thiết bị đang đăng nhập, khoá Eve, bảo vệ tài khoản.
Từ máy khác vào Cài đặt hệ thống > Tài khoản và bảo mật > Thiết bị đang đăng nhập, đăng xuất thiết bị đó, rồi Đổi mật khẩu. Trên điện thoại còn có nút Khoá (mở lại bằng PIN) ở hàng cuối của menu Thêm.
