# Đưa webhook kênh nhắn tin ra internet

| Thuộc tính | Giá trị |
|---|---|
| Đầu việc | EVE-007, kiểm soát ISO 27001 A.8.20, A.8.21, A.8.22 |
| Phiên bản | 1.0, ngày 19/11/2026 |
| Nguồn | Đọc mã bản tham chiếu 0.593.0 (commit `fe6c74c5`), kế hoạch dự án v1.1, câu N8, N9 |
| Liên quan | Đặc tả hành vi CHN-01 đến CHN-07; rủi ro R05, R12 trong `docs/isms/03-so-rui-ro.md` |

## 1. Kênh nào cần URL công khai

| Kênh | Cách nhận tin | Cần webhook vào? | Kiểm tra nguồn |
|---|---|---|---|
| Telegram Bot | Long-polling `getUpdates`, Eve chủ động gọi ra | Không | Lọc theo ID người gửi (CHN-01) |
| Zalo Bot | Long-polling, Eve chủ động gọi ra | Không | Lọc theo ID người gửi |
| Zalo cá nhân | Sidecar nội bộ (CHN-03, CHN-04) | Không | Token nội bộ giữa sidecar và Eve |
| Messenger (Meta) | Webhook HTTPS | Có | `X-Hub-Signature-256` = HMAC-SHA256(App Secret, body) |
| Zalo OA | Webhook HTTPS | Có | `X-ZEvent-Signature`; xác minh tên miền bằng tệp `zalo_verifier<mã>.html` |

**Kết luận:** ở v0.0.0 (theo N8, Messenger và Zalo OA chạy giả lập), Eve **không cần mở gì ra internet**.
Telegram và Zalo Bot chạy được ngay sau NAT của VM.

## 2. Bản tham chiếu làm thế nào

Bản tham chiếu có ba cách:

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
| WHK-01 | Dùng **named Cloudflare Tunnel** chạy bằng image `cloudflare/cloudflared` ghim theo digest trong `deploy/docker-compose.yml` (profile `tunnel`, mặc định tắt) | L (sau N9) | Không mở port firewall; image ghim digest thay cho tải binary lúc chạy |
| WHK-02 | Token tunnel đặt bằng `eve secret set tunnel.token`, nạp vào container qua biến môi trường lúc khởi động; không ghi vào repo, `.env` hay log | L | Bí mật nằm trong kho mã hoá (SEC-03) |
| WHK-03 | Ingress của tunnel **chỉ** chuyển `/webhooks/messenger` và `/webhooks/zalo-oa` (cùng tệp xác minh Zalo) tới Eve; mọi đường dẫn khác trả 404 ở Cloudflare | L | Giảm bề mặt tấn công; giao diện quản trị không lộ ra internet |
| WHK-04 | Giao diện quản trị từ xa (nếu cần) đi qua Cloudflare Access hoặc VPN/Tailscale, không qua đường webhook | L | Tách kênh quản trị và kênh dữ liệu |
| WHK-05 | Endpoint webhook kiểm chữ ký trước khi đọc nội dung, so sánh hằng thời gian, giới hạn kích thước body và tần suất; sai chữ ký trả 401 và ghi audit | P (giả lập ở v0.0.0) | CHN-07; chống giả mạo và DoS đơn giản |
| WHK-06 | Không dùng quick tunnel ở môi trường prod | P | Địa chỉ ngẫu nhiên, không quản lý được |

## 4. Việc của chủ dự án (khi bật kênh thật)

| Mã | Việc | Phụ thuộc |
|---|---|---|
| EVE-071 | Tài khoản Cloudflare và tên miền; tạo named tunnel, lấy token | N9 |
| EVE-066 | Zalo OA: khai URL webhook, đặt tệp xác minh tên miền | EVE-071 |
| EVE-067 | Meta App: khai URL webhook và verify token | EVE-071 |

Rollback: tắt profile `tunnel` (`docker compose --profile tunnel down`) và xoá route ở Cloudflare; Eve vẫn chạy bình thường trong LAN.
