# 01. Giới thiệu và định vị Eve

Eve (hiển thị là "Eve Brain") là trợ lý AI tự cài đặt trên máy của người dùng, kiêm "bộ não thứ hai" (Second Brain). Phiên bản áp dụng: v0.1.33. Từ khoá: Eve là gì, giới thiệu, định vị, self-hosted, tự host, Second Brain, bộ não thứ hai, trợ lý AI, giấy phép MIT, mã nguồn mở.

## Eve là gì

### Eve là gì và dùng để làm gì?
Từ khoá: Eve là gì, Eve Brain, EveBrain, Eve One, giới thiệu, tác dụng, để làm gì.
Eve (tên hiển thị "Eve Brain", viết liền là EveBrain; "Eve One" là tên gọi cũ của cùng sản phẩm) là phần mềm trợ lý AI do người dùng tự cài và tự vận hành trên máy hoặc máy chủ của mình. Eve làm bốn việc chính: (1) trò chuyện với các AI (Claude, ChatGPT, Gemini, OpenAI, Ollama chạy tại máy... ), (2) lưu kiến thức thành ghi chú Markdown tương thích Obsidian trong "Second Brain" và dùng chúng làm ngữ cảnh khi trả lời, (3) làm việc có hệ thống: nhiệm vụ, nhắc hẹn, việc lặp, trợ lý riêng (Trợ lý), nhóm trợ lý (Team), (4) nhận lệnh và trả lời khách qua Telegram, Zalo, Messenger.

### Eve khác gì ChatGPT hay Claude dùng trên web?
Từ khoá: so sánh ChatGPT, Claude web, khác biệt, ưu điểm, dữ liệu riêng.
Eve không phải một AI mới. Eve là lớp ứng dụng chạy trên máy của người dùng, nối với các AI có sẵn (bằng tài khoản thuê bao hoặc khoá API). Khác biệt chính: dữ liệu (ghi chú, hội thoại, tệp) nằm trên máy người dùng chứ không ở máy chủ của nhà phát triển; một nơi dùng được nhiều AI; có bộ nhớ dài hạn dưới dạng ghi chú tự đọc lại được; có công cụ, nhắc hẹn, tự động hoá và kênh nhắn tin. Đổi lại người dùng phải tự cài đặt, sao lưu và cập nhật.

### Eve dành cho ai?
Từ khoá: đối tượng, ai nên dùng, người dùng mục tiêu, cá nhân, văn phòng nhỏ, bán hàng.
Eve phù hợp với: cá nhân muốn một trợ lý AI có trí nhớ riêng; người làm văn phòng hoặc doanh nghiệp nhỏ cần trợ lý, nhắc việc và bộ ghi chú chung của mình; người bán hàng, chăm sóc khách muốn bot trả lời tin nhắn trên Telegram, Zalo hoặc Messenger bằng tài liệu của mình; người làm IT muốn tự host và kiểm soát dữ liệu. Eve chưa phù hợp với ai không muốn tự cài đặt trên máy của mình hoặc cần dịch vụ có cam kết vận hành (SLA).

### Dữ liệu của người dùng nằm ở đâu? Nhà phát triển có thấy không?
Từ khoá: dữ liệu, riêng tư, quyền riêng tư, nhà phát triển có thấy không, máy chủ trung tâm.
Mỗi bản cài Eve độc lập và chỉ có một chủ sở hữu. Nhà phát triển không vận hành máy chủ trung tâm nhận dữ liệu, không có tài khoản chung và không gắn mã theo dõi hay thống kê sử dụng. Ghi chú, hội thoại, tệp và cấu hình nằm trên máy người dùng. Chỉ khi người dùng bật một dịch vụ (ví dụ gửi câu hỏi cho một AI, sao lưu lên Google Drive) thì dữ liệu liên quan mới đi tới dịch vụ đó. Chi tiết ở file 17.

### Eve có miễn phí không? Chi phí gồm những gì?
Từ khoá: giá, chi phí, miễn phí, trả phí, license, giấy phép, thuê bao, API key.
Phần mềm Eve miễn phí, mã nguồn mở theo giấy phép MIT. Chi phí phát sinh nằm ở bên ngoài Eve: (1) máy chạy Eve (máy ảo, máy nhà hoặc VPS thuê), (2) AI: gói thuê bao như Claude Pro/Max hoặc ChatGPT, hoặc khoá API trả theo mức dùng, hoặc chạy Ollama tại máy (cần phần cứng, không trả theo lượt), (3) tên miền và tài khoản Cloudflare nếu muốn địa chỉ riêng (tuỳ chọn), (4) dịch vụ lưu trữ nếu sao lưu lên đám mây (Google Drive, OneDrive thường có gói miễn phí giới hạn dung lượng). Giá cụ thể do nhà cung cấp quyết định và thay đổi theo thời gian: người dùng cần xem trang giá của nhà cung cấp.

### Giấy phép của Eve là gì?
Từ khoá: license, MIT, mã nguồn mở, bản quyền, thương mại.
Eve dùng giấy phép MIT (xem tệp LICENSE trong kho mã). Một số thành phần bên thứ ba giữ giấy phép riêng, liệt kê trong THIRD_PARTY_NOTICES.md của kho mã. Mã nguồn công khai tại https://github.com/trungnt-1987/Brain-Eve.

## Giai đoạn thử nghiệm

### Eve đã ổn định chưa? Có dùng cho dữ liệu quan trọng được không?
Từ khoá: thử nghiệm, ổn định, beta, 0.x, dữ liệu quan trọng, rủi ro.
Chưa. Eve đang ở giai đoạn thử nghiệm (các bản 0.x): giao diện, dữ liệu và cách cài vẫn đang thay đổi. Chưa nên dùng cho dữ liệu quan trọng và người dùng cần tự sao lưu dữ liệu của mình. Phần mềm cung cấp "nguyên trạng", không bảo hành (theo giấy phép MIT). Lỗi và góp ý gửi ở mục Issues của kho GitHub (không dán mật khẩu, khoá API hay dữ liệu riêng tư vào Issue).

### Eve đã có những phiên bản nào?
Từ khoá: lịch sử phiên bản, release, v0.0.0, v0.0.1, v0.0.2, v0.0.3, bản phát hành.
v0.0.0 (20/11/2026): bản đầu, nền tảng chat, nhiều Model, bộ nhớ Second Brain, MCP Hub, nhắc hẹn, kênh nhắn tin, Tự học mức 1. v0.0.1 (01/12/2026): bản phát hành có chữ ký đầu tiên, nhiều bộ não tách biệt, trình cập nhật. v0.0.2 (04/12/2026): giao diện và menu sắp xếp lại, thẻ ChatGPT đăng nhập bằng tài khoản, Zalo cá nhân nhiều tài khoản, chuông thông báo, WhatsApp. v0.0.3 (10/12/2026): bản đầu mở cho người thử nghiệm, bộ cài một lệnh, Trợ lý, Kỹ năng, Chatbot, Team, sao lưu đám mây, Giọng nói, ảnh, Tự học mức 2. v0.1.0 (kế tiếp sau v0.0.3, trước đây trong tài liệu dự án gọi là v0.0.4 hoặc v0.4.0): thêm Truy cập từ xa trên giao diện, trình cập nhật tự cập nhật, Claude Code và Zalo cá nhân có sẵn, đăng nhập bằng nút cho Zalo OA và Messenger, Messenger làm chatbot trả lời khách, trang Mức dùng, kết nối GitHub và các dòng mới ở menu "+" của chat. v0.1.1 và v0.1.2 (14/12/2026): sửa lỗi, kênh chọn Trợ lý trả lời, hai công tắc mới ở Tự học. v0.1.3: kết nối Google Workspace và Meta (Fanpage, Instagram, Threads). Chi tiết ở file 20.

## Tổng quan chức năng

### Eve có những chức năng chính nào?
Từ khoá: tính năng, chức năng, danh sách, tổng quan, Eve làm được gì.
Trò chuyện cùng Eve (nhiều Model, gửi tệp và ảnh, tạo ảnh, giọng nói); Second Brain và Tệp tin (ghi chú Markdown, đồ thị, lịch sử git); Dự án (tài liệu và hướng dẫn riêng); Nhiệm vụ và nhắc hẹn; Việc định kỳ; Tự học (Eve tự rút ký ức, có duyệt và hoàn tác); Kỹ năng (hướng dẫn cách làm việc); Trợ lý và Quy trình (trợ lý riêng, dây chuyền nhiều bước); Team (nhóm trợ lý cùng làm việc); Chatbot (bot trả lời khách trên Telegram, Zalo, Messenger, Instagram và bình luận Facebook, Threads); Kênh nhắn tin; Sao lưu và khôi phục; Công cụ và MCP; kết nối Google Workspace và Fanpage Facebook; Webhook; Thông báo; Kiểm tra bảo mật mã nguồn; Truy cập từ xa; Cập nhật bằng một nút.

### Eve chạy được trên hệ điều hành nào?
Từ khoá: hệ điều hành, Windows, macOS, Linux, Ubuntu, hỗ trợ.
Có hai bản. (1) Bản cho máy chủ và máy Linux: Ubuntu 24.04 và 26.04, kiến trúc amd64 hoặc arm64, chạy bằng Docker. (2) Từ v0.1.33, bản cho máy tính Windows: Windows 10 bản 22H2 hoặc Windows 11, 64 bit (x64), cài bằng tệp .exe, chạy như một phần mềm có cửa sổ riêng, không cần Docker hay máy ảo (xem file 03). Chưa hỗ trợ Windows Server, Windows trên chip ARM và macOS: người dùng các máy đó có thể chạy Ubuntu trong máy ảo (VMware, VirtualBox...) hoặc thuê VPS Ubuntu. Người dùng truy cập Eve bằng trình duyệt trên bất kỳ thiết bị nào, kể cả điện thoại (có thể cài như ứng dụng PWA).

### Eve có hỗ trợ tiếng Việt không?
Từ khoá: tiếng Việt, ngôn ngữ, English, giao diện, đa ngôn ngữ.
Có. Giao diện có tiếng Việt và English, đổi bằng nút VI/EN ở chân thanh bên hoặc Cài đặt > Hiển thị > Ngôn ngữ. Eve trả lời theo ngôn ngữ người dùng hỏi, tuỳ khả năng của Model đang dùng. Giọng đọc có sẵn giọng tiếng Việt.

### Eve có dùng được trên điện thoại không?
Từ khoá: điện thoại, mobile, PWA, ứng dụng, cài như app, Android, iPhone.
Có. Giao diện thích ứng với màn hình nhỏ (thanh dưới có 5 ô: Thêm, Dự án, Nhiệm vụ, Trò chuyện, Tổng quan; từ v0.1.29 mỗi màn hình được bố trí riêng cho điện thoại) và có thể "Cài Eve lên máy" như ứng dụng web (PWA). Micro và thông báo đẩy trên điện thoại cần trang HTTPS (ví dụ qua Truy cập từ xa hoặc Cloudflare Tunnel). Chi tiết ở file 05.
