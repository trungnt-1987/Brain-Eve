# 02. Sổ tài sản thông tin

Phân loại (A.5.12): **Mật** (lộ gây hại lớn), **Nội bộ** (chỉ chủ dự án), **Công khai**.

| Mã | Tài sản | Loại | Vị trí | Chủ sở hữu | Phân loại | Bảo vệ chính | Kiểm soát |
|---|---|---|---|---|---|---|---|
| TS01 | Mã nguồn Eve | Phần mềm | GitHub `Brain-Eve` (công khai từ khi chủ dự án bấm Public, ADR 0017), máy dev | Chủ dự án | Công khai | Ruleset `eve`/`eve-dev`, PR, CI, quét bí mật, CodeQL | 8.4, 8.32 |
| TS02 | Tài liệu dự án (kế hoạch, ISMS, đặc tả) | Thông tin | `docs/`, thư mục `02-docs` | Chủ dự án | Nội bộ | Git, sao lưu | 5.37 |
| TS03 | Lịch sử chat (SQLite) | Dữ liệu | Máy chủ Eve (VM) | Chủ dự án | Mật | Quyền tệp, sao lưu mã hoá | 8.10, 8.13 |
| TS04 | Vault Second Brain (Markdown, git) | Dữ liệu | Máy chủ Eve | Chủ dự án | Mật | Git để rollback, sao lưu mã hoá | 8.13 |
| TS05 | Khoá API AI (Anthropic, OpenAI...) và phiên Claude Code | Bí mật | Kho bí mật Fernet của Eve | Chủ dự án | Mật | Mã hoá, không log | 8.24, 8.12 |
| TS06 | Token kênh (Telegram, Zalo Bot/OA, Meta) | Bí mật | Kho bí mật Fernet | Chủ dự án | Mật | Mã hoá, xoay vòng khi lộ | 8.24 |
| TS07 | Đăng nhập Zalo cá nhân (cookie, imei, user agent) | Bí mật | Tệp `credentials.enc` trong volume `zalo-personal` (AES-256-GCM, khoá dẫn xuất HKDF từ bí mật sidecar) | Chủ dự án | Mật | Mã hoá; chmod 600; xoá khi đăng xuất; dùng tài khoản phụ | 8.24 |
| TS08 | Khoá chủ Fernet | Bí mật | Tệp `keys/master.key` (quyền 600), tách khỏi `data/` | Chủ dự án | Mật | Sao lưu riêng, ngoại tuyến; xoay khoá bằng `eve keys rotate` | 8.24 |
| TS09 | Mật khẩu đăng nhập + bí mật TOTP | Bí mật | CSDL (băm argon2 / mã hoá) | Chủ dự án | Mật | Băm, khoá tài khoản | 8.5 |
| TS10 | Bản sao lưu | Dữ liệu | Synology, đám mây (rclone crypt) | Chủ dự án | Mật | Mã hoá trước khi đẩy | 8.13, 5.23 |
| TS11 | VM thử nghiệm Ubuntu 26.04.1 | Hạ tầng | VMware Workstation, `E:\Setup\vm-Eve` | Chủ dự án | Nội bộ | Cập nhật, firewall | 8.31 |
| TS12 | Tài khoản GitHub | Dịch vụ | github.com | Chủ dự án | Mật | 2FA, quyền tối thiểu cho app | 8.5, 5.18 |
| TS13 | Tài khoản Cloudflare + tên miền | Dịch vụ | Cloudflare | Chủ dự án | Mật | 2FA, token phạm vi hẹp | 5.23 |
| TS15 | Phiên đăng nhập (cookie, CSRF token) | Bí mật | Trình duyệt; CSDL chỉ lưu SHA-256 của cookie | Chủ dự án | Mật | HttpOnly, SameSite=Strict, hết hạn 60 phút rảnh / 12 giờ | 8.5 |
| TS16 | Nhật ký kiểm toán (audit log) | Dữ liệu | Bảng `audit_events` + log JSON | Chủ dự án | Nội bộ | Đã che bí mật trước khi ghi; sao lưu cùng CSDL | 8.15 |
| TS17 | Cấu hình rclone (`keys/rclone.conf`: token OAuth, mật khẩu crypt) | Bí mật | Thư mục `keys/` (quyền 600), không vào bản sao lưu | Chủ dự án | Mật | Mật khẩu crypt lưu trong trình quản lý mật khẩu; scope `drive.file` | 8.24, 5.23 |
| TS30 | Cấu hình máy chủ MCP ngoài và token OAuth | Bí mật | Bảng `mcp_servers` (mã hoá), kho bí mật `mcp.<id>.*` | Chủ dự án | Mật | Fernet; API không trả giá trị; audit khi thêm/sửa/xoá | 8.24 |
| TS31 | Plugin (mã Python do chủ cài) và trạng thái duyệt | Phần mềm | `<data>/plugins/`, bảng `plugin_states` | Chủ dự án | Nội bộ | Mặc định tắt; duyệt theo SHA-256; chạy tiến trình riêng | 8.19 |
| TS32 | Kết quả công cụ lưu tạm | Dữ liệu | Bảng `tool_results` | Chủ dự án | Mật | Mã hoá Fernet; xoá sau 24 giờ; chỉ đọc trong cùng cuộc trò chuyện | 8.10, 8.24 |
| TS14 | Mã bên thứ ba (harness2, mã MIT chép) | Phần mềm | `third_party/`, tệp ghi trong REUSED-CODE | Tác giả gốc | Theo giấy phép | Sổ REUSED-CODE, NOTICES | 5.32 |
| TS40 | Evidence store, lượt chạy và thông số tự học | Dữ liệu | Bảng `learning_evidence`, `learning_runs`, `learned_memories`, `learning_settings` (tạm dừng và 3 thông số của từng Bộ não, M9 PR8b) | Chủ dự án | Nội bộ | Chỉ id, đường dẫn, con số; giữ 365 ngày; sao lưu cùng CSDL; đổi thông số ghi kiểm toán `learning.settings` | 8.10, 8.11 |
| TS41 | Đề xuất cải tiến và báo cáo sandbox | Dữ liệu | Bảng `improvement_proposals` | Chủ dự án | Nội bộ | Từ chối bí mật khi tạo; chỉ chủ duyệt; audit log | 8.32 |
| TS20 | Khoá HMAC webhook, khoá riêng VAPID | Bí mật | Kho bí mật Fernet (`webhook.<id>.hmac`, `push.vapid.private_key`) | Chủ dự án | Mật | Mã hoá bằng khoá chủ; khoá webhook chỉ hiện một lần; đổi khoá trên web | 8.24 |
| TS21 | Hộp thư, nhắc hẹn, thẻ Kanban | Dữ liệu | Bảng `inbox_items`, `scheduled_jobs`, `kanban_cards` | Chủ dự án | Nội bộ | Chỉ chủ đăng nhập xem; sao lưu cùng CSDL; mục ngoài gắn `untrusted`; tin đã đọc tự xoá sau 90 ngày, đã lưu trữ sau 30 ngày (chủ đổi được trong Cài đặt > Thông báo, tin chưa đọc không tự xoá kể cả khi lưu trữ; mỗi lần xoá ghi kiểm toán `inbox.prune`) | 5.12, 8.10, 8.13 |
| TS22 | Đăng ký thông báo đẩy của trình duyệt | Dữ liệu | Bảng `push_subscriptions` | Chủ dự án | Nội bộ | Danh sách máy chủ đẩy cho phép; tự xoá khi hết hạn (404/410) hoặc lỗi 5 lần | 8.20 |
| TS50 | Token Cloudflare Tunnel | Bí mật | `deploy/cloudflared.env` trên máy chủ | Chủ dự án | Mật | chmod 600, ngoài git, xoay khi lộ | 8.24 |
| TS51 | Liên kết tài khoản chủ trên kênh (mã người dùng nền tảng) | Dữ liệu | Bảng `channel_states` | Chủ dự án | Nội bộ | Chỉ đổi khi chủ đã đăng nhập; ghi audit | 5.15 |
| TS52 | Trình cập nhật trên máy chủ | Phần mềm | `deploy/updater/eve_updater.py` (bản chạy: `/usr/local/lib/eve-updater/eve_updater.py`, chủ root), unit `eve-updater-check.*` (tài khoản sở hữu `/opt/brain-eve`) và `eve-updater-apply.*` (root) trên máy chủ Eve | Chủ dự án | Nội bộ | Chỉ thư viện chuẩn, `python3 -I`; bản chạy nằm ngoài kho mã; unit hạn chế quyền (`ProtectSystem=strict`, `NoNewPrivileges`, bước kiểm tra không capability, bước cập nhật chỉ capability cần thiết); git luôn chạy bằng tài khoản sở hữu kho; không token riêng; không có `docker.sock` trong Eve | 8.2, 8.19 |
| TS53 | Tệp trạng thái cập nhật và thư mục yêu cầu | Dữ liệu | `deploy/volumes/updater/state/{status,apply}.json`, `deploy/volumes/updater/requests/` | Chủ dự án | Nội bộ | `status.json`, `apply.json` (644) chỉ trình cập nhật ghi, Eve gắn chỉ đọc, không có đường dẫn hay đầu ra lệnh; `requests` (2770, nhóm 10001) chỉ nhận yêu cầu kiểm tra, cập nhật, quay lại; mỗi bên kiểm tra chặt tệp của bên kia (ADR 0013) | 8.9, 8.32 |
| TS54 | Khoá ký tag phát hành (khoá bí mật SSH) | Bí mật | Máy của chủ dự án (`%USERPROFILE%\.ssh\eve_release_signing`), bản sao lưu ngoại tuyến | Chủ dự án | Mật | Khoá riêng cho việc ký, passphrase, không lên máy chủ hay GitHub; lộ thì gỡ khỏi `allowed_signers` (`docs/ops/ky-tag-phat-hanh.md`) | 5.17, 8.24 |
| TS55 | Danh sách khoá được ký bản phát hành | Cấu hình | `/etc/eve-updater/allowed_signers` trên máy chủ | Chủ dự án | Nội bộ | Chủ root, `644`, thư mục `755` của root; quyền rộng hơn thì trình cập nhật từ chối (`signers_unsafe`) | 8.9, 8.24 |
| TS56 | Bản sao lưu trước cập nhật và lịch sử cập nhật của root | Dữ liệu | `/var/backups/eve-updater/<id>/` (dữ liệu, khoá), `/var/lib/eve-updater/` (lịch sử, dấu lần chạy) | Chủ dự án | Mật | Chủ root, thư mục `700`, tệp `600`; giữ 3 bản sao lưu và bản nút quay lại cần; lịch sử 200 mục | 8.13, 8.15 |
| TS57 | Token đọc số liệu lượt tải (`EVE_TRAFFIC_TOKEN`) và tệp số liệu | Bí mật, dữ liệu | Secret của kho trên GitHub; nhánh `thong-ke` (`thong-ke/luot-tai.csv`) | Chủ dự án | Mật (token), Công khai (số liệu tổng) | Token fine-grained chỉ kho này, chỉ Administration: Read, hết hạn 1 năm; chỉ workflow `thong-ke.yml` dùng; tệp chỉ có số tổng theo ngày, không có danh tính người tải | 5.17, 8.5 |
| TS58 | Tệp đính kèm trong chat (bản gốc và chữ đã đọc) | Dữ liệu | Thư mục `staging/` trong dữ liệu của Bộ não (`<id>/file.*`, `text.txt`, `meta.json`) | Chủ dự án | Mật | Thư mục `700`; tự xoá sau 3 ngày; chỉ PDF, Word, Excel, TXT, MD, CSV; đọc trong tiến trình con giới hạn; "Lưu vào Nguồn" chép chữ vào `sources/` của vault (một commit, hoàn tác được) | 8.10, 8.12 |
| TS59 | Kỹ năng của Bộ não và kỹ năng hệ thống | Dữ liệu, phần mềm | `skills/<slug>/SKILL.md` trong vault (kèm tệp tham khảo `.md`); kỹ năng hệ thống đi kèm mã Eve (chỉ đọc); `skills-state.json` (lượt dùng, tắt kỹ năng hệ thống) | Chủ dự án | Nội bộ | Mỗi thay đổi một commit, hoàn tác được; nhập chỉ nhận `.md` sau khi xem trước; kỹ năng hệ thống không sửa được, chỉ tắt hoặc sao chép | 8.25, 8.28 |
| TS60 | Cộng sự: trợ lý, quy trình, bài học, lịch sử chạy | Dữ liệu | `agents/<mã>.md`, `workflows/<mã>.md` trong vault; `memory/agents/<mã>/MEMORY.md` (luật chủ dặn) và `runs/` (nhật ký chạy, không vào git); bảng `agent_lessons`, `agent_lesson_events`, `workflow_runs`, `persona_state` trong CSDL của Bộ não | Chủ dự án | Nội bộ | Mỗi thay đổi ghi chú một commit, hoàn tác được; bài học thu hồi giữ lịch sử (bảng sự kiện); gói chia sẻ chỉ nhận `.md`, giới hạn dung lượng, không ghi đè thứ đã có | 8.10, 8.28 |

Cập nhật sổ này khi thêm loại dữ liệu, bí mật hoặc dịch vụ mới (mục kiểm tra trong mẫu PR).
