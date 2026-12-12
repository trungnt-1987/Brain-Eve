# Trình cập nhật trên máy chủ (Cài đặt > Hệ thống > Cập nhật)

Áp dụng từ M9 PR11a (kiểm tra) và PR11b (cập nhật, quay lại bản trước). Thiết kế và lý do:
[ADR 0013](../adr/0013-trinh-cap-nhat-tren-may-chu.md), mục 9 cho PR11b.

Trình cập nhật là dịch vụ systemd chạy trên máy chủ, **không** chạy trong container Eve. Nó có hai
bước:

- **Kiểm tra** (mục 1 đến 6, tài khoản sở hữu kho): `git fetch` nhánh `eve` và các tag, đọc
  `CHANGELOG.md` và kiểm chữ ký của từng bản phát hành, rồi ghi tóm tắt vào
  `deploy/volumes/updater/state/status.json` để trang Cài đặt > Hệ thống > Cập nhật hiển thị.
- **Cập nhật** (mục 7, root): khi chủ bấm "Cập nhật ngay" (không hỏi lại, từ v0.0.3) hay "Quay lại bản trước" (nhập mã TOTP),
  bước này sao lưu, cập nhật, kiểm tra sức khoẻ và tự quay lại khi lỗi.

Cả hai bước chạy bản sao `/usr/local/lib/eve-updater/eve_updater.py`, chủ là root, không chạy bản
trong kho mã (ADR 0013 mục 9.2).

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

Bước 3.4 (`status=0/SUCCESS`) là chỗ chắc chắn dịch vụ lấy được dữ liệu.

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

> **Cảnh báo:** bước 3.5 tạo lại container `eve-server` để gắn hai thư mục mới. Eve ngừng khoảng
> 30 giây. Việc này không đụng tới dữ liệu, khoá hay bản sao lưu.

**3.1. Tạo hai thư mục giao tiếp.** Tài khoản của anh làm chủ cả hai. Nhóm 10001 (tài khoản `eve`
trong container) được ghi vào thư mục yêu cầu, không được ghi vào thư mục trạng thái.

Bước kiểm tra chạy bằng tài khoản sở hữu kho, nên tài khoản đó phải đi qua được thư mục `volumes`
(chủ 10001, quyền `700` theo hướng dẫn triển khai). Lệnh `chmod 711` chỉ cho đi qua, không cho xem
danh sách bên trong; `data`, `keys`, `backups` vẫn giữ `700`. Trả lại như cũ: `sudo chmod 700 volumes`
(trình cập nhật khi đó không ghi được trạng thái).

```bash
cd /opt/brain-eve/deploy
sudo chmod 711 volumes
sudo install -d -m 755  -o "$USER" -g "$(id -gn)" volumes/updater volumes/updater/state
sudo install -d -m 2770 -o "$USER" -g 10001   volumes/updater/requests
sudo ls -ld volumes volumes/data volumes/keys volumes/updater/state volumes/updater/requests
```

Kết quả cần có:

- `drwx--x--x 10001 10001 … volumes`, còn `data` và `keys` vẫn là `drwx------`;
- `drwxr-xr-x <tài khoản> <nhóm của anh> … state`;
- `drwxrws--- <tài khoản> 10001 … requests`.

Nếu thư mục đã có do Docker tạo trước (chủ là `root`), lệnh `install -d` vẫn đổi lại chủ và quyền.

**3.2. Cài script ra ngoài kho mã, chủ là root.**

```bash
sudo install -d -o root -g root -m 755 /usr/local/lib/eve-updater
sudo install -o root -g root -m 644 /opt/brain-eve/deploy/updater/eve_updater.py /usr/local/lib/eve-updater/
ls -l /usr/local/lib/eve-updater/eve_updater.py
```

Kết quả cần có: `-rw-r--r-- 1 root root … eve_updater.py`.

Vì sao: bước cập nhật `git checkout` một tag mới. Nếu systemd chạy script ngay trong kho, tag đó thay
luôn chương trình đang kiểm nó. Bản sao của root thì chỉ đổi khi anh tự chép lại (mục 7.6).

**3.3. Chép unit và điền tài khoản.**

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

**3.4. Chạy lần đầu, rồi bật timer và path unit.**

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

**3.5. Gắn hai thư mục vào Eve.** `docker-compose.yml` của bản PR11a đã có sẵn hai dòng gắn thư
mục:

```bash
docker compose up -d
docker compose exec -T eve-server ls -l /var/lib/eve/updater/state /var/lib/eve/updater/requests
```

Kết quả cần có: thấy `status.json` trong `state`, còn `requests` trống.

**3.6. Kiểm tra trên giao diện.** Mở Eve, vào **Cài đặt > Hệ thống > Cập nhật**:

1. "Bản đang chạy" hiện phiên bản và mã commit.
2. "Kiểm tra bản mới" hiện "Lần kiểm tra gần nhất" vừa xong.
3. Bấm **Kiểm tra lại**. Trang hiện "Đang chờ trình cập nhật kiểm tra..." rồi "Đã kiểm tra xong."
   sau vài giây.
4. Vào Cài đặt > Nhật ký bảo mật: có dòng `system.update_check`.

## 4. Theo dõi và xử lý sự cố

| Dấu hiệu trên trang | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| "Trình cập nhật chưa được cài" | Container chưa gắn thư mục, hoặc chưa có `status.json` | Làm lại 3.4 và 3.5 |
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

Đã cài cả bước cập nhật (mục 7) thì gỡ nó trước theo mục 7.8.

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


## 7. Bước cập nhật: "Cập nhật ngay" và "Quay lại bản trước" (PR11b)

Làm sau khi mục 1 đến 3 đã chạy tốt. Chưa cài bước này thì nút "Cập nhật ngay" bị tắt và trang ghi
"Bước cập nhật của trình cập nhật chưa được cài"; anh vẫn lên bản bằng tay theo sổ tay vận hành 5.2.

> **Cảnh báo:** bước này chạy bằng **root** và điều khiển Docker trên máy chủ. Nó chỉ làm khi anh
> bấm trên trang (quay lại bản trước thì kèm mã TOTP), và chỉ lên đúng bản mới nhất có chữ ký của anh. Trước khi cài,
> chụp snapshot VM **khi VM đã tắt** (không chụp lúc đang chạy), hoặc sao lưu theo sổ tay 5.2.

### 7.1. Điều kiện

| # | Kiểm tra | Lệnh | Kết quả cần có |
|---|---|---|---|
| 1 | Mục 3 đã xong, kiểm tra chạy tốt | `systemctl status eve-updater-check.service --no-pager` | `status=0/SUCCESS` |
| 2 | root chạy được Docker Compose trong `deploy` | `cd /opt/brain-eve/deploy && sudo docker compose ps` | Thấy `eve-server`, `eve-web` |
| 3 | Dữ liệu và khoá là thư mục thường (không phải volume có tên, link hay ổ gắn riêng) | Lệnh ngay dưới bảng | Hai khối `type: bind` với `source: /opt/brain-eve/deploy/volumes/data` và `.../keys` |
| 4 | Chỗ trống đủ cho một bản sao lưu | `sudo du -sh volumes/data volumes/keys; df -h /var/backups /opt/brain-eve` | Còn trống hơn tổng dung lượng dữ liệu cộng 256 MB, ở cả hai chỗ |
| 5 | Kho mã sạch (không sửa tay tệp nào) | `git -C /opt/brain-eve status --short --untracked-files=no` | Không in gì |
| 6 | `server/eve/__init__.py` của bản đang chạy có đúng số phiên bản | `curl -s http://192.168.116.15:8080/api/health` | `"version"` khớp tag đang chạy |

Lệnh cho bước 3:

```bash
cd /opt/brain-eve/deploy && sudo docker compose config | grep -B2 -A1 'target: /var/lib/eve/'
```

Bước 6 dùng địa chỉ `EVE_WEB_BIND` trong `.env`. Nếu `.env` có `EVE_DATA_PATH` hoặc `EVE_KEYS_PATH`
trỏ ra ngoài `/opt/brain-eve` thì bước 3 vẫn phải là `type: bind` tới một thư mục thường, **và** ở
mục 7.3 phải thêm thư mục cha của chúng vào `ReadWritePaths=` của `eve-updater-apply.service`. Thiếu
thì trình cập nhật từ chối (`layout_unsupported`), vì nó sẽ không đặt lại được dữ liệu khi cần.

### 7.2. Ghim khoá công khai dùng ký tag

Làm sau khi đã tạo khoá ký trên máy anh theo [ky-tag-phat-hanh.md](ky-tag-phat-hanh.md) mục 1.
Chép **khoá công khai** (`eve_release_signing.pub`, một dòng bắt đầu bằng `ssh-ed25519`) lên máy
chủ, rồi:

```bash
sudo install -d -o root -g root -m 755 /etc/eve-updater
printf 'release@eve namespaces="git" %s\n' "$(cat ~/eve_release_signing.pub)" | sudo tee /etc/eve-updater/allowed_signers >/dev/null
sudo chmod 644 /etc/eve-updater/allowed_signers
ls -l /etc/eve-updater/allowed_signers; cat /etc/eve-updater/allowed_signers
rm ~/eve_release_signing.pub
```

Kết quả cần có: `-rw-r--r-- 1 root root … allowed_signers`, nội dung một dòng
`release@eve namespaces="git" ssh-ed25519 AAAA… <ghi chú>`.

Vì sao chủ phải là root và chỉ root được sửa: ai sửa được tệp này thì tự thêm khoá của mình và tạo
được "bản phát hành" hợp lệ. Trình cập nhật từ chối tệp có quyền rộng hơn (`signers_unsafe`).

Chạy lại kiểm tra để trang biết bản nào có chữ ký: `sudo systemctl start eve-updater-check.service`.

### 7.3. Cài unit của bước cập nhật

```bash
sudo cp /opt/brain-eve/deploy/systemd/eve-updater-apply.{service,path} /etc/systemd/system/
sudo cp /opt/brain-eve/deploy/systemd/eve-updater-check.service /etc/systemd/system/
sudo sed -i "s/^User=CHANGE_ME$/User=$USER/" /etc/systemd/system/eve-updater-check.service
sudo install -d -o root -g root -m 700 /var/backups/eve-updater
sudo systemctl daemon-reload
systemd-analyze verify /etc/systemd/system/eve-updater-apply.{service,path} /etc/systemd/system/eve-updater-check.service
grep -n 'ExecStart' /etc/systemd/system/eve-updater-{check,apply}.service
```

Kết quả cần có: `systemd-analyze` không in lỗi; cả hai `ExecStart` trỏ vào
`/usr/local/lib/eve-updater/eve_updater.py`.

Lệnh thứ hai chép lại unit kiểm tra, vì từ PR11b nó cũng chạy bản sao của root. Lệnh `install -d`
tạo sẵn thư mục sao lưu: unit chỉ cho ghi vào những thư mục đã có (unit cũng tự tạo nó trước mỗi lần
chạy). Kho mã hay thư mục updater không nằm ở chỗ mặc định thì sửa đường dẫn như mục 3.3; dữ liệu
nằm ngoài `/opt/brain-eve` thì thêm vào `ReadWritePaths=` như mục 7.1.

### 7.4. Chạy lần đầu, rồi bật path unit

```bash
sudo systemctl start eve-updater-apply.service
systemctl status eve-updater-apply.service --no-pager
sudo python3 -m json.tool /opt/brain-eve/deploy/volumes/updater/state/apply.json | head -12
sudo systemctl enable eve-updater-apply.service
sudo systemctl enable --now eve-updater-apply.path
```

Kết quả cần có:

- dịch vụ ở `inactive (dead)` với `status=0/SUCCESS` (không có yêu cầu thì nó chỉ ghi trạng thái);
- `apply.json` có `"ready": true` và `"problem": null`;
- `/var/lib/eve-updater` và `/var/backups/eve-updater` thuộc root, quyền `700`
  (`sudo ls -ld /var/lib/eve-updater /var/backups/eve-updater`).

`enable` cho dịch vụ để nó chạy một lần mỗi khi máy khởi động: lần cập nhật bị cắt ngang (mất điện)
được ghi "Bị dừng giữa chừng" và **không** tự chạy tiếp.

| `problem` | Nghĩa | Cách xử lý |
|---|---|---|
| `needs_attention` | Lần chạy trước kết thúc "Cần xử lý" hoặc "Bị dừng giữa chừng" | Sổ tay vận hành mục 5.6; bước cuối là xoá `/var/lib/eve-updater/needs-attention` |
| `repo_owner` | `/opt/brain-eve/.git` thuộc root | Như mục 1 bước 3 |
| `no_signers` | Chưa có `/etc/eve-updater/allowed_signers` hoặc tệp trống | Mục 7.2 |
| `signers_unsafe` | Tệp hoặc thư mục khoá không thuộc root, hoặc nhóm/người khác ghi được | `sudo chown root:root …; sudo chmod 644 …` (thư mục `755`) |
| `docker` | root không chạy được `docker compose` trong `deploy` | Mục 7.1 bước 2 |

Cảnh báo không chặn (từ v0.0.3): nếu `sudo docker buildx version` báo lỗi, trang Cập nhật ghi "Máy
chủ chưa có Docker buildx". Eve vẫn cập nhật được bằng trình build cũ (Dockerfile không dùng
`COPY --chmod`), chỉ chậm hơn. Cài gói `docker-buildx-plugin` (Docker CE) hoặc `docker-buildx`
(docker.io của Ubuntu). Trình cập nhật chạy Docker bằng root với `DOCKER_CONFIG` riêng, nên buildx
cài riêng cho một tài khoản (`~/.docker/cli-plugins`) không được tính.

### 7.5. Thử trên giao diện

1. Vào **Cài đặt > Hệ thống > Cập nhật**. Có bản mới đã ký thì nút **Cập nhật ngay** sáng; chưa ký thì nút tắt
   và ghi lý do.
2. Đọc ô **Cần biết trước khi cập nhật** (sao lưu, thời gian ngừng, migration, tự quay lại), rồi bấm
   **Cập nhật ngay** (cạnh **Kiểm tra lại**). Từ v0.0.3 nút chạy luôn, không có hộp hỏi lại.
3. Khung **Kiểm tra bản mới** hiện từng bước. Lúc Eve khởi động lại, trang ghi "Eve đang khởi động lại" rồi tự nối lại.
4. Xong thì bấm **Tải lại trang**. Trên **Lịch sử phiên bản**, bản mới có nhãn "Đang dùng" và dòng "Đã cập
   nhật lên bản này"; khối gập **Nhật ký cập nhật trên máy này** có dòng "Xong", chuông có một thông báo, Cài
   đặt > Nhật ký bảo mật có `system.update` và `system.update_result`.

Lần đầu, nên thử trên VM thử trước, với một tag thử do anh ký.

### 7.5a. Zalo cá nhân (container `zalo-personal`)

Từ v0.1.0 container `zalo-personal` là một phần của bộ Docker (không còn profile riêng): trình
cập nhật build lại, dừng và chạy lại nó như các container khác, không cần lệnh thêm. Nó không nằm
trong danh sách theo dõi sức khoẻ của trình cập nhật (`eve-server`, `eve-web`, `eve-sandbox`), nên
Zalo lỗi không làm hỏng một lần cập nhật. Dữ liệu đăng nhập nằm trong volume `eve-zalo-data` (hoặc
thư mục trong `EVE_ZALO_DATA_PATH`), không bị đụng tới.

Tới v0.0.3 container này chạy bằng profile `zalo-personal` và trình cập nhật bỏ qua nó; máy đã cài
bằng script cũ được chép đăng nhập sang volume mới tự động (xem
[zalo-ca-nhan.md](../channels/zalo-ca-nhan.md)).

### 7.6. Khi một bản mới sửa chính trình cập nhật

**Từ v0.1.0 việc này tự động.** Sau mỗi lần cập nhật thành công, `eve-updater-install.service`
(gọi bằng `OnSuccess=` của bước cập nhật) lấy script và các unit **từ tag đã kiểm chữ ký** bằng
`git show` (không lấy từ thư mục làm việc), chạy thử script mới (`selftest`) rồi mới thay, giữ bản
cũ là `*.prev` trong cùng thư mục, rồi `systemctl daemon-reload`. Chỉ đi tới (quay lại bản trước
không hạ trình cập nhật), và tệp nào đã sửa tay (khác mọi bản phát hành cũ) thì để nguyên, ghi vào
nhật ký (`journalctl -u eve-updater-install`). Lần ghi gần nhất: `/usr/local/lib/eve-updater/installed.json`.

Máy cài từ v0.0.3 trở về trước chưa có unit này: chạy **một lệnh** `sudo bash eve-cai-dat.sh --chi-cap-nhat`
(xem [cai-dat-mot-lenh.md](../deploy/cai-dat-mot-lenh.md) mục 4.1; thêm `--xem-truoc` để chỉ xem tệp nào sẽ đổi),
từ đó về sau không phải làm nữa. Các lệnh làm tay dưới đây vẫn đúng, chỉ khi cần làm từng bước.

Script của root không tự đổi theo kho (đó là chủ ý). Khi `CHANGELOG.md` của bản mới ghi có sửa
trình cập nhật, sau khi cập nhật xong, lấy script **từ tag đã kiểm chữ ký**, không lấy từ thư mục làm
việc (thay `X.Y.Z` bằng bản vừa lên):

```bash
cd /opt/brain-eve
git -c gpg.format=ssh -c gpg.ssh.allowedSignersFile=/etc/eve-updater/allowed_signers verify-tag eve-vX.Y.Z
git show eve-vX.Y.Z:deploy/updater/eve_updater.py > /tmp/eve_updater.py
diff /tmp/eve_updater.py /usr/local/lib/eve-updater/eve_updater.py
sudo install -o root -g root -m 644 /tmp/eve_updater.py /usr/local/lib/eve-updater/eve_updater.py && rm /tmp/eve_updater.py
for u in eve-updater-apply.service eve-updater-apply.path eve-updater-check.service eve-updater-install.service; do git show eve-vX.Y.Z:deploy/systemd/$u | sudo tee /etc/systemd/system/$u >/dev/null; done
sudo sed -i "s/^User=CHANGE_ME$/User=$USER/" /etc/systemd/system/eve-updater-check.service
sudo systemctl daemon-reload
```

Kết quả cần có: `verify-tag` in `Good "git" signature for release@eve`. Đọc phần khác nhau (`diff`)
trước khi chép: đây là chương trình chạy bằng root. Nếu đã sửa unit (đường dẫn, `ReadWritePaths`)
thì sửa lại như mục 7.3 trước `daemon-reload`.

### 7.7. Xử lý sự cố

| Dấu hiệu | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| "Bước cập nhật ... chưa được cài" | Chưa có `apply.json` | Mục 7.3, 7.4 |
| "Bản này chưa có chữ ký hợp lệ" | Tag không ký, ký bằng khoá khác, hoặc chưa ghim khoá | [ky-tag-phat-hanh.md](ky-tag-phat-hanh.md) mục 3; mục 7.2 |
| "Trình cập nhật chưa nhận yêu cầu" | Path unit không chạy | `systemctl status eve-updater-apply.path` |
| Kết quả "Không thành công, Eve vẫn chạy bản cũ" | Lỗi trước khi dừng Eve (build lỗi, kho bẩn, thiếu chỗ) | Đọc nhật ký, sửa nguyên nhân rồi bấm lại |
| Kết quả "Đã tự quay lại" | Bản mới không chạy ổn trong 3 phút, hoặc báo sai số phiên bản | Nhật ký, `docker compose logs eve-server`. Báo lại để sửa bản phát hành |
| Kết quả "Cần xử lý" hoặc "Bị dừng giữa chừng" | Không tự quay lại được, hoặc máy tắt giữa chừng | Sổ tay vận hành mục 5.6 |
| Path unit `failed` | Quá nhiều yêu cầu một lúc, hoặc dịch vụ lỗi liên tục | Đọc nhật ký, rồi `sudo systemctl reset-failed eve-updater-apply.service eve-updater-apply.path` và `sudo systemctl start eve-updater-apply.path` |

Nhật ký: `journalctl -u eve-updater-apply --since today --no-pager`. Lịch sử đầy đủ:
`sudo python3 -m json.tool /var/lib/eve-updater/history.json | less`.

### 7.8. Gỡ bước cập nhật (rollback việc cài)

Không ảnh hưởng dữ liệu Eve. Bản sao lưu trong `/var/backups/eve-updater` giữ nguyên cho tới khi anh
tự xoá.

```bash
sudo systemctl disable --now eve-updater-apply.path eve-updater-apply.service
sudo rm /etc/systemd/system/eve-updater-apply.{service,path}
sudo systemctl daemon-reload
sudo rm -f /opt/brain-eve/deploy/volumes/updater/state/apply.json
```
