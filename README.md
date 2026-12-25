# Eve

Eve (Eve Brain) là trợ lý AI tự host kiêm "bộ não thứ hai" (Second Brain): chat với Claude, ChatGPT
và các Models khác, gọi công cụ qua MCP Hub có phân quyền, lưu kiến thức thành ghi chú Markdown
tương thích Obsidian, nhắc việc, và nhận lệnh qua Telegram, Zalo, Messenger.

*Eve is a self-hosted AI assistant and second brain. Project documents are in Vietnamese;
code, comments and commit messages are in English.*

> [!WARNING]
> **Đang thử nghiệm.** Eve đang ở giai đoạn thử nghiệm (v0.x): giao diện, dữ liệu và cách cài còn
> thay đổi. **Chưa dùng cho dữ liệu quan trọng**; tự sao lưu dữ liệu của mình. Phần mềm cung cấp
> "nguyên trạng", không bảo hành (giấy phép MIT).
>
> *Testing phase: not for important data yet. Provided as is, without warranty.*

## Cài đặt

### Windows 10 và 11

Windows 10 bản 22H2 hoặc Windows 11, 64 bit, ít nhất 8 GB RAM. Tải `EveBrain-Setup-Web.exe` (tệp nhỏ, tự
tải phần còn lại) hoặc `EveBrain-Setup.exe` (đủ mọi thứ) ở trang
[Releases](https://github.com/trungnt-1987/Brain-Eve/releases/latest) rồi mở. Eve chạy như một phần mềm có
cửa sổ riêng, không cần Docker. Chi tiết: [docs/deploy/cai-dat-windows.md](docs/deploy/cai-dat-windows.md).

### Máy chủ hoặc máy Ubuntu

Máy Ubuntu 24.04 hoặc 26.04 (amd64/arm64), ít nhất 2 GB RAM và 10 GB đĩa trống, có `sudo`. Cấu hình
khuyến nghị: 2 CPU, 4 GB RAM, 40 GB đĩa trống.

```bash
curl -fsSLO https://raw.githubusercontent.com/trungnt-1987/Brain-Eve/eve/deploy/eve-cai-dat.sh
sudo bash eve-cai-dat.sh
```

Lệnh trên luôn lấy bộ cài của bản phát hành mới nhất. Bộ cài tự cài các gói còn thiếu, kiểm chữ ký bản
phát hành bằng khoá có sẵn trong bộ cài, chạy Eve và hỏi tài khoản chủ. Bản mới về sau: vào
**Cài đặt > Cập nhật** trong Eve và bấm **Cập nhật ngay**; trình cập nhật tự cập nhật chính nó. Dấu vân
tay khoá ký bản phát hành: `SHA256:2TeGoxCUc/TDbjhe2X28+6yBW/FeHVHs6C87bvzbX+U`. Chi tiết:
[docs/deploy/cai-dat-mot-lenh.md](docs/deploy/cai-dat-mot-lenh.md).

## Ký mã (Code signing policy)

Bản Windows chưa được ký mã. Ai duyệt, ký những tệp nào và tạo ra sao:
[docs/CODE_SIGNING_POLICY.md](docs/CODE_SIGNING_POLICY.md).

## Báo lỗi

- Lỗi và góp ý: mở **Issues** của kho theo mẫu báo lỗi. Không dán mật khẩu, khoá API, mã thiết lập
  hay dữ liệu riêng tư vào Issue.
- Lỗ hổng bảo mật: **không** mở Issue công khai; báo kín theo [SECURITY.md](SECURITY.md).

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
