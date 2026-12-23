# ADR 0015: Thiết lập lần đầu bằng mã một lần

- Trạng thái: Chấp nhận (05/12/2026)
- Sửa đổi: ADR 0004, quyết định 1 ("Tạo chủ sở hữu chỉ bằng CLI")
- Căn cứ: v0.0.3 Đợt 1, câu hỏi D2 trên trang duyệt thiết kế (chủ dự án chọn phương án 1 ngày
  05/12/2026); A11 trình cài một lệnh, A12 mở thử nghiệm cho người dùng khác; ISO/IEC 27001:2022
  A.5.17 (thông tin xác thực), A.8.5 (xác thực an toàn), A.8.32 (quản lý thay đổi)

## Bối cảnh

Từ v0.0.3, Eve được cài cho người dùng khác ngoài chủ dự án. Người cài (quản trị máy chủ) và
người dùng Eve thường là hai người. Với `eve owner create`, người cài gõ mật khẩu và thấy khoá
TOTP của người dùng; người dùng phải tin rằng người cài không giữ lại. ADR 0004 cố ý không có trang
"thiết lập lần đầu" để bản cài mới không bị chiếm từ mạng. Mã nguồn mẫu từng có mã thiết lập rồi bỏ
(bản 0.64.47): người đầu tiên mở trang tạo được tài khoản, và đã có sự cố người lạ tạo tài khoản qua
đường hầm công khai.

## Quyết định

1. Trang "Thiết lập lần đầu" chỉ mở khi Eve chưa có tài khoản chủ **và** đang có một mã thiết lập
   còn hiệu lực. Không có mã thì trang chỉ hướng dẫn lệnh tạo mã; không ai tạo được tài khoản.
2. Mã do lệnh `eve owner setup-code` trên máy chủ tạo (trình cài gọi lệnh này): 20 ký tự từ bảng
   31 ký tự dễ đọc (~99 bit), dùng một lần, hết hạn sau 24 giờ. Tạo mã mới thì mã cũ hết hiệu lực.
   Đĩa chỉ lưu SHA-256 của mã (tệp `owner-setup.json`, quyền 0600). Từ v0.1.28 nhập sai không
   còn huỷ mã (trước đó sai 5 lần thì huỷ, nên người lạ tới được cổng web huỷ được mọi mã mà không
   cần đăng nhập, SEC1-002): lần sai được đếm theo địa chỉ IP với cùng mức khoá như đăng nhập sai
   (5 lần thì địa chỉ đó chờ 15 phút, gấp đôi mỗi lần lặp) và được ghi vào nhật ký bảo mật
   (`auth.setup_code`). Tạo mã mới thì bộ đếm của mọi địa chỉ bắt đầu lại.
3. Thêm giới hạn theo IP như đăng nhập (`setup:<ip>`), và một khoá tuần tự ở bước cuối để hai
   trình duyệt không cùng tạo chủ.
4. Người dùng tự đặt tên đăng nhập, mật khẩu (cùng chính sách Argon2 như ADR 0004) và quét mã QR
   TOTP trong trình duyệt. Khoá TOTP chỉ được lưu sau khi người dùng nhập đúng một mã 6 số; bước
   thời gian của mã đó được ghi lại nên không dùng lại để đăng nhập được.
5. Tạo xong thì mã bị xoá; trang trở về đăng nhập bình thường. Nhật ký kiểm toán ghi
   `actor=setup:<ip>`.
6. `eve owner create` vẫn giữ cho ai muốn tạo chủ bằng dòng lệnh.

## Hệ quả

- Người cài không biết mật khẩu và khoá TOTP của người dùng (tách nhiệm vụ, A.5.3).
- Rủi ro còn lại: ai thấy được mã (tin nhắn, ảnh chụp màn hình) trong 24 giờ và vào được trang Eve
  thì tạo được tài khoản trước người dùng. Giảm bằng: mã dùng một lần, hết hạn ngắn, trình cài mặc
  định chỉ mở Eve ở 127.0.0.1 (D3), và người dùng thấy "đã có tài khoản chủ" nếu bị tạo trước, khi đó
  người cài xoá và cài lại.
- Mã QR tạo trên máy chủ bằng `segno` (BSD-3-Clause) thành ảnh SVG dạng `data:`, không gọi dịch
  vụ ngoài.
