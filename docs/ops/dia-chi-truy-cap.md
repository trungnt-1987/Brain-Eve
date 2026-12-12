# Địa chỉ truy cập: Eve tự nhận, không phải sửa `.env`

Áp dụng từ v0.1.0. Trước đây mỗi lần đổi IP của máy hay đổi cách vào (http sang https) phải sửa
`EVE_ALLOWED_HOSTS`, `EVE_ALLOWED_ORIGINS`, `EVE_COOKIE_SECURE`. Giờ Eve tự suy ra, an toàn, khi
`EVE_ENV` không phải `prod`.

ISO/IEC 27001:2022: A.8.9 (cấu hình), A.8.20 (an ninh mạng), A.8.26 (bảo mật ứng dụng web).

## 1. Ai vào được

- Cổng web mở theo `EVE_WEB_BIND` (bộ cài mới đặt `0.0.0.0` khi chọn mạng LAN, `127.0.0.1` khi chọn
  chỉ máy này). Máy đã có `EVE_WEB_BIND` trong `.env` giữ nguyên.
- Eve **luôn đòi đăng nhập**: không có chế độ tắt. Chưa có tài khoản chủ thì phải có mã thiết lập
  một lần (in trên máy chủ) mới tạo được. Đóng cổng bằng tường lửa mạng là lớp thêm, không thay thế.
- Docker mở cổng bỏ qua UFW: chặn ở tường lửa của mạng nếu không muốn cả LAN thấy trang đăng nhập.

## 2. Eve tự nhận gì

| Thứ | Cách Eve suy ra | Vì sao an toàn |
|---|---|---|
| Host (chống DNS rebinding) | Nhận thêm địa chỉ IP (v4, v6), tên một từ (`eve`, `nas-01`), tên `.local` và `.home.arpa` | Kẻ tấn công dùng tên miền của hắn (`evil.example`, có dấu chấm, đăng ký được); IP, tên một từ, `.local` thì trang ở site khác không khiến trình duyệt gửi được |
| Origin (chống CSRF) | Nhận Origin bằng đúng Host của chính yêu cầu (cùng giao thức, cùng cổng) | Trang của site khác luôn mang Origin của nó, không thể trùng Host của Eve; cần thêm mã CSRF trong phiên như cũ |
| Cookie phiên `Secure` | `Secure` (tên `__Host-eve_session`) đúng khi Origin hoặc Referer của trình duyệt là `https://`; trang http thì không | Cookie `Secure` gửi qua http sẽ không bao giờ quay lại, vậy nên theo trang; qua Cloudflare Tunnel (https) tự có `Secure` |
| Tên miền riêng (có dấu chấm) | **Không** tự nhận: thêm vào `EVE_ALLOWED_HOSTS` hoặc bật Truy cập từ xa (Eve tự thêm địa chỉ của nó) | Đây chính là dạng tên mà kẻ tấn công dùng |

Ghi trong `.env` thì cái đã ghi thắng: `EVE_ALLOWED_HOSTS` và `EVE_ALLOWED_ORIGINS` (cộng thêm vào phần
tự nhận), `EVE_COOKIE_SECURE` (đúng như đã ghi). `EVE_STRICT_HOSTS=true` tắt phần tự nhận (chỉ còn
hai danh sách). `EVE_ENV=prod` luôn là chế độ chặt: chỉ danh sách, cookie `Secure`, Origin https.

## 3. Rủi ro còn lại

1. Ai ở cùng mạng LAN thấy được trang đăng nhập (và thử mật khẩu): đã có khoá sau nhiều lần sai,
   mã hai lớp tuỳ chọn, giới hạn tốc độ. Cần kín hơn thì chọn "chỉ máy này" hoặc chặn ở tường lửa.
2. Qua http thuần trong LAN, cookie phiên không có `Secure`, nên ai nghe được mạng chiếm được phiên.
   Dùng Wi-Fi tin cậy hoặc bật Truy cập từ xa (https).
3. Tên một từ như `eve` hay tên `.local` có thể bị kẻ trong cùng mạng giả mạo bằng DNS nội bộ: họ ở
   cùng mạng nên đã chạm được tới cổng. Máy chủ chạy ở môi trường nhiều người không tin nhau thì đặt
   `EVE_STRICT_HOSTS=true` và liệt kê địa chỉ.
