# Rà soát bảo mật độc lập M11: màn hình Sao lưu (26/11/2026)

- Phạm vi: EVE-106 so với `eve-dev` tại `9e58294`. Gồm `eve.backup.screen`, `eve.backup.routes`
  (`/api/backup`), `eve.backup.service` (khoá chạy trùng, đích chính và dự phòng),
  `eve.backup.rclone.remote_providers`, các biến mới trong `eve.core.config`, và giao diện
  `web/src/features/backup/`.
- Quyết định của anh Trung:
  - Vòng 6 E1–E3: trang gồm trạng thái, lịch sử, Sao lưu ngay, Kiểm tra khôi phục, đích đám mây,
    tải về cần TOTP. Lịch chỉ xem. Mỗi nút tối đa 1 lần trong 10 phút, không cần TOTP.
  - 26/11: Google Drive và OneDrive, một đích chính và một đích dự phòng. Synology "Đang phát
    triển".
- Căn cứ: ISO/IEC 27001:2022 A.5.15, A.8.5 (xác thực), A.8.12 (chống rò rỉ dữ liệu),
  A.8.13 (sao lưu), A.8.15 (ghi nhật ký), A.8.24 (mật mã), A.5.23 (dịch vụ đám mây), A.8.28.
- Cách làm: một tác tử riêng, chỉ đọc. Tác tử rà các đường tấn công sau:
  - đường dẫn tệp qua tên bản sao lưu hoặc mã tải;
  - dùng lại, đoán hoặc dùng chéo mã tải;
  - CSRF;
  - vượt TOTP và đếm khoá tài khoản;
  - lộ bí mật, đường dẫn hoặc `rclone.conf` qua API, nhật ký hay log;
  - tranh chấp giữa cờ trong tiến trình và khoá tệp dùng chung với CLI.

## Kết quả

Không có phát hiện mức cao hoặc trung bình. Kiểm thử: 10 bài mới trong
`tests/test_backup_screen.py`, 6 bài vitest. Mọi mục dưới đã sửa trong cùng PR.

| Mã | Phát hiện | Xử lý |
|---|---|---|
| B1 (thấp) | Lỗi "rclone config not found: /var/lib/eve/keys/rclone.conf" đi vào kết quả việc, nhật ký và API, làm lộ đường dẫn thư mục khoá | Thiếu rclone hoặc `rclone.conf` thì hiện một câu cố định. Mọi thông báo khác hiện trên màn hình đều bỏ đường dẫn (`clean()`) |
| B2 (thấp) | Lỗi kiểm tra khôi phục có thể kèm stderr của git và đường dẫn tạm | Các lỗi gửi lên màn hình đều qua `clean()` và giới hạn độ dài |
| B3 (thấp, A.8.15) | Nhật ký ghi "đã tải" ngay khi cấp mã, kể cả khi tệp chưa từng được tải | Ghi `backup.download_offer` khi cấp mã. Khi tải thật, ghi `backup.download` thành công hoặc thất bại (mã hết hạn hoặc đã dùng) |
| B4 (thấp) | Bộ hẹn giờ chạy theo múi giờ của máy chủ, còn màn hình tính theo `EVE_TIMEZONE`, nên trên máy chủ để UTC sẽ lệch 7 giờ | `eve-backup.timer` ghi rõ `02:30:00 Asia/Ho_Chi_Minh`; tài liệu nhắc đổi cả `EVE_BACKUP_SCHEDULE` |
| B5 (ghi chú) | Một người dùng khác gọi mã tải thì mã của chủ bị mất | Kiểm tra người dùng trước rồi mới huỷ mã |
| B6 (ghi chú) | Mã tải hết hạn thì trình duyệt rời ứng dụng, mở trang lỗi JSON | Liên kết có thuộc tính `download`, nên trình duyệt lưu thành tệp chứ không chuyển trang |
| B7 (ghi chú) | Đẩy lên đích lỗi không phải `EveError` (ví dụ rclone quá 6 giờ) thì không ghi nhật ký, màn hình vẫn hiện lần gửi cũ | Mọi lỗi khi đẩy đều được ghi `backup.push` thất bại |

## Đã kiểm tra và ổn

- **Tên bản sao lưu:** phải khớp hoàn toàn mẫu `eve-backup-<giờ UTC>.tar.gz`, sau đó `resolve()`
  và kiểm tra thư mục cha. Không đi ra ngoài thư mục được, symlink bị từ chối.
- **Mã tải:** 192 bit ngẫu nhiên, dùng một lần, hết hạn sau 60 giây theo đồng hồ đơn điệu, gắn
  với người dùng.
- **CSRF:** hai yêu cầu POST đều cần phiên và `X-CSRF-Token`.
- **TOTP:** dùng cùng đường với `secrets_api`. Thiếu mã thì không tính vào lần khoá, sai mã thì
  có tính; mã đã dùng không dùng lại được.
- **`rclone.conf`:** chỉ đọc hai khoá `type` và `remote`, không nội suy giá trị. Tệp cấu hình đã
  đặt mật khẩu thì trả về "unknown". Không giá trị bí mật nào xuất hiện trong phản hồi.
- **Khoá chạy trùng:**
  - Không có `await` giữa bước kiểm tra cờ và bước đặt cờ.
  - `flock` chặn được cả trong tiến trình lẫn với CLI.
  - Tiến trình con không được hưởng khoá; khoá luôn được nhả trong `finally`.
  - Khi CLI hoặc lịch đang giữ khoá, người dùng không bị tính vào giới hạn 10 phút.
- **Tên remote:** không cho bắt đầu bằng `-`, nên không thể bị hiểu là tuỳ chọn của rclone.

## Rủi ro còn lại (chấp nhận)

- **R-M11-B1:** bản tải về chưa mã hoá (giống bản tại chỗ, SR-06 của M8).
  - Giảm thiểu: cần mã TOTP, liên kết dùng một lần, nhật ký ghi lại, và màn hình cảnh báo rõ.
  - Mã hoá bản sao lưu tại chỗ là việc của v0.1.
- **R-M11-B2:** nút Sao lưu ngay và Kiểm tra khôi phục không cần TOTP (anh Trung chọn ở E3).
  - Giảm thiểu: giới hạn 1 lần trong 10 phút và mỗi lúc chỉ chạy một việc.
  - Hai nút chỉ tạo hoặc kiểm tra bản sao lưu, không xoá hay ghi đè dữ liệu thật.

## Bổ sung 28/11: đưa lên bố cục nhiều Brain (ADR 0012)

Phạm vi: `/api/backup` thành nhóm API chung của máy chủ (không nhận `/api/b/<id>/`), chỉ vai trò
`owner`, `BackupScreen` nằm ở `CoreState` với nhật ký kiểm toán chung, bản nén định dạng 2 gồm mọi
Brain; dòng "Sao lưu" ở Nhiệm vụ > Eve làm đọc trạng thái thật. Rà soát độc lập lần 2: không có
mức Cao hay Trung bình.

| Mã | Mức | Phát hiện | Xử lý |
|---|---|---|---|
| L1 | Thấp | Bản sao lưu lúc tách `eve.db` (lần khởi động đầu sau nâng cấp) không giữ khoá `.eve-backup.lock`; nếu trùng giây với lịch thì có thể ghi chung tệp tạm | Chấp nhận: chỉ chạy một lần, máy thử đã tách xong; ghi lại để xử lý khi sửa mã tách |
| L2 | Thấp | Tắt máy chủ khi đang "Sao lưu ngay" để lại tệp `.partial` mãi mãi | Đã sửa: lúc tắt chờ việc đang chạy tối đa 8 giây; lần sao lưu sau (đang giữ khoá) xoá tệp dở |
| L3 | Thấp | Xoá bớt bản cũ đúng lúc màn hình đọc danh sách thì trả lỗi 500 | Đã sửa: tệp vừa biến mất được bỏ qua. Tải về đúng bản vừa bị xoá thì trả 404 (đã ghi nhật ký) |
| N1 | Ghi chú | Lấy và xoá mã tải về không nguyên tử | Đã sửa: dùng `pop`, yêu cầu thứ hai nhận 404 |
| N2 | Ghi chú | Bộ não trong thùng rác (còn khôi phục được 30 ngày) không có trong bản sao lưu mới | Đã sửa theo anh Trung (29/11): bản sao lưu gồm cả bộ não trong thùng rác; xoá hẳn (bằng tay hoặc tự động sau 30 ngày) chờ khi đang có việc sao lưu (409 `backup_busy`, lượt tự động thử lại sau 6 giờ) |
| N3 | Ghi chú | Các API chung cần ít nhất một Brain đang mở để kiểm tra phiên | Có sẵn từ 2b-1, giống `/api/brains`; giữ nguyên |
| N4 | Ghi chú | Lần sao lưu lúc tách không ghi tên tệp vào nhật ký | Hiển thị, không ảnh hưởng an toàn |

- **R-M11-B3 (đã đóng 29/11):** bộ não trong thùng rác trước đây chỉ còn trong các bản sao lưu cũ;
  nay mọi bản sao lưu đều có nó cho tới khi bị xoá hẳn.
