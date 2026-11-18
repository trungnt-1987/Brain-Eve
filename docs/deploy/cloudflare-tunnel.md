# Đưa Eve ra internet bằng Cloudflare Tunnel (EVE-052)

Áp dụng: ISO/IEC 27001:2022 A.8.20 (an ninh mạng), A.8.22 (phân tách mạng), A.8.24 (mật mã).

Cloudflare Tunnel cho phép Telegram, Zalo, Messenger gọi webhook của Eve qua HTTPS mà **không
mở port nào** trên FortiGate/MikroTik: container `cloudflared` chủ động kết nối ra Cloudflare,
Cloudflare cấp chứng chỉ TLS cho tên miền.

```
Telegram/Zalo/Meta ──HTTPS──> Cloudflare ──(kết nối ra từ VM)──> cloudflared ──> eve-web (nginx) ──> eve-server
```

## 0. Điều kiện tiên quyết (việc của anh: EVE-071)

| Hạng mục | Kiểm tra | Kết quả mong đợi |
|---|---|---|
| Tài khoản Cloudflare có bật 2FA | Cloudflare Dashboard > My Profile > Authentication | Two-Factor Authentication: On |
| Tên miền đã trỏ nameserver về Cloudflare | Dashboard > Websites | Trạng thái **Active** |
| Eve chạy được trong LAN | `docker compose ps` | `eve-server`, `eve-web` đều healthy |
| VM ra được internet cổng 443 và 7844 (TCP/UDP) | `curl -I https://www.cloudflare.com` | HTTP/2 200 |

[Nhận định] Nếu FortiGate có policy chặn outbound theo cổng, cần cho phép VM ra cổng 7844
(TCP và UDP) tới Cloudflare; cloudflared tự lùi về HTTP/2 qua 443 nếu QUIC bị chặn.

## 1. Tạo tunnel trên Cloudflare (giao diện web)

1. Vào **Cloudflare One / Zero Trust** > **Networks** > **Tunnels** > **Create a tunnel**.
2. Chọn **Cloudflared**, đặt tên ví dụ `eve-vm`, bấm **Save tunnel**.
3. Ở bước cài đặt, chọn môi trường **Docker**. Cloudflare hiện một lệnh có dạng
   `docker run cloudflare/cloudflared:latest tunnel --no-autoupdate run --token eyJ...`.
   **Chỉ chép phần token** (chuỗi sau `--token`). Không chạy lệnh đó.
4. Tab **Public Hostname** > **Add a public hostname**:
   - Subdomain: `eve` (ví dụ), Domain: tên miền của anh
   - Service: Type **HTTP**, URL **`eve-web:8080`**
   - Bấm **Save hostname**.

Vì sao `eve-web:8080`: cloudflared chạy trong cùng Docker Compose, gọi nginx bằng tên dịch vụ;
nginx mới là cổng duy nhất của Eve.

## 2. Lưu token trên VM

```bash
cd /opt/brain-eve/deploy
cp cloudflared.env.example cloudflared.env
nano cloudflared.env          # dán token vào sau TUNNEL_TOKEN=
chmod 600 cloudflared.env
```

Kiểm tra: `ls -l cloudflared.env` hiện `-rw-------`. Tệp này nằm trong `.gitignore`, không
bao giờ commit. Token này tương đương quyền chạy tunnel của anh: lộ thì xoá tunnel hoặc
**Refresh token** trong Zero Trust ngay.

## 3. Sửa `.env` của Eve cho môi trường có HTTPS

```
EVE_ENV=prod
EVE_COOKIE_SECURE=true
EVE_WEB_BIND=127.0.0.1
EVE_PUBLIC_URL=https://eve.example.com
EVE_ALLOWED_HOSTS=localhost,127.0.0.1,eve.example.com
EVE_ALLOWED_ORIGINS=https://eve.example.com
```

Thay `eve.example.com` bằng hostname ở bước 1. Vì sao: `EVE_WEB_BIND=127.0.0.1` để chỉ
tunnel đi vào được, LAN không vào thẳng cổng 8080 nữa; `EVE_PUBLIC_URL` để Eve biết địa chỉ
đăng ký webhook.

> **Cảnh báo mất truy cập:** sau bước này anh không mở Eve bằng `http://<IP-VM>:8080` được
> nữa, chỉ qua `https://eve.example.com`. Muốn quay lại: đặt lại 3 dòng `EVE_ENV=test`,
> `EVE_COOKIE_SECURE=false`, `EVE_WEB_BIND=0.0.0.0` rồi `docker compose up -d`.
> Sao lưu trước: `cp .env .env.bak-$(date +%F)`.

## 4. Khởi động

```bash
docker compose --profile tunnel up -d
docker compose logs --tail=20 cloudflared
```

Kết quả mong đợi: log có dòng `Registered tunnel connection` (thường 4 dòng). Trong Zero Trust,
tunnel chuyển sang **HEALTHY**. Mở `https://eve.example.com/api/health` phải thấy
`{"status":"ok",...}`.

## 5. Bảo vệ giao diện web bằng Cloudflare Access (khuyến nghị mạnh)

Webhook phải mở cho nền tảng gọi, nhưng giao diện web chỉ anh dùng. Thêm một lớp đăng nhập
của Cloudflare trước Eve:

1. Zero Trust > **Access** > **Applications** > **Add an application** > **Self-hosted**.
2. Application domain: `eve.example.com`, path để trống. Policy **Allow**, Include: **Emails**
   = email của anh.
3. Tạo application thứ hai cho cùng domain, path `webhooks/`, policy **Bypass**, Include:
   **Everyone**.

Kiểm tra: mở `https://eve.example.com` trong cửa sổ ẩn danh phải thấy trang đăng nhập của
Cloudflare; `curl -X POST https://eve.example.com/webhooks/ch/telegram/x` phải trả `401` của Eve
(không phải trang Cloudflare).

## 6. Rollback

```bash
docker compose --profile tunnel stop cloudflared
cp .env.bak-YYYY-MM-DD .env && docker compose up -d
```

Xoá hẳn: Zero Trust > Networks > Tunnels > tunnel `eve-vm` > **Delete**.

## Ghi chú kỹ thuật

- nginx chỉ tin header `CF-Connecting-IP` khi request đến từ mạng `tunnel` (172.31.251.0/29),
  nên giới hạn tần suất theo IP vẫn đúng người gửi thật. Nếu dải này trùng mạng LAN, đổi ở cả
  `docker-compose.yml` và `deploy/docker/nginx.conf`.
- Ảnh `cloudflared` được ghim phiên bản (`CLOUDFLARED_TAG`), Dependabot đề xuất cập nhật.
- [Chưa xác minh] Chưa chạy thật trên VM: chờ anh có tên miền + tài khoản Cloudflare (EVE-071).
