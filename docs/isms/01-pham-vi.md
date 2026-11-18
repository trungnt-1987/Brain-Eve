# 01. Phạm vi ISMS

| Thuộc tính | Giá trị |
|---|---|
| Phiên bản | 0.1 (bản nháp, chờ duyệt) |
| Ngày | 18/11/2026 |
| Chủ sở hữu | Ngô Thành Trung (chủ dự án) |

## 1. Trong phạm vi

1. **Phát triển phần mềm Brain Eve**: mã nguồn, tài liệu, quy trình nhánh/PR/CI trên GitHub.
2. **Môi trường thử nghiệm**: VM Ubuntu 26.04.1 LTS trên VMware Workstation (máy của chủ dự án).
3. **Dữ liệu Eve xử lý khi chạy**: lịch sử chat, vault Second Brain, khoá API, token kênh nhắn tin,
   thông tin đăng nhập Zalo cá nhân, bản sao lưu.
4. **Dịch vụ bên ngoài Eve phụ thuộc**: GitHub, Anthropic (Claude), nhà cung cấp AI khác,
   Telegram, Zalo, Meta, Cloudflare, Synology, Google Drive/OneDrive/Dropbox.

## 2. Ngoài phạm vi

- Hạ tầng mạng văn phòng (FortiGate, MikroTik...) ngoài các luật firewall phục vụ Eve.
- Hệ thống của khách hàng trong tương lai (sẽ xác định khi lên v0.3 nhiều người dùng).
- Bảo mật nội bộ của các nhà cung cấp bên ngoài (chỉ đánh giá theo A.5.19–A.5.23).

## 3. Bên liên quan và yêu cầu

| Bên | Yêu cầu chính |
|---|---|
| Chủ dự án (người dùng duy nhất v0.x) | Dữ liệu cá nhân và khoá không bị lộ; khôi phục được khi hỏng |
| Tác giả mã bên thứ ba | Tuân thủ giấy phép MIT/Apache-2.0 (A.5.32) |
| Nhà cung cấp nền tảng (Anthropic, Zalo, Meta, Telegram) | Tuân thủ điều khoản dịch vụ (A.5.31) |
| Người dùng tương lai (doanh nghiệp nhỏ) | Có bằng chứng phát triển an toàn khi Eve thương mại hoá |

## 4. Ranh giới và giao diện

Eve nhận kết nối từ trình duyệt (LAN hoặc qua Cloudflare Tunnel) và webhook kênh nhắn tin qua
Cloudflare Tunnel; không mở port trên firewall. Eve gọi ra API AI, API kênh, đích sao lưu.

## 5. Vai trò

| Vai trò | Người | Trách nhiệm |
|---|---|---|
| Chủ dự án, chủ rủi ro | Anh Trung | Duyệt phạm vi, rủi ro, PR; quản lý bí mật thật |
| Người phát triển | Claude | Viết mã, test, tài liệu; không giữ bí mật thật |
