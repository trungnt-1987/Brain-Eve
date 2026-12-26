# 19. Lỗi thường gặp và cách xử lý

Bảng triệu chứng, nguyên nhân thường gặp và cách xử lý cho cài đặt, đăng nhập, truy cập, kết nối Model, kênh nhắn tin, sao lưu, cập nhật. Phiên bản áp dụng: v0.1.34. Từ khoá: lỗi, không vào được, invalid_host, địa chỉ không được phép, mã sai, Permission denied, port, không nhận tin, Google invalid_client, cập nhật lỗi, Docker, xử lý sự cố, troubleshooting.

Nguyên tắc: hỏi người dùng đang ở bản nào, cài bằng cách nào, thấy thông báo gì nguyên văn; không yêu cầu họ gửi mật khẩu, khoá, token. Nếu không chắc nguyên nhân, nói không chắc và hướng dẫn xem nhật ký hoặc báo lỗi ở Issues của kho GitHub.

## Cài đặt và khởi động

### Bộ cài dừng lại báo thiếu RAM, đĩa hoặc không hỗ trợ hệ điều hành?
Từ khoá: bộ cài báo lỗi, không đủ RAM, thiếu đĩa, hệ điều hành không hỗ trợ, bước kiểm tra điều kiện, 1900 MB.
Bộ cài kiểm tra trước khi làm: Ubuntu 24.04 hoặc 26.04, amd64 hoặc arm64, tối thiểu khoảng 2 GB RAM (1900 MB), 10 GB đĩa trống, có Docker (bộ cài tự cài) và ra được internet. Nếu thiếu, bộ cài dừng và nói lý do. Cách xử lý: nâng cấu hình máy, giải phóng đĩa (df -h), hoặc dùng máy khác; xem nhật ký /var/log/eve/eve-cai-dat.log. Lần build đầu mất khoảng 5 đến 15 phút, không phải treo.

### Mở Eve báo {"code":"invalid_host"} hoặc "địa chỉ không được phép"?
Từ khoá: invalid_host, Origin, EVE_ALLOWED_HOSTS, EVE_ALLOWED_ORIGINS, địa chỉ không được phép, truy cập bằng IP khác, tên miền.
Eve chỉ chấp nhận các địa chỉ (Host) và nguồn (Origin) hợp lệ để chống giả mạo. Từ v0.1.0, ngoài chế độ prod, Eve tự nhận địa chỉ IP, tên một từ (như eve, nas) và tên .local, nhận Origin bằng đúng Host của yêu cầu, nên đổi IP máy không phải sửa .env; Truy cập từ xa cũng tự được chấp nhận. Lỗi này còn gặp khi: mở Eve bằng tên miền có dấu chấm (ví dụ eve.example.com) mà chưa có trong EVE_ALLOWED_HOSTS; EVE_ENV=prod hoặc EVE_STRICT_HOSTS=true (chỉ nhận danh sách trong .env); hoặc bản cũ hơn v0.1.0. Cách xử lý: thêm địa chỉ đó vào EVE_ALLOWED_HOSTS (và http://<địa chỉ>:8080 vào EVE_ALLOWED_ORIGINS nếu cần) rồi chạy docker compose up -d.

### Đúng mật khẩu nhưng báo sai mã 6 số (2 lớp)?
Từ khoá: mã TOTP sai, giờ máy lệch, đồng bộ giờ, timedatectl, xác thực 2 lớp không vào được.
Nguyên nhân thường gặp nhất là giờ của máy chủ hoặc điện thoại lệch. Kiểm tra bằng timedatectl trên máy chủ: phải có "System clock synchronized: yes"; bật đồng bộ giờ (NTP) nếu chưa. Đồng bộ giờ điện thoại tự động. Mất ứng dụng xác thực thì dùng mã khôi phục (xem tệp 17).

### Quên mật khẩu đăng nhập thì làm sao?
Từ khoá: quên mật khẩu, Quên mật khẩu?, mã khôi phục, đặt lại mật khẩu, reset-password, không đăng nhập được.
Ở trang đăng nhập bấm "Quên mật khẩu?", nhập tên đăng nhập, một mã khôi phục chưa dùng và mật khẩu mới (từ 12 ký tự, nhập hai lần), bấm "Đặt mật khẩu mới". Mã chỉ dùng một lần; mọi phiên đăng nhập bị thu hồi; nếu tài khoản bật xác thực 2 lớp thì lần đăng nhập sau vẫn cần mã 6 số hoặc mã khôi phục khác, còn đang tắt thì mật khẩu mới là đủ. Hết mã khôi phục hoặc chưa từng tạo bộ mã (Tài khoản và bảo mật > Tạo bộ mã khôi phục mới, dùng được cả khi chưa bật xác thực 2 lớp): người có quyền trên máy chủ chạy docker compose run --rm eve-server eve owner reset-password <tên>. Xem thêm tệp 17.

### Báo Permission denied trên volumes hoặc Eve không khởi động?
Từ khoá: Permission denied, volumes, chown 10001, master.key quyền 600, eve-server thoát mã 78, không khởi động.
Container Eve chạy bằng người dùng số 10001. Nếu thư mục volumes sai chủ sở hữu: sudo chown -R 10001:10001 volumes (trong thư mục deploy). Log báo "readable by group/others" thì khoá có quyền sai: sudo chmod 600 volumes/keys/master.key. Thoát mã 78 nghĩa là chưa có khoá chủ. Cần xem log: docker compose logs eve-server. Thư mục volumes thuộc 10001 nên cd thẳng vào có thể bị từ chối; dùng sudo cho từng lệnh.

### Cổng 8080 bị chiếm hoặc người khác vào được dù đã chặn tường lửa?
Từ khoá: port 8080 đã dùng, đổi cổng, EVE_WEB_PORT, UFW không chặn Docker, tường lửa bỏ qua.
Đổi cổng bằng EVE_WEB_PORT trong .env (hoặc --cong khi cài) rồi chạy lại. Docker thường bỏ qua quy tắc UFW khi publish cổng, nên không nên tin UFW để chặn; dùng chế độ "Chỉ máy này" (EVE_WEB_BIND=127.0.0.1) hoặc tường lửa ở router/FortiGate/nhà cung cấp VPS.

## Truy cập và đăng nhập

### Micro, thông báo đẩy, nút Cài Eve không hoạt động?
Từ khoá: micro không chạy, push không có, không cài được ứng dụng, HTTP không an toàn.
Do trang đang mở bằng HTTP (ví dụ http://IP:8080). Các tính năng này cần HTTPS hoặc localhost. Dùng Truy cập từ xa (tệp 05) để có HTTPS. Cũng kiểm tra đã cho phép micro hoặc thông báo trong trình duyệt.

### Tải tệp từ Eve bị trình duyệt báo lỗi hoặc không tải được?
Từ khoá: tải file lỗi, trình quản lý tải xuống chặn, IDM, File wasn't available, tải về bị chặn.
Máy chủ vẫn phục vụ tệp nhưng phần mềm tăng tốc tải (như Internet Download Manager) hoặc tiện ích trình duyệt có thể chặn tải từ địa chỉ IP nội bộ. Thử tắt phần mềm đó cho địa chỉ Eve (thêm ngoại lệ), hoặc giữ Alt khi nhấp, hoặc dùng trình duyệt khác. Đây là lỗi phía máy khách, không phải lỗi Eve.

## Model và kênh

### Eve báo "Model này chưa được kết nối" hoặc không trả lời?
Từ khoá: chưa kết nối Model, không trả lời, hết hạn mức, khoá API sai, đăng nhập Claude lỗi.
Vào Cài đặt > Models AI kiểm tra thẻ đã kết nối chưa. Khoá API: kiểm tra còn hiệu lực, còn hạn mức, đúng nhà cung cấp. Claude: đăng nhập lại hoặc lấy token mới (menu ⋯). ChatGPT: đăng nhập lại; gói Free có thể bị từ chối với tạo ảnh. Ollama: kiểm tra máy chạy Ollama, địa chỉ, cổng 11434 và tường lửa. Model nào có thông báo lỗi thì gửi nguyên văn thông báo (không kèm khoá).

### Bot Telegram, Zalo hoặc Messenger không trả lời?
Từ khoá: bot không trả lời, chưa ghép mã, /pair sai, webhook không nhận, kênh lỗi, token hết hạn.
Kiểm tra theo thứ tự: kênh đã Bật chưa; đã Lấy mã ghép và gửi /pair đúng trong 10 phút chưa (gửi sai bot im lặng); bấm Kiểm tra token; với Messenger, Zalo OA, WhatsApp: có địa chỉ HTTPS công khai chưa và webhook đã đăng ký chưa; Zalo cá nhân: phiên hết hạn thì Đăng nhập lại bằng QR; Model có hoạt động không. Chỉ tài khoản chủ đã ghép mới được Eve trả lời. Với chatbot khách: bot mới luôn tắt, cần bấm Bật bot; kiểm tra Giờ trực và quyền. Chatbot Messenger (v0.1.0) còn cần: Eve truy cập được từ internet; Địa chỉ gọi lại và Mã xác minh ở Chatbot > Kênh > Thêm kênh > Messenger đã dán đúng vào Meta for Developers (Messenger > Webhooks) cùng các sự kiện messages, messaging_postbacks, message_echoes; Meta chỉ cho Page trả lời trong 24 giờ sau tin cuối của khách; khi ứng dụng Meta chưa được duyệt pages_messaging thì chỉ người trong nhóm của ứng dụng nhận được trả lời; nhân viên tự trả lời trong hộp thư Page thì bot nhường cuộc chat đó. Từ v0.1.3: mở Kết nối MCP > Đang kết nối > Kết nối Meta, bấm Kiểm tra ở Trang đó để xem đúng chỗ lỗi (tệp 24).

### Địa chỉ trycloudflare đổi hoặc webhook mất sau khi khởi động lại?
Từ khoá: trycloudflare đổi địa chỉ, tunnel khởi động lại, webhook mất, Messenger mất kết nối.
Kiểu Nhanh cấp địa chỉ ngẫu nhiên đổi mỗi lần đường hầm khởi động lại; Zalo Bot tự đăng ký lại (Telegram tự lấy tin nên không cần webhook), còn Messenger, Zalo OA, WhatsApp phải cập nhật tay (Fanpage từ v0.1.3: bấm Kiểm tra rồi Sửa webhook ở thẻ Kết nối Meta). Kết nối Google và Meta phải dán lại địa chỉ chuyển về mới khi đăng nhập lại. Giải pháp: dùng kiểu Tên miền riêng để có địa chỉ cố định.

## Sao lưu và cập nhật

### Kết nối Google Drive báo invalid_client hoặc chờ rất lâu?
Từ khoá: invalid_client, Client secret sai, Google Drive không kết nối, mã ngắn, Google chưa có ứng dụng, dòng Google Drive không hiện.
invalid_client nghĩa là Client ID hoặc Client secret của ứng dụng Google bị sai (thường do dán thiếu hoặc thừa ký tự). Dán lại đúng ở màn Sao lưu (dòng Google Drive > Nhập Client ID và Client secret, cần mật khẩu hoặc PIN; Client secret chỉ ghi vào, không hiện lại và không phải sửa .env). Từ v0.1.0 Eve báo ngay ở thẻ Google Drive "Client secret Google không đúng (hoặc Client ID sai)" và không chạy sao lưu, thay vì thử lại khoảng 3 đến 4 phút rồi mới báo "copy failed"; đăng nhập bằng mã ngắn gặp lỗi này cũng báo đúng câu đó; đăng nhập bị thu hồi (invalid_grant) cũng báo ngay. Khi máy chủ chưa có Client ID, dòng Google Drive ghi "Chưa có ứng dụng" kèm nút nhập Client ID và Client secret. Lưu ý: kết nối hai lần liên tiếp thì chỉ nhập mã ngắn mới nhất. Không dán secret vào chat; nếu lỡ lộ, xoá và tạo secret mới ở Google Cloud Console.

### Trang Sao lưu hiện cảnh báo chưa chạy hoặc "eve-backup.timer"?
Từ khoá: Lần chạy tiếp theo, eve-backup.timer, cảnh báo sao lưu 26 giờ, lịch sao lưu tự động, Chưa bật.
Ở các bản cũ trang hiện thông tin lịch cũ khi chưa cài hẹn giờ của hệ thống. Bản v0.1.0 chỉ cảnh báo "chưa có bản sao lưu mới trong 26 giờ qua" khi đã có lịch (Lịch sao lưu tự động đang bật, hoặc Eve thấy eve-backup.timer của máy chủ) mà lịch đó không chạy; chưa bật lịch (sao lưu bằng tay) thì ô "Lần chạy tiếp theo" ghi "Chưa bật" kèm gợi ý bật lịch hoặc bấm Sao lưu ngay, không hứa giờ chạy và không có cảnh báo, vì đó là lựa chọn của người dùng. Muốn có bản tự động: bật Lịch sao lưu tự động ở màn Sao lưu.

### Cập nhật thất bại hoặc nút Cập nhật ngay bị mờ?
Từ khoá: cập nhật lỗi, Đã tự quay lại, Cần xử lý, nút mờ, trình cập nhật, bản mới không chạy.
Xem tệp 04 (đầy đủ). Tóm tắt: "Đã tự quay lại" nghĩa là bản mới không chạy ổn trong 3 phút nên đã về bản cũ, Eve vẫn dùng được; "Không thành công" nghĩa là lỗi trước khi dừng Eve (build, đĩa, mạng); "Cần xử lý" hoặc "Bị dừng giữa chừng" cần người quản trị xử lý bằng tay theo sổ tay vận hành. Nút mờ khi đang là bản mới nhất hoặc trình cập nhật chưa cài.

### Eve chậm hoặc hết bộ nhớ trên máy ít RAM?
Từ khoá: chậm, thiếu RAM, 4 GB, EVE_SANDBOX_MEMORY, EVE_CODEX_POOL_MB, Team nhiều trợ lý, hộp cát.
Máy khoảng 4 GB RAM chạy chung dịch vụ khác có thể căng. Từ v0.1.0, khi cài mới trên máy dưới khoảng 5 GB RAM, bộ cài đã đặt sẵn trong .env EVE_SANDBOX_MEMORY=512m, EVE_SANDBOX_DISK=256m và EVE_SANDBOX_SLOTS=1 (một việc hộp cát mỗi lần), còn tiến trình Codex giữ sẵn tự co theo RAM trống; máy đã có .env từ trước thì .env giữ nguyên (mặc định hộp cát 1g, 512m đĩa tạm, 2 việc). Người quản trị có thể hạ EVE_SANDBOX_MEMORY (ví dụ 512m) và EVE_CODEX_POOL_MB trong .env, tắt đồ thị bộ não ở Hiển thị, giảm số Team chạy cùng lúc, hoặc nâng RAM. Một số tính năng nặng (Team, kiểm toán bảo mật mã nguồn) cần nhiều RAM hơn.

### Ghim thư mục làm việc báo chưa có thư mục hoặc chưa ghi được?
Từ khoá: Ghim thư mục làm việc, volumes/work, thư mục làm việc chung, EVE_WORK_ROOTS, chưa ghi được, Thư mục mới.
Từ v0.1.0 bộ cài và trình cập nhật tạo sẵn thư mục chung volumes/work và gắn vào Eve, không phải đặt EVE_WORK_ROOTS; hộp chọn thư mục có nút "Thư mục mới" để tạo thư mục con. Nếu hộp báo máy chủ chưa có thư mục làm việc: cập nhật Eve lên bản mới nhất hoặc chạy lại bộ cài. Nếu báo Eve chưa ghi được vào thư mục: bấm Cập nhật ngay (mỗi lần cập nhật, trình cập nhật chỉnh lại chủ và quyền của thư mục volumes/work), hoặc người quản trị đặt lại quyền cho volumes/work cho nhóm 10001 ghi được. Bản cài máy cá nhân Linux (--may-ca-nhan) dùng thư mục Eve trong thư mục home của người dùng thay cho volumes/work (EVE_WORK_PATH trong .env). Muốn dùng thư mục khác thì người quản trị đặt EVE_WORK_ROOTS trong .env (rỗng là tắt tính năng) và gắn thư mục đó vào eve-server.

### Đăng nhập GitHub bằng mã không được?
Từ khoá: Đăng nhập GitHub bằng mã, mã ngắn GitHub, Device Flow, hết hạn mã, Eve Brain, không thấy nút.
Ở Kết nối > GitHub bấm Đăng nhập GitHub bằng mã (cần mật khẩu hoặc PIN), mở trang github.com/login/device, nhập mã và cho phép ứng dụng GitHub "Eve Brain". Mã hết hạn thì bấm lấy mã mới; từ chối trên GitHub thì bấm lại; không có nút nghĩa là máy chủ chưa có Client ID của ứng dụng GitHub (người quản trị đặt EVE_GITHUB_CLIENT_ID). Lúc nào cũng có thể dán token thay thế. Ứng dụng chỉ thấy repository đã chọn: bấm "Chọn repository cho Eve Brain" rồi chọn đúng repository cần dùng.

### Thêm bot Telegram báo "Bot này đang là kênh Telegram của chủ" hoặc "đang dùng cho Chatbot"?
Từ khoá: Bot này đang là kênh Telegram của chủ, đang dùng cho Chatbot, một bot chỉ phục vụ một việc, token trùng, bot khách, kênh của chủ.
Một bot Telegram không dùng được cùng lúc cho kênh của chủ (Kết nối > Kênh nhắn tin > Telegram) và cho Chatbot khách (Chatbot > Kênh), vì hai bên sẽ tranh nhau đọc tin của cùng bot. Từ v0.1.1 Eve kiểm tra ở mọi Bộ não và nêu tên Bộ não hoặc tài khoản đang giữ bot. Cách xử lý: tạo thêm một bot ở @BotFather cho việc còn lại; hoặc gỡ tài khoản đó khỏi Chatbot > Kênh (hay xoá token ở kênh của chủ) rồi thêm lại ở nơi muốn dùng. Eve không bao giờ hiện token trong thông báo này.
