# Sao lưu, đẩy ra ngoài site và kiểm tra khôi phục

Áp dụng: ISO/IEC 27001:2022 A.8.13 (sao lưu), A.8.24 (mật mã), A.5.23 (dịch vụ đám mây), A.5.30
(sẵn sàng ICT). Tài sản TS03, TS04, TS10, TS17. Rủi ro R10, R40, R41. Đầu việc EVE-034..036.

## 1. Chính sách (quy tắc 3-2-1)

| Bản | Nơi | Tần suất | Giữ | Mã hoá |
|---|---|---|---|---|
| 1. Dữ liệu gốc | `volumes/data` trên máy chủ Eve | - | - | Bí mật trong CSDL đã mã hoá Fernet |
| 2. Bản tại chỗ | `volumes/backups` | Hằng ngày 02:30 (giờ Việt Nam) | 10 bản mới nhất (`EVE_BACKUP_KEEP`) | Quyền 600, thư mục 700 |
| 3. Bản ngoài site | Remote rclone **crypt**: một đích **chính** và một đích **dự phòng** (Google Drive, OneDrive) | Sau mỗi lần sao lưu | 90 ngày | rclone crypt (XSalsa20-Poly1305) trước khi rời máy |

**Synology: Đang phát triển, chưa kiểm thử** (quyết định của anh Trung 26/11/2026, chưa có thiết
bị để thử). Bước 2 và phần SFTP ở bước 3 giữ lại để tham khảo; màn hình Sao lưu hiện Synology là
"Đang phát triển".
| Kiểm tra | Khôi phục thử bản mới nhất vào thư mục tạm | Ngày 1 hằng tháng 04:00 | Kết quả trong journal + audit log | - |

**Không bao giờ nằm trong bản sao lưu:** `keys/master.key` và `keys/rclone.conf`. Hai tệp này sao
lưu riêng, ngoại tuyến (xem [khoa-chu-va-sao-luu.md](../security/khoa-chu-va-sao-luu.md)). Vì sao:
ai lấy được bản sao lưu mà không có khoá thì vẫn không đọc được bí mật trong CSDL.

## 2. Một bản sao lưu gồm gì

Tệp `eve-backup-<YYYYMMDDTHHMMSSZ>.tar.gz` (giờ UTC):

| Thành phần | Cách tạo | Ghi chú |
|---|---|---|
| `db/eve.db` | SQLite online backup API | Nhất quán kể cả khi Eve đang chạy |
| `vault/` | Toàn bộ vault **kèm `.git`** | Giữ được lịch sử để rollback ghi chú |
| `manifest.json` | SHA-256 + kích thước từng tệp | Dùng để kiểm tra toàn vẹn |

## 3. Các lệnh

Chạy trong thư mục `deploy/` của máy chủ:

| Việc | Lệnh | Kết quả mong đợi |
|---|---|---|
| Tạo bản sao lưu | `docker compose exec -T eve-server eve backup create` | `created /var/lib/eve/backups/eve-backup-...tar.gz` |
| Tạo và đẩy ra remote | `docker compose exec -T eve-server eve backup create --push` | `OK <remote>: copied and checked` cho từng remote |
| Liệt kê | `docker compose exec -T eve-server eve backup list` | Danh sách, mới nhất trước |
| Kiểm tra checksum | `docker compose exec -T eve-server eve backup verify /var/lib/eve/backups/<tệp>` | `OK: N files checked` |
| Khôi phục thử | `docker compose exec -T eve-server eve backup restore-test` | `OK` + các dòng `+ ...` |
| Xem lịch sử vault | `docker compose exec -T eve-server eve brain history` | Các commit mới nhất |

Mã thoát: `0` thành công, `1` lỗi cấu hình (ví dụ chưa có bản sao lưu, thiếu rclone.conf),
`2` kiểm tra thất bại.

## 4. Thiết lập lần đầu

### Bước 1. Tạo thư mục sao lưu

```bash
mkdir -p volumes/backups
sudo chown 10001:10001 volumes/backups && sudo chmod 700 volumes/backups
docker compose up -d
docker compose exec -T eve-server eve backup create
```

Kiểm tra: `ls -l volumes/backups` thấy một tệp `.tar.gz`, quyền `-rw-------`.

### Bước 2 (tuỳ chọn, ĐANG PHÁT TRIỂN, chưa kiểm thử). Ghi thẳng vào Synology qua NFS

Chưa kiểm thử trên thiết bị thật; chỉ dùng khi đã tự thử kỹ. Phù hợp khi máy chủ Eve và Synology cùng LAN.

> **Cảnh báo (SR-06, rà soát M8):** bản sao lưu tại chỗ **chưa mã hoá**. Trong đó có `eve.db`
> (lịch sử chat là văn bản thường, chỉ khoá API/token được mã hoá Fernet) và toàn bộ vault.
> NFS với `Security = sys` truyền dữ liệu không mã hoá và chỉ tin theo IP, nên ai đọc được
> shared folder hoặc nghe được đường mạng giữa VM và NAS đều đọc được mọi cuộc trò chuyện.
> Chỉ dùng bước này khi: VM và NAS cùng VLAN quản trị (không chung VLAN người dùng/khách),
> shared folder chỉ cấp cho IP máy chủ Eve, và tài khoản DSM có 2FA. Nếu không đáp ứng được,
> bỏ bước 2 và chỉ đẩy qua remote `crypt` ở bước 3 (mã hoá trước khi rời máy chủ), hoặc dùng
> NFS với `Security = krb5p` (cần Kerberos). Mã hoá bản sao lưu tại chỗ là việc của v0.1.

1. DSM: **Control Panel > Shared Folder > Create**: tên `eve-backup`, bật **Enable data checksum**
   (nếu volume là Btrfs). Không bật quyền cho `guest`.
2. DSM: **Control Panel > File Services > NFS**: bật NFS (NFSv4.1).
3. DSM: sửa shared folder `eve-backup` > **NFS Permissions > Create**: Hostname/IP = IP máy chủ Eve,
   Privilege = Read/Write, Squash = **No mapping**, Security = sys.
4. Trên máy chủ Eve:

```bash
sudo apt install -y nfs-common
sudo mkdir -p /mnt/nas-eve
echo '192.168.1.10:/volume1/eve-backup /mnt/nas-eve nfs4 defaults,_netdev,nofail 0 0' | sudo tee -a /etc/fstab
sudo mount -a && sudo chown 10001:10001 /mnt/nas-eve && sudo chmod 700 /mnt/nas-eve
```

5. Trong `deploy/.env`: `EVE_BACKUP_PATH=/mnt/nas-eve`, rồi `docker compose up -d`.

Bật thêm **Snapshot Replication** cho shared folder `eve-backup` trên DSM (snapshot hằng ngày, giữ
30) để chống ransomware xoá bản sao lưu. (IP `192.168.1.10` ở trên là ví dụ; thay bằng IP thật.)

### Bước 3. Remote mã hoá: Google Drive và OneDrive (một chính, một dự phòng)

1. Tạo cấu hình bằng trình hỏi đáp của rclone (bí mật không đi qua lịch sử shell):

```bash
docker compose run --rm -it eve-server rclone config --config /var/lib/eve/keys/rclone.conf
```

   Tạo một remote lưu trữ (`nas` kiểu `sftp`, `gdrive` kiểu `drive` với scope `drive.file`...) rồi
   một remote **crypt** bọc nó (`nas-crypt`, `gdrive-crypt`). Mẫu:
   [deploy/rclone/rclone.conf.example](../../deploy/rclone/rclone.conf.example).
   Google Drive/OneDrive/Dropbox cần đăng nhập trình duyệt: chọn "No" ở câu *Use web browser to
   automatically authenticate* rồi chạy `rclone authorize "drive"` trên máy có trình duyệt.
2. **Lưu hai mật khẩu crypt vào trình quản lý mật khẩu ngay.** Mất chúng thì không đọc được
   bất kỳ bản sao lưu nào trên remote.
3. `sudo chmod 600 volumes/keys/rclone.conf && sudo chown 10001:10001 volumes/keys/rclone.conf`
4. Trong `.env`: chọn đích chính và (tuỳ chọn) đích dự phòng ở dịch vụ còn lại, rồi
   `docker compose up -d`:

   ```
   EVE_BACKUP_PRIMARY_REMOTE=gdrive-crypt:eve
   EVE_BACKUP_STANDBY_REMOTE=onedrive-crypt:eve
   ```

   Mỗi lần sao lưu gửi lên đích chính trước rồi tới đích dự phòng; đích chính lỗi thì đích dự
   phòng vẫn nhận. Đích dự phòng chỉ hợp lệ khi đã có đích chính, và hai đích phải khác nhau.
   Biến cũ `EVE_BACKUP_REMOTES` vẫn được nhận (gửi sau hai đích trên).
5. Thử: `docker compose exec -T eve-server eve backup create --push`.

Eve từ chối remote không phải kiểu `crypt` (báo `must be type crypt`), sau khi chép sẽ chạy
`rclone cryptcheck` để so checksum, và xoá bản trên remote cũ hơn `EVE_BACKUP_REMOTE_KEEP_DAYS`.

### Bước 4. Lập lịch

```bash
sudo cp systemd/eve-backup.* systemd/eve-restore-test.* /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now eve-backup.timer eve-restore-test.timer
systemctl list-timers 'eve-*'
```

Sửa `WorkingDirectory` trong hai tệp `.service` nếu repo không nằm ở `/opt/brain-eve`.
`eve-backup.timer` ghi rõ múi giờ `Asia/Ho_Chi_Minh`; nếu đổi giờ chạy thì đổi cả
`EVE_BACKUP_SCHEDULE` (chỉ để màn hình Sao lưu hiện đúng giờ).

### Bước 5. Màn hình Sao lưu (giao diện web)

**Cài đặt > Hệ thống > Sao lưu** (M11, EVE-106; địa chỉ `/settings/backup` từ M9.2). Màn hình này chung cho cả máy chủ, không thuộc riêng
Brain nào: mỗi bản sao lưu gồm cơ sở dữ liệu chung và **mọi Brain** (định dạng 2, ADR 0012), nên
dù đang mở Brain nào cũng thấy cùng một danh sách. Brain trong thùng rác cũng được sao lưu cho tới khi
bị xoá hẳn (việc xoá hẳn chờ khi đang có việc sao lưu). Chỉ tài khoản chủ (owner) dùng được.

| Mục | Ghi chú |
|---|---|
| Lần sao lưu gần nhất, lần chạy tiếp theo, kiểm tra khôi phục gần nhất | Đọc từ thư mục sao lưu và nhật ký kiểm toán, nên thấy cả lần chạy theo lịch và bằng CLI. Quá 26 giờ không có bản mới thì hiện cảnh báo |
| **Sao lưu ngay**, **Kiểm tra khôi phục** | Không cần TOTP. Mỗi lúc chỉ một việc (dùng chung khoá tệp `.eve-backup.lock` với CLI và lịch), mỗi nút tối đa 1 lần trong 10 phút |
| Đích đám mây | Nhãn Chính / Dự phòng, nhận biết Google Drive hay OneDrive từ `rclone.conf` (chỉ đọc khoá `type` và `remote`), lần gửi cuối và lỗi |
| Tải về | Cần mã TOTP; liên kết dùng một lần trong 60 giây. Bản tải về **chưa mã hoá** (có lịch sử trò chuyện): cất nơi an toàn, xoá khi xong. Nhật ký ghi `backup.download_offer` và `backup.download` |

Lịch và số bản giữ lại chỉ xem trên màn hình, đổi bằng cấu hình máy chủ. Khôi phục thật vẫn làm
bằng lệnh ở mục 5 vì phải dừng Eve One.
Khi M3 (việc nền) xong, kết quả sẽ được đẩy vào Inbox; hiện tại xem bằng
`journalctl -u eve-backup -u eve-restore-test --since -2d`.

## 5. Khôi phục thật (khi mất dữ liệu)

> **Cảnh báo:** các bước này thay dữ liệu đang chạy. Làm theo đúng thứ tự, giữ lại thư mục cũ
> đến khi chắc chắn Eve chạy đúng.

1. Lấy tệp sao lưu: từ `volumes/backups`, hoặc từ remote:
   `docker compose run --rm eve-server rclone copy nas-crypt:eve/<tệp> /var/lib/eve/backups/ --config /var/lib/eve/keys/rclone.conf`
2. Kiểm tra: `docker compose run --rm eve-server eve backup verify /var/lib/eve/backups/<tệp>`
3. Giải nén vào thư mục trống (lệnh không bao giờ ghi đè dữ liệu đang có):
   `docker compose run --rm eve-server eve backup restore /var/lib/eve/backups/<tệp> /var/lib/eve/backups/restore`
4. Dừng Eve: `docker compose down`
5. Đổi thư mục (giữ bản cũ để rollback):

```bash
sudo mv volumes/data volumes/data.old-$(date +%F)
sudo mkdir volumes/data
sudo mv volumes/backups/restore/db/eve.db volumes/data/eve.db
sudo mv volumes/backups/restore/vault volumes/data/brain
sudo chown -R 10001:10001 volumes/data && sudo chmod 700 volumes/data/brain
```

6. Đặt lại `keys/master.key` từ nơi cất khoá nếu cũng bị mất (cùng thời điểm hoặc mới hơn bản
   sao lưu). Khoá khác thì đăng nhập TOTP sẽ báo lỗi.
7. `docker compose up -d`, đăng nhập, mở trang Second Brain kiểm tra ghi chú.
8. **Rollback** nếu có lỗi: `docker compose down`, trả `volumes/data.old-<ngày>` về `volumes/data`,
   `docker compose up -d`.

## 6. Ghi nhận kiểm tra khôi phục (bằng chứng ISO)

Mỗi lần chạy `restore-test` ghi một sự kiện `backup.restore_test` vào audit log (thành công hoặc
thất bại kèm lỗi). Hằng quý, chủ dự án xem lại journal và ký vào bảng:

| Ngày | Tệp sao lưu | Kết quả | Số ghi chú | Revision CSDL | Người kiểm tra |
|---|---|---|---|---|---|
| | | | | | |
