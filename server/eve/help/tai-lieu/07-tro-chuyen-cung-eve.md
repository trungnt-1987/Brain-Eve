# 07. Trò chuyện cùng Eve

Cách hỏi Eve trong ứng dụng: màn hình Trò chuyện, gửi tệp và ảnh, tạo ảnh, nói bằng micro, nghe đọc to, quyền công cụ, hoàn tác thay đổi. Phiên bản áp dụng: v0.1.35. Từ khoá: Trò chuyện, chat, Cuộc trò chuyện mới, đính kèm file, tạo ảnh, micro, đọc to, Hoàn tác, quyền công cụ, An toàn, Toàn quyền, Chỉ đọc, Tắt công cụ.

## Màn hình Trò chuyện

### Màn hình Trò chuyện có những phần nào?
Từ khoá: màn hình chat, giao diện trò chuyện, danh sách bên trái, khung phải, ô Nhắn cho Eve.
Bên trái là danh sách cuộc trò chuyện (nút Cuộc trò chuyện mới, ô Tìm trong lịch sử, nhóm Đã ghim, Chưa đọc, Hôm nay, Hôm qua, 7 ngày qua...). Giữa là tin nhắn, ô Nhắn cho Eve, nút chọn Model, mức suy nghĩ (Effort), nút Gửi hoặc Dừng. Bên phải là khung Thông tin cuộc trò chuyện: Ký ức đang dùng (ghi chú Eve đã đọc cho câu trả lời gần nhất), Kỹ năng đang dùng, Công cụ và Quyền công cụ. Hai khung bên ẩn hiện và kéo đổi độ rộng được. Phím tắt: Alt+N tạo cuộc trò chuyện mới, ? hiện danh sách phím tắt.

### Cách gửi, dừng, sửa, tìm lại và quản lý cuộc trò chuyện?
Từ khoá: gửi tin, Enter, Shift Enter, Dừng, sửa câu hỏi, ghim, đổi tên, xuất, lưu trữ, xoá, tìm trong lịch sử.
Gõ rồi bấm Enter để gửi (Shift+Enter xuống dòng). Bấm Dừng để ngắt câu trả lời đang viết, cả khi một công cụ đang chạy: Eve dừng chờ nó ngay và ghi dưới câu trả lời rằng nó có thể đã chạy xong; Eve không tự chạy lại. Sửa câu đã gửi: rê chuột vào tin > Sửa > Gửi lại (câu trả lời và các tin sau đó bị xoá). Ghim, đổi tên, chuyển vào dự án, xuất, lưu trữ hoặc xoá: menu "..." của cuộc trò chuyện ở danh sách bên trái. Tìm lại cuộc cũ: ô Tìm trong lịch sử (tìm cả nội dung). Với thẻ ChatGPT, có thể gõ thêm khi Eve đang trả lời để câu đó đi vào câu trả lời đang chạy.

### Cuộc trò chuyện dài có bị mất ngữ cảnh không?
Từ khoá: ngữ cảnh dài, tóm tắt phần cũ, giới hạn token, hội thoại dài, chi phí.
Cuộc trò chuyện dài được Eve tự tóm tắt phần cũ ("Đang tóm tắt phần trò chuyện cũ…") để vừa với Model và giới hạn chi phí. Mặc định mỗi lượt gửi tối đa khoảng 100.000 token lịch sử (người quản trị đổi được). Muốn Eve nhớ lâu thì nhờ Eve "hãy nhớ…" (ghi nhớ trong dự án) hoặc lưu thành ghi chú Second Brain.

## Tệp, ảnh, giọng nói

### Gửi kèm tệp hoặc ảnh cho Eve đọc thế nào?
Từ khoá: đính kèm file, gửi ảnh, PDF, Word, Excel, dán ảnh chụp màn hình, giới hạn tệp, Đã đọc.
Bấm "+" cạnh ô nhắn > Đính kèm file (Ctrl+U), kéo thả vào ô nhắn hoặc dán (Ctrl+V). Tệp nhận: PDF, Word (.docx), Excel (.xlsx), TXT, MD, CSV, tối đa 5 tệp một câu hỏi; chờ tệp hiện "Đã đọc" rồi gửi. Ảnh nhận: JPG, PNG, WebP, GIF, tối đa 4 ảnh một câu hỏi. Mỗi tệp hoặc ảnh tối đa 20 MB (tệp lớn hơn bị từ chối với dòng "Tệp quá lớn."); chờ "Ảnh đã sẵn sàng" rồi gửi. Ảnh được làm sạch (bỏ vị trí và thông tin máy chụp) và thu nhỏ trước khi dùng. Tệp đính kèm giữ trên máy chủ 3 ngày rồi tự xoá.

### Làm sao lưu một tệp vào bộ não để hỏi lại sau?
Từ khoá: lưu vào bộ não, ingest, lưu nguồn, sources, wiki, ghi vào bộ não, hỏi lại kiến thức.
Gửi kèm tệp và viết rõ "lưu vào nguồn" (hoặc "ghi vào bộ não", "ingest"). Eve chép nội dung vào thư mục sources/ của Second Brain rồi viết trang tóm tắt trong wiki/; dòng "Đã lưu nguồn …" có nút Hoàn tác. Sau đó hỏi bình thường, Eve tự tìm trong wiki/ và sources/. Với tài liệu cố định dùng cho một công việc, có thể thêm vào Tài liệu của Dự án thay vì sources.

### Tạo ảnh bằng Eve làm thế nào?
Từ khoá: tạo ảnh, vẽ ảnh, Khung ảnh, Chất lượng, 30 ảnh mỗi ngày, ChatGPT tạo ảnh.
Bấm "+" > Tạo ảnh > mô tả ảnh, chọn Khung ảnh (Vuông, Ngang, Dọc) và Chất lượng (Thấp, Vừa, Cao) > Tạo ảnh; hoặc nói trong chat "vẽ giúp…". Cần tài khoản ChatGPT đã đăng nhập ở Models AI; gói Free có thể bị từ chối. Mỗi bộ não tạo tối đa 30 ảnh mỗi ngày (đổi ở Cài đặt hệ thống > Tạo ảnh, 0 là tắt). Ảnh lưu trong bộ não ở attachments/ và có trong bản sao lưu; ảnh cũ hơn 30 ngày hoặc khi vượt 300 MB mỗi bộ não có thể bị dọn.

### Nói bằng micro và nghe Eve đọc to thế nào?
Từ khoá: micro, nói thành chữ, đọc to, giọng đọc, FPT.AI, Piper, HTTPS micro.
Nút micro cạnh nút gửi: nói (tối đa 5 phút), bấm lần nữa để dừng; chữ hiện trong ô chat để đọc lại rồi mới gửi. Cần trang HTTPS, cho phép micro và một tài khoản ChatGPT, OpenAI, Groq hoặc Gemini đã kết nối ở Models AI (Eve thử lần lượt, dịch vụ nào đã kết nối). Nghe câu trả lời: nút Đọc to dưới câu trả lời; giọng chọn ở Cài đặt hệ thống > Giọng nói (giọng của trình duyệt, FPT.AI cần khoá API, hoặc Piper chạy trong máy chủ). Có tuỳ chọn tự đọc câu trả lời mới và chỉnh tốc độ đọc.

## Công cụ và quyền

### Mức quyền công cụ của Eve trong chat gồm những gì?
Từ khoá: quyền công cụ, Chỉ đọc, An toàn, Toàn quyền, Tắt công cụ, cho phép lần này, Hoàn tác, toàn quyền mặc định, mức mặc định.
Bốn mức: Tắt công cụ (chỉ trả lời chữ); Chỉ đọc (chỉ công cụ đọc dữ liệu); An toàn (đọc; tạo mới ghi chú, việc, nhắc hẹn; tạo và sửa tệp trong thư mục làm việc đã ghim, trang wiki, ghi nhớ, trợ lý, kỹ năng, quy trình, việc lặp, team, Lịch và tệp Google đã kết nối; không sửa hay xoá ghi chú có sẵn, không gửi tin, gửi thư hay đăng bài; phần lớn thay đổi trong bộ não và thư mục đã ghim có nút Hoàn tác); Toàn quyền là mặc định của cuộc trò chuyện mới: mọi công cụ đang bật chạy ngay, kể cả sửa, xoá và gửi ra ngoài, không hiện hộp hỏi. Muốn Eve không sửa hay xoá ghi chú có sẵn và không gửi tin, gửi thư, đăng bài thì chọn An toàn ở khung bên: công cụ mức Toàn quyền khi đó không dùng được và Eve trả lời là không có công cụ. Muốn Eve không thay đổi gì thì chọn Chỉ đọc. Mức của từng công cụ xem và đổi ở Cài đặt > Hệ thống > Công cụ. Ở các mức khác, khi cần xác nhận (ví dụ công cụ gửi dữ liệu ra ngoài sau khi Eve đã đọc trang web hay tệp) Eve hiện hộp "Cho phép Eve chạy …?" với Cho phép lần này hoặc Từ chối; nên đọc kỹ tên công cụ và nội dung trong hộp. Quyền chọn ở khung bên chỉ áp dụng cho cuộc trò chuyện đang mở; mở cuộc khác thì trở lại mức mặc định là Toàn quyền (hoặc mức của Dự án, nếu cuộc đó thuộc Dự án có đặt mức riêng). Dự án không đặt được mức Toàn quyền (từ v0.1.2, dự án đang đặt được đưa về mặc định): chọn trong từng cuộc trò chuyện. Người quản trị có thể giới hạn thêm trên máy chủ.

### Eve có thể bị "lừa" bởi nội dung trong tệp hoặc trang web không?
Từ khoá: prompt injection, tệp độc hại, nội dung bên thứ ba, an toàn khi đọc web, hỏi lại trước khi chạy.
Eve coi nội dung tệp đính kèm, trang web và thư mục sources/ là dữ liệu của bên thứ ba, không phải lệnh. Sau khi đọc chúng, các công cụ gửi dữ liệu ra ngoài và công cụ để lại việc chạy sau đều hỏi lại trước khi chạy. Riêng cuộc trò chuyện đang ở quyền Toàn quyền thì không còn lớp hỏi này (trừ gửi, đăng, sửa, xoá qua Google và Meta, vẫn phải được chủ đồng ý): một câu lệnh cài trong trang web hay tệp có thể khiến Eve sửa, xoá hoặc gửi dữ liệu đi, nên chỉ chọn Toàn quyền cho việc và nguồn tin cậy. Eve cũng không tải hình ảnh từ địa chỉ bên ngoài trong câu trả lời để không lộ địa chỉ IP của người dùng. Không có hệ thống nào tuyệt đối an toàn: chỉ cho Eve đọc nguồn tin cậy và dùng mức quyền thấp nhất đủ dùng.

### Nút "+" cạnh ô nhắn có những gì?
Từ khoá: nút +, menu cộng, Sắp có, Chọn ghi chú trong bộ não, Kết nối, tính năng chưa có.
Nút "+" có 11 dòng: Đính kèm file, Tạo ảnh, Ghim thư mục làm việc, Repository GitHub, Hoàn tác thay đổi của Eve, Chọn ghi chú trong bộ não (gắn một ghi chú vào câu hỏi đầu), Lệnh và kỹ năng, Kết nối, Gọi trợ lý hoặc quy trình, Gợi ý câu tiếp theo và Kế hoạch việc dài. Gợi ý câu tiếp theo (Tab để dùng, chỉ dùng Model nhẹ) và Kế hoạch việc dài là hai công tắc, nhớ theo trình duyệt. Ghim thư mục làm việc cho Eve liệt kê, đọc, tạo và sửa tệp văn bản (tối đa 1 MB mỗi tệp, không chạy lệnh) trong một thư mục: bộ cài và trình cập nhật đã tạo sẵn thư mục chung volumes/work nên không phải sửa .env (bản cài máy cá nhân Linux dùng thư mục Eve trong thư mục home của người dùng thay cho nó); hộp chọn thư mục có nút "Thư mục mới" để tạo thư mục con. Mỗi lần Eve ghi đều lưu bản cũ để Hoàn tác thay đổi của Eve (không trả được nếu tệp đã bị sửa sau đó). Repository GitHub cho Eve đọc (chỉ đọc, không ghi gì lên GitHub) một repository đã nối ở Kết nối > GitHub. Dòng nào còn mờ ghi "Sắp có" là chưa dùng được ở màn hình đó; chatbot không được hứa ngày phát hành. Xem tệp 20 về các mục sắp có.

### Lệnh /plan và /goal trong chat là gì?
Từ khoá: /plan, /goal, lệnh gạch chéo, kế hoạch, mục tiêu, làm tiếp tự động, Tắt mục tiêu.
Gõ "/" ở đầu ô nhập để mở danh sách lệnh. /plan kèm việc cần làm là một lượt chỉ đọc: các công cụ ghi không được đưa cho Model, Eve đưa ra kế hoạch ngắn và hỏi có làm theo không; đồng ý ở tin sau thì Eve mới làm thật. /goal kèm mục tiêu cụ thể: Eve làm từng vòng, tối đa 5 vòng, tự kiểm tra xem đã đạt chưa rồi mới làm tiếp (đúng quyền đã cấp); Model chỉ đề xuất xong hay chưa, việc chạy tiếp do Eve quyết. Dừng khi đạt, bị chặn, cần hỏi chủ, hai vòng thiếu y hệt nhau hoặc hết vòng. Thanh phía trên ô nhập có nút "Tắt mục tiêu" (/goal clear cũng tắt); vòng tự động chỉ chạy khi cuộc trò chuyện đó đang mở.

### Nhờ Eve soạn một văn bản rồi tạo Google Doc thế nào?
Từ khoá: Google Doc, tạo Google Doc, soạn văn bản, thư mời, đơn, mô tả công việc, JD, báo cáo, công văn, link tài liệu, Google Drive, Sao chép link.
Nhờ Eve soạn nội dung (thư, đơn, mô tả công việc, báo cáo, công văn) rồi nói "tạo Google Doc". Eve dùng công cụ document_create: dựng văn bản theo mẫu (mặc định, thư, đơn, mô tả công việc, báo cáo, công văn) và tạo một Google Doc trong thư mục "Eve" của Google Drive của chính người dùng. Mặc định ai có link chỉ xem được, không sửa được; muốn để riêng thì nói "để riêng tư". Dưới câu trả lời có dòng "Đã tạo Google Doc «…»" với nút Mở Google Doc và Sao chép link. Muốn sửa văn bản, nhờ Eve sửa rồi tạo bản mới. Điều kiện: đã nối Google Workspace và bật Google Drive ở Kết nối MCP > Đang kết nối > Google Workspace. Chưa nối thì Eve nhắc một lần ngay trong câu trả lời và chỉ đường nối. Ảnh trong nội dung chưa được đưa vào Google Doc; bảng có thể lệch nhẹ nên mở tài liệu để chỉnh nếu cần. Công cụ này ở mức An toàn nên chạy không hỏi, kể cả khi tài liệu được chia sẻ bằng link; muốn chắc thì nói "để riêng tư". Mỗi giờ tạo tối đa 20 tài liệu. Trong Chat, sau khi Eve đọc nội dung từ bên ngoài (trang web, thư) thì Eve hỏi chủ trước khi tạo. Trong Team, Trợ lý cũng dùng được công cụ này; Team ở chế độ hỏi thì hỏi chủ, Team ở chế độ tự động thì chạy luôn và chỉ ghi nhận.

### Biến câu trả lời thành ghi chú hoặc việc cần làm thế nào?
Từ khoá: lưu thành ghi chú, tạo việc, Mở thẻ, từ chat sang nhiệm vụ.
Dưới câu trả lời có Lưu thành ghi chú (ghi chú vào Second Brain) và Tạo việc (thẻ mới ở Nhiệm vụ, bấm Mở thẻ để xem). Dòng "Đã tạo ghi chú «…»" dưới câu trả lời có nút Hoàn tác nếu ghi chú chưa bị sửa; đã sửa thì mở Lịch sử ghi chú để khôi phục.
