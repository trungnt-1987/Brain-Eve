# ADR 0020: Xác thực 2 lớp tuỳ chọn và tài khoản tạo ngay khi cài

- Trạng thái: Chấp nhận (07/12/2026)
- Sửa đổi: ADR 0004 (TOTP bắt buộc khi đăng nhập), ADR 0015 quyết định 4 (quét mã QR khi thiết
  lập lần đầu)
- Căn cứ: v0.0.3 Đợt 5, bảng câu hỏi 2 (A1, A2) và bảng 3 (T1 phương án 1), chủ dự án trả lời
  06/12/2026; yêu cầu "cho phép bật tắt bảo mật 2 lớp" 06/12/2026; mã nguồn mẫu 0.692.0
  (`install.sh` hỏi tài khoản, `/auth/2fa/*`); ISO/IEC 27001:2022 A.5.17, A.8.5, A.8.32

## Bối cảnh

Đến v0.0.3 Đợt 4, Eve bắt buộc TOTP: mọi tài khoản chủ phải quét mã QR lúc tạo, đăng nhập luôn hỏi
mã 6 số, các bước nhạy cảm (xoá dự án, Toàn quyền, quay lại bản cũ, đăng xuất thiết bị mới hơn...)
hỏi mã mới. Người dùng mới cài thấy bước này nặng. Mã nguồn mẫu cho xác thực 2 lớp là tuỳ chọn,
bật và tắt trong cài đặt, và trình cài hỏi tên đăng nhập, mật khẩu ngay (Enter thì tự tạo mật khẩu,
in một lần). Chủ dự án chọn: tạo tài khoản ngay khi cài, không bắt quét hay nhập TOTP ở bước này;
TOTP chỉ bật khi người dùng cần; có công tắc bật và tắt trong Eve.

## Quyết định

1. Xác thực 2 lớp là tuỳ chọn ở mọi nơi tạo tài khoản: trình cài, trang thiết lập lần đầu (ô
   "Bật xác thực 2 lớp ngay", mặc định không tích) và `eve owner create` (cờ `--2fa`).
2. Trình cài `deploy/eve-cai-dat.sh` hỏi "cài để tự dùng hay cho người khác". Tự dùng: hỏi tên
   đăng nhập (mặc định `admin`) và mật khẩu (Enter, `--tu-dong` hoặc không có bàn phím thì tự tạo 20
   ký tự ngẫu nhiên, in ra màn hình một lần, không ghi nhật ký). Mật khẩu đi vào máy chủ qua stdin
   (`eve owner create --password-stdin`), không nằm trong tham số lệnh hay `.env`, chỉ lưu dạng
   Argon2 (khác mẫu, nơi mật khẩu nằm trong `.env`). Mật khẩu tự tạo được đánh dấu để Eve nhắc đổi.
   Cho người khác (`--cho-nguoi-khac`): giữ mã thiết lập một lần như ADR 0015.
3. Đăng nhập: tài khoản không bật 2 lớp chỉ cần tên và mật khẩu. Tài khoản đã bật: mật khẩu đúng mà
   thiếu mã thì máy chủ trả `totp_required` (không tính là một lần sai, như `needs_2fa` của mẫu),
   trang đăng nhập hiện ô mã. Ô mã nhận mã 6 số hoặc mã khôi phục.
4. Bật trong Cài đặt > Tài khoản và bảo mật > Xác thực 2 lớp: mật khẩu, rồi khoá mới (mã QR vẽ trên
   máy chủ) chờ xác nhận tối đa 15 phút, lưu mã hoá trong CSDL; nhập đúng một mã thì mới bật. Trả về
   10 mã khôi phục dạng `XXXX-XXXX-XXXX` (bảng 31 ký tự dễ đọc, khoảng 59 bit), hiện một lần, chỉ
   lưu SHA-256 có muối; mỗi mã dùng một lần.
5. Tắt cần mật khẩu **và** mã 6 số hiện tại hoặc một mã khôi phục (hạ mức bảo vệ nên đòi cả hai,
   như mẫu). Tạo lại bộ mã khôi phục cần mật khẩu. Bật, tắt, tạo lại mã, đăng nhập bằng mã khôi
   phục: ghi kiểm toán và báo lên chuông. Quản trị máy chủ tắt được bằng
   `eve owner reset-totp <tên> --off` (mất cả điện thoại lẫn mã khôi phục), lệnh đăng xuất mọi
   thiết bị.
6. Khi tài khoản chưa bật 2 lớp, mọi bước trước đây hỏi mã TOTP mới thì hỏi mật khẩu hoặc PIN
   (`confirm_secret`, cùng bộ đếm khoá tài khoản). Khi đã bật, vẫn hỏi mã 6 số như cũ.
7. Khoá TOTP không giải mã được (khoá chủ đổi hoặc mất) thì vẫn hỏi mã: chỉ mã khôi phục vào được,
   không bao giờ lùi về chỉ mật khẩu (đóng an toàn, như mẫu).
8. Sau lần đăng nhập đầu tiên: hộp Chào mừng (tên hiển thị, Model chính, múi giờ, bỏ qua được);
   sau đó dải nhắc "Nên bật xác thực 2 lớp" với "Để sau" (ẩn 30 ngày), và dải nhắc đổi mật khẩu
   khi mật khẩu do trình cài tạo.

## Hệ quả

- Tài khoản chưa bật 2 lớp chỉ còn mật khẩu (Argon2id, khoá theo IP và theo tài khoản, giới hạn
  tần suất). Rủi ro này do người dùng chọn; Eve nhắc bật và ghi trong sổ rủi ro (R150).
- Mật khẩu tự tạo hiện trên màn hình người cài một lần; ai đứng cạnh hoặc chụp màn hình thấy được.
  Giảm bằng: không ghi nhật ký, nhắc đổi sau khi đăng nhập, cài cho người khác thì dùng mã thiết lập.
- Câu trả lời `totp_required` cho biết mật khẩu đúng. Chỉ xảy ra sau khi đã qua giới hạn tần suất
  và khoá tài khoản, giống mẫu và các dịch vụ lớn.
- Hạ cấp CSDL về trước c0008 khi có tài khoản tắt 2 lớp thì bản cũ không đăng nhập được: chỉ hạ
  cấp sau khi bật lại 2 lớp (ghi trong migration).
