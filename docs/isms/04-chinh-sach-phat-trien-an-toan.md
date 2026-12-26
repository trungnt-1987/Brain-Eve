# 04. Chính sách phát triển an toàn

| Thuộc tính | Giá trị |
|---|---|
| Phiên bản | 0.1 (bản nháp, chờ duyệt) |
| Áp dụng cho | Mọi mã, cấu hình, tài liệu trong repo Eve One |
| Kiểm soát | ISO/IEC 27001:2022 A.8.25 – A.8.32, A.5.32 |

## 1. Vòng đời (A.8.25)

Mỗi thay đổi đi qua: đầu việc trên bảng tiến độ → nhánh `eve-feat-*` hoặc `eve-fix-*` → PR vào
`eve-dev` → CI xanh → chủ dự án duyệt → merge. Phát hành qua `eve-release-*`, tag `eve-v*`.

## 2. Yêu cầu bảo mật (A.8.26)

- Mỗi đầu việc ghi kiểm soát ISO liên quan; PR mô tả tác động bảo mật.
- Mặc định an toàn: quyền tool mặc định của kênh nhắn tin là `readonly` (trò chuyện web của chủ mặc định `full` từ v0.1.13, chủ quyết định 16/12/2026, xem R180); kênh nhắn tin chỉ nhận lệnh từ chủ; tính năng
  rủi ro (Zalo cá nhân) mặc định tắt.

## 3. Kiến trúc an toàn (A.8.27)

Theo [ADR 0001](../adr/0001-modular-monolith-va-cau-truc-repo.md). Mọi đầu vào từ ngoài (HTTP,
WebSocket, webhook, kết quả tool, tệp vault) coi là không tin cậy và được kiểm tra tại ranh giới.

## 4. Lập trình an toàn (A.8.28)

| Quy tắc | Cách kiểm |
|---|---|
| Không viết bí mật vào mã, log, thông báo lỗi | gitleaks, review |
| Truy vấn CSDL qua ORM / tham số hoá, không ghép chuỗi SQL | semgrep, bandit |
| Không `eval`/`exec`, `pickle` với dữ liệu ngoài; `subprocess` không dùng `shell=True` | bandit, ruff `S` |
| Gọi HTTP ra ngoài có timeout, chặn địa chỉ nội bộ khi URL do người dùng/AI cung cấp (SSRF) | review, test |
| Mật khẩu băm argon2; bí mật mã hoá Fernet; TLS cho mọi kết nối ra internet | review, test |
| Kiểu tĩnh đầy đủ | mypy strict |
| Phụ thuộc mới phải có giấy phép cho phép thương mại và được ghi lý do trong PR | pip-licenses, review |

## 5. Kiểm thử (A.8.29)

- Test tự động bắt buộc trước merge; coverage lõi >= 70% (tăng dần).
- Tính năng bảo mật (đăng nhập, TOTP, CSRF, quyền tool, chữ ký webhook) phải có test trường hợp xấu.
- Trước phát hành: kiểm thử E2E, kiểm thử theo OWASP ASVS mức 1 (EVE-054, EVE-055).

## 6. Phát triển thuê ngoài / dùng AI (A.8.30)

Mã do Claude viết được xử lý như mã thuê ngoài: luôn qua PR, CI và chủ dự án duyệt. Claude không
được giữ bí mật thật, không push thẳng vào `eve`/`eve-dev`, không tự merge.

## 7. Tách môi trường (A.8.31)

| Môi trường | Nơi | Dữ liệu |
|---|---|---|
| Dev | Máy phát triển, CI | Dữ liệu giả, không bí mật thật |
| Test | VM Ubuntu 26.04.1 | Bí mật thử nghiệm, tài khoản phụ |
| Prod (sau này) | Máy chủ riêng | Dữ liệu thật |

## 8. Quản lý thay đổi (A.8.32)

Mọi thay đổi qua PR; rollback bằng revert PR, quay về tag/image trước, Alembic downgrade + bản sao lưu.

## 9. Sở hữu trí tuệ (A.5.32)

Theo [CONTRIBUTING.md](../../CONTRIBUTING.md) mục 5, [ADR 0003](../adr/0003-viet-moi-thay-vi-chep-ban-mau.md)
và [REUSED-CODE.md](../../REUSED-CODE.md).

## 10. Xử lý khi lộ bí mật

1. Thu hồi/xoay vòng khoá ngay tại nhà cung cấp (không chờ xoá khỏi git).
2. Xoá khỏi mã, ghi sự việc vào nhật ký sự cố (`docs/isms/`, tạo khi có sự cố đầu tiên).
3. Xem xét viết lại lịch sử git nếu repo đã public, sau khi chủ dự án đồng ý.
