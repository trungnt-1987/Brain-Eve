# ADR 0005: Vault git và sao lưu bằng tệp lưu trữ + rclone crypt

- Trạng thái: Đề xuất (M4, 2026-11-18)
- Liên quan: EVE-031..036, BRN-01..06, R07, R10, R23, R24, R25

## Bối cảnh

Second Brain cần mở được bằng Obsidian, mọi ghi tự động phải rollback được (BRN-02), và dữ liệu
phải có bản ngoài site mã hoá (A.8.13, A.5.23). Luồng M2 làm chat song song, dùng migration Alembic.

## Quyết định

| Chủ đề | Chọn | Phương án khác | Vì sao |
|---|---|---|---|
| Lưu ghi chú | Thư mục Markdown + git CLI (`subprocess`, không shell, tắt hook) | Lưu trong CSDL; thư viện dulwich | Tương thích Obsidian; git CLI ổn định, ai cũng biết dùng để sửa tay |
| Ghi đồng thời | Khoá trong tiến trình + `base_hash` (SHA-256) khi sửa | Khoá tệp | Phát hiện được sửa từ Obsidian, trả 409 |
| Tìm kiếm | Quét trong bộ nhớ, bỏ dấu tiếng Việt | Bảng FTS5 | Vault cá nhân nhỏ; không cần migration, không đụng M2. Chuyển FTS5 khi > 5.000 ghi chú |
| Chọn skill (BRN-06) | Từ khoá: `triggers` + `description` | Nhúng (embedding) | Không phụ thuộc engine; giao diện `BrainContext.sections()` giữ nguyên khi đổi sang nhúng |
| Định dạng sao lưu | `tar.gz` + `manifest.json` (SHA-256) | Synology Hyper Backup kéo về | Kiểm tra toàn vẹn độc lập với NAS; khôi phục được không cần DSM |
| Ra ngoài site | rclone, **chỉ remote crypt**, `cryptcheck` sau khi chép | Hyper Backup lên C2/GDrive | Một công cụ cho Synology SFTP, GDrive, OneDrive, Dropbox; mã hoá trước khi rời máy |
| Bí mật sao lưu | `rclone.conf` ở `keys/` cạnh `master.key`, không vào bản sao lưu | Kho Fernet | rclone cần tự ghi lại token OAuth khi làm mới |
| Lập lịch | systemd timer trên host | Job trong Eve | M3 (việc nền) chưa có; chuyển sang job + Inbox ở M3 |

## Hệ quả

- Image server cài thêm `git` và `rclone` (gói Debian).
- Không có migration mới ở M4.
- Khôi phục thật là thao tác tay có tài liệu (đổi thư mục), lệnh `restore` chỉ giải nén vào thư
  mục trống để tránh ghi đè nhầm.
