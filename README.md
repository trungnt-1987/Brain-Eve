# Eve One

Eve One là trợ lý AI tự host kiêm "bộ não thứ hai" (Second Brain): chat với Claude và các
mô hình khác, gọi công cụ qua MCP Hub có phân quyền, lưu kiến thức thành ghi chú Markdown
tương thích Obsidian, nhắc việc, và nhận lệnh qua Telegram, Zalo, Messenger.

*Eve is a self-hosted AI assistant and second brain. Project documents are in Vietnamese;
code, comments and commit messages are in English.*

> Trạng thái: **v0.0.0 bản ứng viên** (mốc M8: kiểm thử tổng, chờ chủ dự án duyệt phát hành).
> Dùng thử được trên máy chủ riêng; xem [giới hạn đã biết](docs/release/v0.0.0.md#4-giới-hạn-đã-biết).

## Cấu trúc repo

| Thư mục | Nội dung |
|---|---|
| `server/` | Máy chủ Python 3.12+ (gói `eve`), FastAPI từ M1 |
| `web/` | Giao diện React + Vite + TypeScript (từ M1) |
| `sidecars/zalo-personal/` | Sidecar Node.js cho Zalo cá nhân (M7, mặc định tắt) |
| `third_party/` | Mã bên thứ ba giữ nguyên văn, kèm giấy phép riêng |
| `deploy/` | Docker Compose, systemd, cloudflared, rclone mẫu |
| `docs/` | Đặc tả, ADR, tài liệu ISMS (ISO/IEC 27001) |
| `tests/e2e/` | Kiểm thử đầu-cuối (Playwright) |
| `licenses/`, `THIRD_PARTY_NOTICES.md`, `REUSED-CODE.md` | Giấy phép và sổ mã tái sử dụng |

## Chạy thử phần server (dành cho người phát triển)

```bash
cd server
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
python -m eve --version
```

## Tài liệu

- Thay đổi theo phiên bản: [CHANGELOG.md](CHANGELOG.md); phát hành v0.0.0: [docs/release/v0.0.0.md](docs/release/v0.0.0.md)
- Cài đặt: [docs/deploy/huong-dan-trien-khai.md](docs/deploy/huong-dan-trien-khai.md); vận hành, cập nhật, rollback: [docs/ops/van-hanh.md](docs/ops/van-hanh.md)
- Quy trình đóng góp, nhánh, định nghĩa "xong": [CONTRIBUTING.md](CONTRIBUTING.md)
- Báo cáo lỗ hổng bảo mật: [SECURITY.md](SECURITY.md)
- Quyết định kiến trúc: [docs/adr/](docs/adr/)
- Tài liệu ISMS: [docs/isms/](docs/isms/)
- Đặc tả hành vi: [docs/spec/](docs/spec/)

## Giấy phép

MIT, xem [LICENSE](LICENSE) và [NOTICE](NOTICE) (chủ dự án chốt ngày 20/11/2026, [ADR 0011](docs/adr/0011-giay-phep-mit-va-ten-eve-one.md)). Thành phần harness2 giữ giấy phép Apache-2.0 của Google. Mã và dữ liệu của bên thứ ba giữ giấy phép riêng, liệt kê ở
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Toàn bộ mã nguồn của Eve được viết mới hoàn toàn. Dự án tham khảo (giấy phép MIT, dòng 1 trong
THIRD_PARTY_NOTICES) chỉ được dùng để tìm hiểu hành vi; Eve không sao chép, chuyển thể hay sử
dụng lại mã nguồn, văn bản hay tài nguyên nào của dự án đó ([ADR 0003](docs/adr/0003-viet-moi-thay-vi-chep-ban-mau.md)).
