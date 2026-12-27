# 17. Bảo mật và quyền riêng tư

Cách Eve bảo vệ dữ liệu và tài khoản, những việc người dùng nên làm và dữ liệu đi đâu. Phiên bản áp dụng: v0.1.35. Từ khoá: bảo mật, quyền riêng tư, privacy, đăng nhập, mật khẩu, PIN, xác thực 2 lớp, TOTP, mã khôi phục, tự động khoá, khoá chủ, master.key, Nhật ký bảo mật, mã hoá, lộ dữ liệu, ISO 27001.

## Tài khoản và đăng nhập

### Eve bảo vệ việc đăng nhập thế nào, tôi nên bật gì?
Từ khoá: đăng nhập an toàn, Xác thực 2 lớp, TOTP, PIN mở khoá nhanh, Tự động khoá, mã khôi phục, đổi mật khẩu.
Eve có một chủ sở hữu mỗi bản cài. Cài đặt hệ thống > Tài khoản và bảo mật có: Đổi mật khẩu, Xác thực 2 lớp (quét QR bằng ứng dụng xác thực, nhận 10 mã khôi phục dùng một lần), PIN mở khoá nhanh (6 số), Tự động khoá sau thời gian không dùng, Thiết bị đang đăng nhập (đăng xuất từ xa), Khoá khôi phục sao lưu và Nhật ký bảo mật (đăng nhập, đổi khoá, bật kênh, thêm tài khoản Zalo...). Xác thực 2 lớp là tuỳ chọn: người dùng tự bật hoặc tắt lại bất cứ lúc nào theo nhu cầu (bật hoặc tắt đều phải nhập lại mật khẩu; tắt thì thêm mã 6 số hiện tại hoặc một mã khôi phục) và việc này được ghi vào Nhật ký bảo mật. Khi chưa bật xác thực 2 lớp, đăng nhập chỉ cần mật khẩu và những chỗ cần "mã 6 số" sẽ hỏi mật khẩu hoặc PIN. Bộ mã khôi phục tạo được dù có bật xác thực 2 lớp hay không (Tài khoản và bảo mật > Tạo bộ mã khôi phục mới, cần mật khẩu), vì đó là cách duy nhất để đặt lại mật khẩu khi quên.

### Mất điện thoại có ứng dụng xác thực hoặc quên mật khẩu thì sao?
Từ khoá: mất điện thoại 2 lớp, mã khôi phục, reset TOTP, quên mật khẩu, khoá tài khoản, đăng nhập sai nhiều lần.
Mất điện thoại: ở ô mã nhập một mã khôi phục (mỗi mã dùng một lần), rồi vào Xác thực 2 lớp tắt rồi bật lại với điện thoại mới. Mất cả mã khôi phục: người quản trị máy chủ chạy docker compose run --rm eve-server eve owner reset-totp <tên>; tài khoản bị khoá thì eve owner unlock <tên>. Quên mật khẩu: không có "quên mật khẩu qua email" vì Eve không có máy chủ trung tâm. Từ v0.1.0, nếu còn một mã khôi phục (có hay không bật xác thực 2 lớp) thì ở trang đăng nhập bấm "Quên mật khẩu?", nhập tên đăng nhập, một mã khôi phục (dùng một lần) và mật khẩu mới hai lần, rồi bấm "Đặt mật khẩu mới": mọi thiết bị đang đăng nhập bị đăng xuất, việc này được ghi nhật ký và chủ nhận thông báo, nếu tài khoản bật xác thực 2 lớp thì đăng nhập sau đó vẫn cần mã 6 số hoặc mã khôi phục khác, còn đang tắt thì mật khẩu mới là đủ; sai nhiều lần thì bị tạm khoá. Hết mã khôi phục hoặc chưa từng tạo bộ mã: người có quyền trên máy chủ chạy docker compose run --rm eve-server eve owner reset-password <tên> trong thư mục deploy (đăng xuất mọi phiên). Vì vậy nên cất mã khôi phục và Tệp khoá khôi phục sao lưu cẩn thận. Đăng nhập sai nhiều lần bị giới hạn tạm thời (báo "too many login attempts", thử lại sau).

### Cần làm gì khi nghi bị lộ tài khoản hoặc mất thiết bị?
Từ khoá: bị lộ tài khoản, mất thiết bị, đăng xuất từ xa, đổi mật khẩu, thu hồi token, xoay khoá, Nhật ký bảo mật.
Làm theo thứ tự: đăng xuất thiết bị bị mất ở Tài khoản và bảo mật > Thiết bị đang đăng nhập; đổi mật khẩu; tạo bộ mã khôi phục 2 lớp mới; xem Nhật ký bảo mật; thu hồi và tạo lại token kênh nhắn tin (Telegram, Zalo...) và khoá API Model có thể đã lộ, đổi khoá webhook (Đổi khoá), nếu từng bật Truy cập từ xa thì tắt rồi bật lại; nếu nghi lộ khoá chủ thì người quản trị xoay khoá chủ bằng lệnh eve keys rotate (tệp 21). Báo lỗ hổng bảo mật qua Security > Report a vulnerability của kho GitHub, không mở issue công khai.

## Dữ liệu và mã hoá

### Dữ liệu của tôi nằm ở đâu và Eve mã hoá những gì?
Từ khoá: dữ liệu nằm đâu, mã hoá Fernet, master.key, khoá API, token, kho bí mật, nhà phát triển có thấy dữ liệu.
Ghi chú, hội thoại, tệp và cấu hình nằm trên máy hoặc máy chủ nơi cài Eve; nhà phát triển không vận hành máy chủ trung tâm và không nhận dữ liệu đó. Bí mật (khoá API Model, token kênh, bí mật TOTP, token Google...) được mã hoá bằng khoá chủ (Fernet) lưu ở tệp keys/master.key tách khỏi thư mục dữ liệu; có cơ sở dữ liệu mà không có khoá thì không đọc được bí mật. Mất khoá chủ thì mất toàn bộ bí mật phải nhập lại. Nội dung hội thoại với khách trong Chatbot cũng được mã hoá trong cơ sở dữ liệu của bộ não. Ghi chú Second Brain là tệp Markdown thường (không mã hoá riêng), bảo vệ bằng quyền máy chủ và mật khẩu đăng nhập.

### Eve gửi dữ liệu ra ngoài khi nào?
Từ khoá: dữ liệu gửi đi đâu, nhà cung cấp Model, Google, GitHub, kênh nhắn tin, telemetry, riêng tư, DeepSeek.
Chỉ khi người dùng bật tính năng tương ứng: gửi nội dung câu hỏi và ngữ cảnh cho nhà cung cấp Model đã kết nối (Claude, ChatGPT, API...); sao lưu đã mã hoá lên Google Drive (quyền drive.file, Eve chỉ thấy tệp do chính Eve tạo); đồng bộ ghi chú lên repo GitHub riêng tư của bạn (không gồm dữ liệu hội thoại, từ v0.1.32); ảnh, khung hình video và tin thoại khách gửi chatbot được gửi cho Model đã kết nối để đọc (từ v0.1.32); từ v0.1.3, các yêu cầu đọc, đăng, sửa gửi tới Google (khi kết nối Google Workspace) và Meta (khi kết nối Fanpage, Instagram, Threads), phần Eve đọc được từ đó có thể nằm trong ngữ cảnh gửi cho Model; tin nhắn đi qua Telegram, Zalo, Messenger, WhatsApp khi bạn bật kênh; tìm web qua DuckDuckGo khi dùng web_search; đường hầm Cloudflare khi bật Truy cập từ xa. Eve kiểm tra bản mới bằng cách hỏi GitHub. DeepSeek xử lý dữ liệu ở Trung Quốc; Ollama giữ dữ liệu trong mạng. Chính sách quyền riêng tư đầy đủ: PRIVACY.md trong kho GitHub (tiếng Việt và tiếng Anh).

### Chính sách quyền riêng tư với dữ liệu Google ra sao?
Từ khoá: chính sách quyền riêng tư Google, Limited Use, thu hồi quyền Google, myaccount.google.com permissions, drive.file.
Eve chỉ xin quyền drive.file (xem và sửa tệp do chính Eve tạo trong thư mục sao lưu) và đọc email tài khoản Google đã kết nối chỉ để hiển thị. Bản sao lưu được mã hoá trên máy trước khi gửi đi. Mã truy cập Google lưu chỉ trên máy chủ Eve của bạn. Dữ liệu Google chỉ dùng cho chức năng sao lưu, không bán, không chia sẻ, không dùng cho quảng cáo hay huấn luyện AI chung. Có thể ngắt kết nối trong màn Sao lưu hoặc thu hồi quyền tại myaccount.google.com/permissions.

## Quyền công cụ và nội dung không tin cậy

### Làm sao để Eve không bị lợi dụng làm việc nguy hiểm?
Từ khoá: an toàn công cụ, prompt injection, quyền tối thiểu, hỏi lại, nội dung không tin cậy, hộp cát, Toàn quyền.
Các lớp bảo vệ: mức quyền công cụ của từng cuộc trò chuyện (mặc định Toàn quyền: công cụ đang bật chạy ngay; chọn An toàn để Eve không sửa hay xoá ghi chú có sẵn, không gửi tin, gửi thư hay đăng bài, nhưng vẫn tạo mới và sửa được tệp trong thư mục đã ghim, trang wiki, ghi nhớ, trợ lý, kỹ năng, quy trình, Lịch và tệp Google đã kết nối; chọn Chỉ đọc để Eve không thay đổi gì); nội dung từ web, tệp đính kèm, sources/, tin của khách được coi là dữ liệu không tin cậy, sau khi đọc chúng các công cụ gửi dữ liệu ra ngoài hỏi lại (trừ cuộc trò chuyện ở quyền Toàn quyền, là mức mặc định của cuộc trò chuyện mới: không hỏi); qua kênh nhắn tin Eve chỉ dùng công cụ chỉ đọc; tập lệnh kỹ năng chạy trong hộp cát không có mạng; plugin và máy chủ MCP mặc định tắt hoặc cần duyệt; mã tải lên kiểm toán bị cô lập. Người dùng nên dùng mức quyền thấp nhất đủ dùng, chỉ bật Toàn quyền, Auto hay Mục tiêu khi tin tưởng và xem Nhật ký.

### Eve có theo tiêu chuẩn bảo mật nào không?
Từ khoá: ISO 27001, tiêu chuẩn, SPDX, Dependabot, CodeQL, gitleaks, bảo mật mã nguồn, báo lỗ hổng, SECURITY.md.
Dự án được xây dựng theo hướng ISO/IEC 27001 (có sổ rủi ro, đánh giá từng thay đổi, kiểm soát truy cập, mật mã, sao lưu) nhưng không có chứng nhận chính thức, không nên nói là "đạt chuẩn ISO". Mã nguồn công khai trên GitHub với quét bí mật (gitleaks), phân tích mã tĩnh (CodeQL, bandit, semgrep), Dependabot, bản phát hành được ký bằng khoá ssh và trình cập nhật kiểm chữ ký trước khi cập nhật. Phần mềm chưa qua kiểm toán độc lập và đang ở giai đoạn thử nghiệm mở, nên dùng cẩn thận với dữ liệu quan trọng và luôn có sao lưu. Báo lỗ hổng riêng tư qua Private vulnerability reporting của kho GitHub.

### Sau khi cài tôi nên kiểm tra những gì về bảo mật?
Từ khoá: checklist bảo mật sau cài, tường lửa, UFW Docker, cổng 8080, cập nhật, sao lưu, kiểm tra bảo mật hệ thống.
Gợi ý checklist: đặt mật khẩu dài; cất mã khôi phục và Tệp khoá khôi phục; giữ Eve ở chế độ Chỉ máy này nếu không cần LAN, hoặc giới hạn ở tường lửa phía ngoài máy chủ (lưu ý Docker có thể bỏ qua UFW khi publish cổng); chỉ đưa ra internet qua Truy cập từ xa có HTTPS; cập nhật Eve và hệ điều hành định kỳ; bật sao lưu tự động và thử Kiểm tra khôi phục; không dán khoá hay token vào chat; dùng tài khoản Zalo phụ; xem Nhật ký bảo mật định kỳ.
