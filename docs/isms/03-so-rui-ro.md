# 03. Sổ rủi ro và kế hoạch xử lý rủi ro

Thang điểm: Khả năng (K) và Tác động (T) từ 1 đến 5; Mức = K × T.
Ngưỡng chấp nhận [Khuyến nghị]: Mức <= 6 chấp nhận được; 8–12 phải có biện pháp; >= 15 phải xử
lý trước khi phát hành. Lựa chọn xử lý: Giảm thiểu / Tránh / Chuyển giao / Chấp nhận.

| Mã | Rủi ro | Tài sản | K | T | Mức | Xử lý | Biện pháp | Kiểm soát | Đầu việc | Còn lại (K×T) |
|---|---|---|---|---|---|---|---|---|---|---|
| R01 | Phạm vi v0.0.0 lớn, kéo dài | TS01 | 4 | 3 | 12 | Giảm thiểu | 9 mốc, tag alpha mỗi mốc, ưu tiên mức Cao | 5.8 | Mọi mốc | 3×3=9 |
| R02 | Tài khoản Zalo cá nhân bị khoá (zca-js không chính thức) | TS07 | 3 | 4 | 12 | Giảm thiểu | [Đã xác nhận N5] Mặc định tắt, cần 2 cờ ENABLED + ACCEPT_RISK; chỉ tài khoản phụ; chỉ đọc tin chữ 1:1; chỉ trả lời người đã nhắn trong 24 giờ; tối thiểu 3 giây/tin, tối đa 60 tin/giờ; cảnh báo khi bật; sidecar tách container | 5.31 | EVE-051 | 2×3=6 |
| R03 | Lẫn mã bản mẫu không ghi nguồn | TS01, TS14 | 2 | 4 | 8 | Giảm thiểu | ADR 0003 viết mới; REUSED-CODE; mục kiểm tra trong mẫu PR | 5.32 | EVE-005, EVE-057 | 1×4=4 |
| R04 | Không tuân thủ Apache-2.0 của harness2 | TS14 | 2 | 4 | 8 | Giảm thiểu | Vendor nguyên văn; giữ LICENSE; ghi NOTICES | 5.32 | EVE-041 | 1×4=4 |
| R05 | Lộ khoá API, token kênh, cookie Zalo | TS05–TS08 | 2 | 5 | 10 | Giảm thiểu | Fernet; khoá chủ tách riêng; gitleaks trong CI; không log bí mật | 8.24, 8.12 | EVE-009, EVE-013 | 1×5=5 |
| R06 | AI thực hiện thao tác phá huỷ | TS03, TS04 | 3 | 4 | 12 | Giảm thiểu | Quyền mặc định safe; thao tác full phải xác nhận; audit log | 8.2, 8.18 | EVE-025 | 2×3=6 |
| R07 | Tự học ghi sai ký ức / cải tiến làm hỏng hành vi | TS04 | 3 | 3 | 9 | Giảm thiểu | Vault git để rollback; sandbox + chủ dự án duyệt | 8.32 | EVE-042, EVE-044 | 2×2=4 |
| R08 | Meta App review / xác thực Zalo OA chậm | - | 4 | 2 | 8 | Chấp nhận + giảm thiểu | Nộp sớm; làm Telegram, Zalo Bot trước | - | EVE-066, EVE-067 | 3×2=6 |
| R09 | VM không có GPU, Ollama chậm | TS11 | 4 | 2 | 8 | Giảm thiểu | Ollama trên host có GPU; model 3–4B nếu chỉ CPU | - | EVE-064 | 2×2=4 |
| R10 | Mất dữ liệu vault/CSDL | TS03, TS04 | 2 | 5 | 10 | Giảm thiểu | Synology hằng ngày, rclone crypt hằng tuần, kiểm tra khôi phục hằng tháng | 8.13 | EVE-034–036 | 1×5=5 |
| R11 | Phụ thuộc có lỗ hổng | TS01 | 3 | 3 | 9 | Giảm thiểu | Dependabot, pip-audit, bandit, semgrep (CodeQL khi public) | 8.8 | EVE-009 | 2×3=6 |
| R12 | Webhook bị giả mạo | TS03 | 2 | 4 | 8 | Giảm thiểu | Kiểm chữ ký từng nền tảng; chỉ nhận lệnh từ chủ; Cloudflare Tunnel | 8.20, 8.22 | EVE-040, EVE-046 | 1×4=4 |
| R13 | Vi phạm điều khoản khi dùng thuê bao Claude cho khách | TS05 | 2 | 4 | 8 | Tránh | Mỗi người dùng/khách dùng tài khoản hoặc khoá riêng | 5.31 | EVE-063 | 1×4=4 |
| R14 | Nhánh chính bị push thẳng, bỏ qua CI/review | TS01 | 3 | 3 | 9 | Giảm thiểu | Bảo vệ nhánh `eve`, `eve-dev`: bắt buộc PR, CI xanh, review | 8.32, 8.4 | EVE-061 | 1×3=3 |
| R15 | Lộ đường dẫn máy, thông tin nội bộ khi repo chuyển public | TS01, TS02 | 3 | 3 | 9 | Giảm thiểu | Rà soát trước khi public; gitleaks; không commit CLAUDE.md chưa làm sạch | 5.12, 8.12 | Câu N4 | 1×3=3 |
| R16 | Action GitHub bên thứ ba bị chiếm quyền (chuỗi cung ứng CI) | TS01 | 2 | 4 | 8 | Giảm thiểu | `permissions: contents: read`; Dependabot cho actions; ghim SHA khi public | 8.30, 5.21 | EVE-009 | 1×4=4 |
| R17 | Mất khoá chủ Fernet: không giải mã được mọi bí mật | TS08 | 2 | 4 | 8 | Giảm thiểu | Khoá ở thư mục riêng; hướng dẫn sao lưu ngoại tuyến; khởi động báo lỗi rõ khi thiếu khoá | 8.24, 8.13 | EVE-013 | 1×4=4 |
| R18 | Chiếm tài khoản qua dò mật khẩu | TS09, TS15 | 3 | 5 | 15 | Giảm thiểu | Argon2id; TOTP bắt buộc, chống dùng lại mã; khoá tăng dần; giới hạn tần suất; cùng một thông báo lỗi | 8.5 | EVE-012, EVE-014 | 1×5=5 |
| R19 | Trang độc hại trong LAN gọi API qua CSRF hoặc DNS rebinding | TS03, TS15 | 2 | 4 | 8 | Giảm thiểu | Danh sách Host/Origin; CSRF token theo phiên; SameSite=Strict; header bảo mật | 8.26, 8.28 | EVE-014 | 1×4=4 |
| R20 | Lộ nội dung trò chuyện qua log hoặc nhà cung cấp AI | TS05, TS06 | 3 | 4 | 12 | Giảm thiểu | Không ghi nội dung chat vào log; Ollama offline cho dữ liệu nhạy cảm; khoá API trong kho Fernet, không trả qua API | 5.34, 8.11, 8.15 | EVE-017..EVE-023 | 2×4=8 |
| R21 | Model gọi công cụ nguy hiểm (prompt injection qua nội dung) | TS05 | 3 | 5 | 15 | Giảm thiểu | MCP Hub kiểm quyền trong mã; mặc định `safe` không đưa công cụ `full`; `full` chờ chủ xác nhận từng lần; nội dung web đánh dấu không tin cậy; Claude Code tắt công cụ có sẵn | 8.2, 8.26 | EVE-018, EVE-025..030 | 1×5=5 |
| R60 | SSRF: công cụ web bị lừa gọi dịch vụ nội bộ, metadata đám mây, router | TS11 | 3 | 4 | 12 | Giảm thiểu | Chỉ địa chỉ công cộng; kết nối tới IP đã kiểm (chống DNS rebinding); kiểm lại mỗi chuyển hướng; giới hạn cổng; bỏ proxy môi trường | 8.20, 8.23 | EVE-029 | 1×4=4 |
| R61 | Công cụ đọc tệp bí mật (`.env`, khoá, `master.key`, `eve.db`) rồi đưa cho nhà cung cấp AI | TS05, TS06, TS08 | 3 | 5 | 15 | Giảm thiểu | Secret guard kiểm mọi tham số dạng đường dẫn trước và sau symlink; chặn thư mục dữ liệu/khoá; che khoá riêng và token trong kết quả | 8.3, 8.12 | EVE-030 | 1×5=5 |
| R62 | Plugin độc hại hoặc lỗi làm sập hoặc chiếm máy chủ | TS11, TS31 | 2 | 5 | 10 | Giảm thiểu | Plugin mới tắt; cảnh báo chạy mã; duyệt theo SHA-256, đổi mã tự ngừng; tiến trình riêng, môi trường tối thiểu, giới hạn RAM/CPU/thời gian; không kho tải từ mạng | 8.19, 8.7 | EVE-027 | 2×4=8 |
| R63 | Máy chủ MCP ngoài khai báo sai mức quyền hoặc trả nội dung độc | TS30, TS32 | 3 | 4 | 12 | Giảm thiểu | Mặc định `full` (luôn hỏi); chỉ tin khai báo khi chủ bật; kết quả bị che bí mật, thu gọn; audit mọi lần gọi | 5.19, 5.21, 8.2 | EVE-026 | 2×3=6 |
| R64 | Lộ token OAuth hoặc header/biến môi trường của máy chủ MCP | TS30 | 2 | 4 | 8 | Giảm thiểu | Cấu hình và token mã hoá Fernet; API chỉ trả tên khoá; `state` OAuth ngẫu nhiên dùng một lần, hết hạn 10 phút; stderr máy chủ stdio vào tệp riêng mode 600 | 8.24, 5.17 | EVE-026 | 1×4=4 |
| R65 | Chủ bấm cho phép theo thói quen (mệt mỏi xác nhận) | TS11, TS32 | 3 | 3 | 9 | Giảm thiểu | Hộp hỏi hiện công cụ, nguồn, tham số; cho phép theo thời gian chỉ 1 công cụ, 1 cuộc trò chuyện, tối đa 15 phút; chế độ mặc định `safe` | 8.2 | EVE-025 | 2×3=6 |
| R22 | Ollama không có xác thực bị truy cập từ mạng khác | TS05, TS15 | 2 | 3 | 6 | Giảm thiểu | Chỉ nghe IP LAN; firewall chỉ cho IP của Eve; URL chỉ đặt từ biến môi trường | 8.20, 8.22 | EVE-021 | 1×3=3 |
| R30 | Webhook giả mạo hoặc gửi lại để chèn dữ liệu | TS20, TS21 | 3 | 4 | 12 | Giảm thiểu | HMAC-SHA256 mỗi webhook một khoá; lệch giờ tối đa 5 phút; mỗi chữ ký dùng một lần; cùng lỗi 401; 64 KB, 60 lần/phút; audit | 8.20, 8.24 | EVE-040 | 1×4=4 |
| R31 | Nội dung từ webhook chứa lệnh nhắm vào AI (prompt injection) | TS21 | 3 | 4 | 12 | Giảm thiểu | Lưu với cờ `untrusted`, giao diện cảnh báo; không tự đưa cho engine; prompt định kỳ không có công cụ | 8.26 | EVE-037, EVE-039 | 1×4=4 |
| R32 | SSRF qua địa chỉ đăng ký thông báo đẩy giả | TS15, TS22 | 2 | 4 | 8 | Giảm thiểu | Chỉ HTTPS, không cổng/user; danh sách máy chủ đẩy cho phép; không theo chuyển hướng | 8.20, 8.23 | EVE-039 | 1×4=4 |
| R33 | Lộ nội dung riêng trên màn hình khoá qua thông báo | TS21 | 3 | 3 | 9 | Giảm thiểu | Mặc định chỉ tiêu đề (`EVE_PUSH_SHOW_BODY=false`); mã hoá đầu cuối RFC 8291 | 5.34, 8.24 | EVE-039 | 2×2=4 |
| R34 | Job lặp gọi engine trả phí quá nhiều | TS05 | 2 | 3 | 6 | Giảm thiểu | Lặp tối thiểu 5 phút; tối đa 200 job; giới hạn token mỗi lần; tạm dừng/xoá trên web | 5.23 | EVE-037 | 1×3=3 |
| R40 | Lộ nội dung vault từ tệp sao lưu tại chỗ hoặc trên đám mây | TS04, TS10 | 2 | 4 | 8 | Giảm thiểu | Tệp 600, thư mục 700; chỉ đẩy qua remote crypt; khoá chủ và rclone.conf không vào bản sao lưu | 8.13, 8.24, 5.23 | EVE-034, EVE-035 | 1×4=4 |
| R41 | Mất mật khẩu rclone crypt: bản ngoài site không đọc được | TS17, TS10 | 2 | 4 | 8 | Giảm thiểu | Lưu mật khẩu trong trình quản lý mật khẩu; kiểm tra khôi phục hằng tháng | 8.13 | EVE-035, EVE-036 | 1×4=4 |
| R42 | Tệp trong vault chạy mã qua git hook hoặc symlink thoát vault | TS04 | 2 | 4 | 8 | Giảm thiểu | Tắt hook (`core.hooksPath=/dev/null`); từ chối symlink, tệp ẩn, `..`; giải nén lọc `data` | 8.28 | EVE-031 | 1×4=4 |
| R70 | Người lạ nhắn bot và điều khiển Eve | TS03, TS06 | 3 | 4 | 12 | Giảm thiểu | Chỉ trả lời tài khoản đã ghép; mã ghép 8 ký tự, 10 phút, 5 lần thử, lưu hash; người lạ không được trả lời | 5.15, 8.5 | EVE-046 | 1×4=4 |
| R71 | Lộ token bot qua log, lỗi hoặc URL | TS06 | 2 | 5 | 10 | Giảm thiểu | Token trong kho Fernet; lỗi HTTP không chứa URL; logger httpx ở WARNING; Messenger dùng header; nginx tắt access log của `/webhooks/ch/` | 8.12, 8.24 | EVE-046..050 | 1×5=5 |
| R72 | Tài khoản chat của chủ bị chiếm, kẻ gian dùng Eve qua kênh | TS03, TS05 | 2 | 4 | 8 | Giảm thiểu | Công cụ kênh tối đa `safe` (mặc định `readonly`); giới hạn 20 tin/phút; `eve channel unpair` gỡ ngay | 5.15, 8.2 | EVE-046 | 2×2=4 |
| R73 | Prompt injection qua nội dung chuyển tiếp vào kênh | TS03, TS04 | 3 | 3 | 9 | Giảm thiểu | Không có công cụ ghi/xoá trên kênh mặc định; mọi lần gọi công cụ vào audit | 8.28 | EVE-046 | 2×2=4 |
| R74 | Phát lại hoặc gửi lại webhook gây trả lời trùng | TS03 | 3 | 2 | 6 | Giảm thiểu | Nhớ mã tin 24 giờ; Zalo OA kiểm thời gian ký 10 phút | 8.20 | EVE-046, EVE-049 | 1×2=2 |
| R75 | Token tunnel Cloudflare bị lộ, kẻ gian dựng tunnel giả | TS13, TS50 | 2 | 4 | 8 | Giảm thiểu | Tệp `cloudflared.env` chmod 600, ngoài git; xoay token trong Zero Trust khi nghi lộ; Access bảo vệ giao diện web | 8.24, 5.23 | EVE-052 | 1×4=4 |
| R76 | Lộ bí mật dùng chung Eve ⇄ sidecar Zalo, kẻ gian giả sự kiện hoặc gửi tin qua sidecar | TS07, TS51 | 2 | 4 | 8 | Giảm thiểu | Bí mật ≥ 32 ký tự trong kho Fernet và tệp env chmod 600; sidecar chỉ ở mạng Docker nội bộ, không publish port; ký HMAC 2 chiều, cửa sổ 5 phút, chống phát lại; sidecar chỉ gửi tới người đã nhắn trong 24 giờ | 8.20, 8.24 | EVE-051 | 1×4=4 |
