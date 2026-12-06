# Sổ đăng ký mã tái sử dụng (REUSED-CODE)

Kiểm soát ISO/IEC 27001:2022 A.5.32 (quyền sở hữu trí tuệ). Mỗi tệp trong Eve có chứa mã
**chép hoặc chuyển thể** từ dự án khác phải có đúng một dòng ở bảng 1. Mã vendor nguyên văn
trong `third_party/` ghi ở bảng 2. Quy tắc chi tiết: [CONTRIBUTING.md](CONTRIBUTING.md) mục 5.

## Quy tắc ghi chú ở đầu tệp chép

```python
# SPDX-License-Identifier: MIT
# Portions copyright (c) <năm> <chủ sở hữu gốc>. See licenses/<tệp giấy phép>.
# Adapted from <dự án gốc> <phiên bản/commit>, <đường dẫn gốc>. Modified for Eve One.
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
| `server/eve/skills/system/security-audit/` | Kỹ năng security-audit của Cloudflare, Inc. (github.com/cloudflare/security-audit-skill), bản đi kèm mã nguồn mẫu 0.692.0 `.claude/skills/security-audit/` (mẫu chỉ đổi gạch dài thành gạch ngắn) | MIT (`LICENSE.txt` cạnh kỹ năng, `licenses/cloudflare-security-audit-skill-MIT.txt`) | 20/21 tệp nguyên văn; `SKILL.md` giữ nguyên thân, thêm phần đầu của Eve (front matter, "Khi nào dùng", "Chạy trong Eve"). v0.0.3 Đợt 2 PR 2F, 06/12/2026, quyết định G3 của chủ dự án. THIRD_PARTY_NOTICES mục 6 |

## 3. Ứng viên đã xét (câu N11, đã đóng)

Kết luận: **không chép module nào**. Eve v0.0.0 viết mới hoàn toàn; bản mẫu tham chiếu chỉ dùng
để đọc hành vi (chủ dự án chốt N11 ngày 18/11/2026 và D1 ngày 20/11/2026). Mọi ý định chép mã
về sau phải được chủ dự án duyệt trước và ghi vào bảng 1.

| Module gốc | Đích | Kết quả |
|---|---|---|
| `server/totp.py` | `server/eve/auth/totp.py` | Viết mới bằng `pyotp` (chuẩn RFC 6238, không cần chép) |
| `server/web_security.py` | `server/eve/security/web.py` | Viết mới theo OWASP, chỉ tham khảo hành vi |
| `server/cron_util.py` | `server/eve/jobs/cron_util.py` | Viết mới, dùng APScheduler `CronTrigger` |
| `server/secret_guard.py` | `server/eve/security/secret_guard.py` | Cân nhắc chép danh sách mẫu tệp bí mật nếu đủ lớn |
