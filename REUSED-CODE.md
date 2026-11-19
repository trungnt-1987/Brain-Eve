# Sổ đăng ký mã tái sử dụng (REUSED-CODE)

Kiểm soát ISO/IEC 27001:2022 A.5.32 (quyền sở hữu trí tuệ). Mỗi tệp trong Eve có chứa mã
**chép hoặc chuyển thể** từ dự án khác phải có đúng một dòng ở bảng 1. Mã vendor nguyên văn
trong `third_party/` ghi ở bảng 2. Quy tắc chi tiết: [CONTRIBUTING.md](CONTRIBUTING.md) mục 5.

## Quy tắc ghi chú ở đầu tệp chép

```python
# SPDX-License-Identifier: MIT
# Portions copyright (c) <năm> <chủ sở hữu gốc>. See licenses/<tệp giấy phép>.
# Adapted from <dự án gốc> <phiên bản/commit>, <đường dẫn gốc>. Modified for Brain Eve.
```

Tệp do Eve viết mới hoàn toàn không cần ghi chú này.

## 1. Mã chép hoặc chuyển thể

| # | Tệp trong Eve | Nguồn (dự án, commit, đường dẫn) | Giấy phép | Mức độ | Ngày | PR |
|---|---|---|---|---|---|---|
| - | *(chưa có)* | | | | | |

Mức độ: `verbatim` (nguyên văn), `adapted` (sửa đổi), `inspired` (chỉ tham khảo hành vi, không cần ghi).

## 2. Mã vendor nguyên văn

| Thư mục | Nguồn | Giấy phép | Trạng thái |
|---|---|---|---|
| `third_party/harness2/` | harness2 (Google LLC), github.com/google-research/harness2 commit `1cfe254e8d25b15f37048c3730134686abe60335` | Apache-2.0 | Đã vendor nguyên văn 19/11/2026 (EVE-041, PR #7); danh sách tệp và SHA-256 trong `third_party/harness2/EVE-VENDOR.md` |

## 3. Ứng viên chờ duyệt (câu N11)

Các module nhỏ của bản mẫu tham chiếu có thể chép kèm ghi chú MIT. **Mặc định Eve viết mới;**
chỉ chép khi chủ dự án duyệt từng dòng. Danh sách sẽ chốt sau khi đọc mã bản 0.593.0.

| Module gốc | Đích dự kiến | Đề xuất hiện tại |
|---|---|---|
| `server/totp.py` | `server/eve/auth/totp.py` | Viết mới bằng `pyotp` (chuẩn RFC 6238, không cần chép) |
| `server/web_security.py` | `server/eve/security/web.py` | Viết mới theo OWASP, chỉ tham khảo hành vi |
| `server/cron_util.py` | `server/eve/jobs/cron_util.py` | Viết mới, dùng APScheduler `CronTrigger` |
| `server/secret_guard.py` | `server/eve/security/secret_guard.py` | Cân nhắc chép danh sách mẫu tệp bí mật nếu đủ lớn |
