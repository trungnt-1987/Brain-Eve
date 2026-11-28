# Rà soát bảo mật độc lập M9 PR9: Cài đặt, Tài khoản và bảo mật (28/11/2026)

- Phạm vi: EVE-088 (M9 PR9, câu hỏi vòng 12 S1–S7) trên nhánh `claude/project-thread-6h8u1y`, so
  với `eve-dev` tại `15780e1`:
  - máy chủ: `eve.auth` (`passwords`: chính sách mật khẩu; `devices`: đọc tên trình duyệt;
    `service`: `change_password`, `list_sessions`, `end_session`, `end_other_sessions`,
    `_reissue`; `routes`: 6 đường API mới), `eve.security.audit_view` (đọc nhật ký, CSV),
    `eve.system` (`GET /api/system/about`), dấu build trong `server/Dockerfile`;
  - giao diện `web/src/features/settings/` (khung Cài đặt, `PasswordForm`, `DeviceList`,
    `SecurityLog`, phím tắt và hộp "?", `AboutSection`).
- Căn cứ: ISO/IEC 27001:2022 A.5.15 (kiểm soát truy cập), A.5.17 (thông tin xác thực), A.8.5
  (xác thực an toàn), A.8.15 (ghi nhật ký), A.8.28 (lập trình an toàn).
- Cách làm: một tác tử riêng, chỉ đọc, rà theo các hướng sau:
  - phân quyền: phiên của người khác, vai trò, phiên đang khoá;
  - dùng lại mã 2 lớp, tranh chấp khi đổi mật khẩu hoặc đăng xuất cùng lúc;
  - vượt khoá tài khoản và giới hạn tần suất;
  - cookie và mã CSRF cũ còn dùng được sau khi đổi mật khẩu;
  - đảo ngược mã tham chiếu phiên;
  - tính toàn vẹn của nhật ký kiểm toán;
  - CSV và công thức Excel, ký tự đại diện LIKE, phân trang, lộ thông tin;
  - XSS ở dòng nhật ký và tên thiết bị; bẫy phím ở hộp "?".

  Tác tử viết thêm bài thử ngoài kho để xác nhận các điểm đánh dấu "đã thử".

## Kết quả

Không có phát hiện mức cao. Có 1 mức trung bình, 4 mức thấp, 4 ghi chú. Đã sửa 7 điểm trong PR
này. Ghi nhận 2 điểm.

| Mã | Mức | Nhận xét | Xử lý |
|---|---|---|---|
| M1 | Trung bình | Đăng xuất một thiết bị hoặc mọi thiết bị khác chỉ cần cookie và mã CSRF. Người lấy được một phiên đang mở có thể hỏi danh sách liên tục và đăng xuất mọi lần chủ đăng nhập lại. Chủ không kịp vào Đổi mật khẩu, chỉ cứu được bằng lệnh `eve owner reset-password` | Đã sửa: cả hai việc cần mã 2 lớp mới (`confirm_totp`, nhận một bước thời gian một lần). Mã sai tính vào khoá tài khoản như đăng nhập sai. Hai đường đổi thành `POST /api/auth/sessions/{ref}/end` và `POST /api/auth/sessions/end-others`, thân `{totp}`, giới hạn tần suất `sessions:{ip}`. Giao diện hiện ô mã trong hộp xác nhận. Ghi vào bảng giữ/bỏ PR9, mục A10 |
| L1 | Thấp | Mở khoá bằng PIN đọc phiên rồi xoá và tạo phiên mới. Nếu lệnh đăng xuất từ thiết bị khác xen vào giữa, phiên mới sinh ra không bị thu hồi. `end_session` có thể gặp lỗi 500 khi phiên vừa đổi mã | Đã sửa: `_reissue` xoá bằng `DELETE ... WHERE revoked_at IS NULL` và kiểm tra số dòng (0 dòng thì báo phiên hết hạn, giao dịch quay lại). `end_session` thu hồi bằng một lệnh `UPDATE` có kiểm tra số dòng (0 dòng thì 404, giao diện tải lại danh sách) |
| L2 | Thấp | Chặn mật khẩu phổ biến dễ lách: `Passw0rd2026!`, `P@ssword2026`, `Qw3rty123456`, `Adm1n1strator!`, `mậtkhẩu2026!`, `adminadminadmin1` đều được nhận | Đã sửa: bỏ dấu tiếng Việt trước khi so; đọc chữ số và ký hiệu thay chữ (0→o, 1→i/l, 3→e, 4/@→a, 5/$→s, 7→t); nhận mọi chuỗi chỉ gồm từ phổ biến (bao nhiêu từ cũng được). Các ví dụ trên thành ca kiểm thử |
| L3 | Thấp | Đăng nhập với tên không tồn tại ghi nguyên chữ đã gõ vào `target`. Nếu chủ gõ nhầm mật khẩu vào ô tên, mật khẩu hiện rõ trên trang Nhật ký bảo mật và trong tệp CSV | Đã sửa: khi `reason=unknown_user`, trang và CSV chỉ hiện chữ đầu và độ dài (`s…(16)`). Áp dụng cả cho dòng cũ. Log JSON của máy chủ (logger `eve.audit`) giữ như trước, chỉ quản trị viên máy chủ đọc được |
| L4 | Thấp | `before` không có cận trên: `?before=10**20` gây lỗi 500 | Đã sửa: `le=2**63-1`, quá cận trả 422 |
| N1 | Ghi chú | Chỉ việc tải CSV được ghi kiểm toán; xem từng trang (200 dòng) thì không | Ghi nhận: xem nhật ký cần phiên chủ đang mở khoá. Ghi mỗi lần xem làm nhật ký đầy sự kiện "đã xem nhật ký". Việc tải CSV là dữ liệu rời khỏi Eve nên được ghi. Ghi vào R82 |
| N2 | Ghi chú | `GET /api/system/about` chưa kiểm tra vai trò chủ | Đã sửa: chỉ vai trò `owner` (403 nếu khác) |
| N3 | Ghi chú | Mỗi lần tải CSV đọc tới 50.000 dòng vào bộ nhớ, chỉ có giới hạn chung theo IP | Đã sửa: thêm giới hạn riêng `audit-csv:{ip}` (cùng mức với lần thử đăng nhập mỗi phút) |
| N4 | Ghi chú | Đăng xuất một thiết bị không đóng ngay kết nối trò chuyện (WebSocket) đang mở của thiết bị đó. Có từ trước PR này | Ghi nhận: kết nối tự kiểm tra lại phiên ở khung tin hoặc ping kế tiếp. Để vào việc sau |

Đã kiểm tra, không thấy vấn đề:

- **Đổi mật khẩu:** sau khi đổi, cookie cũ bị từ chối (401) và mã CSRF cũ bị từ chối (403), đã thử. Mọi phiên khác bị thu hồi. Phiên này nhận cookie, mã CSRF và thời hạn mới.
- **Mã 2 lớp:** bước thời gian được nhận một lần, nên dùng lại thì thất bại và bị tính là lần sai. Chính sách mật khẩu được kiểm trước khi dùng mã. Sai mật khẩu và sai mã cùng một câu trả lời. Lần sai tính chung giới hạn theo IP và bộ đếm khoá tài khoản với đăng nhập.
- **Đổi mật khẩu cùng lúc:** hai lần đổi xếp hàng ở lệnh cập nhật người dùng; bên thua quay lại.
- **Phiên đang khoá:** mọi đường mới cần phiên chưa khoá (423 khi đang khoá).
- **CSRF:** POST cần mã CSRF (403 nếu thiếu) và qua kiểm tra Origin.
- **Đường dẫn Bộ não:** đường có tiền tố Bộ não trả 404.
- **Mã tham chiếu phiên:** chỉ thuộc phiên của chính người dùng. Đây là SHA-256 cắt ngắn của mã phiên, mà mã phiên lại là băm của token. Không đảo ngược được, không dùng làm cookie được, so sánh thời gian hằng, có kiểm tra định dạng.
- **CSV:**
  - ô bắt đầu bằng `=`, `+`, `-`, `@`, tab, CR, LF được thêm `'` (đã thử với tên đăng nhập dựng sẵn);
  - mô-đun `csv` lo phần trích dẫn;
  - tên tệp trong `Content-Disposition` là chữ cố định;
  - có `no-store` và `nosniff`.
- **Bộ lọc:** mẫu LIKE là hằng và đã thoát ký tự. Loại và kết quả chỉ nhận giá trị cố định. `limit` tối đa 200, `days` tối đa 90.
- **Hiển thị:** dòng nhật ký và tên thiết bị là chữ React. Liên kết duy nhất trỏ tới tệp giấy phép cố định.
- **Hộp "?":** bỏ qua khi đang gõ chữ hoặc khi một hộp thoại khác đang mở. Esc đóng hộp, Tab giữ trong hộp, tiêu điểm trở lại chỗ cũ. Hộp gỡ ra sau lớp che khi khoá.
- **Dấu build:** `EVE_COMMIT` được trích dẫn trong `printf`. Máy chủ kiểm mã commit bằng regex và đọc tối đa 64 ký tự.
- **Dữ liệu cũ:** không đổi lược đồ, mật khẩu đang dùng vẫn đăng nhập được.

## Kiểm thử

- `pytest`: toàn bộ đạt (1421 ca trước khi sửa theo rà soát; chạy lại sau khi sửa, xem mô tả PR). `tests/test_account_security.py` có 40 ca, gồm:
  - M1: mã sai không đăng xuất ai và được tính là lần sai; mã đã dùng không dùng lại được;
  - L1: phiên đã thu hồi không được cấp lại;
  - L2: các mật khẩu lách ở trên;
  - L3: tên lạ bị che trên trang và trong CSV;
  - L4: `before` quá lớn trả 422.
- `vitest`: 346 đạt (hộp nhập mã khi đăng xuất thiết bị: mã sai, mã đúng, Huỷ).
- Playwright E2E: 29/29, thêm `09-settings.spec.ts`.
- `ruff`, `mypy`, `eslint`, `tsc`: sạch.

## Rà soát bổ sung sau các thay đổi Trung yêu cầu ngày 28/11

Phạm vi: commit `e8b8da0`. Nội dung gồm:

- tối đa 5 thiết bị;
- chỉ hỏi mã khi máy kia đăng nhập cùng lúc hoặc sau;
- nhật ký gọn 2 dòng.

Người rà soát độc lập (chỉ đọc, chạy thử trên bản sao `git archive`) không thấy lỗi Cao hay Trung bình. Theo người rà soát, một phiên cũ bị lấy không đăng xuất được phiên mới hơn của chủ khi chưa có mã. Các trường hợp đã thử:

- giờ trùng nhau;
- mở khoá bằng PIN;
- `authenticated_at` rỗng;
- giờ có và không có múi giờ;
- đăng nhập chen vào giữa.

Khi hai lần đăng nhập chạy cùng lúc ở mức 5 thiết bị, vẫn còn đúng 5 phiên.

| # | Mức | Phát hiện | Xử lý |
|---|---|---|---|
| L1 | Thấp | Phiên cũ thử đăng xuất máy mới hơn mà không có mã chỉ nhận lỗi 400 `totp_required` và không để lại dấu vết. Đây lại là dấu hiệu rõ nhất của phiên bị lấy | Đã sửa: ghi `account.session_end` / `account.sessions_end_others` kết quả `denied`, `reason=code_needed`. Không tính vào khoá tài khoản. Sự kiện thuộc nhóm quan trọng. Trang hiện "thiếu mã 2 lớp" |
| L2 | Thấp | Thứ tự đăng nhập dựa vào đồng hồ. Đồng hồ máy chủ lùi (NTP, khôi phục snapshot VM) thì lần đăng nhập mới có giờ sớm hơn phiên bị lấy, nên phiên đó đăng xuất được máy mới mà không cần mã | Đã sửa: giờ đăng nhập mới (và mở khoá bằng mật khẩu) lấy giá trị lớn hơn giữa `now` và giờ đăng nhập mới nhất đang sống cộng 1 µs. Có ca kiểm thử lùi đồng hồ 5 phút |
| L3 | Thấp | Trình duyệt còn phiên mà đăng nhập lại (thẻ thứ hai đang ở trang đăng nhập) thì phiên cũ vẫn sống nhưng cookie đã bị ghi đè. Phiên đó chiếm một trong 5 chỗ, nên có thể đẩy một máy thật ra | Đã sửa: đăng nhập nhận mã phiên của cookie đang gửi kèm và kết thúc phiên đó trong cùng giao dịch, chỉ khi cùng người dùng |
| L4 | Thấp | Khi không cần mã, tiêu điểm nhảy vào nút "Đăng xuất" màu đỏ. Bấm Enter hai lần (hoặc giữ phím) là đăng xuất ngay | Đã sửa: tiêu điểm vào câu hỏi (`tabIndex=-1`), Enter không gửi. Có ca kiểm thử |
| N5 | Ghi chú | `account.session_limit` chỉ có IP của lần đăng nhập mới, không rõ máy nào bị đăng xuất | Đã sửa: thêm `target` (mã tham chiếu), `device_ip` và `signed_in` của máy bị đăng xuất. Trang hiện "IP máy đó …, đăng nhập lúc …" |
| N6 | Ghi chú | Kiểm toán ghi các dòng đã chọn, không phải các dòng `UPDATE` thật sự thu hồi (khác nhau được trên PostgreSQL) | Đã sửa: `UPDATE … RETURNING`, chỉ ghi các dòng trả về |
| N7 | Ghi chú (thiết kế) | Phiên mới hơn bị lấy (cookie ngay sau đăng nhập, mã bị lừa lấy) đăng xuất được mọi máy cũ hơn mà không cần mã | Ghi nhận và chấp nhận theo lựa chọn của Trung (A10). Đã ghi vào R81 cách khắc phục: đăng nhập lại, đăng xuất phiên lạ không cần mã, rồi đổi mật khẩu |
| N8 | Ghi chú | Dòng thứ hai của nhật ký bị cắt bằng dấu "…", chỉ đọc đủ qua `title` (không dùng được trên điện thoại) | Đã sửa: dòng thứ hai xuống dòng khi dài. Giới hạn 30 dòng giữ nguyên theo yêu cầu của Trung, cũ hơn thì tải CSV |
| N9 | Ghi chú | Câu giải thích chưa gắn với ô nhập mã | Đã sửa: `aria-describedby` |

Kiểm thử sau khi sửa:

- `tests/test_account_security.py`: 78 ca. Thêm các ca: lần thử bị từ chối được ghi, đăng nhập lại cùng trình duyệt, đồng hồ lùi, chi tiết máy bị đăng xuất.
- `vitest` phần Cài đặt: 34 ca. Thêm: tiêu điểm vào câu hỏi, cách ghi chi tiết.
- `tests/test_session_lock.py`: 2 ca dùng một trình duyệt để giả lập "thiết bị khác" đăng nhập. Sau khi sửa L3, hai ca này xoá cookie trước lần đăng nhập thứ hai, đúng như một thiết bị khác. Chạy lại cả tệp: 28 ca đạt.

Kết quả chạy toàn bộ trên bản cuối:

- `pytest`: 1468 ca đạt. Lần chạy toàn bộ được 1466 ca đạt và 2 ca hỏng ở trên; hai ca đó đã sửa và chạy lại riêng. Độ phủ 92,8%.
- `vitest`: 350 ca đạt.
- Playwright E2E: 29/29 đạt.
- `ruff`, `mypy`, `eslint`, `tsc`: sạch.
