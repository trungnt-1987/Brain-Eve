# Rà soát bảo mật độc lập M9 PR11b: Cập nhật ngay, Quay lại bản trước (28/11/2026)

- Phạm vi: M9 PR11b (ADR 0013 mục 9) trên nhánh cục bộ `pr11-local`, so với `7488190` (PR11a):
  - máy chủ: `deploy/updater/eve_updater.py` bước `apply` (chạy bằng root): kiểm chữ ký tag, quét
    yêu cầu, git dưới tài khoản sở hữu kho, sao lưu và đặt lại dữ liệu, kiểm sức khoẻ, tự quay lại,
    lịch sử; ba unit systemd `eve-updater-apply.service`, `eve-updater-apply.path`,
    `eve-updater-check.service`;
  - Eve: `eve.system.apply` (đọc `apply.json`), `eve.system.updates` (yêu cầu cập nhật, quay lại),
    hai đường `POST /api/system/update/apply` và `/rollback`, thông báo kết quả;
  - giao diện `web/src/features/update/` (Cập nhật ngay, tiến trình, Quay lại bản trước, Lịch sử);
  - tài liệu ADR 0013, `docs/ops/trinh-cap-nhat.md` mục 7, `ky-tag-phat-hanh.md`, `van-hanh.md` 5.6.
- Căn cứ: ISO/IEC 27001:2022 A.5.15 (kiểm soát truy cập), A.8.2 (quyền đặc quyền), A.8.8 (quản lý
  lỗ hổng kỹ thuật), A.8.13 (sao lưu), A.8.19 (cài phần mềm trên hệ thống vận hành), A.8.28 (lập
  trình an toàn), A.8.32 (quản lý thay đổi).
- Cách làm: một tác tử riêng rà `git diff 7488190..pr11-local` theo các hướng:
  - người chỉ có quyền đẩy lên GitHub, hoặc Eve đã bị chiếm, có làm root chạy mã chưa ký không;
  - đường leo quyền từ tài khoản sở hữu kho hay container lên root;
  - an toàn tệp khi root ghi, đọc, sao lưu, phục hồi (symlink, FIFO, tranh chấp);
  - mất điện, systemd dừng giữa chừng, khả năng khôi phục theo sổ tay;
  - từ chối dịch vụ, lịch sử bị làm nhiễu;
  - systemd hardening; phía Eve: phân quyền, TOTP, CSRF, đọc dữ liệu không tin cậy.

  Tác tử dựng lại các điểm đánh dấu "đã dựng lại" bằng kho git, tài khoản và bài thử tạm ngoài kho.

## Kết quả

Không có phát hiện mức cao. Có 3 mức trung bình, 5 mức thấp, 5 ghi chú. Đã sửa cả 13 điểm trong PR
này; riêng phần đầu ra `exec` của N3 được ghi nhận.

| Mã | Mức | Nhận xét | Xử lý |
|---|---|---|---|
| M1 | Trung bình | Khoá SSH đã ghim không phải cách duy nhất để tag được coi là đã ký. git chọn chương trình kiểm theo loại chữ ký trong tag, không theo `gpg.format`: tag ký OpenPGP được kiểm bằng `gpg` của chủ kho (keyring của họ, hoặc chương trình ghi trong cấu hình git của họ). Đã dựng lại: tag có khối PGP giả, cấu hình kho trỏ `gpg.program` tới script in `GOODSIG`, `git verify-tag` cũ trả 0 | Đã sửa: đọc đối tượng tag, chỉ nhận đúng một khối `SSH SIGNATURE` và không khối chữ ký loại khác; `verify-tag` thêm `gpg.program`, `gpg.openpgp.program`, `gpg.x509.program` = `/bin/false`; môi trường git có `GIT_NO_REPLACE_OBJECTS=1`. Bài thử mới với tag PGP và "gpg" nói dối. Sửa câu chữ ADR 9.1 và `ky-tag-phat-hanh.md` |
| M2 | Trung bình | Bản ghi `run.json` chỉ viết một lần trước mọi bước. Mất điện giữa chừng thì lịch sử ghi `from.commit`, `backup` trống, mọi bước `skipped`, trong khi migration đã chạy. Người vận hành theo sổ tay 5.6 sẽ không biết commit cũ, thư mục sao lưu, và bỏ qua phục hồi dữ liệu | Đã sửa: `run.json` viết lại sau từng bước, có thêm `stopped`, `touched`; bước đang chạy lúc bị cắt ghi `failed`. Bài thử cắt ngang ở bước kiểm sức khoẻ. Sổ tay 5.6 đọc `touched`, có cách tìm khi thông tin trống |
| M3 | Trung bình | `ReadWritePaths` nêu `/var/backups/eve-updater` khi thư mục chưa có: lần cài đầu unit không khởi động được (`226/NAMESPACE`) | Đã sửa: `ExecStartPre=+/usr/bin/install -d -m 0700 /var/backups/eve-updater`, và hướng dẫn 7.3 tạo sẵn thư mục. Cần thử thật trên VM thử (container không có systemd) |
| L1 | Thấp | `RestrictSUIDSGID=yes` làm hỏng phục hồi dữ liệu có bit setuid/setgid (tar không đặt lại được quyền), dẫn tới `revert_failed`. Đã dựng lại bằng bộ lọc seccomp tương đương | Đã sửa: bỏ `RestrictSUIDSGID` (script không tạo tệp như vậy). Mức phơi nhiễm `systemd-analyze security` 2.7, vẫn OK |
| L2 | Thấp | Eve bị chiếm gửi xen kẽ hai loại yêu cầu sai: mỗi lời từ chối thành một dòng, đẩy hết các lần chạy thật (và lời mời quay lại) ra khỏi lịch sử của root. Đã dựng lại với 200 lần | Đã sửa: chỉ giữ 20 lời từ chối mới nhất, không bao giờ bỏ lần chạy thật vì lời từ chối. Sổ tay 5.6 lọc theo `result`. Bài thử mới |
| L3 | Thấp | Sau `interrupted` hay `revert_failed`, lần cập nhật mới vẫn chạy được sau 5 phút, chồng thêm thay đổi lên máy ở trạng thái chưa rõ | Đã sửa: root để tệp `/var/lib/eve-updater/needs-attention`; mọi yêu cầu bị từ chối (`needs_attention`) và trang ghi lý do, cho tới khi người vận hành làm xong sổ tay 5.6 và xoá tệp. Bài thử mới. Ghi vào bảng giữ/bỏ PR11b, nhóm mới |
| L4 | Thấp | Dữ liệu ngoài `/opt/brain-eve` (`EVE_DATA_PATH`) sao lưu được nhưng không phục hồi được dưới `ProtectSystem=strict`: `revert_failed`, Eve dừng | Đã sửa: kiểm trước khi dừng Eve, thư mục cha của data và keys phải ghi được, không thì từ chối `layout_unsupported`. Hướng dẫn 7.1, 7.3 và chú thích trong unit nói thêm đường dẫn vào `ReadWritePaths` |
| L5 | Thấp | `Requires=docker.service`: Docker khởi động lại thì systemd dừng luôn lần chạy bằng SIGTERM, không quay lại, Eve có thể dừng | Đã sửa: `Wants=` thay `Requires=`; script bắt SIGTERM một lần và đặt lại như sau bước lỗi; `TimeoutStopSec=20min`, `KillMode=mixed`. Bài thử SIGTERM lúc build |
| N1 | Ghi chú | Tài khoản sở hữu kho nằm trong vùng tin cậy của root (nó vốn chạy được Docker): `.env`, `docker-compose.override.yml`, cấu hình git, `state/.lock` là FIFO hay bị giữ khoá | Đã sửa phần rẻ: `.lock` mở `O_NONBLOCK`, phải là tệp thường, chờ khoá tối đa 10 phút. Ghi rõ ranh giới vào ADR 9.2 |
| N2 | Ghi chú | Đo dung lượng lúc Eve còn chạy dùng `scandir` theo đường dẫn: thư mục bị đổi thành symlink thì root đi khắp máy; tệp thưa bị tính quá lớn | Đã sửa: duyệt bằng `os.fwalk` (theo fd, không theo link), tính theo block |
| N3 | Ghi chú | (a) Thư mục sao lưu đặt theo id do Eve chọn: id trùng thì `backup_failed` sau khi đã dừng Eve. (b) Phiên bản gốc lấy từ container cũ (Eve trả lời), dùng làm phiên bản phải khớp khi quay lại; đầu ra `exec` không giới hạn | (a) Đã sửa: root tự đặt tên (thời điểm và số ngẫu nhiên). (b) Đã sửa phần phiên bản: đọc `__version__` của commit bằng `git show`, container chỉ là phương án cuối. Ghi nhận phần đầu ra `exec`: chỉ đọc khi Eve đang chạy bản đã ký, giới hạn 30 giây; xem lại nếu có báo lỗi |
| N4 | Ghi chú | `main()` đặt `umask 022` đè `UMask=0077` của unit | Đã sửa: `umask 022` chỉ cho bước kiểm tra |
| N5 | Ghi chú | (a) Hướng dẫn 7.6 chép script root từ thư mục làm việc. (b) Sổ tay 5.6 viết cứng tag image `local`. (c) Tag đã ký bị xoá trên GitHub có thể bị đẩy lại. (d) Bản mới đổi chỗ gắn dữ liệu thì sao lưu, quay lại vẫn nhắm chỗ cũ | (a) Đã sửa: lấy từ tag đã `verify-tag` bằng `git show`, chép lại cả unit. (b) Đã sửa: đọc `EVE_IMAGE_TAG`. (c) Đã sửa: `ky-tag-phat-hanh.md` dặn phát hành bản mới hơn, không xoá tag. (d) Đã sửa: sau khi đổi mã, đọc lại compose; nơi để dữ liệu khác thì đặt lại mã trước khi dừng Eve (`layout_unsupported`). Bài thử mới |

## Phần đã kiểm và đạt

- Quét thư mục yêu cầu (root): `dir_fd`, `O_NOFOLLOW | O_NONBLOCK`, `fstat` phải là tệp thường tối
  đa 4 KB, JSON thuần ASCII, tên khớp mẫu và khớp nội dung. Symlink, FIFO, tệp lớn bị gỡ; thư mục
  đổi tên `.bad-*`. Không tạo được liên kết cứng qua bind mount (EXDEV).
- Kiểm tag (ngoài M1): tag nhẹ, tag trỏ tree hay blob, tag đã ký của bản khác chép sang tên mới,
  khoá không được ghim, tag bị dời, commit không nối tiếp HEAD hay không phải bản mới nhất: đều bị
  từ chối. Checkout đúng hash 40 ký tự dưới cùng khoá với bước kiểm tra, kiểm `rev-parse HEAD` sau
  đó.
- Git dưới tên chủ kho: đổi `user`, `group`, bỏ nhóm phụ, môi trường sạch,
  `core.hooksPath=/dev/null`. Root không chạy lệnh nào từ cây mã mới trước khi kiểm chữ ký.
- Sao lưu và phục hồi: `tar --create` không theo symlink, chạy khi `eve-server` đã dừng; thư mục
  700, tệp 600, `O_EXCL | O_NOFOLLOW`; bản dở bị xoá; phục hồi giải nén vào thư mục tạm rồi đổi chỗ
  bằng `rename`, hoàn tác ngược nếu lỗi. `prune_backups` giữ đúng bản lời mời quay lại cần.
- `write_file` của root: `mkstemp` (`O_EXCL | O_NOFOLLOW`), `fchmod` trên fd, `os.replace`.
- Phía Eve: `apply.json` đọc như dữ liệu không tin cậy (`O_NOFOLLOW | O_NONBLOCK`, giới hạn 1 MB,
  pydantic, mã lạ thành `internal`). Hai đường chỉ cho chủ, có CSRF, kiểm điều kiện trước rồi mới
  tiêu mã TOTP, có kiểm toán. Thông báo dùng lời cố định. Web không có `dangerouslySetInnerHTML`.
- Unit: `systemd-analyze verify` không lỗi; kết nối socket Docker vẫn được dưới
  `ProtectSystem=strict`.

## Sự cố trong lúc rà soát

Khi dựng lại M1, một lệnh `cd` lỗi khiến tác tử rà soát tạo nhầm tag thử `eve-v2.0.0` trong kho làm
việc và chạy một lần `git push origin eve-v2.0.0`. Lần đẩy bị proxy chặn (HTTP 403). Đã kiểm lại bằng
`git ls-remote`: GitHub chỉ có `eve-v0.0.0`, không có gì được đẩy lên. Tag thử đã xoá cục bộ; nhánh
`pr11-local` không đổi. Bài học: tác tử rà soát chỉ được làm trong thư mục tạm có kho riêng, không có
remote; lời giao việc lần sau ghi rõ "không bao giờ push".

## Kiểm thử sau khi sửa

- Bài mới: chỉ chữ ký SSH (tag PGP, "gpg" nói dối trong cấu hình kho), bản ghi sau mất điện ở bước
  kiểm sức khoẻ, SIGTERM lúc build, bản mới đổi chỗ dữ liệu, lời từ chối không đẩy lần chạy thật,
  `needs_attention` sau lần chạy bị cắt. Tên thư mục sao lưu đọc từ lịch sử của root.
- `test_eve_updater_apply.py`, `test_eve_updater.py`, `test_update*.py`, giấy phép: 329 đạt, 1 bỏ
  qua.
- `systemd-analyze verify` không lỗi; `security --offline` 2.7 OK.
- ruff, mypy (223 tệp), bandit, tsc, eslint không lỗi.
- Chạy lại đầy đủ: pytest 1619 đạt, 1 bỏ qua, 1 lỗi ở bài `test_blocked_reasons[cooldown]` do bài thử
  lấy giờ lúc nạp tệp mà hạn chờ chỉ 3 phút (cả bộ chạy gần 8 phút). Đã nới hạn thành 1 giờ, thêm ca
  `needs_attention`, chạy lại tệp đó 32/32. vitest 403/403; E2E trang Cập nhật 3/3.
