# 06. Models AI: kết nối bộ não trả lời cho Eve

Trang Cài đặt hệ thống > Models AI (menu "Models AI"; tiếng Anh: AI Models): Eve dùng Model nào để trả lời, cách kết nối từng loại (đăng nhập gói thuê bao, khoá API, Ollama chạy tại máy, cổng tương thích), thứ tự dùng và dự phòng. Phiên bản áp dụng: v0.1.35. Từ khoá: Models, Model, khoá API, API key, Claude Code, ChatGPT, Anthropic, OpenAI, Gemini, Groq, DeepSeek, OpenRouter, Ollama, Thứ tự dùng, MAIN, dự phòng, Effort.

Lưu ý quan trọng khi tư vấn: Eve không tự có "trí tuệ", Eve cần ít nhất một Model đã kết nối. Người dùng thường đã có sẵn một gói thuê bao hoặc khoá API; hãy tôn trọng Model họ đang dùng, chỉ gợi ý chứ không chỉ định.

## Tổng quan

### Eve cần Model nào để hoạt động, có bắt buộc phải trả tiền không?
Từ khoá: Model là gì, cần Model nào, bắt buộc trả tiền, miễn phí, chưa kết nối Model, Model chưa được kết nối.
Eve là lớp ứng dụng (ghi nhớ, công cụ, kênh nhắn tin, sao lưu); phần "suy nghĩ" do Model AI bên ngoài hoặc chạy tại máy đảm nhiệm. Chưa kết nối Model nào thì Eve hiện "Model này chưa được kết nối" và chưa trả lời được. Eve miễn phí (MIT) nhưng Model có thể mất phí tuỳ nhà cung cấp: gói thuê bao (Claude, ChatGPT), khoá API tính theo lượng dùng, hoặc Ollama chạy tại máy (không phí dịch vụ, nhưng tốn phần cứng). Một số nhà cung cấp có gói miễn phí giới hạn do chính họ quy định.

### Trang Models có những thẻ nào?
Từ khoá: danh sách Model, 13 thẻ, Ollama Cloud, Muse, các nhà cung cấp, providers, thẻ Models.
Trang Models có 13 thẻ: Claude Code (gói thuê bao Claude), ChatGPT (đăng nhập tài khoản ChatGPT, chạy qua Codex), Anthropic API, OpenAI, OpenRouter, Google Gemini, Groq, Ollama Cloud (khoá API tại ollama.com), Muse (khoá API của Meta tại dev.meta.ai), DeepSeek, Ollama (Local) chạy tại máy, OpenAI Compatible và Anthropic Compatible (cổng tương thích do người dùng nhập địa chỉ). Mỗi thẻ có thể có nhiều tài khoản hoặc khoá (trừ Ollama (Local) và hai thẻ Compatible). Thẻ DeepSeek có thông báo dữ liệu được xử lý tại máy chủ ở Trung Quốc và người dùng phải xác nhận trước khi lưu khoá đầu tiên.

### Thứ tự dùng, Model chính (MAIN) và Model dự phòng là gì?
Từ khoá: Thứ tự dùng, MAIN, dự phòng, fallback, Model chính, hết hạn mức, đổi Model.
Trong Models AI, mục "Thứ tự dùng" xếp các thẻ: thẻ đầu là Model chính (MAIN) dùng cho cuộc trò chuyện mới; các thẻ sau là Model dự phòng khi MAIN lỗi, hết hạn mức hoặc bị từ chối. Mỗi cuộc trò chuyện còn tự chọn Model ở nút chọn Model dưới ô chat. Có mục Model cho việc nền (tóm tắt, tự học, sửa dấu câu giọng nói...) để dùng Model rẻ hơn cho việc phụ. Gợi ý: nếu có thể, kết nối ít nhất hai thẻ để có dự phòng, nhưng đó là lựa chọn của người dùng.

### Effort (mức suy nghĩ) là gì?
Từ khoá: Effort, mức suy nghĩ, thinking, chậm hay nhanh, chất lượng trả lời.
Với các Model hỗ trợ, nút Effort cạnh ô chat chọn mức "suy nghĩ" của Model: mức cao thường cho câu trả lời kỹ hơn nhưng chậm và có thể tốn hạn mức hơn. Hai thẻ Compatible không có Effort. Mặc định là đủ cho phần lớn việc hằng ngày.

### Xem Eve đã dùng bao nhiêu token ở đâu?
Từ khoá: Mức dùng, Usage, token, lượt trả lời, thống kê dùng, chi phí.
Cài đặt > Hệ thống > Mức dùng cho biết số token và số lượt trả lời theo ngày, tháng, năm, xem được theo Model, nhà cung cấp, trợ lý, cuộc trò chuyện hoặc nguồn. Trang đếm cả lượt chatbot khách, việc nền, từng bước của Quy trình và ảnh vẽ (ảnh chỉ đếm theo số ảnh). Chỉ có token, không có tiền vì Eve không giữ bảng giá; lượt Model không báo số token thì Eve ước tính và ghi "ước tính".

## Kết nối từng loại

### Kết nối Claude (Claude Code) bằng gói thuê bao thế nào?
Từ khoá: Claude Code, đăng nhập claude.ai, Claude Pro, Claude Max, Authorize, token dự phòng, setup-token.
Từ v0.1.0, Claude Code đã được đóng sẵn trong Eve, không cần cài thêm. Vào Models AI > thẻ Claude Code > Đăng nhập tài khoản > Đăng nhập claude.ai. Eve hiện nút Mở trang đăng nhập claude.ai; đăng nhập tài khoản Claude (gói Pro/Max), bấm Authorize, copy mã hiện ra dán vào ô "Dán mã trang claude.ai đưa" rồi bấm Đăng nhập. Eve kiểm tra bằng một câu thử rồi lưu; thẻ hiện email và gói. Link đăng nhập dùng được 15 phút; mã sai hoặc hết hạn thì bấm lại để lấy link mới.

### Claude Code cần "token dự phòng" không?
Từ khoá: token dự phòng, setup-token, Lấy token dự phòng, Để sau, phiên claude.ai hết hạn.
Không bắt buộc. Sau bước đăng nhập, Eve có thể mở thêm bước lấy token dài hạn (dùng khi phiên claude.ai hết hạn hoặc bị từ chối): bấm Authorize, copy mã, bấm Lấy token; token lưu mã hoá, hạn khoảng 1 năm. Bấm Để sau thì vẫn dùng được; muốn lấy sau thì dùng menu ⋯ của tài khoản > Lấy token dự phòng. Từ v0.1.0 Eve không còn hiện thông báo nhắc thiếu token dự phòng. Ngoài ra có cách cứu hộ: chạy claude setup-token trên máy khác và dán token vào ô "Hoặc dán token làm ở máy khác" (không dán token vào khung chat).

### Dùng Claude Code có bị giới hạn công cụ không và điều khoản thuê bao ra sao?
Từ khoá: Claude Code công cụ, điều khoản Claude, thuê bao cá nhân, dùng cho nhiều người, Claude plan terms.
Eve gọi công cụ của Eve cho Claude Code qua một MCP nội bộ, theo mức quyền của cuộc trò chuyện. Phiên đăng nhập claude.ai được lưu trong dữ liệu của Eve ở dạng tệp của chính Claude Code (Eve không mã hoá riêng thư mục này) và bản sao lưu của Eve không chứa thư mục đó; xoá tài khoản hoặc bấm Ngắt kết nối thì thư mục bị xoá. Về điều khoản: gói Claude thuê bao là của cá nhân; nên dùng cho chính chủ tài khoản và khi phục vụ nhiều người khác (ví dụ chatbot cho khách) hãy xem điều khoản của Anthropic hoặc dùng khoá API riêng. Đây là nhận định thận trọng, người dùng tự kiểm tra điều khoản hiện hành.

### Kết nối ChatGPT thế nào, có lưu ý gì?
Từ khoá: ChatGPT, đăng nhập ChatGPT, Codex, mã thiết bị, gói Free, tạo ảnh, ChatGPT Plus.
Vào Models AI > thẻ ChatGPT và đăng nhập (bằng mã thiết bị hoặc trình duyệt). Từ v0.0.3, câu trả lời của thẻ này chạy qua chương trình Codex của OpenAI có sẵn trong Eve, nên Eve dùng được công cụ, ghi nhớ dự án, Trợ lý và Team. Codex chỉ đóng vai bộ não: không tự chạy lệnh hay sửa tệp trên máy chủ. Đây là cách đăng nhập chưa chính thức, tuỳ chính sách của OpenAI có thể thay đổi. Tài khoản gói Free có thể bị từ chối khi tạo ảnh; tạo ảnh và Nói thành chữ dùng tài khoản ChatGPT này.

### Dùng khoá API (Anthropic, OpenAI, Gemini, Groq, DeepSeek, OpenRouter) thì làm thế nào?
Từ khoá: khoá API, API key, dán khoá, Lưu khoá, trả theo lượng dùng, nhà cung cấp lấy khoá.
Vào Models AI, chọn thẻ nhà cung cấp, dán khoá API, bấm lưu; khoá được mã hoá trong kho bí mật của Eve và có hiệu lực ngay, không cần khởi động lại. Lấy khoá ở: Anthropic Console (API Keys), platform.openai.com (API keys), openrouter.ai (Keys), Google AI Studio (Get API key), console.groq.com (API Keys), platform.deepseek.com (API keys). Khoá API tính tiền theo lượng dùng (trừ khi nhà cung cấp có gói miễn phí): nên đặt hạn mức chi tiêu ở phía nhà cung cấp. Không dán khoá vào khung chat. Có thể thêm nhiều khoá cho một thẻ, nhưng mỗi khoá chỉ có một lần trên cùng thẻ (Eve báo "Key này đã có trên thẻ"); thẻ khác vẫn dùng được khoá đó.

### Ollama (chạy Model tại máy, offline) dùng khi nào và cấu hình ra sao?
Từ khoá: Ollama, offline, chạy tại máy, GPU, riêng tư, qwen3, địa chỉ 11434, không gửi dữ liệu ra ngoài.
Ollama chạy Model ngay trên máy của bạn hoặc máy trong mạng nội bộ, dữ liệu không rời khỏi mạng đó. Cần phần cứng đủ: tối thiểu Model 3–4B chạy CPU được nhưng chậm; khuyến nghị GPU 12–16 GB VRAM cho Model 8–14B; GPU 24 GB cho khoảng 30B. Trên máy chạy Ollama, đặt OLLAMA_HOST để cho phép máy Eve gọi vào, tải Model (ví dụ ollama pull qwen3:8b), chỉ cho phép địa chỉ máy Eve vào cổng 11434 (Ollama không có xác thực). Trong Eve: thẻ Ollama (offline), kiểm tra địa chỉ (Eve đã điền sẵn địa chỉ dò được) rồi bấm Kết nối. Khi Ollama không trả lời, Eve hỏi có chuyển tạm sang Model đám mây không; chọn Không thì giữ nguyên ở Ollama. Model chạy chậm vẫn được viết hết câu trả lời (tối đa 1 giờ); Eve chỉ dừng khi Model im lặng quá 5 phút.

### OpenAI Compatible và Anthropic Compatible dùng để làm gì?
Từ khoá: OpenAI Compatible, Anthropic Compatible, cổng tương thích, LM Studio, vLLM, gateway, địa chỉ tuỳ chỉnh.
Hai thẻ này cho nối Eve với dịch vụ hoặc máy chủ tự chọn nói cùng "ngôn ngữ" giao tiếp với OpenAI hoặc Anthropic (ví dụ máy chủ nội bộ, cổng trung gian của công ty). Nhập địa chỉ (endpoint) và khoá nếu có (thẻ OpenAI Compatible cho phép để trống khoá, phù hợp cổng trong mạng LAN). Hai thẻ này chỉ có một cấu hình mỗi thẻ và không có Effort. Chỉ dùng cổng mà bạn tin cậy vì mọi nội dung hội thoại đi qua đó.

### Dữ liệu của tôi đi đâu khi dùng từng loại Model?
Từ khoá: quyền riêng tư Model, dữ liệu gửi đi đâu, DeepSeek Trung Quốc, dữ liệu đám mây, offline.
Khi dùng Model đám mây (Claude, ChatGPT, API...), nội dung câu hỏi, tài liệu và ghi nhớ đưa vào lời nhắc được gửi tới nhà cung cấp đó và chịu chính sách của họ. Eve không gửi toàn bộ Second Brain, chỉ phần cần cho câu trả lời. DeepSeek xử lý dữ liệu ở Trung Quốc. Ollama và cổng nội bộ giữ dữ liệu trong mạng của bạn. Dữ liệu và khoá của Eve nằm trên máy của chính bạn.

## Gợi ý lựa chọn (chỉ để tham khảo)

### Tôi nên chọn Model nào cho Eve?
Từ khoá: chọn Model, nên dùng Model nào, so sánh Model, gợi ý Model, Model nào rẻ, Model nào riêng tư.
Chatbot chỉ gợi ý, không chỉ định; người dùng đã có gói hoặc khoá nào thì ưu tiên dùng cái đó. Gợi ý theo nhu cầu: đã có gói Claude Pro/Max: thẻ Claude Code, dùng hạn mức gói sẵn có. Đã có ChatGPT Plus: thẻ ChatGPT, có thêm tạo ảnh và giọng nói. Muốn trả theo lượng dùng, linh hoạt nhiều dịch vụ: khoá API Anthropic/OpenAI/OpenRouter. Cần rẻ hoặc có hạn mức miễn phí để thử: Google Gemini hoặc Groq (kiểm tra điều kiện hiện hành của nhà cung cấp). Ưu tiên riêng tư tuyệt đối: Ollama tại máy. Hỏi ngược trước khi gợi ý: Bạn đã có gói hoặc khoá nào chưa? Ngân sách hằng tháng? Dữ liệu có nhạy cảm không? Có GPU không?

### Bảng so sánh nhanh các cách kết nối Model
Từ khoá: bảng so sánh Model, ưu nhược điểm Model, chi phí Model, so sánh Claude ChatGPT Ollama.
Claude Code (gói Claude): chi phí cố định theo gói, hạn mức theo gói, đăng nhập 2 bước, có công cụ qua MCP; ràng buộc điều khoản thuê bao cá nhân.
ChatGPT (gói ChatGPT): chi phí theo gói, dùng được tạo ảnh và giọng nói, công cụ qua Codex; cách đăng nhập chưa chính thức, gói Free hạn chế.
Khoá API (Anthropic, OpenAI, Gemini, Groq, DeepSeek, OpenRouter): trả theo lượng dùng, ổn định cho dùng nhiều và nhiều người, cần quản lý hạn mức; dữ liệu qua nhà cung cấp.
Ollama: không phí dịch vụ, riêng tư; cần GPU, chất lượng tuỳ Model nhỏ hay lớn, ít công cụ hơn.
Compatible: linh hoạt với hạ tầng riêng; người dùng tự chịu trách nhiệm địa chỉ và độ tin cậy.

### Chatbot cho khách (Telegram, Zalo) nên dùng Model nào?
Từ khoá: Model cho chatbot, chatbot khách hàng, chi phí chatbot, nhiều người dùng chung.
Chatbot có thể dùng Model riêng được chọn trong cấu hình Trợ lý của chatbot. Vì nhiều khách dùng cùng lúc, thường hợp lý khi dùng khoá API (tính theo lượng dùng, tách bạch) thay vì gói thuê bao cá nhân; có thể chọn Model nhẹ, rẻ cho câu hỏi đơn giản. Đây chỉ là gợi ý; người dùng quyết định theo ngân sách và điều khoản của nhà cung cấp.

## Xử lý sự cố Model

### Eve báo lỗi khi gọi Model (hết hạn mức, token hết hạn, từ chối)?
Từ khoá: lỗi Model, hết hạn mức, rate limit, token hết hạn, đăng nhập lại Claude, đổi sang dự phòng.
Kiểm tra thẻ ở Models AI xem tài khoản còn hợp lệ không (Claude: đăng nhập lại hoặc lấy token mới ở menu ⋯; ChatGPT: đăng nhập lại; khoá API: kiểm tra khoá còn hiệu lực và còn hạn mức ở phía nhà cung cấp). Nếu có thẻ dự phòng trong Thứ tự dùng, Eve có thể chuyển sang thẻ đó. Với Claude Code, từ 7 ngày trước khi token hết hạn, chuông thông báo của Eve báo mỗi ngày một lần.

### Chọn Model nào để Eve đọc ảnh, tạo ảnh, nói thành chữ?
Từ khoá: đọc ảnh, tạo ảnh, vẽ ảnh, nói thành chữ, giọng nói, Model không xem được ảnh.
Model không xem được ảnh (một số Model chạy tại máy, DeepSeek, Groq) sẽ nhận mô tả ảnh do thẻ khác đã kết nối xem hộ (thẻ chính, ChatGPT hoặc Claude Code); không thẻ nào xem được thì Eve nói rõ là không xem được. Tạo ảnh cần tài khoản ChatGPT đăng nhập ở Models AI (gói Free có thể bị từ chối). Nói thành chữ dùng ChatGPT, OpenAI, Groq hoặc Gemini đã kết nối và cần trang HTTPS.
