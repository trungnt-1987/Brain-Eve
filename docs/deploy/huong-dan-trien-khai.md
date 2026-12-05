# Hướng dẫn triển khai Eve trên VM Ubuntu (môi trường Test)

Áp dụng: EVE-016, ISO/IEC 27001:2022 A.8.31 (tách môi trường), A.8.9 (cấu hình).
Môi trường đích: VM Ubuntu 26.04.1 LTS, 4 vCPU, 12 GB RAM, 100 GB, NAT (VMware Workstation).

> **Phạm vi M1:** chạy Eve trong LAN qua HTTP để thử. Đưa ra internet (HTTPS, Cloudflare
> Tunnel) làm ở EVE-052 (M7). Không mở port Eve trên FortiGate/MikroTik.

> **Từ v0.0.3:** cài máy mới bằng một lệnh theo [cai-dat-mot-lenh.md](cai-dat-mot-lenh.md). Các bước
> tay dưới đây vẫn đúng, dùng khi cần hiểu hoặc sửa từng bước.

## 0. Điều kiện tiên quyết

| Hạng mục | Kiểm tra | Kết quả mong đợi |
|---|---|---|
| Docker Engine + Compose v2 | `docker version` và `docker compose version` | Có cả Client và Server; Compose ≥ 2.24 |
| Git | `git --version` | Có phiên bản |
| Quyền truy cập repo | `git clone` repo Brain-Eve | Clone được (repo private: dùng PAT hoặc SSH key) |
| IP của VM | `ip -4 addr` | Ghi lại, ví dụ `192.168.1.50` (đây chỉ là ví dụ) |

[Chưa xác minh] Docker có thể chưa phát hành gói chính thức cho Ubuntu 26.04 ngay khi ra mắt.
Nếu `apt` không tìm thấy gói của Docker, dùng gói `docker.io` + `docker-compose-v2` của Ubuntu.

## 1. Lấy mã nguồn

```bash
sudo mkdir -p /opt/brain-eve && sudo chown "$USER" /opt/brain-eve
git clone -b eve-dev https://github.com/trungnt-1987/Brain-Eve.git /opt/brain-eve
cd /opt/brain-eve/deploy
```

## 2. Cấu hình

```bash
cp .env.example .env
nano .env
```

Sửa 2 dòng theo IP của VM (giữ `localhost,127.0.0.1`):

```
EVE_ALLOWED_HOSTS=localhost,127.0.0.1,192.168.1.50
EVE_ALLOWED_ORIGINS=http://192.168.1.50:8080,http://localhost:8080
```

Vì sao: Eve từ chối mọi request có `Host` hoặc `Origin` lạ để chống DNS rebinding và CSRF.
Nếu mở trình duyệt bằng địa chỉ không có trong danh sách, trang đăng nhập sẽ báo lỗi
"địa chỉ không được phép".

## 3. Tạo thư mục dữ liệu và khoá

```bash
mkdir -p volumes/data volumes/keys volumes/backups
sudo chown -R 10001:10001 volumes      # UID của user "eve" trong container
sudo chmod 700 volumes volumes/data volumes/keys volumes/backups
```

Vì sao: `data/` chứa CSDL (lịch sử chat, mật khẩu đã băm, bí mật đã mã hoá). Quyền `700` để
user khác trên VM không đọc được. Container cũng tạo tệp mới với `umask 077`.

Nếu anh đã cài trước bản này, chạy thêm một lần: `sudo chmod -R go-rwx volumes`.

## 4. Build image và tạo khoá chủ

```bash
docker compose build
docker compose run --rm eve-server eve keys init
```

> **Cảnh báo:** sao lưu `volumes/keys/master.key` **ngay bây giờ** theo
> [khoa-chu-va-sao-luu.md](../security/khoa-chu-va-sao-luu.md). Mất tệp này là mất mọi bí mật.

## 5. Tạo CSDL và tài khoản chủ

```bash
docker compose run --rm eve-server eve db upgrade
docker compose run --rm eve-server eve owner create trung
```

Nhập mật khẩu (≥ 12 ký tự, không chứa tên đăng nhập). Lệnh in ra `Secret` và `URI`:
thêm vào Microsoft Authenticator / Google Authenticator bằng "Nhập khoá thủ công" với Secret.
Secret chỉ hiện một lần; nếu lỡ mất, chạy `eve owner reset-totp trung`.

**Cách khác, khi người dùng Eve không phải người cài:** bỏ lệnh `eve owner create` ở trên, chạy

```bash
docker compose run --rm eve-server eve owner setup-code
```

Lệnh in một mã thiết lập dạng `XXXXX-XXXXX-XXXXX-XXXXX` (dùng một lần, hết hạn sau 24 giờ). Đưa mã
cho người dùng; sau bước 6, họ mở Eve, trang "Thiết lập lần đầu" hiện ra, họ nhập mã rồi tự đặt tên
đăng nhập, mật khẩu và quét mã QR vào ứng dụng xác thực. Người cài không biết mật khẩu và khoá
xác thực. Xem ADR 0015.

## 6. Chạy

```bash
docker compose up -d
docker compose ps
```

Mong đợi: `eve-server` và `eve-web` đều `healthy`. Mở `http://192.168.1.50:8080`, đăng nhập
bằng tên, mật khẩu và mã 6 số.

Để trò chuyện, đặt ít nhất một khoá cho Models (ví dụ Anthropic):
`docker compose exec eve-server eve secret set models.anthropic.api_key`.
Chi tiết từng nhà cung cấp và Ollama: [docs/models/huong-dan-models.md](../models/huong-dan-models.md).

## 7. Tự chạy khi khởi động VM (systemd)

```bash
sudo cp systemd/eve-compose.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now eve-compose
systemctl status eve-compose --no-pager
```

`WorkingDirectory` trong tệp mặc định là `/opt/brain-eve/deploy`; sửa nếu anh để repo nơi khác.

## 8. Vận hành thường ngày

| Việc | Lệnh |
|---|---|
| Xem log (JSON) | `docker compose logs -f eve-server` |
| Mở khoá tài khoản bị khoá | `docker compose run --rm eve-server eve owner unlock trung` |
| Mở khoá IP bị khoá (tự hết sau 15 phút, mỗi lần sau gấp đôi) | `docker compose restart eve-server` |
| Đổi mật khẩu (đăng xuất mọi phiên) | `docker compose run --rm eve-server eve owner reset-password trung` |
| Cấp lại TOTP | `docker compose run --rm eve-server eve owner reset-totp trung` |
| Xoay khoá chủ | `docker compose run --rm eve-server eve keys rotate` |

> **Cảnh báo firewall:** Docker tự mở cổng `EVE_WEB_PORT` và **bỏ qua UFW**. Nếu đặt
> `EVE_WEB_BIND=0.0.0.0`, mọi máy thấy được VM đều vào được trang đăng nhập; chặn ở
> FortiGate/MikroTik hoặc đặt `EVE_WEB_BIND` bằng đúng IP LAN của VM.

## 9. Cập nhật và rollback

Trước khi cập nhật: `docker compose down`, sao lưu `volumes/` (cả `data` và `keys`).

```bash
git pull
docker compose build
docker compose up -d          # eve-server tự chạy "eve db upgrade" khi khởi động
```

Rollback:

1. `git checkout <tag hoặc commit cũ>` rồi `docker compose build`.
2. Nếu bản mới đã đổi CSDL: chép lại `volumes/data` từ bản sao lưu (cách an toàn nhất),
   hoặc chạy `eve db downgrade <revision>` **bằng image mới** trước khi build lại bản cũ.
3. `docker compose up -d`.

Đặt `EVE_AUTO_MIGRATE=false` trong `.env` nếu muốn tự chạy migration bằng tay.

## 10. Chạy không dùng Docker (tuỳ chọn)

```bash
sudo useradd --system --home /var/lib/eve --shell /usr/sbin/nologin eve
sudo install -d -o eve -g eve -m 700 /var/lib/eve /var/lib/eve/keys
sudo python3 -m venv /opt/eve && sudo /opt/eve/bin/pip install /opt/brain-eve/server
sudo install -d -m 750 /etc/eve && sudo cp .env.example /etc/eve/eve.env   # sửa EVE_DATA_DIR=/var/lib/eve/data
sudo -u eve env $(grep -v '^#' /etc/eve/eve.env | xargs) /opt/eve/bin/eve keys init
sudo cp systemd/eve-server.service /etc/systemd/system/ && sudo systemctl enable --now eve-server
```

Cách này chỉ chạy API (cổng 8000, nghe `127.0.0.1`); giao diện web cần nginx phục vụ
`web/dist` với cấu hình như `deploy/docker/nginx.conf`. Khuyến nghị dùng Docker cho M1.

## 11. Xử lý sự cố

| Triệu chứng | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| `eve-server` thoát mã 78 | Chưa có khoá chủ | Làm bước 4 |
| Log báo `readable by group/others` | Quyền tệp khoá sai | `sudo chmod 600 volumes/keys/master.key` |
| `{"code":"invalid_host"}` | IP/tên máy chưa có trong `EVE_ALLOWED_HOSTS` | Sửa `.env`, `docker compose up -d` |
| Đăng nhập báo "địa chỉ không được phép" | Origin chưa có trong `EVE_ALLOWED_ORIGINS` | Thêm `http://<ip>:8080` |
| Đúng mật khẩu nhưng vẫn sai mã | Giờ VM lệch | `timedatectl` phải `System clock synchronized: yes` |
| `Permission denied` trên `volumes/` | Sai chủ sở hữu | `sudo chown -R 10001:10001 volumes` |
