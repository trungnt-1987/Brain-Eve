# ADR 0001: Modular monolith và cấu trúc monorepo

- Trạng thái: Chấp nhận (18/11/2026)
- Căn cứ: quyết định B1–B7 của chủ dự án trong kế hoạch dự án v1.0

## Bối cảnh

Bản mẫu tham chiếu dồn phần lớn logic vào một tệp máy chủ khoảng 35 nghìn dòng, khó kiểm thử
và khó rà soát bảo mật. Eve phục vụ một người dùng ở v0.x nhưng phải sẵn đường lên doanh nghiệp nhỏ.

## Quyết định

1. Một tiến trình Python (FastAPI) chia module theo miền, mỗi module là một gói con của `eve`:
   `core`, `auth`, `security`, `engines`, `mcp`, `plugins`, `brain`, `learning`, `jobs`, `channels`.
2. Module chỉ gọi nhau qua giao diện công khai trong `__init__.py` của module đó; không import
   chéo vào phần nội bộ. Kiểm tra bằng review ở M0, thêm công cụ kiểm tra import ở M1 [Khuyến nghị].
3. Một repo chứa tất cả: `server/`, `web/`, `sidecars/`, `third_party/`, `deploy/`, `docs/`.
4. Test đơn vị đặt cạnh mã (`server/tests`, test web trong `web/`); `tests/e2e/` cho kiểm thử
   đầu-cuối. Đây là điều chỉnh nhỏ so với bảng 5.2 của kế hoạch (vốn gom mọi test vào `tests/`),
   vì công cụ Python và JS chạy dễ hơn khi test nằm trong dự án của chúng.
5. Sidecar Node.js (Zalo cá nhân) là tiến trình riêng, nói chuyện với Eve qua MCP stdio.

## Hệ quả

- Triển khai đơn giản (một container server + một container web tĩnh), phù hợp Docker Compose.
- Ranh giới module rõ giúp tách thành dịch vụ riêng sau này nếu cần.
- Cần kỷ luật import; vi phạm sẽ bị chặn ở review.
