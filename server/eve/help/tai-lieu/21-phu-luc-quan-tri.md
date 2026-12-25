# 21. Phụ lục dành cho người quản trị: .env, cổng, Docker và lệnh eve

Tra cứu nhanh cho người quản trị máy chủ chạy Eve: cấu trúc thư mục, container, cổng, biến môi trường trong tệp .env, lệnh docker compose và lệnh eve. Phiên bản áp dụng: v0.1.33. Từ khoá: .env, biến môi trường, EVE_, docker compose, eve CLI, eve owner, eve keys, eve secret, eve backup, eve channel, volumes, container, cổng 8080, quản trị, phụ lục.

Lưu ý: chỉ hướng dẫn thao tác trên máy chủ cho người có quyền quản trị; hầu hết việc hằng ngày làm trên giao diện web. Bộ cài một lệnh đặt mã ở /opt/brain-eve, thư mục triển khai là /opt/brain-eve/deploy (nếu cài ở thư mục khác thì dùng thư mục đó). Mọi lệnh docker compose chạy trong thư mục deploy.

## Cấu trúc và container

### Eve gồm những container nào và nằm ở đâu?
Từ khoá: container, eve-server, eve-web, eve-sandbox, tunnel, zalo-personal, docker compose ps, kiến trúc, volumes.
Các container: eve-server (ứng dụng chính, không mở cổng ra ngoài), eve-web (nginx, cổng duy nhất của Eve, mặc định 8080), eve-sandbox (hộp cát không mạng chạy mã không tin cậy), tunnel (Truy cập từ xa, nằm chờ khi chưa bật), zalo-personal (kênh Zalo cá nhân, nằm chờ khi chưa bật) và cloudflared tuỳ chọn (cách cũ, profile tunnel). Dữ liệu trong deploy/volumes: data (cơ sở dữ liệu, bộ não), keys (master.key và khoá từng bộ não), backups (bản sao lưu), updater (trạng thái trình cập nhật), work (thư mục làm việc chung cho "Ghim thư mục làm việc"). Container chạy bằng người dùng 10001. Kiểm tra: docker compose ps (eve-server và eve-web phải healthy).

### Cổng và địa chỉ mặc định là gì?
Từ khoá: cổng 8080, EVE_WEB_PORT, EVE_WEB_BIND, 127.0.0.1, 0.0.0.0, bind, mở cổng, health.
Eve chỉ mở một cổng ra ngoài: cổng của eve-web, mặc định 8080 (EVE_WEB_PORT). Địa chỉ lắng nghe do EVE_WEB_BIND quyết định: 127.0.0.1 (chỉ máy này), IP LAN của máy, hoặc 0.0.0.0 (mọi giao diện, Docker bỏ qua UFW nên cần tường lửa mạng). Bộ cài một lệnh hỏi "Mạng LAN" (mặc định, EVE_WEB_BIND=0.0.0.0) hoặc "Chỉ máy này" (127.0.0.1) và ghi vào .env; máy đã có .env thì giữ nguyên. Kiểm tra nhanh: curl -s http://127.0.0.1:<cổng>/api/health trả JSON có trạng thái và version. Từ v0.1.0, Eve luôn đòi đăng nhập (không có chế độ tắt), kể cả khi truy cập bằng địa chỉ không phải localhost và tự suy ra Host/Origin (xem mục dưới).

## Biến môi trường (.env)

### Những biến .env quan trọng nhất là gì?
Từ khoá: biến môi trường, .env, EVE_ENV, EVE_ALLOWED_HOSTS, EVE_ALLOWED_ORIGINS, EVE_COOKIE_SECURE, EVE_TIMEZONE, EVE_PUBLIC_URL, chỉnh cấu hình.
Tệp deploy/.env (không commit, không chia sẻ). Mật khẩu và khoá API không nằm ở đây mà mã hoá trong cơ sở dữ liệu. Biến thường dùng: EVE_ENV (test cho HTTP trong LAN, prod cần HTTPS); EVE_ALLOWED_HOSTS và EVE_ALLOWED_ORIGINS (địa chỉ truy cập được phép; từ v0.1.0 ngoài chế độ prod Eve tự nhận địa chỉ IP, tên một từ, tên .local và Origin trùng Host của yêu cầu, nên thường không cần đặt; tên miền có dấu chấm thì thêm vào đây hoặc dùng Truy cập từ xa; EVE_STRICT_HOSTS=true tắt phần tự nhận); EVE_COOKIE_SECURE (tự theo http/https của trang, đặt thì giá trị đặt thắng); EVE_WEB_BIND, EVE_WEB_PORT; EVE_TIMEZONE (mặc định Asia/Ho_Chi_Minh, ảnh hưởng nhắc hẹn); EVE_PUBLIC_URL (địa chỉ công khai, bỏ trống nếu dùng Truy cập từ xa trên giao diện); EVE_MAX_BRAINS; EVE_SESSION_* (thời gian phiên, khoá, tối đa 5 thiết bị); EVE_LOGIN_MAX_FAILURES, EVE_LOGIN_LOCKOUT_MINUTES (giới hạn đăng nhập sai). Đổi .env xong chạy docker compose up -d để áp dụng.

### Biến nào liên quan Model, công cụ, tìm web và hộp cát?
Từ khoá: EVE_MODELS_DEFAULT, EVE_OLLAMA_BASE_URL, EVE_CHAT_TOOLS_ENABLED, EVE_WEB_SEARCH_PROVIDER, EVE_SANDBOX_MEMORY, EVE_CODEX_POOL_MB, EVE_CODEX_MODE.
EVE_MODELS_DEFAULT (nhà cung cấp mặc định cho cuộc trò chuyện mới), EVE_OLLAMA_BASE_URL và EVE_OLLAMA_MODEL (Ollama), EVE_CHAT_TOOLS_ENABLED (true bật công cụ), EVE_TOOLS_DEFAULT_MODE (full mặc định), EVE_TOOLS_FILE_ROOTS (thư mục Eve được đọc, trống là tắt), EVE_WEB_SEARCH_PROVIDER (duckduckgo mặc định, brave, searxng, none), EVE_CODEX_MODE (off thì thẻ ChatGPT chỉ trả lời chữ), EVE_CODEX_POOL_MB (RAM Codex giữ sẵn), EVE_SANDBOX_MEMORY, EVE_SANDBOX_CPUS, EVE_SANDBOX_DISK, EVE_SANDBOX_SLOTS (hộp cát; mặc định 1g, 512m, 2 việc; khi cài mới trên máy dưới khoảng 5 GB RAM bộ cài đặt sẵn 512m, 256m, 1), EVE_WORK_ROOTS (thư mục cho "Ghim thư mục làm việc" ở menu "+"; mặc định là thư mục chung volumes/work do bộ cài tạo (bản cài máy cá nhân --may-ca-nhan đặt EVE_WORK_PATH về thư mục Eve trong home), rỗng là tắt tính năng), EVE_FILES_MAX_UPLOAD_MB (mặc định 100), EVE_PROJECT_MAX_FILE_MB (mặc định 20), EVE_AUDIT_MAX_UPLOAD_MB (mặc định 95). Máy ít RAM có thể hạ thêm EVE_SANDBOX_MEMORY và EVE_CODEX_POOL_MB (tiến trình Codex giữ sẵn vốn đã tự co theo RAM trống).

### Biến nào liên quan sao lưu, Google, kênh nhắn tin và Zalo?
Từ khoá: EVE_BACKUP_KEEP, EVE_BACKUP_SCHEDULE, EVE_CLOUD_GOOGLE_CLIENT_ID, EVE_CLOUD_GOOGLE_CLIENT_SECRET, EVE_CHANNEL_POLLING, EVE_ZALO_PERSONAL_ENABLED.
Sao lưu: EVE_BACKUP_PATH (nơi chứa bản sao lưu), EVE_BACKUP_KEEP (giữ 10 bản), EVE_BACKUP_SCHEDULE (giờ, ví dụ 02:30), EVE_BACKUP_REMOTE_KEEP_DAYS (90). Google Drive: Client ID và Client secret dán ngay ở màn Sao lưu (chỉ ghi vào, cần mật khẩu hoặc PIN), không cần sửa .env; EVE_CLOUD_GOOGLE_CLIENT_ID và EVE_CLOUD_GOOGLE_CLIENT_SECRET trong .env vẫn chạy và giá trị nhập trên màn Sao lưu được ưu tiên; EVE_CLOUD_MICROSOFT_CLIENT_ID chỉ để thử OneDrive. GitHub: EVE_GITHUB_CLIENT_ID (Client ID công khai của ứng dụng GitHub "Eve Brain" cho nút Đăng nhập GitHub bằng mã, có sẵn trong mã, rỗng thì ẩn nút) và EVE_GITHUB_APP_SLUG (cho liên kết chọn repository). Kênh: EVE_CHANNEL_POLLING (true: Telegram luôn tự hỏi tin mới, Zalo Bot tự hỏi khi chưa có địa chỉ công khai; để mặc định true), EVE_CHANNEL_TOOL_MODE (readonly), EVE_CHANNEL_OWNER_RATE_PER_MINUTE (20). Zalo: EVE_ZALO_PERSONAL_ENABLED=false tắt kênh Zalo cá nhân cho cả máy chủ; từ v0.1.0 mặc định bật, không cần đặt. EVE_EXTRAS=claude-code của bản cũ có thể để nguyên, không còn tác dụng.

## Lệnh thường dùng

### Các lệnh docker compose cơ bản là gì?
Từ khoá: docker compose up, down, ps, logs, restart, build, xem log, khởi động lại Eve.
Trong thư mục deploy: docker compose ps (trạng thái); docker compose logs --tail=100 eve-server (nhật ký, không chứa khoá); docker compose up -d (áp dụng đổi .env, khởi động); docker compose restart eve-server; docker compose down (dừng, dữ liệu vẫn nằm trong volumes); docker compose build rồi up -d sau khi cập nhật mã bằng tay. Dùng sudo nếu người dùng chưa thuộc nhóm docker. Thư mục volumes thuộc người dùng 10001 nên truyền đường dẫn thẳng cho sudo thay vì cd vào.

### Lệnh eve quản trị tài khoản và khoá là gì?
Từ khoá: eve owner, reset-password, reset-totp, unlock, setup-code, eve keys init, rotate, eve secret list set delete, eve db.
Chạy bằng docker compose run --rm eve-server eve <lệnh> (hoặc docker compose exec eve-server eve <lệnh> khi Eve đang chạy). Tài khoản: eve owner create, exists, setup-code, reset-password <tên> (đăng xuất mọi phiên; chạy không có terminal thì thêm --password-stdin rồi đưa mật khẩu mới qua đầu vào chuẩn), reset-totp <tên> (cấp lại 2 lớp), unlock <tên> (mở khoá tài khoản và mọi thiết bị đang bị tạm khoá do nhập sai, có hiệu lực ngay, không cần khởi động lại Eve). Khoá: eve keys init (tạo khoá chủ, chỉ khi cài thủ công), eve keys rotate (xoay khoá chủ; sao lưu volumes/keys và data trước; --brain <ID> hoặc --all). Bí mật: eve secret list (chỉ in tên), eve secret set <tên> (nhập ẩn), eve secret delete <tên>. Cơ sở dữ liệu: eve db current | upgrade | downgrade. Không bao giờ dán giá trị bí mật vào chat.

### Lệnh eve cho sao lưu, kênh và bộ não là gì?
Từ khoá: eve backup create, list, verify, restore-test, eve channel list, pair, unpair, eve brain history, eve learn.
Sao lưu: eve backup create (tạo bản), create --push (đẩy lên remote đã cấu hình), list, verify <tệp>, restore-test (khôi phục thử vào thư mục tạm); mã thoát 0 là đạt. Kênh: eve channel list, enable/disable <kênh>, pair <kênh> (mã ghép), unpair <kênh>, url <kênh>, webhook <kênh>, rotate-path <kênh>. Bộ não: eve brain init, eve brain history. Tự học: eve learn status | sweep | prune. Các thao tác này đều có tương đương trên giao diện web, nên dùng web khi có thể.

### Hộp cát, Codex và Claude Code kiểm tra ở đâu?
Từ khoá: kiểm tra eve-sandbox, kiểm tra Claude Code, claude auth status, codex, kiểm tra container.
Hộp cát: Cài đặt > Công cụ (dòng Hộp cát) và docker compose ps eve-sandbox. Claude Code: có sẵn trong ảnh eve-server từ v0.1.0; trạng thái đăng nhập xem ở thẻ Claude Code trong Models AI. ChatGPT: thẻ ChatGPT trong Models AI; EVE_CODEX_MODE=off để tắt chế độ Codex. Truy cập từ xa: Cài đặt > Hệ thống > Truy cập từ xa và docker compose logs tunnel. Zalo cá nhân: Kênh nhắn tin > Zalo cá nhân và docker compose logs zalo-personal.

### Gỡ cài đặt hoặc dọn dẹp Eve làm thế nào?
Từ khoá: gỡ cài đặt, xoá Eve, uninstall, --go, dọn dẹp, xoá dữ liệu.
Bộ cài có tuỳ chọn --go để gỡ (xem tệp 03); trước khi gỡ hãy sao lưu và tải Tệp khoá khôi phục nếu còn cần dữ liệu. Gỡ có thể xoá dữ liệu, nên cần đọc kỹ thông báo xác nhận. Chỉ xoá thủ công thư mục volumes khi chắc chắn đã có bản sao lưu ở nơi khác.
