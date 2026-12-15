# Quy trình phát triển Eve One

Áp dụng cho mọi thay đổi trong repo. Căn cứ: chính sách phát triển an toàn
([docs/isms/04-chinh-sach-phat-trien-an-toan.md](docs/isms/04-chinh-sach-phat-trien-an-toan.md)),
ISO/IEC 27001:2022 A.8.25–A.8.32.

## 1. Nhánh

| Nhánh | Mục đích | Ai được push |
|---|---|---|
| `eve` | Nhánh chính, chỉ chứa bản phát hành | Chỉ merge từ `eve-release-*`, chủ dự án duyệt |
| `eve-dev` | Nhánh tích hợp | Chỉ merge qua PR có CI xanh và được duyệt |
| `eve-feat-*` | Tính năng mới | Người phát triển |
| `eve-fix-*` | Sửa lỗi | Người phát triển |
| `eve-release-*` | Chuẩn bị phát hành, gắn tag `eve-v*` | Chủ dự án |

## 2. Commit

- Viết tiếng Anh, dạng mệnh lệnh, dòng đầu không quá 72 ký tự (ví dụ `Add TOTP verification`).
- Dùng email noreply của GitHub.
- Không commit bí mật, tệp `.env`, khoá, CSDL, vault. CI chặn bằng gitleaks.

## 3. Pull request

1. Tạo nhánh từ `eve-dev`, mở PR vào `eve-dev`, điền mẫu PR.
2. CI phải xanh: ruff, mypy, pytest (coverage >= 70%), bandit, semgrep, gitleaks, quét giấy phép.
3. Chủ dự án duyệt rồi merge. Không tự merge PR của chính mình.

## 4. Định nghĩa "xong" một đầu việc

Có test tự động, CI xanh, tài liệu cập nhật, mục ISO liên quan đã xử lý, PR được duyệt.

## 5. Mã của bên thứ ba và mã tái sử dụng

- Mặc định **viết mới**. Không chép mã từ bản mẫu tham chiếu nếu chưa được duyệt.
- Mã chép từ dự án khác phải: (a) có giấy phép cho phép dùng thương mại; (b) giữ nguyên dòng
  copyright và giấy phép ở đầu tệp; (c) ghi một dòng vào [REUSED-CODE.md](REUSED-CODE.md);
  (d) có mục tương ứng trong [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) và văn bản đầy
  đủ trong `licenses/`.
- Mã vendor nguyên văn đặt trong `third_party/<tên>/`, không sửa.
- Khi mã tái sử dụng bị thay thế hoàn toàn: xoá dòng trong REUSED-CODE.md, và nếu không còn
  tệp nào dùng giấy phép đó thì xoá mục trong THIRD_PARTY_NOTICES.md và tệp trong `licenses/`.
- Không dùng mã không có giấy phép hoặc giấy phép cấm thương mại (ví dụ PolyForm Noncommercial).
- Không đưa tên, liên kết, logo của tác giả bản mẫu vào mã hay giao diện; thông tin bản quyền
  của họ chỉ nằm ở `licenses/` và THIRD_PARTY_NOTICES.md khi thật sự dùng mã của họ.

## 6. Giấy phép và header tệp

Eve One dùng giấy phép MIT (chủ dự án chốt lại ngày 20/11/2026, [ADR 0011](docs/adr/0011-giay-phep-mit-va-ten-eve-one.md)). Mỗi tệp mã do Eve One viết mở đầu bằng:

```python
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
```

Với TypeScript/JavaScript dùng `//` thay cho `#`. Test `server/tests/test_license_headers.py`
kiểm tra header của mọi tệp Python trong `server/`. Tệp web, cấu hình, script, CSS cũng cần header (test `server/tests/test_license_headers_repo.py`); chạy `bash scripts/kiem-tra-header.sh` (vài giây, không cần Python hay Node) trước khi đẩy, hoặc bật móc tự động một lần: `git config core.hooksPath .githooks`. Tệp chép từ dự án khác dùng header ở
[REUSED-CODE.md](REUSED-CODE.md), tệp vendor trong `third_party/` giữ nguyên.

Đóng góp gửi vào repo được cấp phép theo MIT, cùng giấy phép với dự án.

## 7. Rollback

Revert PR. Với triển khai: quay về image/tag trước. Với CSDL: Alembic downgrade và bản sao lưu.
