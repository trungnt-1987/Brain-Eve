# ADR 0002: CI bảo mật khi repo còn private

- Trạng thái: Chấp nhận (18/11/2026)
- Căn cứ: G6 (bật đủ 4 lớp CI bảo mật), ISO 27001 A.8.8, A.8.25, A.8.28, A.8.29

## Bối cảnh

Kế hoạch dự kiến dùng CodeQL và GitHub secret scanning. Với repo **private** trên tài khoản cá
nhân, hai tính năng này cần GitHub Advanced Security (trả phí) [Nhận định, theo chính sách
GitHub đến 2026; cần kiểm tra lại khi bật]. Kết quả SARIF cũng không tải lên được tab Security.

## Quyết định

| Lớp | Khi private (bây giờ) | Khi public |
|---|---|---|
| Phân tích mã tĩnh (SAST) | bandit + semgrep (bộ luật `p/python`, `p/owasp-top-ten`), lỗi làm hỏng CI | Thêm CodeQL |
| Lộ bí mật | gitleaks quét toàn bộ lịch sử ở mỗi PR và push | Thêm GitHub secret scanning + push protection |
| Lỗ hổng phụ thuộc | Dependabot (pip, github-actions; npm khi có `web/package.json`) + `pip-audit` | Giữ nguyên |
| Giấy phép phụ thuộc | `pip-licenses` chặn GPL/AGPL/LGPL/SSPL/PolyForm-NC | Giữ nguyên |
| Chất lượng, test | ruff, mypy strict, pytest coverage >= 70% | Giữ nguyên |

Mọi job chạy với `permissions: contents: read`. Action bên ngoài hiện ghim theo tag phiên bản;
Dependabot cập nhật [Khuyến nghị: ghim theo SHA commit khi repo public].

## Hệ quả

- Không tốn phí; kết quả xem trong log job thay vì tab Security.
- Khi chuyển public, mở PR thêm `codeql.yml` và bật secret scanning trong Settings.
