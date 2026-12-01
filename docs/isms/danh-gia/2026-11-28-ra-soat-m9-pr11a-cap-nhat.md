# Rà soát bảo mật độc lập M9 PR11a: trang Cập nhật và trình cập nhật trên máy chủ (28/11/2026)

- Phạm vi: M9 PR11a (câu hỏi vòng 13 U1–U10, ADR 0013), các thay đổi chưa commit so với PR10
  (`1588eb3`):
  - trình cập nhật `deploy/updater/eve_updater.py` và unit `deploy/systemd/eve-updater-check.*`;
  - `deploy/docker-compose.yml` (hai thư mục gắn vào Eve);
  - `server/eve/system/updates.py`, `server/eve/system/routes.py`, `server/eve/state.py` (thông báo
    chuông), `server/eve/app.py`, `server/eve/core/config.py`;
  - trang `web/src/features/update/`, chấm đỏ ở menu, chuông và thanh dưới;
  - `docs/adr/0013-trinh-cap-nhat-tren-may-chu.md`, `docs/ops/trinh-cap-nhat.md`.
- Căn cứ: ISO/IEC 27001:2022 A.8.2 (quyền truy cập đặc quyền), A.8.8 (quản lý lỗ hổng kỹ thuật),
  A.8.9 (quản lý cấu hình), A.8.19 (cài phần mềm lên hệ thống vận hành), A.8.25 (vòng đời phát
  triển an toàn), A.8.28 (lập trình an toàn), A.8.32 (quản lý thay đổi).
- Cách làm: một tác tử riêng đọc mã và tài liệu, dựng lại các tình huống chính bằng kho git và
  script thử trong thư mục tạm, không sửa tệp nào của dự án. Các hướng rà:
  - container Eve bị chiếm có dùng trình cập nhật để đọc, ghi, chạy gì trên máy chủ, hay làm nó
    chạy liên tục không;
  - ai đặt được tag thì đưa được bản phát hành giả lên trang và thông báo không;
  - ghi chú phát hành có làm trình cập nhật treo, làm trống danh sách hay chèn mã vào trang không;
  - chữ từ kho mã có đi ra ngoài Eve (thông báo đẩy, Telegram, Zalo) không;
  - unit systemd và hướng dẫn cài có chỗ nào sai hay hở không.

## Kết quả

Không có phát hiện mức cao: container Eve không khiến được trình cập nhật đọc, ghi hay chạy gì ngoài
thư mục yêu cầu, và không chữ nào lên giao diện dạng HTML. Có 2 mức trung bình, 5 mức thấp và 10
ghi chú, chủ yếu về tính sẵn sàng và tính toàn vẹn của bản phát hành. Đã sửa 2 trung bình, 5 thấp
và 9 ghi chú trong PR này; ghi chú N10 (và phần còn lại của M1) chỉ áp dụng khi có bước cập nhật,
đã ghi thành điều kiện của PR11b ở ADR 0013 mục 8.

| Mã | Mức | Nhận xét | Xử lý |
|---|---|---|---|
| M1 | Trung bình | Mọi tag tên `eve-vX.Y.Z` nằm ở bất kỳ đâu trong lịch sử nhánh `eve` đều được coi là bản phát hành. Ai đẩy được tag (`eve-v9.0.0` trên commit đầu tiên) thì làm chuông báo bản mới, chấm đỏ không tắt, và vì Eve chỉ báo bản mới nhất nên bản vá thật sau đó không có thông báo. Tag xoá trên GitHub vẫn còn trên máy chủ. Ở PR11b, "Cập nhật ngay" sẽ hạ về commit cũ | Theo thứ tự phiên bản, tag phải nối tiếp bản phát hành được nhận ngay trước và `CHANGELOG.md` của chính tag phải có mục `## [X.Y.Z]`; tag sai bị bỏ, lần kiểm tra ghi `tag_rejected`. Lấy tag bằng `--no-tags --prune` với refspec `refs/tags/eve-v*`, nên tag đã xoá cũng bị xoá. Eve báo mọi bản mới chưa báo, không chỉ bản đầu. Chữ ký tag hoặc ruleset GitHub: điều kiện trước PR11b (ADR 0013 mục 8) |
| M2 | Trung bình | Path unit theo dõi `check-*.json` nhưng script chỉ lấy tên đúng mẫu chặt, nên tên như `check-x.json` ở lại và kích dịch vụ chạy liên tục (`git fetch` mỗi vài giây) hoặc làm path unit hỏng. Giới hạn 30 giây chỉ nằm trong Eve, Eve bị chiếm thì vượt được. Một mục lỗi (tệp bị đổi thành thư mục giữa chừng, tên `.bad-*` đặt sẵn) dừng cả lần chạy trước khi ghi trạng thái | Mọi mục khớp `check-*.json` đều bị lấy đi (tệp xoá, thư mục đổi sang `.bad-<16 hex ngẫu nhiên>`), mỗi mục xử lý riêng qua `dir_fd`, bắt `OSError` từng mục. Trình cập nhật chờ đủ 30 giây kể từ lần `fetch` trước (mốc `.last-fetch`), dù ai hỏi. Service có `StartLimitIntervalSec=10min`, `StartLimitBurst=30`; path unit có `TriggerLimitIntervalSec=1min`, `TriggerLimitBurst=10`. Sửa lời ADR và R86 |
| L1 | Thấp | Biểu thức tìm liên kết trong `CHANGELOG.md` chậm theo bình phương độ dài dòng: 40.000 ký tự `[` mất 4,5 giây, tệp 2 MB đủ làm mọi lần chạy hết 10 phút | Cắt mỗi dòng còn 4.000 ký tự trước khi đọc, biểu thức có giới hạn độ dài. Bài kiểm thử 1 MB ký tự `[` phải xong dưới 1 giây |
| L2 | Thấp | Một tag trỏ vào blob hoặc tree làm `rev-parse` lỗi và cả danh sách bản thành trống (`git_failed`); lệnh đếm migration cũng vậy. Hai tiến trình con cho mỗi tag | Một lệnh `for-each-ref --merged` duy nhất, bóc tới commit; tag không trỏ vào commit bị bỏ và ghi nhật ký. Tối đa 60 tag ứng viên. Lỗi đọc `CHANGELOG.md` hay đếm migration chỉ ảnh hưởng bản đó |
| L3 | Thấp | `fetch --tags` từ chối khi tag trên GitHub bị dời ("would clobber existing tag") nên trang báo `fetch_failed` mãi; tag đã xoá không bị dọn; mọi tag (mọi loại, mọi cỡ) vào kho thật của chủ | Chỉ lấy nhánh `eve` và tag `eve-v*`, `--prune`. Tag bị dời có mã lỗi riêng `tag_moved` (là dấu hiệu bảo mật), máy chủ giữ tag cũ. Bỏ `--quiet` để nhận ra lỗi này |
| L4 | Thấp | Trình cập nhật không giữ các giới hạn mà Eve đòi (`migrations` tối đa 999, tổng dung lượng), nên một tag có 1.000 migration hay một mục ghi chú rất lớn làm Eve bỏ cả tệp trạng thái | Trình cập nhật giới hạn `migrations` ở 999 và giữ tệp dưới 800 KB (bớt ghi chú bản cũ nhất trước). Eve kiểm từng bản, bản sai bị bỏ, tối đa 10 bản (chủ dự án chọn 10 thay cho 30 ở bảng giữ/bỏ, B4) |
| L5 | Thấp | Nội dung thông báo chuông chép tiêu đề mục `###` từ kho mã (tối đa 80 ký tự tuỳ ý) dưới tên Eve; thông báo được lưu là tin cậy nên có thể đi tiếp qua thông báo đẩy, Telegram, Zalo | Nhãn cố định theo loại ("Tính năng", "Sửa lỗi", "Bảo mật") kèm số mục, không chép chữ từ kho mã |
| N1 | Ghi chú | Lọc ký tự vô hình thiếu U+061C, U+200B–U+200D, U+2060–U+2064, U+FEFF, U+2028/2029, C1 | Cả hai phía lọc theo nhóm Unicode (Cc, Cf, Zl, Zp) |
| N2 | Ghi chú | Dấu `$` trong biểu thức nhận cả dòng mới ở cuối tên yêu cầu | Dùng `fullmatch` ở cả hai phía |
| N3 | Ghi chú | Unit thiếu giới hạn tài nguyên và vài lớp cứng hoá; `git fetch` có thể mở dọn kho nền bị systemd giết giữa chừng | Thêm `Nice=10`, `IOSchedulingClass=idle`, `CPUQuota=50%`, `MemoryMax=512M`, `TasksMax=64`, `SystemCallFilter=@system-service`, `MemoryDenyWriteExecute`, `ProtectProc=invisible`, `ProcSubset=pid`, `PrivateIPC`; `fetch --no-auto-maintenance`. `systemd-analyze verify` (systemd 255) không báo lỗi |
| N4 | Ghi chú | `GIT_SSH_COMMAND` đè `core.sshCommand` của chủ (deploy key); `GIT_CONFIG_NOSYSTEM` bỏ cấu hình `/etc/gitconfig`; `credential-cache` không chạy được dưới `ProtectHome=read-only`; `is_ancestor` dùng môi trường khác | Chỉ đặt SSH `BatchMode` khi chủ chưa có `core.sshCommand`; bỏ `GIT_CONFIG_NOSYSTEM`; mọi lệnh git dùng chung một môi trường. Hướng dẫn cài ghi rõ `credential-cache` không dùng được, nên dùng khoá SSH (deploy key chỉ đọc) |
| N5 | Ghi chú | Hướng dẫn cài: `-g "$USER"` giả định có nhóm trùng tên; chưa kiểm nhóm 10001 trên máy chủ; chưa cấm `User=root`; thư mục `.bad-*` có thể cần `sudo` để xoá; chạy thử dùng `/tmp` cố định; unit không theo `EVE_UPDATER_PATH` | Đã sửa cả sáu chỗ trong `docs/ops/trinh-cap-nhat.md`, thêm dòng xử lý sự cố cho `updater_busy`, `tag_rejected`, `tag_moved` và path unit bị `failed` (`reset-failed`) |
| N6 | Ghi chú | Tệp tạm `.check-*.tmp` và thư mục `.bad-*` tính vào giới hạn 20 tệp, đầy thì nút báo sai `updater_not_installed` | Trình cập nhật dọn tệp tạm quá 10 phút; Eve không tính `.bad-*` và báo lỗi riêng `updater_busy` |
| N7 | Ghi chú | Sự kiện kiểm toán "đã báo" ghi trước khi thêm thông báo, thêm lỗi thì mất thông báo | Thêm thông báo trước, chỉ ghi kiểm toán khi đã thêm được |
| N8 | Ghi chú | Mã `changelog_unreadable` có trong tài liệu nhưng không bao giờ được ghi | Tag thiếu hoặc không đọc được `CHANGELOG.md` giờ ghi `changelog_unreadable` |
| N9 | Ghi chú | Trang hỏi trạng thái mỗi 3 giây trong 3 phút như người dùng thật (giữ phiên thức); yêu cầu không ai lấy làm nút tắt mãi | Hỏi ở chế độ nền; nút chỉ tắt khi chính trang đang chờ một lần kiểm tra |
| N10 | Ghi chú | systemd chạy `eve_updater.py` ngay trong kho mà PR11b sẽ `git checkout`, nên một tag như ở M1 thay được trình cập nhật và chạy bằng tài khoản máy chủ | Điều kiện của PR11b (ADR 0013 mục 8): cài trình cập nhật ra ngoài kho mã, chủ `root`. PR11a không checkout mã từ tag nên chưa bị ảnh hưởng |

## Phần đã kiểm và đạt

- Xử lý yêu cầu trên máy chủ: mở với `O_NOFOLLOW | O_NONBLOCK`, `fstat` phải là tệp thường tối đa
  4 KB; yêu cầu là liên kết thì xoá liên kết, không đụng tệp đích; FIFO, socket không làm treo. Từ
  container không tạo được liên kết cứng qua bind mount (EXDEV) hay tệp thiết bị (`cap_drop ALL`).
  `volumes/updater` do tài khoản máy chủ sở hữu (755), nên xoá và đổi tên chỉ chạm tới mục bên
  trong `requests`. Yêu cầu chỉ mang một mã; không đường dẫn, tag hay lệnh nào đi từ Eve sang máy
  chủ.
- Cách dùng git: đối số cố định, không qua shell; tag kiểm theo mẫu chặt trước khi tới git; commit
  kiểm là 40 hex; ref đầy đủ; `--is-ancestor` lỗi thì coi là không; tắt hỏi mật khẩu, có giới hạn
  thời gian; lỗi git không vào `status.json`, địa chỉ kho trong nhật ký được che thông tin đăng
  nhập; không lệnh nào đụng thư mục làm việc; `-I` chặn module đặt sẵn.
- Ghi `status.json`: nguyên tử (tệp tạm, `fsync`, `replace`, `fsync` thư mục), quyền 644.
- Eve đọc `status.json`: lược đồ chặt, tag phải khớp phiên bản, mã lỗi lạ thành `internal`; bộ đệm
  theo (inode, cỡ, `mtime_ns`) đúng với cách ghi bằng `replace`.
- Web: mọi chữ của bản phát hành hiện dạng chữ React, không có `dangerouslySetInnerHTML`, chuỗi
  dịch không chứa HTML, trang Thông báo hiện nội dung dạng chữ.
- API: cả ba đường chỉ chủ gọi được; POST cần mã CSRF; GET gửi `no-store`; `host_commit` không lộ
  ra; lời hỏi chấm đỏ ở chế độ nền; yêu cầu mới ghi kiểm toán, có giới hạn, dùng lại khi còn chờ.
- Compose và systemd: thư mục trạng thái gắn `:ro`, không `docker.sock`, hai thư mục nằm trong
  `.gitignore`; oneshot không `RemainAfterExit`, `ProtectSystem=strict`, chỉ ghi được `.git` và
  thư mục trình cập nhật, `NoNewPrivileges`, không capability.
- Hướng dẫn cài: `install -d` đổi lại chủ, nhóm và quyền của thư mục Docker tạo sẵn (đã thử).

## Kiểm thử sau khi sửa

- `server/tests/test_eve_updater.py` và `test_updates.py`: 44 đạt, 1 bỏ qua (bài chỉ có ý
  nghĩa khi không chạy bằng `root`). Bài mới cho từng điểm: tag trên commit cũ, tag thiếu ghi chú, tag bị dời và
  tag bị xoá, tag trỏ vào blob, chỉ lấy tag phát hành, dòng 1 MB, tệp dưới giới hạn, giới hạn 30
  giây trên máy chủ, ký tự vô hình, mục lỗi không dừng các mục khác, thư mục yêu cầu đầy, bản sai
  bị bỏ riêng, báo mọi bản mới, báo lại khi thông báo chưa thêm được.
- `systemd-analyze verify` cho ba unit: không lỗi.
- Chạy lại đầy đủ sau khi sửa: pytest 1554 đạt, 1 bỏ qua; vitest 391/391; E2E 40/40 (5,5 phút);
  ruff, mypy, tsc, eslint không lỗi.
