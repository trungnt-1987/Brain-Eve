# Rà soát bảo mật độc lập M12: Kết nối Claude 2 bước (03/12/2026)

- Phạm vi: D2-17, bước 1 đăng nhập đầy đủ claude.ai cho thẻ Claude Code:
  - `eve.providers.claude_login` (mới): chạy `claude auth login --claudeai`, gõ mã, hỏi
    `claude auth status`, thư mục phiên `data/claude-sessions/<tài khoản>`;
  - `eve.providers.claude_code`: chạy bằng phiên trước, token dự phòng khi Claude từ chối phiên;
  - `eve.providers.service`, `eve.models_api.routes` (`/api/models/{thẻ}/login*`), `routing.Account`;
  - giao diện `ClaudeConnect.tsx`, `ClaudeSignIn.tsx`, `CardPanel.tsx`.
- Căn cứ: ISO/IEC 27001:2022 A.5.17, A.8.5, A.8.12, A.8.24, A.8.28.
- Cách làm: một tác tử riêng, chỉ đọc, so với luồng `claude setup-token` đã rà soát (R95). Kẻ tấn
  công giả định có phiên và CSRF token của chủ, hoặc điều khiển chữ CLI in ra, hoặc gửi yêu cầu
  đua nhau.

## Kết quả

Không có phát hiện mức cao hoặc trung bình. Giữ được: mã tài khoản theo mẫu chặt ở route và ở
thư mục (không thoát khỏi `claude-sessions`); lệnh cố định, không qua shell; môi trường chỉ PATH,
ngôn ngữ, múi giờ, proxy, CA cùng `HOME`/`CLAUDE_CONFIG_DIR` của tài khoản (không `EVE_*`, không
khoá); mã chỉ ký tự in được, so mã phiên bằng `compare_digest`; phản hồi, kiểm toán và lời lỗi
không chứa token hay nội dung phiên; chạy tối đa hai lần (phiên rồi token), `tools=[]`,
`setting_sources=[]`; xoá tài khoản thì xoá thư mục; bản sao lưu không chứa thư mục phiên; trang
chỉ mở link claude.ai dạng `oauth/authorize` với `rel="noopener noreferrer"`.

| # | Mức | Phát hiện | Xử lý |
|---|-----|-----------|-------|
| 1 | Thấp | Gửi cùng một mã hai lần có thể làm mất phiên mới khi đổi tài khoản | Đã sửa: mỗi phiên đăng nhập chỉ nhận một mã (`busy`); chuyển thư mục kiểm tra thư mục mới còn đó và trả lại phiên cũ nếu chuyển lỗi |
| 2 | Thấp | Huỷ trong lúc hỏi `claude auth status` vẫn lưu được phiên | Đã sửa: huỷ thắng, thư mục bị xoá, báo `ended` |
| 3 | Thấp | Lệnh `eve` bất kỳ dọn thư mục tạm của phiên đang chạy trong máy chủ | Đã sửa: chỉ dọn mục cũ hơn thời gian tối đa của một phiên đăng nhập |
| 4 | Thấp | Thư mục phiên có thể sót lại (ghi trang lỗi, xoá tài khoản chỉ có token) | Đã sửa: chuyển thư mục sau khi trang đã lưu; xoá tài khoản hay ngắt thẻ luôn xoá thư mục cùng mã |
| 5 | Thông tin | Email từ CLI có thể chứa ký tự điều khiển | Đã sửa: chỉ nhận email dạng ASCII thường |
| 6 | Thông tin | Lượt chạy bằng phiên giữ trạng thái Claude Code (cả bản ghi hội thoại) trong thư mục phiên | Chấp nhận: thư mục 700, không sao lưu, xoá cùng tài khoản; ghi trong R96 |
| 7 | Thông tin | SDK chuyển toàn bộ biến môi trường máy chủ cho Claude Code | Không đổi so với trước; máy chủ Eve không đặt `ANTHROPIC_*` |

Rủi ro: R96 (mới). Chủ chấp nhận phiên claude.ai không được Eve mã hoá (thẻ quyết định 03/12).
