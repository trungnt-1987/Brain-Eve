# Đưa webhook kênh nhắn tin ra internet

| Thuộc tính | Giá trị |
|---|---|
| Đầu việc | EVE-007, kiểm soát ISO 27001 A.8.20, A.8.21, A.8.22 |
| Phiên bản | 1.1, ngày 19/11/2026 (khớp với ADR 0009 của M7) |
| Nguồn | Đọc mã bản tham chiếu 0.593.0 (commit `fe6c74c5`), kế hoạch dự án v1.1, câu N8, N9 |
| Liên quan | Đặc tả hành vi CHN-01 đến CHN-07; ADR 0007 (webhook việc nền), ADR 0009 (kênh nhắn tin và Cloudflare Tunnel); rủi ro R05, R12, R70–R76 |

## 1. Kênh nào cần URL công khai

| Kênh | Bản tham chiếu nhận tin bằng | Eve nhận tin bằng (ADR 0009) | Bằng chứng của nền tảng |
|---|---|---|---|
| Telegram Bot | Long-polling `getUpdates` | Webhook `/webhooks/ch/telegram/<mã>` | `X-Telegram-Bot-Api-Secret-Token` |
| Zalo Bot | Long-polling | Webhook `/webhooks/ch/zalo_bot/<mã>` | `X-Bot-Api-Secret-Token` |
| Zalo OA | Webhook | Webhook `/webhooks/ch/zalo_oa/<mã>` | `X-ZEvent-Signature`; tệp xác minh tên miền `zalo_verifier<mã>.html` |
| Messenger (Meta) | Webhook | Webhook `/webhooks/ch/messenger/<mã>` (GET để xác minh, POST để nhận tin) | `X-Hub-Signature-256` = HMAC-SHA256(App Secret, body) |
| Zalo cá nhân | Không có | Sidecar nội bộ gọi `/webhooks/ch/zalo_personal/<mã>`, ký HMAC hai chiều | Chỉ trong mạng Docker, không cần ra internet |
| Webhook việc nền (M5) | Không có | `/webhooks/in/<id>`, ký HMAC | Chỉ cần ra internet nếu nguồn gửi nằm ngoài LAN |

**Kết luận:**

- Eve chọn webhook cho mọi kênh để có một đường xử lý chung, kiểm chữ ký thống nhất và không phải giữ kết nối polling.
- Vì vậy, **khi bật bất kỳ kênh thật nào** (kể cả Telegram), Eve cần địa chỉ công khai qua Cloudflare Tunnel (EVE-071).
- Ở v0.0.0, Zalo OA và Messenger chỉ chạy giả lập (N8). Telegram và Zalo Bot chạy thật khi anh có token (EVE-068, EVE-069) và tunnel.
- Nhận định: nếu cần chạy Telegram trong LAN mà chưa có tunnel, có thể thêm chế độ long-polling sau v0.0.0. Hiện chưa làm.

## 2. Bản tham chiếu làm thế nào

Bản tham chiếu có bốn cách:

| Cách | Mô tả | Nhận xét cho Eve |
|---|---|---|
| Quick tunnel | Chạy `cloudflared tunnel --url`, nhận địa chỉ ngẫu nhiên `*.trycloudflare.com`, không cần tài khoản | Địa chỉ đổi mỗi lần chạy, phải khai lại với Meta/Zalo; không có SLA. Chỉ dùng để thử |
| Named tunnel (token) | Tunnel có tên trên tài khoản Cloudflare; token lưu mã hoá, truyền cho cloudflared qua biến môi trường `TUNNEL_TOKEN` | Phù hợp nhất; khớp CHN-05 |
| Tailscale serve | Chỉ máy trong tailnet truy cập được | Không nhận được webhook của Meta/Zalo; chỉ hợp để chủ truy cập từ xa |
| Caddy + TLS theo yêu cầu | VPS mở cổng 80/443, Caddy xin chứng chỉ cho tên miền được endpoint kiểm tra cho phép | Phải mở firewall; không hợp với VM sau NAT |

Biện pháp bảo vệ trong bản tham chiếu: tunnel chỉ chạy khi đã đặt mật khẩu quản trị và bắt đăng nhập.

Điểm yếu thấy được (Eve không lặp lại):

1. Tải `cloudflared` từ release "latest" trên GitHub lúc chạy; không thấy kiểm tra checksum hay chữ ký.
2. Tunnel đưa **toàn bộ** giao diện web ra internet, không chỉ các đường dẫn webhook.

## 3. Lựa chọn của Eve

| Mã | Yêu cầu | Mức | Vì sao |
|---|---|---|---|
| WHK-01 | Named Cloudflare Tunnel chạy bằng container `cloudflare/cloudflared` (Compose profile `tunnel`, mặc định tắt), ghim phiên bản qua `CLOUDFLARED_TAG`, chạy với `--no-autoupdate` | P khi bật kênh thật | Không mở port vào FortiGate/MikroTik; dùng image chính thức thay vì tải binary lúc chạy |
| WHK-02 | Token tunnel nằm trong `deploy/cloudflared.env` (quyền 600, đã gitignore), không vào repo, image hay log | P | Bí mật không rời máy chủ (SEC-03, R05) |
| WHK-03 | Cloudflare Access bảo vệ toàn bộ tên miền; chỉ tiền tố `/webhooks/` được Bypass để nền tảng gọi vào | P (khuyến nghị mạnh) | Giao diện quản trị không lộ ra internet; webhook vẫn tự xác thực ở Eve |
| WHK-04 | nginx chỉ tin `CF-Connecting-IP` từ mạng Docker cố định của `cloudflared`; tắt access log của `/webhooks/ch/` | P | Không giả mạo IP; mã bí mật trong đường dẫn không vào log (R71) |
| WHK-05 | Mỗi webhook kiểm mã đường dẫn và chữ ký/khoá của nền tảng trước khi đọc nội dung, so sánh hằng thời gian, giới hạn kích thước và tần suất, chống phát lại (nhớ mã tin 24 giờ); sai trả 401 và ghi audit | P | CHN-07; chống giả mạo, dò kênh và DoS đơn giản |
| WHK-06 | Không dùng quick tunnel (`trycloudflare.com`) ở môi trường prod | P | Địa chỉ ngẫu nhiên, không quản lý được |

Hướng dẫn cài đặt chi tiết: `docs/deploy/cloudflare-tunnel.md` (có trong PR #8 của M7).

## 4. Việc của chủ dự án (khi bật kênh thật)

| Mã | Việc | Phụ thuộc |
|---|---|---|
| EVE-071 | Tài khoản Cloudflare và tên miền; tạo named tunnel, lấy token, bật Cloudflare Access | N9 |
| EVE-068, EVE-069 | Tạo Telegram Bot, Zalo Bot; nhập token bằng `eve secret set` | EVE-071 |
| EVE-066 | Zalo OA: khai URL webhook, đặt tệp xác minh tên miền | EVE-071 |
| EVE-067 | Meta App: khai URL webhook và verify token | EVE-071 |

Rollback: `docker compose --profile tunnel down` và xoá route ở Cloudflare; Eve vẫn chạy bình thường trong LAN, các kênh ngừng nhận tin.

## 5. Quyết định của chủ dự án (19/11/2026, sau EVE-062)

| Vấn đề | Quyết định | Ghi chú |
|---|---|---|
| Thời điểm làm tunnel | Làm khi tới mốc M7 (EVE-052), không làm trước | Hiện chưa có tên miền trên Cloudflare (EVE-071 chưa bắt đầu) |
| Cách lấy IP thật (WHK-04) | nginx module `real_ip`: `set_real_ip_from <IP cố định của cloudflared>/32`, `real_ip_header CF-Connecting-IP`, `real_ip_recursive off`. Eve giữ `EVE_TRUSTED_PROXY_HEADER=X-Real-IP` | **Không** đặt `EVE_TRUSTED_PROXY_HEADER=CF-Connecting-IP`: máy trong LAN sẽ gửi được header giả và né khoá theo IP. Kiểm thử: header `CF-Connecting-IP` giả gửi thẳng tới nginx phải bị bỏ qua |
| Truy cập trong LAN khi đã có tunnel | Chỉ qua tunnel: `EVE_WEB_BIND=127.0.0.1` | Giảm bề mặt tấn công trong LAN. Khi cần vào trực tiếp: `ssh -L 8080:127.0.0.1:8080 <VM>` rồi mở `http://localhost:8080`. `EVE_ALLOWED_HOSTS`/`ORIGINS` đổi sang tên miền |
| Cloudflare Access (WHK-03) | Chủ dự án quyết sau | Khuyến nghị giữ nguyên WHK-03 |
