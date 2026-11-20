# Biên bản kiểm thử bảo mật trên VM Ubuntu (EVE-062), 19/11/2026

- Mục đích: chạy lại kiểm thử tấn công thủ công của rà soát M1
  ([2026-11-19-ra-soat-m1.md](2026-11-19-ra-soat-m1.md), mục 2) trên VM thật có Docker, và kiểm
  chứng lại các bản sửa F1–F7 trong môi trường triển khai.
- Căn cứ: ISO/IEC 27001:2022 A.8.29 (kiểm thử bảo mật), A.8.31 (tách môi trường Test).
- Người thực hiện: chủ dự án (thao tác trên VM và trình duyệt), Claude (thiết kế phép thử, phân
  tích kết quả, sửa F14).
- Kết luận: **Đạt.** 1 phát hiện mới (F14, mức Thấp) đã sửa và kiểm chứng lại trên VM.

## 1. Môi trường

| Hạng mục | Giá trị |
|---|---|
| Máy ảo | VMware Workstation, mạng NAT (VMnet8), hostname `brain-eve` |
| Hệ điều hành | Ubuntu 26.04 (`resolute`) |
| Mạng | `ens33` IP tĩnh `192.168.116.15/24`, gateway và DNS `192.168.116.2` (Netplan, có bản sao lưu và đã thử rollback về DHCP) |
| Docker | Engine 29.10.0 (repo chính thức `download.docker.com`), Compose v5.8.0 |
| Mã nguồn | `eve-dev`, clone qua deploy key SSH **chỉ đọc**. Kiểm thử ở `42c0925`; sau khi sửa F14 là `80ef2c0` |
| Cấu hình | `EVE_ENV=test`, `EVE_WEB_BIND=192.168.116.15`, `EVE_COOKIE_SECURE=false` (HTTP trong LAN) |
| Máy kiểm thử | Tấn công: chính VM (`curl`, IP `192.168.116.15`). Người dùng hợp lệ: trình duyệt trên Windows (`192.168.116.1`) |

## 2. Kiểm thử tấn công (mục 2 của rà soát M1)

| Phép thử | Cách làm | Kết quả |
|---|---|---|
| Host lạ | `evil.example`, `localhost@evil.com`, `127.0.0.1.nip.io`, `IP:8080.evil.com` | 400. Riêng `IP:8080.evil.com` lần đầu trả 200 (**F14**); sau khi sửa trả 400 |
| Origin lạ | `http://evil.example`, `null`, thiếu Origin, `http://localhost:5173.evil.com`, `http://IP:8080.evil.com` | 403 cả 5 (đối chứng Origin đúng: 422) |
| CORS | `OPTIONS` và `GET /api/auth/session` với Origin lạ | Không có header `Access-Control-Allow-*` |
| Giả mạo `X-Real-IP` | Đăng nhập sai với `X-Real-IP: 6.6.6.6`, `X-Forwarded-For: 6.6.6.6` | 401; log ghi `client_ip: 192.168.116.15` |
| Cookie phiên | DevTools → Application → Cookies | `eve_session`: HttpOnly ✓, SameSite=Strict, Path=/. Secure trống, đúng thiết kế khi chạy HTTP |
| Đăng nhập, tải lại, đăng xuất | Trình duyệt trên Windows | Đạt cả 3. Kênh chat WebSocket "Đã kết nối" |

## 3. Kiểm chứng bản sửa

| Mã | Phép thử trên VM | Kết quả |
|---|---|---|
| F1 | 8 request đăng nhập song song, cùng mật khẩu và cùng mã TOTP | 1 × 200, 7 × 401. **Đạt** |
| F2 | Không đo được trên VM: lần đăng nhập đúng đã đặt lại bộ đếm (`failed_logins = 0`) | Có test tự động trong pytest. Chưa kiểm trên VM |
| F3 | VM gửi 18 lần sai cho `trung` | 401 × 4 → 403 (IP bị khoá ở lần sai thứ 5) → 429 (giới hạn tần suất). Windows vẫn đăng nhập được; `locked_until = None`. **Đạt** |
| F4 | `eve keys rotate` khi `eve-server` đang chạy | `rotated: 2 keys -> 1, re-encrypted 0 secrets, 1 TOTP`; server không khởi động lại; đăng nhập ngay được. **Đạt** |
| F5 | `stat` thư mục và tệp | `volumes/*` 700, `eve.db` 600, `master.key` 600, chủ sở hữu UID 10001; `.env` 600. **Đạt** |
| F7 | `docker compose ps` | `eve-web` chỉ mở `192.168.116.15:8080`; `eve-server` không mở cổng ra host. **Đạt** |

## 4. Phát hiện

| Mã | Mức | Phát hiện | Xử lý |
|---|---|---|---|
| F14 | Thấp | `host_without_port()` bỏ phần sau dấu `:` mà không kiểm tra đó có phải số, nên `Host: 192.168.116.15:8080.evil.com` qua được danh sách cho phép. Không khai thác được DNS rebinding qua trình duyệt (port trong URL luôn là số). Eve không dùng `Host` để tạo URL | Sửa ở PR #13: port phải gồm 1–5 chữ số ASCII; với IPv6, sau `]` chỉ được có `:port`. Có test hồi quy. Kiểm lại trên VM: 400 |

## 5. Sao lưu và khoá

- Khoá chủ được sao lưu vào trình quản lý mật khẩu ngay sau `eve keys init`, và sao lưu lại sau
  khi xoay khoá (theo `docs/security/khoa-chu-va-sao-luu.md`).
- `volumes/` được sao lưu trước khi xoay khoá: `/root/eve-volumes-before-rotate-2026-11-19-1042.tgz`.

## 6. Việc còn lại

| Việc | Ghi chú |
|---|---|
| ~~Xem lỗi đỏ trong tab Console của trình duyệt~~ | Đóng: DevTools từng báo 1 lỗi trong lúc kiểm thử (khi có lúc `eve-server` khởi động lại và lúc đăng xuất). Ở phiên đăng nhập mới không còn lỗi. Không xác định được nội dung; theo dõi nếu tái hiện khi hệ thống ổn định |
| Chạy `tests/security/eve062-vm-check.sh` sau mỗi lần cập nhật | Kiểm thử hồi quy tự động cho mục 2 và 3 (PR #14). Chỉ dùng `--rotate` khi định xoay khoá |
| Khi bật Cloudflare Tunnel (M7) | nginx phải lấy IP thật từ `CF-Connecting-IP`, nếu không khoá theo IP sẽ khoá mọi người dùng (đã ghi ở rà soát M1) |
| Dọn tệp sao lưu tạm trong `/root` | Xoá `eve-volumes-before-rotate-*.tgz` khi không còn cần. Tệp chứa CSDL và khoá cũ |
