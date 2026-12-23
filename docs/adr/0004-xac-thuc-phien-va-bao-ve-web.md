# ADR 0004: Xác thực, phiên và bảo vệ web

- Trạng thái: Chấp nhận (18/11/2026)
- Căn cứ: EVE-012, EVE-013, EVE-014; yêu cầu SEC-01..SEC-06 trong đặc tả hành vi

## Bối cảnh

Eve v0 phục vụ một chủ sở hữu, chạy trong LAN rồi ra internet qua Cloudflare Tunnel (M7).
Cần chống chiếm tài khoản, CSRF, DNS rebinding và lộ bí mật mà không thêm dịch vụ ngoài.

## Quyết định

1. **Tạo chủ sở hữu chỉ bằng CLI** (`eve owner create`) trên máy chủ. Web không có trang
   "thiết lập lần đầu", nên bản cài mới không thể bị chiếm từ mạng.
   *Sửa đổi 05/12/2026 (ADR 0015):* có thêm trang thiết lập lần đầu, chỉ mở khi máy chủ đã tạo một
   mã thiết lập dùng một lần.
2. **Mật khẩu Argon2id + TOTP bắt buộc** (RFC 6238, cửa sổ ±30 giây). Mã đã dùng không dùng lại
   được (lưu bước thời gian cuối). Mọi lỗi đăng nhập trả cùng một thông báo.
3. **Khoá hai mức, tăng dần** (sửa đổi 19/11/2026 sau rà soát):
   - Theo **IP**: 5 lần sai liên tiếp thì IP đó bị khoá 15 phút, mỗi lần sau gấp đôi (tối đa ×32).
     Người lạ biết tên đăng nhập không khoá được chủ tài khoản đang dùng IP khác.
   - Theo **tài khoản**: tổng 50 lần sai từ mọi IP thì khoá cả tài khoản (cùng cách tăng dần),
     chặn dò rải trên nhiều IP. Mở bằng `eve owner unlock`.
   - Bộ đếm tài khoản tăng bằng một câu SQL nguyên tử; bước TOTP được "giành" bằng UPDATE có
     điều kiện, nên gửi song song không vượt được giới hạn và một mã chỉ dùng được một lần.
   - *Sửa đổi v0.1.28 (kiểm thử bảo mật vòng 1, không đổi các ngưỡng trên):* (a) mỗi lần thử được
     "giữ chỗ" trong bộ đếm theo IP trước khi kiểm mật khẩu, nên các yêu cầu gửi cùng lúc cũng chỉ
     được kiểm 5 mật khẩu và IP chỉ bị khoá một lần; (b) khoá theo IP nằm trong bộ nhớ của máy
     chủ, lệnh `eve owner unlock` (hoặc `reset-password`) chạy ở tiến trình khác nên máy chủ đọc
     sự kiện `user.unlock` trong nhật ký để bỏ các khoá IP có trước lệnh đó; (c) tên đăng nhập
     không tồn tại cũng nhận câu "tài khoản tạm khoá" sau cùng số lần sai như tài khoản thật (bộ
     đếm trong bộ nhớ), để câu trả lời không cho biết tên nào có thật; (d) tên đăng nhập không
     khớp tài khoản nào chỉ được ghi vào nhật ký dưới dạng ký tự đầu và độ dài, vì đó có thể là
     mật khẩu gõ nhầm ô.
4. **Phiên dạng cookie mờ** (`eve_session`, hoặc `__Host-eve_session` khi HTTPS): HttpOnly,
   SameSite=Strict. CSDL chỉ lưu SHA-256 của cookie. Hết hạn 60 phút không dùng hoặc 12 giờ.
5. **CSRF hai lớp**: (a) mọi request thay đổi dữ liệu và mọi WebSocket phải có `Origin`
   (hoặc `Referer`) nằm trong `EVE_ALLOWED_ORIGINS`; (b) request đã đăng nhập phải gửi
   `X-CSRF-Token` khớp token của phiên. Đường dẫn `/webhooks/` được miễn lớp (a) vì sẽ kiểm
   chữ ký nền tảng (M7).
6. **Chống DNS rebinding**: từ chối request có `Host` ngoài `EVE_ALLOWED_HOSTS`.
7. **Giới hạn tần suất trong bộ nhớ** theo IP (120/phút cho API, 10/phút cho đăng nhập).
   Chỉ tin header IP của proxy khi đặt `EVE_TRUSTED_PROXY_HEADER`.
8. **Kho bí mật Fernet** (MultiFernet) với khoá chủ ở tệp riêng quyền 600; xoay khoá bằng
   `eve keys rotate` (thêm khoá mới, mã hoá lại, bỏ khoá cũ).

## Hệ quả

- Cần thêm bước CLI khi cài; đổi lại không có cửa sau qua web.
- Giới hạn tần suất trong bộ nhớ chỉ đúng với một tiến trình; khi chạy nhiều bản (v0.3) cần
  chuyển sang kho chung.
- Mất khoá chủ là mất mọi bí mật: bắt buộc sao lưu khoá theo
  [docs/security/khoa-chu-va-sao-luu.md](../security/khoa-chu-va-sao-luu.md).
