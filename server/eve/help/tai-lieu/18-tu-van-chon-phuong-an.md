# 18. Tư vấn chọn phương án phù hợp

Bộ câu hỏi ngược và bảng gợi ý để chatbot giúp người dùng chọn cách cài, cách truy cập, Model, kênh, sao lưu. Phiên bản áp dụng: v0.1.11. Từ khoá: tư vấn, nên chọn, so sánh, phù hợp, Nếu bạn là, hỏi ngược, gợi ý, lựa chọn, nên dùng cách nào.

NGUYÊN TẮC TƯ VẤN: luôn tôn trọng quyết định của người dùng và các Model họ đang có và đang dùng. Chỉ gợi ý để tham khảo kèm lý do, không chỉ định, không ép đổi. Hỏi 3 đến 5 câu ngược trước khi gợi ý. Nói rõ ưu và nhược. Không hứa tính năng chưa có.

## Cài đặt và nơi chạy

### Nên cài Eve ở đâu: máy tính cá nhân, máy ảo hay VPS?
Từ khoá: cài ở đâu, VPS hay máy nhà, máy ảo, Raspberry, so sánh nơi cài, chạy 24/7.
Hỏi ngược: Bạn muốn Eve chạy 24/7 hay chỉ khi bật máy? Bạn cần truy cập từ ngoài nhà không? Bạn có máy Linux hoặc biết dùng máy ảo chưa? Dữ liệu có nhạy cảm đến mức muốn giữ hoàn toàn trong nhà không?
Gợi ý: Nếu bạn muốn dùng 24/7 và truy cập từ điện thoại thì VPS Ubuntu có 2 GB RAM trở lên (khuyến nghị 2 CPU, 4 GB RAM, 40 GB đĩa) thường tiện. Nếu bạn ưu tiên dữ liệu ở nhà thì máy ảo hoặc máy Linux trong nhà là hợp lý. Nếu chỉ thử thì máy ảo trên máy tính cá nhân là đủ. Eve cần Ubuntu 24.04 hoặc 26.04 (amd64 hoặc arm64), 2 GB RAM tối thiểu, 10 GB đĩa trống.

### Nên chọn "Chỉ máy này" hay "Mạng nội bộ" khi cài?
Từ khoá: Chỉ máy này, LAN, 127.0.0.1, chọn bind, mạng nội bộ, truy cập từ máy khác.
Hỏi ngược: Bạn sẽ dùng Eve ngay trên máy cài hay từ máy khác? Mạng nội bộ có đáng tin cậy không? Bạn có định dùng Truy cập từ xa (Cloudflare) không?
Nếu bạn là người dùng một mình trên máy cài hoặc dùng qua đường hầm SSH hay Truy cập từ xa, "Chỉ máy này" an toàn nhất (phải chọn lựa chọn 2 khi cài, vì mặc định của bộ cài là Mạng LAN). Nếu bạn cần mở từ máy tính khác trong nhà hoặc văn phòng, "Mạng nội bộ" (mặc định) tiện hơn, Eve vẫn luôn đòi đăng nhập, nhưng dữ liệu đi bằng HTTP không mã hoá, nên chỉ dùng ở mạng tin cậy. Bạn có thể đổi sau (EVE_WEB_BIND trong .env).

## Truy cập từ xa

### Nên truy cập từ xa bằng cách nào?
Từ khoá: chọn truy cập từ xa, trycloudflare hay tên miền, SSH hay Cloudflare, VPN.
Nếu bạn chỉ thử hoặc dùng thỉnh thoảng, không có tên miền: kiểu Nhanh (trycloudflare) vì bật một nút, có HTTPS, nhưng địa chỉ đổi mỗi lần khởi động lại. Nếu bạn dùng hằng ngày, dùng điện thoại, hoặc kết nối Messenger, Zalo OA: kiểu Tên miền riêng vì địa chỉ cố định (cần tài khoản Cloudflare và tên miền). Nếu bạn có sẵn VPN và quen dùng: VPN hoặc SSH tunnel không phải mở gì ra internet. Hỏi ngược: Bạn có tên miền chưa? Dùng điện thoại không? Có nhu cầu micro hoặc thông báo đẩy không (cần HTTPS)?

## Models

### Chọn Model nào để bắt đầu?
Từ khoá: chọn Model, Model đầu tiên, nên dùng Claude hay ChatGPT, Ollama, ngân sách.
Hãy hỏi người dùng trước: Bạn đã có gói hoặc khoá nào chưa (Claude, ChatGPT, API)? Ngân sách mỗi tháng? Dữ liệu có nhạy cảm không? Máy có GPU không?
Nếu bạn đã có gói Claude Pro/Max: thẻ Claude Code. Nếu bạn đã có ChatGPT Plus: thẻ ChatGPT (kèm tạo ảnh, giọng nói). Nếu muốn trả theo lượng dùng: khoá API Anthropic, OpenAI hoặc OpenRouter. Nếu muốn thử rẻ: Gemini hoặc Groq (xem điều kiện hiện hành). Nếu cần riêng tư tuyệt đối: Ollama tại máy hoặc trong mạng (cần phần cứng). Luôn tôn trọng Model người dùng đang có; kết nối thêm một thẻ dự phòng là tuỳ chọn.

### Nên dùng một Model hay nhiều Model?
Từ khoá: nhiều Model, dự phòng, Thứ tự dùng, Model nền, hết hạn mức.
Một Model là đơn giản nhất. Nếu bạn hay chạm hạn mức hoặc muốn tiết kiệm: thêm một thẻ dự phòng trong Thứ tự dùng và chọn Model rẻ cho việc nền (tóm tắt, tự học). Nếu bạn dùng chatbot cho khách: cân nhắc khoá API riêng để chi phí tách bạch. Hỏi ngược: Bạn gặp lỗi hết hạn mức thường không? Muốn dùng Model nào cho việc phụ?

## Kênh và chatbot

### Nên dùng kênh nhắn tin nào để nói chuyện với Eve?
Từ khoá: kênh nào dễ nhất, Telegram hay Zalo, Messenger, WhatsApp, chọn kênh.
Nếu bạn muốn dễ nhất: Telegram (không cần tên miền, tạo bot bằng @BotFather). Nếu bạn dùng Zalo hằng ngày: Zalo cá nhân (dùng tài khoản phụ, có rủi ro khoá tài khoản). Nếu bạn có Page Facebook và HTTPS: Messenger. Zalo OA cần OA đã xác thực. WhatsApp cần Meta App và số WhatsApp Business. Hỏi ngược: Bạn dùng ứng dụng nào nhiều nhất? Bạn có tên miền và HTTPS chưa? Bạn có tài khoản phụ cho Zalo không?

### Tôi muốn bot trả lời khách thì chọn gì?
Từ khoá: chatbot khách hàng chọn kênh, Telegram hay Zalo cho khách, mức quyền bot, bắt đầu chatbot.
Chatbot hỗ trợ Telegram, Zalo cá nhân và Messenger (Messenger từ v0.1.0, chưa thử với Page thật). Hỏi ngược: Khách của bạn dùng Zalo, Telegram hay Messenger? Bot chỉ hỏi đáp hay cần ghi đơn? Có tài khoản Zalo phụ không? Với Messenger: có Page Facebook riêng cho khách, ứng dụng Meta và Eve truy cập được từ internet không? Gợi ý bắt đầu: tạo Cộng sự với vai trò rõ, nạp tài liệu (bảng giá, chính sách), tạo bot ở mức Đọc tài liệu, dùng Thử và Bot bí vài ngày, chọn A.I. soạn tôi duyệt trước khi cho tự trả lời; chỉ nâng quyền khi cần. Từ v0.1.3 Chatbot còn nhận bình luận Facebook, tin nhắn và bình luận Instagram, bình luận Threads (tệp 24); nên để bình luận ở mức Chỉ hiện trong Hộp thư lúc đầu. Nếu khách chủ yếu dùng Messenger: chatbot Messenger có, nhưng bot chỉ trả lời tin nhắn riêng trong 24 giờ sau tin cuối của khách và, khi ứng dụng Meta chưa được duyệt pages_messaging, chỉ người trong nhóm của ứng dụng nhận được trả lời.

## Sao lưu và dữ liệu

### Nên sao lưu theo cách nào?
Từ khoá: chọn cách sao lưu, Google Drive hay GitHub, sao lưu thủ công hay tự động, an toàn dữ liệu.
Hỏi ngược: Dữ liệu quan trọng đến mức nào? Bạn có tài khoản Google không? Bạn có ngại thao tác tạo ứng dụng Google Cloud không? Gợi ý: tối thiểu bật sao lưu tự động trên máy và cất Tệp khoá khôi phục. Nếu quan trọng, thêm sao lưu mã hoá lên Google Drive (cần tạo Client ID Google một lần). Nếu chỉ cần ghi chú an toàn và đồng bộ nhiều máy, thêm đồng bộ GitHub repo Private. Không có lựa chọn nào thay được việc cất Tệp khoá khôi phục.

## Chức năng nâng cao

### Khi nào dùng Dự án, Cộng sự, Quy trình, Team, Việc định kỳ?
Từ khoá: chọn Dự án hay Cộng sự, Team hay Quy trình, việc định kỳ hay nhắc hẹn, chức năng nào.
Gợi ý ngắn: gom tài liệu và hướng dẫn cho một việc: Dự án. Một trợ lý có vai trò riêng, cũng để làm chatbot: Cộng sự. Dây chuyền nhiều bước cố định: Quy trình. Nhiều vai cùng bàn và duyệt: Team. Việc lặp định kỳ do Eve tự làm: Việc định kỳ (bắt đầu ở chế độ Đề xuất). Nhắc một việc theo giờ: nhắc hẹn ở Nhiệm vụ > Eve làm. Hỏi ngược: Việc này lặp lại hay một lần? Bạn muốn tự duyệt hay Eve tự làm? Có gửi gì ra ngoài không?
