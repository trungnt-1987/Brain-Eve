# 13. Team: nhóm trợ lý cùng làm việc

Team là nhóm chat giữa người dùng (Trưởng nhóm) và các Trợ lý, có Điều phối lập kế hoạch, chia việc, nghiệm thu và xin phê duyệt. Phiên bản áp dụng: v0.1.34 (một số mục nâng cao ghi rõ ở tệp 20). Từ khoá: Team, Trưởng nhóm, Điều phối, Giao việc, Việc, Chờ duyệt, Nghiệm thu, Tài liệu team, Lên tiếng, Mục tiêu phòng ban, Cài đặt Team, @all.

## Khái niệm và cách làm

### Team là gì, khác Trợ lý và Quy trình ở đâu?
Từ khoá: Team là gì, nhóm trợ lý, Điều phối, Trưởng nhóm, khác Quy trình, khác Trợ lý.
Team là một nhóm chat giữa bạn (Trưởng nhóm) và các Trợ lý. Một Trợ lý làm Điều phối: trả lời khi không ai được gọi, lập kế hoạch, chia phần và tổng hợp kết quả. Nhắn để trò chuyện; bật Giao việc để cả team làm một việc thật qua nhiều bước (Lập kế hoạch, Làm, Hỗ trợ, Tổng hợp). Khác Quy trình: Quy trình là dây chuyền cố định, Team linh hoạt hơn, có chat nhóm, phê duyệt và nghiệm thu. Mở ở thanh bên > Trợ lý AI > Team.

### Tạo team và trò chuyện với team thế nào?
Từ khoá: Tạo team, thành viên tối đa 12, @Tên, @all, trợ lý lên tiếng, máy chủ quá tải.
Tạo team: tên, mục tiêu (tuỳ chọn), tick thành viên (tối đa 12), chọn Điều phối > Tạo team. Từ team thứ 5 trở lên trang báo máy chủ có thể quá tải (mỗi trợ lý gọi Model nên tốn RAM và hạn mức). Nhắn bình thường thì Điều phối trả lời; gọi @Tên để hỏi đúng người (tối đa 3 người mỗi tin), @all gọi cả team. Trợ lý có thể tự lên tiếng khi thấy phù hợp (có nhãn "tự lên tiếng"); tab Lên tiếng chỉnh Độ hăng hái từng trợ lý (Ít nói, Vừa, Hăng hái). Lượt trò chuyện chỉ trả lời bằng chữ.

### Giao việc cho team và theo dõi thế nào?
Từ khoá: Giao việc, tab Việc, Thử lại, Cho thêm lượt, Huỷ việc, Ưu tiên lên đầu, Sửa yêu cầu, Kết quả việc.
Bật Giao việc, mô tả việc và thế nào là xong, Gửi. Điều phối lập kế hoạch, giao từng phần; mỗi thành viên làm phần của mình với công cụ của Eve; xong thì Điều phối gửi Kết quả việc vào chat và chuông báo. Tab Việc cho xem trạng thái (Chờ lượt, Đang làm, Đang dừng, Xong, Đã huỷ), các bước và kết quả; điều khiển bằng Ưu tiên lên đầu, Sửa yêu cầu, Huỷ việc, Thử lại, Cho thêm lượt. Trợ lý cũng có thể tự mở việc khi được nhờ (mặc định tối đa 5 việc mỗi ngày, đổi ở Cài đặt Team). Việc tốn nhiều lượt gọi Model nên có chi phí.

### Duyệt kết quả và hành động của team thế nào?
Từ khoá: Chờ duyệt, Phê duyệt, Duyệt, Yêu cầu sửa, Từ chối, hành động ra ngoài, Hỏi tôi trước, Chỉ mở việc bạn nhờ, Đề xuất việc, tự mở việc.
Thẻ chờ quyết gồm kế hoạch, kết quả một bước, hành động ra ngoài (kèm đúng lời gọi sẽ chạy), câu hỏi của trợ lý. Xem ở tab Chờ duyệt của team hoặc nút Phê duyệt cạnh chuông, chọn Duyệt, Yêu cầu sửa (ghi rõ cần sửa gì) hoặc Từ chối. Mỗi thẻ chỉ quyết một lần, thẻ của Team không hết hạn. Duyệt hành động ra ngoài thì Eve chạy đúng lời gọi đó một lần. Ở mức Chỉ mở việc bạn nhờ (mức của team mới, trước v0.1.34 tên là Hỏi tôi trước), nhờ làm việc trong chat thì trợ lý mở việc ngay dù không bật Giao việc, tối đa 5 việc mỗi ngày; hết số đó thì Điều phối gửi thẻ Đề xuất việc để bấm Tạo việc hoặc Bỏ qua. Muốn luôn được hỏi trước thì đặt Cài đặt Team > Giới hạn > Việc trợ lý tự mở mỗi ngày bằng 0.

### Nghiệm thu sản phẩm của team là gì?
Từ khoá: Nghiệm thu, tiêu chí nghiệm thu, Có file, File JSON có khoá, Lệnh kiểm tra, Trưởng nhóm tự xác nhận, vòng sửa.
Việc có thể có tiêu chí nghiệm thu: Có file, File có nội dung, File JSON có khoá, Lệnh kiểm tra chạy đạt (mã thoát 0, chạy trong hộp cát) hoặc Trưởng nhóm tự xác nhận (tối đa 12 tiêu chí, số vòng sửa 0 đến 5, mặc định 2). Khi team gửi kết quả, việc chuyển Đang kiểm sản phẩm; đạt hết thì Xong, chưa đạt và còn vòng sửa thì người làm ra sản phẩm sửa lại (bước Làm, có công cụ) theo các dòng chưa đạt, rồi Điều phối tổng hợp lại và việc được kiểm lại. Cài đặt Team > Chất lượng và nghiệm thu (mặc định tắt) cho đặt nghiệm thu mặc định cho cả team.

### Cấp tài liệu, thư mục làm việc và kỹ năng cho team thế nào?
Từ khoá: tab Tài liệu, thư mục làm việc, Gắn link, Tải tệp lên, Ghim quyết định, kỹ năng trong team, đính kèm tệp chat team.
Tab Tài liệu: Tải tệp lên (lưu ở team-files/<mã team>/ trong Brain), Gắn tệp hay thư mục của Brain, Gắn link; tối đa 50 tài liệu mỗi team. Mọi lượt của team đọc các tài liệu này (tệp chữ, .pdf, .docx, .xlsx đọc phần đầu; ảnh, thư mục chỉ thấy tên). Việc giao từ hội thoại của một dự án không đọc tài liệu nằm trong dự án khác. Làm thư mục làm việc để team thấy cây thư mục và ưu tiên làm việc trong đó. Ghim quyết định để mọi lượt đọc (tối đa 20); việc giao từ hội thoại của một dự án không đọc quyết định ghim từ tin thuộc việc của dự án khác. Gõ / trong ô nhắn để dùng kỹ năng (tối đa 3 mỗi lượt). Đính kèm tối đa 10 tệp mỗi tin bằng nút kẹp giấy.

### Giao việc cho team từ chat, Telegram hoặc Zalo cá nhân được không?
Từ khoá: giao việc từ Telegram, giao cho team Marketing, hỏi việc tới đâu, quản lý team bằng lời, báo cáo về chat.
Được, ở chat chính của Eve, Telegram hay Zalo cá nhân đã ghép đôi với chủ sở hữu: ví dụ "Giao cho team Marketing viết 3 bài về …"; hỏi "Việc #12 của team Marketing tới đâu rồi?". Eve cũng tạo team, đổi tên, thêm thành viên bằng lời; bớt thành viên và xoá team Eve hỏi lại, xoá chỉ được với team đã lưu trữ. Việc giao từ Telegram/Zalo chỉ báo về kênh một dòng trạng thái, kết quả đầy đủ xem ở trang Team. Đây là kênh của chủ sở hữu, không phải chatbot cho khách.

### Mục tiêu phòng ban của team là gì?
Từ khoá: Mục tiêu phòng ban, Cơ hội từ mục tiêu, Bật, Tạm dừng, Thu hồi, theo dõi mục tiêu, mặc định tắt.
Tab Mục tiêu có Mục tiêu phòng ban (mặc định tắt): team theo dõi một mục tiêu dài hạn, nhìn thấy "cơ hội" và có thể đề xuất việc. Có nút Bật, Tạm dừng, Tắt, Thu hồi; biểu mẫu mục tiêu, nguồn, cách đo, phạm vi, chu kỳ, giới hạn và mức tự quyết. Là tính năng nâng cao, nên bắt đầu với Team cơ bản (Giao việc và Chờ duyệt) trước.

### Chia sẻ team sang Eve khác bằng tệp thế nào?
Từ khoá: Xuất team, Nhập team, .eve-team.zip, chia sẻ team, sao chép team, nhập trợ lý, quyết định đã ghim.
Ở trang Team, Xuất team tải về một tệp .eve-team.zip gồm thành viên, hướng dẫn và kỹ năng của họ, kèm quyết định đã ghim nếu người dùng muốn. Tệp không bao giờ kèm cuộc trò chuyện, tệp, thư mục, giới hạn, mức duyệt, mục tiêu giao việc, Model hay bộ nhớ; văn bản có dạng khoá bí mật thì việc xuất dừng lại. Nhập team: Eve cho xem trước từng trợ lý và quyết định rồi mới ghi; trợ lý mới được đánh dấu là nội dung từ nguồn ngoài, kỹ năng nhập ở trạng thái tắt, cái đã có thì giữ nguyên, team mới bắt đầu ở mức an toàn nhất, quyết định đã ghim chỉ nhập khi người dùng tự tích chọn.

### Thả emoji lên tin của trợ lý có tác dụng gì?
Từ khoá: emoji, cảm xúc, thả cảm xúc, khen chê trợ lý, bài học Emoji của chủ.
Trong chat Team, chủ sở hữu thả một trong 6 cảm xúc lên tin của trợ lý (chọn lại để bỏ). Với tin của trợ lý (cả ở chat riêng), 👍 ❤️ 😮 là lời khen, 😢 😡 là lời chê, 😂 không tạo bài học: Eve ghi một bài học ngắn tên "Emoji của chủ" để trợ lý lần sau làm theo; bỏ hoặc đổi emoji thì bài học đổi theo. Tin có nội dung từ bên ngoài thì không học.
