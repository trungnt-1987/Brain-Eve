# Trình cập nhật trên máy chủ (Hệ thống > Cập nhật)

Áp dụng từ M9 PR11a. Thiết kế và lý do: [ADR 0013](../adr/0013-trinh-cap-nhat-tren-may-chu.md).

Trình cập nhật là một dịch vụ systemd chạy trên máy chủ, **không** chạy trong container Eve. Ở bản
này nó chỉ **kiểm tra** bản mới: `git fetch` nhánh `eve` và các tag, đọc `CHANGELOG.md` của từng
bản phát hành, rồi ghi tóm tắt vào `deploy/volumes/updater/state/status.json` để trang Hệ thống >
Cập nhật hiển thị. Nút "Cập nhật ngay" có ở PR11b.

Chưa cài trình cập nhật thì Eve vẫn chạy bình thường. Trang Cập nhật chỉ ghi "Trình cập nhật chưa
được cài" và nút "Kiểm tra lại" bị tắt.

## 1. Điều kiện trước khi cài

| # | Kiểm tra | Lệnh | Kết quả cần có |
|---|---|---|---|
| 1 | Eve đã lên bản có PR11a | `git -C /opt/brain-eve log --oneline -1 -- deploy/updater` | Có một dòng commit |
| 2 | Python 3.11 trở lên | `python3 --version` | `Python 3.11` trở lên |
| 3 | Tài khoản sở hữu kho mã (dùng cho `User=` ở mục 3) | `stat -c %U /opt/brain-eve/.git` | Tên tài khoản thường, ví dụ `trungnt`, **không phải `root`**. Đăng nhập SSH bằng đúng tài khoản này |
| 4 | Tài khoản đó `git fetch` được mà không hỏi mật khẩu | `GIT_TERMINAL_PROMPT=0 git -C /opt/brain-eve fetch --dry-run origin` | Không lỗi, không hỏi gì |
| 5 | Múi giờ máy chủ (giờ chạy 03:00 tính theo múi này) | `timedatectl` | `Time zone: Asia/Ho_Chi_Minh` hoặc múi anh muốn |
| 6 | Nhóm 10001 trên máy chủ không có ai | `getent group 10001` | Không in gì, hoặc in một nhóm không có thành viên (phần sau dấu `:` cuối trống) |

Nếu bước 3 ra `root` (kho được tạo bằng `sudo git clone`) thì dừng ở đây và hỏi lại: trình cập nhật
không bao giờ chạy bằng `root`. Cách sửa thường là `sudo chown -R <tài khoản>: /opt/brain-eve`, nhưng
việc này đụng tới quyền của cả kho, nên làm cùng em từng bước.

Nếu bước 4 hỏi mật khẩu hay báo lỗi thì dừng ở đây. Trình cập nhật dùng đúng quyền git đó và không
có token riêng.

Nếu bước 6 in ra một nhóm có thành viên: mọi tài khoản trong nhóm đó trên máy chủ cũng ghi được vào
thư mục yêu cầu, tức là bấm được "Kiểm tra lại" thay Eve. Không nguy hiểm (chỉ là kiểm tra thêm, tối
đa mỗi 30 giây), nhưng nên biết.

Bước 4 chạy trong phiên SSH thường của anh. Dịch vụ chạy trong môi trường hẹp hơn, nên có hai chỗ
khác:

- `credential-cache` (git nhớ mật khẩu trong bộ nhớ) không dùng được trong dịch vụ, vì dịch vụ không
  tạo được tệp trong thư mục nhà. Nên dùng khoá SSH, tốt nhất là deploy key chỉ đọc của kho.
- `core.sshCommand` của anh (ví dụ chỉ định một deploy key) vẫn được dùng; cấu hình trong
  `/etc/gitconfig` cũng vậy.

Bước 3.3 (`status=0/SUCCESS`) là chỗ chắc chắn dịch vụ lấy được dữ liệu.

Nếu muốn đổi múi giờ: `sudo timedatectl set-timezone Asia/Ho_Chi_Minh`.

> **Lưu ý:** đổi múi giờ cũng dời giờ chạy của các timer khác trên máy, như `eve-backup.timer`.

## 2. Chạy thử, không cần sudo

Chạy thử với thư mục tạm. Bước này không đổi gì của Eve:

```bash
T=$(mktemp -d)
python3 -I /opt/brain-eve/deploy/updater/eve_updater.py check --repo /opt/brain-eve --state "$T"
echo "exit=$?"
python3 -m json.tool "$T/status.json" | head -30
rm -rf "$T"
```

`mktemp -d` tạo một thư mục tạm chỉ anh đọc được, để không ai khác trên máy đặt sẵn tệp vào đó.

Kết quả cần có:

- `exit=0`;
- trong tệp có `"check": {"ok": true, "error": null}`;
- `releases` liệt kê các tag `eve-v…`.

`exit=1` kèm `fetch_failed` thì quay lại mục 1 bước 4.

## 3. Cài đặt

Các bước sau cần `sudo` và chạy từ thư mục `/opt/brain-eve/deploy`.

> **Cảnh báo:** bước 3.4 tạo lại container `eve-server` để gắn hai thư mục mới. Eve ngừng khoảng
> 30 giây. Việc này không đụng tới dữ liệu, khoá hay bản sao lưu.

**3.1. Tạo hai thư mục giao tiếp.** Tài khoản của anh làm chủ cả hai. Nhóm 10001 (tài khoản `eve`
trong container) được ghi vào thư mục yêu cầu, không được ghi vào thư mục trạng thái.

```bash
cd /opt/brain-eve/deploy
sudo install -d -m 755  -o "$USER" -g "$(id -gn)" volumes/updater volumes/updater/state
sudo install -d -m 2770 -o "$USER" -g 10001   volumes/updater/requests
ls -ld volumes/updater/state volumes/updater/requests
```

Kết quả cần có:

- `drwxr-xr-x <tài khoản> <nhóm của anh> … state`;
- `drwxrws--- <tài khoản> 10001 … requests`.

Nếu thư mục đã có do Docker tạo trước (chủ là `root`), lệnh `install -d` vẫn đổi lại chủ và quyền.

**3.2. Chép unit và điền tài khoản.**

```bash
sudo cp /opt/brain-eve/deploy/systemd/eve-updater-check.{service,timer,path} /etc/systemd/system/
sudo sed -i "s/^User=CHANGE_ME$/User=$USER/" /etc/systemd/system/eve-updater-check.service
grep '^User=' /etc/systemd/system/eve-updater-check.service
sudo systemctl daemon-reload
systemd-analyze verify /etc/systemd/system/eve-updater-check.{service,timer,path}
```

Kết quả cần có:

- `User=<tài khoản của anh>`;
- `systemd-analyze` không in lỗi.

Kho mã không nằm ở `/opt/brain-eve` thì sửa mọi đường dẫn trong ba tệp vừa chép bằng
`sudo nano` trước khi chạy `daemon-reload`. Nếu `.env` có `EVE_UPDATER_PATH` (đặt hai thư mục ở chỗ
khác) thì cũng sửa `--state`, `--requests`, `ReadWritePaths=` trong `.service` và
`PathExistsGlob=` trong `.path` cho khớp: unit không tự đọc `.env`.

**3.3. Chạy lần đầu, rồi bật timer và path unit.**

```bash
sudo systemctl start eve-updater-check.service
systemctl status eve-updater-check.service --no-pager
sudo systemctl enable --now eve-updater-check.timer eve-updater-check.path
systemctl list-timers eve-updater-check.timer --no-pager
ls -l volumes/updater/state/status.json
```

Kết quả cần có:

- dịch vụ ở `inactive (dead)` với `status=0/SUCCESS`;
- timer có cột `NEXT` lúc 03:00;
- `status.json` có quyền `-rw-r--r--`.

**3.4. Gắn hai thư mục vào Eve.** `docker-compose.yml` của bản PR11a đã có sẵn hai dòng gắn thư
mục:

```bash
docker compose up -d
docker compose exec -T eve-server ls -l /var/lib/eve/updater/state /var/lib/eve/updater/requests
```

Kết quả cần có: thấy `status.json` trong `state`, còn `requests` trống.

**3.5. Kiểm tra trên giao diện.** Mở Eve, vào **Hệ thống > Cập nhật**:

1. "Bản đang chạy" hiện phiên bản và mã commit.
2. "Kiểm tra bản mới" hiện "Lần kiểm tra gần nhất" vừa xong.
3. Bấm **Kiểm tra lại**. Trang hiện "Đang chờ trình cập nhật kiểm tra..." rồi "Đã kiểm tra xong."
   sau vài giây.
4. Vào Cài đặt > Nhật ký bảo mật: có dòng `system.update_check`.

## 4. Theo dõi và xử lý sự cố

| Dấu hiệu trên trang | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| "Trình cập nhật chưa được cài" | Container chưa gắn thư mục, hoặc chưa có `status.json` | Làm lại 3.3 và 3.4 |
| "Không đọc được tệp trạng thái" | `status.json` hỏng hoặc không phải tệp thường | `sudo systemctl start eve-updater-check`, rồi đọc nhật ký |
| "Không lấy được dữ liệu từ GitHub" (`fetch_failed`) | Mất mạng, hoặc quyền git của tài khoản hết hạn | Chạy lại mục 1 bước 4 bằng chính tài khoản trong `User=` |
| "Kho mã trên máy chủ chưa có nhánh eve" (`no_branch`) | Kho trên máy chủ không có `origin/eve` | `git -C /opt/brain-eve branch -r` |
| Nút "Kiểm tra lại" bị tắt dù đã cài | Container không ghi được vào `requests` | `ls -ld volumes/updater/requests` phải ra `drwxrws--- … 10001` (mục 3.1) |
| "Trình cập nhật chưa trả lời" sau 3 phút | Path unit không chạy | `systemctl status eve-updater-check.path` |
| "Đã hơn hai ngày chưa kiểm tra" | Timer dừng, hoặc máy chủ tắt quá lâu | `systemctl list-timers eve-updater-check.timer` |
| "Thư mục yêu cầu đã đầy" (`updater_busy`) | Path unit không chạy nên yêu cầu dồn lại, hoặc còn tệp lạ trong `requests` | `systemctl status eve-updater-check.path`, rồi `ls -la volumes/updater/requests` |
| Path unit ở trạng thái `failed` (`trigger-limit-hit` hoặc `start-limit-hit`) | Có quá nhiều yêu cầu trong một phút, hoặc dịch vụ lỗi liên tục | Đọc nhật ký trước, sửa nguyên nhân, rồi `sudo systemctl reset-failed eve-updater-check.service eve-updater-check.path` và `sudo systemctl start eve-updater-check.path` |
| "Có tag phát hành bị bỏ qua" (`tag_rejected`) | Có tag `eve-v…` gắn vào commit không nối tiếp bản trước, hoặc `CHANGELOG.md` của tag không có mục của bản đó | Nhật ký ghi tên tag. Xem ai đã đặt tag trên GitHub; tag đặt nhầm thì xoá trên GitHub, lần kiểm tra sau sẽ xoá nó trên máy chủ |
| "Một tag phát hành đã bị chuyển" (`tag_moved`) | Tag `eve-v…` trên GitHub bị dời sang commit khác. Máy chủ giữ tag cũ | Coi như sự cố bảo mật: xem ai đã dời tag, đưa tag về đúng commit. Chỉ khi chắc chắn tag mới đúng mới xoá tag cũ trên máy chủ: `git -C /opt/brain-eve tag -d <tên tag>` |

Lệnh đọc nhật ký: `journalctl -u eve-updater-check --since today --no-pager`. Thông tin đăng nhập
git trong địa chỉ kho được che thành `***` trước khi ghi.

Thư mục `requests` có mục tên `.bad-…` nghĩa là ai đó đã đặt một thư mục giả làm yêu cầu. Trình
cập nhật đã gạt nó sang một bên và không mở nó. Hãy xem nhật ký bảo mật cùng thời điểm rồi xoá nó
bằng tay. Thư mục đó do tài khoản 10001 tạo và có thể không cho ai đọc, nên có thể cần
`sudo rm -rf volumes/updater/requests/.bad-<phần còn lại của tên>`. Gõ đúng tên đầy đủ, không dùng
dấu `*`.

## 5. Gỡ cài (rollback)

Gỡ trình cập nhật không ảnh hưởng dữ liệu Eve:

```bash
sudo systemctl disable --now eve-updater-check.timer eve-updater-check.path
sudo rm /etc/systemd/system/eve-updater-check.{service,timer,path}
sudo systemctl daemon-reload
rm -f /opt/brain-eve/deploy/volumes/updater/state/status.json
```

Sau đó trang Cập nhật trở lại "Trình cập nhật chưa được cài". Hai thư mục trong
`volumes/updater` có thể giữ lại hoặc xoá.

## 6. Quy ước ghi chú phát hành

Trang lấy nội dung từ `CHANGELOG.md` **của chính tag**. Người viết ghi chú cần theo quy ước sau:

- Mỗi bản có tiêu đề `## [X.Y.Z] - YYYY-MM-DD` và tag `eve-vX.Y.Z` trên nhánh `eve`. Tag có hậu tố
  (`-rc1`) và tag ở nhánh khác không được đưa ra.
- Các mục `###` được nhóm theo chữ đầu:

  | Chữ đầu mục `###` | Nhóm trên trang |
  |---|---|
  | `Tính năng` | Tính năng |
  | `Sửa` | Sửa lỗi |
  | `Bảo mật` | Bảo mật |
  | `Lưu ý`, `Thay đổi hành vi`, `Cần làm` | Ô "Trước khi cập nhật" |
  | Các mục khác | Khác |

- Mỗi dòng gạch đầu dòng cấp 1 là một mục. Phần **in đậm** là tiêu đề, câu đầu tiên phía sau là tóm
  tắt. Ngoặc đơn ngay sau tiêu đề (ví dụ `(M9 PR11a)`) chỉ là mã tham chiếu, không đưa vào tóm tắt.
  Bảng hai cột cũng được đọc.
- Việc anh phải tự làm khi lên bản (đổi cổng, chạy lệnh, xoá tệp cũ) ghi vào mục
  `### Lưu ý khi cập nhật` để trang đưa nó lên ô "Trước khi cập nhật".
