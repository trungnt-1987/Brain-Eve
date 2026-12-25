# 02. Chuẩn bị trước khi cài Eve

Những điều người dùng cần biết và chuẩn bị trước khi cài Eve: máy, hệ điều hành, mạng, tài khoản, khoá, chi phí. Phiên bản áp dụng: v0.1.33. Từ khoá: yêu cầu hệ thống, cấu hình tối thiểu, chuẩn bị, trước khi cài, RAM, ổ đĩa, Ubuntu, Docker, cổng 8080, tài khoản cần có, danh sách kiểm tra.

## Máy chạy Eve

### Cấu hình tối thiểu để cài Eve là gì?
Từ khoá: cấu hình tối thiểu, RAM, ổ đĩa, CPU, yêu cầu phần cứng, 2 GB, 10 GB.
Bộ cài kiểm tra và từ chối cài nếu máy không đủ: Ubuntu 24.04 hoặc 26.04 (amd64 hoặc arm64), ít nhất 2 GB RAM (máy 2 GB thường báo khoảng 1,9 GB là vẫn đạt), ít nhất 10 GB đĩa trống, một tài khoản có sudo và ra được Internet. Đây là mức tối thiểu để cài được, không phải mức dùng thoải mái.

### Cấu hình khuyến nghị là gì?
Từ khoá: cấu hình khuyến nghị, nên dùng bao nhiêu RAM, 2 CPU, 4 GB, 40 GB, ổ đĩa.
Cấu hình khuyến nghị chính thức (từ v0.1.1; không phải ngưỡng chặn, bộ cài chỉ chặn dưới mức tối thiểu): 2 CPU, 4 GB RAM, 40 GB đĩa trống. Lý do: hộp cát (container eve-sandbox) mặc định được dùng tối đa 1 GB RAM, tiến trình Codex của thẻ ChatGPT giữ sẵn tối đa 1,2 GB, các ảnh Docker chiếm vài GB (riêng Claude Code từ v0.1.0 thêm khoảng 430 MB), ghi chú, ảnh và bản sao lưu lớn dần theo thời gian. Máy dưới khoảng 5 GB RAM: bộ cài tự đặt sẵn trong .env hộp cát 512 MB RAM, 256 MB đĩa tạm (EVE_SANDBOX_MEMORY, EVE_SANDBOX_DISK) và một việc mỗi lần (EVE_SANDBOX_SLOTS=1); tiến trình Codex giữ sẵn tự co theo RAM trống. Máy đủ RAM giữ mặc định; tính năng không đổi.

### Có thể cài Eve trên Windows hoặc macOS không?
Từ khoá: Windows, macOS, Mac, cài trên Windows, máy ảo, WSL.
Windows: có, từ v0.1.33. Cần Windows 10 bản 22H2 hoặc Windows 11, 64 bit (x64), RAM tối thiểu 8 GB, khoảng 3,2 GB đĩa trống lúc cài. Không cần Docker, WSL hay máy ảo. Cách cài ở file 03. macOS, Windows Server, Windows trên chip ARM: chưa có bộ cài; cách phổ biến là tạo một máy ảo Ubuntu (VMware Workstation, VirtualBox, Parallels...) rồi cài Eve trong đó. Cách khác là thuê một VPS Ubuntu. Chưa xác nhận việc chạy bản Ubuntu trong WSL.

### Nên cài Eve ở đâu: máy ảo, máy nhà hay VPS?
Từ khoá: VPS, máy ảo, VM, máy nhà, server, chọn nơi cài, so sánh.
Máy ảo hoặc máy nhà trong mạng nội bộ: dữ liệu nằm hẳn trong tay người dùng, không tốn tiền thuê, truy cập bằng địa chỉ mạng nội bộ; nhược điểm là ngoài nhà không vào được trừ khi bật Truy cập từ xa và máy tắt thì Eve dừng. VPS Ubuntu: chạy 24/7, có địa chỉ Internet, phù hợp khi bot Telegram hoặc Zalo cần luôn trực; nhược điểm là tốn phí thuê hàng tháng và cần chú ý bảo mật vì máy có địa chỉ công khai. Chi tiết tư vấn ở file 18.

## Mạng và cổng

### Máy chạy Eve cần ra được những địa chỉ nào trên Internet?
Từ khoá: mạng, Internet, firewall, tường lửa, địa chỉ cần truy cập, github.com, Docker.
Khi cài và cập nhật, máy cần ra được: github.com và raw.githubusercontent.com (lấy mã và kiểm chữ ký), kho của Docker và kho Ubuntu (cài gói), huggingface.co và GitHub (tải giọng đọc Piper và chương trình Codex lúc build). Khi dùng: địa chỉ của nhà cung cấp AI đã chọn (ví dụ claude.ai, api.anthropic.com, chatgpt.com, api.openai.com), Telegram hoặc Zalo nếu bật kênh, Google hoặc Microsoft nếu sao lưu đám mây. Nếu mạng chặn đi ra theo cổng, Cloudflare Tunnel cần ra cổng 7844 (TCP và UDP) hoặc 443.

### Eve dùng cổng nào? Có phải mở cổng trên router hay firewall không?
Từ khoá: cổng, port, 8080, mở cổng, port forwarding, router, firewall.
Giao diện web của Eve chạy ở cổng 8080 (mặc định). Nếu cổng đang có dịch vụ khác dùng, bộ cài báo tên dịch vụ đó và đề xuất cổng trống gần nhất (hoặc dùng tuỳ chọn --cong). Không cần mở cổng vào trên router hay firewall: muốn dùng từ ngoài mạng thì dùng Truy cập từ xa (Cloudflare Tunnel, kết nối đi ra) hoặc đường hầm SSH, đừng mở thẳng cổng 8080 ra Internet.

### Docker có bỏ qua tường lửa UFW không?
Từ khoá: UFW, Docker, tường lửa, cổng bị mở, bảo mật cổng, 0.0.0.0.
Có. Docker tự mở cổng được công bố và bỏ qua UFW. Vì vậy khi Eve mở cho mạng (EVE_WEB_BIND=0.0.0.0, lựa chọn mặc định "Mạng LAN" của bộ cài), mọi máy thấy được máy chủ đều vào được trang đăng nhập (Eve luôn đòi đăng nhập). Cách an toàn: chọn "Chỉ máy này" để Eve chỉ nghe ở 127.0.0.1 rồi dùng đường hầm SSH hoặc Truy cập từ xa; hoặc chỉ mở cho mạng nội bộ và chặn ở firewall của mạng. Trên VPS có IP công khai, nên chọn "Chỉ máy này".

### Giờ của máy có quan trọng không?
Từ khoá: múi giờ, đồng bộ giờ, NTP, mã 6 số sai, TOTP, lệch giờ.
Có. Mã xác thực 2 lớp (6 số) phụ thuộc giờ. Nếu đúng mật khẩu mà vẫn báo sai mã, thường là giờ máy chủ lệch: chạy timedatectl và kiểm tra "System clock synchronized: yes". Múi giờ chạy lịch của máy chủ (nhắc hẹn, việc nền) là biến EVE_TIMEZONE trong tệp .env; bộ cài đặt nó theo múi giờ của máy khi cài (tệp mẫu mặc định Asia/Ho_Chi_Minh). Cách hiển thị giờ trên giao diện chỉnh ở Cài đặt > Hiển thị.

## Tài khoản và khoá cần có

### Eve cần những tài khoản hay khoá nào để chạy?
Từ khoá: tài khoản cần có, khoá API, API key, Claude, ChatGPT, bắt buộc, tuỳ chọn.
Bắt buộc: ít nhất một Model để Eve trả lời, gồm một trong các cách: tài khoản Claude Pro hoặc Max (đăng nhập ở thẻ Claude Code), tài khoản ChatGPT (đăng nhập ở thẻ ChatGPT), khoá API (Anthropic, OpenAI, OpenRouter, Gemini, Groq, DeepSeek), hoặc Ollama chạy tại máy hay mạng nội bộ. Tuỳ chọn: bot Telegram (tạo ở @BotFather), tài khoản Zalo phụ, Zalo OA hoặc Facebook Page và Meta App cho Zalo OA và Messenger, tài khoản Google và ứng dụng Google Cloud cho sao lưu lên Google Drive, tài khoản Cloudflare và tên miền cho địa chỉ riêng, kho GitHub riêng tư (Private) để đồng bộ ghi chú.

### Eve có cần Docker cài sẵn không?
Từ khoá: Docker, Docker Compose, cài Docker, buildx, gói phụ thuộc.
Không cần cài trước. Bộ cài tự cài Docker Engine (kèm buildx và compose) từ kho chính thức của Docker và các gói còn thiếu từ kho Ubuntu. Nếu kho Docker chưa có gói cho phiên bản Ubuntu mới, bộ cài dùng gói docker.io của Ubuntu.

### Cần chuẩn bị gì để Chatbot trả lời khách trên Telegram hoặc Zalo?
Từ khoá: chuẩn bị chatbot, bot Telegram, Zalo phụ, tài liệu bot, Trợ lý.
Cần: (1) một Trợ lý trong Eve làm "giọng" của bot, kèm tài liệu khách cần biết (bảng giá, chính sách); (2) với Telegram: một bot mới tạo ở @BotFather, khác với bot dùng để chủ nói chuyện với Eve; (3) với Zalo: một tài khoản Zalo phụ đã đăng nhập ở Kênh nhắn tin > Zalo cá nhân (API Zalo cá nhân là chưa chính thức, nên không dùng tài khoản chính); (4) với Messenger: một Page Facebook khác Page đang nói chuyện với Eve, một ứng dụng Meta và Eve phải truy cập được từ internet (ví dụ bật Truy cập từ xa); (5) ít nhất một Model đã kết nối. Chi tiết ở file 14 và 15.

## Danh sách kiểm tra

### Có danh sách kiểm tra nhanh trước khi cài không?
Từ khoá: checklist, danh sách kiểm tra, trước khi cài, sẵn sàng cài.
Trước khi chạy bộ cài, người dùng nên kiểm tra: (1) máy Ubuntu 24.04 hoặc 26.04, đủ 2 GB RAM và 10 GB đĩa trống (khuyến nghị 2 CPU, 4 GB RAM, 40 GB đĩa); (2) có tài khoản sudo; (3) máy ra được Internet, tới github.com; (4) đã quyết định "Chỉ máy này" hay "Mạng nội bộ" (xem file 03); (5) nếu cài trên VPS có IP công khai thì chọn "Chỉ máy này"; (6) có sẵn nơi cất mật khẩu và khoá khôi phục (trình quản lý mật khẩu hoặc USB); (7) đã có ít nhất một tài khoản hoặc khoá AI để kết nối sau khi cài.

### Cài Eve mất bao lâu?
Từ khoá: thời gian cài, cài lâu, build, tải về, mất bao lâu.
Bộ cài tự ghi "lần đầu mất khoảng 5 đến 15 phút" ở bước build và chạy Eve. Lần cài đầu build các ảnh Docker và tải thêm các thành phần (Claude Code, Codex, giọng đọc Piper) nên lâu hơn các lần cập nhật sau; thời gian thực tế phụ thuộc tốc độ mạng và máy. Bộ cài chờ Eve khởi động tối đa 3 phút rồi báo lỗi nếu chưa lên và ghi nhật ký tại /var/log/eve/eve-cai-dat.log.
