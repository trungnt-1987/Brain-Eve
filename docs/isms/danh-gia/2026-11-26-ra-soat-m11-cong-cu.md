# Rà soát bảo mật độc lập M11: màn hình Công cụ (26/11/2026)

- Phạm vi: EVE-103 trên nhánh `claude/project-thread-rey8bk`, so với `eve-dev` tại `9a277b4`:
  `eve.mcp.routes` (`patch_tool`, `enable_plugin`, `confirm_with_totp`), `eve.auth.service`
  (`TotpRequiredError`), giao diện `web/src/features/tools/`, `web/src/components/TotpPrompt.tsx`,
  `web/src/features/mcp/ServersPanel.tsx` (tách từ bảng Công cụ cũ), menu và trang Trò chuyện.
- Căn cứ: ISO/IEC 27001:2022 A.5.15 (kiểm soát truy cập), A.8.2 (quyền truy cập đặc quyền),
  A.8.5 (xác thực an toàn), A.8.19 (cài đặt phần mềm), A.8.26, A.8.28, A.8.29.
- Cách làm: một tác tử riêng, chỉ đọc, rà theo các đường tấn công: vượt TOTP (đổi hai bước, đặt
  lại về mức mặc định full, bật một công cụ full đang tắt), lệch tên giữa `catalog()` và
  `configure()`, thứ tự kiểm tra và ghi, đường ghi khác vào `ToolSetting`/plugin, phát lại mã,
  khoá tài khoản, CSRF, XSS, các route giao diện mới.

## Kết quả

Không có phát hiện mức cao hoặc trung bình (ngưỡng tin cậy 8/10).

| Mã | Nhận xét (không chặn) | Xử lý |
|---|---|---|
| F1 | Khi bộ cung cấp công cụ lỗi lúc kiểm tra nhưng chạy được lúc ghi, `patch_tool` có thể bỏ qua kiểm tra TOTP | Đã sửa: không thấy công cụ thì trả 404, không ghi (fail closed) |
| F2 | Máy chủ MCP ngoài mặc định `full` và bật ngay khi thêm, không cần TOTP | Đưa vào EVE-104 (câu C3 vòng 6: thêm/sửa stdio và đặt mặc định full cần TOTP) |
| F3 | Thiết lập công cụ lưu theo tên; công cụ khác nguồn trùng tên sẽ thừa hưởng mức full đã duyệt | Đưa vào EVE-104: kiểm tra trùng tên khi đăng ký công cụ MCP/plugin |
| F4 | Plugin được duyệt theo SHA-256 lúc bấm bật; ai sửa được thư mục plugins trong khoảnh khắc đó thì mã mới được duyệt | Rủi ro có sẵn, cần quyền ghi máy chủ; giữ nguyên |
| F5 | Chỉ mức full cần TOTP; nâng readonly lên safe không cần | Đúng quyết định của chủ sở hữu (B2) |

## Kiểm thử

- `pytest`: 831 đạt, độ phủ 93%; thêm `tests/test_tools_totp.py` (7 ca: thiếu mã, sai mã, phát
  lại, hạ quyền không cần mã, đặt lại về mặc định full, bật công cụ full, thiếu mã không tính
  vào khoá tài khoản, plugin cần xác nhận và mã).
- `vitest`: 75 đạt (thêm `ToolsPage.test.tsx`); Playwright E2E: 20/20.
- `ruff`, `mypy`, `eslint`, `tsc`: sạch.
