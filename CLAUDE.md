# CLAUDE.md

Hướng dẫn cho Claude Code khi làm việc trên repo Brain-Eve.

## Đặt tên phiên (Claude Code cloud)

Khi bắt đầu một phiên mới trên repo này, Claude tự đổi tiêu đề phiên theo mẫu `Update v0.1.N`:

1. Gọi `list_sessions` (với `mine: true`) để tìm phiên có tiêu đề `Update v0.1.X` với X lớn nhất.
2. Đặt N = X + 1.
3. Đổi tên phiên hiện tại bằng `set_session_title`, rồi báo cho người dùng tên mới.

Bỏ qua bước này nếu phiên đã có tiêu đề dạng `Update v0.1.N` hoặc nếu người dùng đặt tên khác.
