# Đưa Eve ra internet bằng Cloudflare Tunnel (EVE-052)

Áp dụng: ISO/IEC 27001:2022 A.8.20 (an ninh mạng), A.8.22 (phân tách mạng), A.8.24 (mật mã).

Cloudflare Tunnel cho phép Telegram, Zalo, Messenger gọi webhook của Eve qua HTTPS mà **không
mở port nào** trên FortiGate/MikroTik: container `cloudflared` chủ động kết nối ra Cloudflare,
Cloudflare cấp chứng chỉ TLS cho tên miền.

```
Telegram/Zalo/Meta ──HTTPS──> Cloudflare ──(kết nối ra từ VM)──> cloudflared ──> eve-web (nginx) ──> eve-server
```

## Từ v0.1.0: bật ngay trên giao diện (khuyến nghị)

Không cần sửa tệp nào trên máy chủ, giống bản mẫu:

1. **Cài đặt > Hệ thống > Truy cập từ xa** (chỉ chủ sở hữu).
2. Chọn cách kết nối:
   - **Nhanh (không cần tài khoản)**: Cloudflare cấp địa chỉ ngẫu nhiên `https://<chữ>.trycloudflare.com`.
     Địa chỉ đổi mỗi khi tunnel khởi động lại; Telegram và Zalo Bot tự đăng ký webhook lại. Các
     kênh dán địa chỉ tay (Messenger, Zalo OA, WhatsApp) nên dùng cách dưới.
   - **Tên miền riêng (token Cloudflare)**: tạo tunnel ở Cloudflare Zero Trust > Networks >
     Tunnels, thêm **Public hostname** trỏ tới `http://eve-web:8080`, dán token (hoặc cả dòng lệnh
     cài đặt Cloudflare hiện ra). Eve tự đọc tên miền; chỉ nhập tay khi Eve không đọc được.
3. Bấm **Bật truy cập từ xa**, nhập mật khẩu hoặc mã PIN. Vài giây sau trang hiện địa chỉ.

Eve tự chấp nhận địa chỉ đó (Host, Origin), dùng nó cho webhook các kênh, nút đăng nhập Zalo OA
và Messenger, máy chủ MCP có OAuth. Không cần đặt `EVE_PUBLIC_URL`, `EVE_ALLOWED_HOSTS`,
`EVE_ALLOWED_ORIGINS`. Tắt bằng nút **Tắt truy cập từ xa**.

Cách làm: container `tunnel` (có sẵn trong bộ Docker, nằm chờ, không kết nối khi chưa bật) chạy
`cloudflared` theo tệp `config.json` Eve ghi trong volume `eve-tunnel`, rồi ghi `status.json`
(trạng thái, địa chỉ) cho Eve đọc. Token được mã hoá trong kho bí mật của Eve; chỉ nằm trong
`config.json` (quyền 640) khi đang bật và được truyền cho cloudflared qua biến môi trường, không
qua dòng lệnh. Mọi người truy cập vẫn phải đăng nhập tài khoản Eve.

Nếu `EVE_PUBLIC_URL` đã được đặt (cách cũ bên dưới), Eve dùng địa chỉ đó và màn hình báo vậy.

## Cách cũ: tự cấu hình (vẫn dùng được)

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
   - **Path: `^/webhooks/ch/`** (chỉ đưa webhook ra internet, xem bảng dưới)
   - Service: Type **HTTP**, URL **`eve-web:8080`** (không bao giờ trỏ thẳng `eve-server:8000`)
   - Bấm **Save hostname**.

Vì sao `eve-web:8080`: cloudflared chạy trong cùng Docker Compose, gọi nginx bằng tên dịch vụ;
nginx mới là cổng duy nhất của Eve. cloudflared nằm trên mạng riêng, không tới được
`eve-server` trực tiếp.

**Chọn phạm vi đưa ra internet (bắt buộc chọn một):**

| Phương án | Cấu hình | Ưu điểm | Nhược điểm |
|---|---|---|---|
| **A. Chỉ webhook (khuyến nghị, mặc định)** | Path `^/webhooks/ch/`; giao diện web chỉ dùng trong LAN/VPN | Đăng nhập, WebSocket và API quản trị không lộ ra internet | Ở ngoài muốn dùng web phải VPN về |
| B. Cả giao diện web | Path để trống **và bắt buộc** làm mục 5 (Cloudflare Access) | Dùng web ở mọi nơi | Bề mặt tấn công lớn hơn; phụ thuộc Access |

Vì sao khuyến nghị A: nền tảng chỉ cần gọi `/webhooks/ch/...`; mọi thứ khác là của riêng anh
(ISO 27001 A.8.20, A.8.22: chỉ mở đúng phần cần).

Từ v0.1.3, Chatbot Messenger, Kết nối Meta và Threads dùng thêm địa chỉ khác. Nếu theo phương án A
và có dùng các phần này, đổi Path thành `^/(webhooks/|privacy/meta$)`. Nút đăng nhập Google, Facebook
và Threads cần trình duyệt mở được Eve qua chính tên miền công khai, nên phải dùng phương án B hoặc
Truy cập từ xa trong ứng dụng.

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

## 3. Sửa `.env` của Eve

**Phương án A (chỉ webhook):** giữ nguyên cách vào web trong LAN, chỉ thêm 2 dòng:

```
EVE_PUBLIC_URL=https://eve.example.com
EVE_ALLOWED_HOSTS=localhost,127.0.0.1,<IP-VM>,eve.example.com
```

Vì sao: `EVE_PUBLIC_URL` để Eve biết địa chỉ đăng ký webhook; Cloudflare gửi Host
`eve.example.com` nên phải có trong danh sách Host được phép.

**Phương án B (cả giao diện web):**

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

Kiểm tra phạm vi (phương án A):

```bash
curl -s -o /dev/null -w '%{http_code}\n' https://eve.example.com/api/health          # không phải 200 của Eve
curl -s -o /dev/null -w '%{http_code}\n' -X POST https://eve.example.com/webhooks/ch/telegram/x   # 401
curl -s https://eve.example.com/webhooks/ch/%2e%2e/%2e%2e/api/health                  # không được thấy {"status":"ok"}
```

[Chưa xác minh] Cách Cloudflare chuẩn hoá đường dẫn có `%2e%2e`: lệnh thứ ba phải chạy thật để
chắc chắn không lách được sang `/api`.

## 5. Bảo vệ giao diện web bằng Cloudflare Access (bắt buộc với phương án B)

Webhook phải mở cho nền tảng gọi, nhưng giao diện web chỉ anh dùng. Với phương án B, **không
được** đưa Eve ra internet khi chưa làm bước này:

1. Zero Trust > **Access** > **Applications** > **Add an application** > **Self-hosted**.
2. Application domain: `eve.example.com`, path để trống. Policy **Allow**, Include: **Emails**
   = email của anh.
3. Tạo application thứ hai cho cùng domain, path `webhooks/`, policy **Bypass**, Include:
   **Everyone**.

"Cài Eve lên máy" (máy tính, điện thoại) chạy được sau Access mà **không cần** application
Bypass nào khác: manifest được tải kèm cookie đăng nhập (`crossorigin="use-credentials"`) và
icon nằm sẵn trong manifest, không phải tải riêng (M12, 03/12).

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
- eve-server chỉ tin `X-Real-IP` khi request đến từ mạng `internal` (172.31.250.0/28, chỉ có
  eve-web) qua `EVE_TRUSTED_PROXY_CIDRS`; từ nơi khác (ví dụ sidecar Zalo) header bị bỏ.
- Phân tách mạng Docker: cloudflared chỉ chung mạng với eve-web (`tunnel`) và có mạng ra
  internet riêng (`egress-tunnel`); sidecar Zalo chỉ chung mạng với eve-server (`zalo`) và
  có `egress-zalo` riêng.
- nginx giới hạn 10 request/giây (burst 40) mỗi IP cho `/webhooks/ch/`, trước giới hạn của Eve;
  error log của location này chỉ ghi mức `crit` vì dòng lỗi chứa đường dẫn có token.
- Ảnh `cloudflared` được ghim phiên bản (`CLOUDFLARED_TAG`), Dependabot đề xuất cập nhật.
- [Chưa xác minh] Chưa chạy thật trên VM: chờ anh có tên miền + tài khoản Cloudflare (EVE-071).
