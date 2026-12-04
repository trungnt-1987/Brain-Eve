# Rà soát bảo mật độc lập M12: ảnh đại diện và tên hiển thị (03/12/2026)

- Phạm vi: D2-31, Cài đặt > Tài khoản và bảo mật:
  - `eve.auth.avatar` (mới): kiểm PNG, kho tệp `data/avatars`, kiểm tên hiển thị;
  - `eve.auth.routes`: `PUT /api/auth/profile`, `PUT` và `DELETE /api/auth/avatar`, `GET /api/auth/avatar/{tên}`;
  - `eve.auth.service`, `eve.auth.models`, migration core `c0006_profile`;
  - web: `ProfileEditor.tsx`, `avatarImage.ts`, `shell/UserAvatar.tsx`.
- Căn cứ: ISO/IEC 27001:2022 A.8.12, A.8.23, A.8.26, A.8.28.
- Cách làm: một tác tử riêng, chỉ đọc. Đường tấn công được rà: đi ngược thư mục, ghi hoặc đọc
  tệp tuỳ ý, XSS lưu trữ qua tệp ảnh hoặc tên hiển thị, đoán kiểu nội dung, polyglot SVG/HTML,
  thân yêu cầu lớn, tranh chấp khi tải cùng lúc, CSRF, quyền xem ảnh, cache, nhật ký, giả mạo
  Unicode, an toàn migration.

## Kết quả

Không có phát hiện mức cao hoặc trung bình. Tên tệp do máy chủ sinh, chỉ nhận theo mẫu
`u<số>-<16 hex>.png` và phải là ảnh hiện tại của một tài khoản; ảnh phát dạng `image/png` với
`nosniff` và CSP chặn mọi thứ; tên hiển thị chỉ hiện dạng chữ trong React; tải lên kiểm CSRF
trước khi đọc thân, giới hạn 512 KB cả khi gửi theo khối.

| # | Mức | Phát hiện | Xử lý |
|---|-----|-----------|-------|
| 1 | Chức năng | Ảnh xem trước trong hộp "Sửa thông tin" dùng `blob:` nhưng CSP của app chỉ cho `img-src 'self' data:` | Đã sửa: xem trước bằng `data:` URL, không nới CSP |
| 2 | Thấp | Hai lần tải ảnh cùng lúc hoặc máy dừng giữa chừng để lại tệp mồ côi | Đã sửa: sau mỗi lần đổi ảnh, xoá ảnh không tài khoản nào dùng và tệp tạm còn sót |
| 3 | Thấp | Cache riêng 1 năm: máy dùng chung còn giữ ảnh sau khi đăng xuất | Đã sửa: 1 ngày |
| 4 | Thấp | Tệp bị xoá giữa lúc tìm và lúc gửi trả lỗi 500 | Đã sửa: đọc tệp trong `try`, thiếu thì 404 |
| 5 | Thông tin | Ảnh không nằm trong bản sao lưu | Chấp nhận, ghi trong CHANGELOG: khôi phục xong hiện chữ cái đầu |
| 6 | Thông tin | Mọi phiên đăng nhập xem được ảnh của mọi tài khoản | Chấp nhận cho v0 (một chủ); thêm kiểm chủ khi có nhiều tài khoản (v0.3) |
| 7 | Thông tin | Chữ cái đầu cắt đôi emoji | Đã sửa: lấy ký tự đầu theo Unicode |
| 8 | Thông tin | Ký tự ghép (Mn) và chữ trông giống nhau vẫn được nhận; emoji ghép ZWJ bị từ chối | Chấp nhận: chỉ chủ nhìn thấy tên |

Rủi ro mới: R97 (mức còn lại 1×3=3).
