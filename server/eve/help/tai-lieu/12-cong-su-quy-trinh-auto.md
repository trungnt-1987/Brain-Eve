# 12. Trợ lý, Quy trình, Auto và Mục tiêu

Trợ lý là những trợ lý AI riêng người dùng tạo cho từng loại việc; Quy trình nối nhiều Trợ lý thành dây chuyền; Eve Core là trợ lý điều phối; Auto và Mục tiêu cho Trợ lý chủ động làm việc nền. Phiên bản áp dụng: v0.1.27. Từ khoá: Trợ lý, Assistants, trợ lý, Eve Core, Quy trình, System prompt, Tài liệu & link, Đã học, Auto, Nhịp chủ động, Mục tiêu, Người review, lệnh "/", slash command.

## Trợ lý

### Trợ lý là gì và dùng để làm gì?
Từ khoá: Trợ lý là gì, trợ lý riêng, assistant, Eve Core, vai trò, System prompt, Người viết, Kiểm chứng viên.
Trợ lý là những trợ lý bạn tạo cho từng loại việc, ví dụ "Người viết", "Kiểm chứng viên", "Trợ lý bán hàng". Mỗi Trợ lý có Tên, Vai trò, System prompt (lời dặn nền), Skills, Model riêng, tài liệu gắn kèm và bộ nhớ riêng. Eve Core là trợ lý điều phối: biết mọi Trợ lý và Quy trình, có thể tạo hoặc sửa chúng bằng lời. Trợ lý cũng là "nhân vật" để chatbot trả lời khách và để Team làm việc. Mở ở thanh bên > Trợ lý AI > Trợ lý (tiếng Anh: AI assistants > Assistants).

### Tạo Trợ lý thế nào?
Từ khoá: Tạo trợ lý, Tạo Trợ lý, nhờ Eve Core tạo, Model riêng, Skills, Ctrl S.
Tab Trợ lý > Tạo trợ lý > điền Tên (bắt buộc), Vai trò, System prompt, tick Skills, chọn Model > Tạo trợ lý. Hoặc chọn Eve Core và nhắn, ví dụ "Tạo trợ lý viết email bán hàng, giọng thân mật"; dòng "Đã tạo …" có Hoàn tác. Cột phải có ba tab. Tab Cài đặt (sửa, Ctrl+S hoặc Lưu thay đổi để lưu): Tên, Vai trò, Tài liệu & link, System prompt, Quyền dùng công cụ (từ v0.1.16 là mức mặc định của trợ lý: hội thoại mới với trợ lý dùng mức này), Skills, Model, Mức suy luận. Tab Lịch sử: các hội thoại, mỗi dòng có nút "…" (Ghim lên đầu, Chuyển vào dự án, Đổi tên, Xuất .md, Đánh dấu chưa đọc, Lưu trữ, Xoá) và dòng Đã lưu trữ. Từ v0.1.16 hội thoại của trợ lý xếp được vào Dự án của Eve (cùng Brain, chung với trang Dự án): nút lọc Tất cả hội thoại / Chưa xếp nhóm / từng dự án, nút Tạo dự án mới, menu ⋮ của dự án (Ghim, Mở Hướng dẫn, Mở File, Mở Link, Đổi icon, Đổi tên, Xoá: hội thoại của trợ lý chỉ bị gỡ khỏi dự án, xoá dự án cần mã xác minh), ô "Tìm trong hội thoại của trợ lý này…". Hội thoại mới tạo khi đang lọc một dự án thì vào luôn dự án đó và mỗi lượt trả lời được nạp Hướng dẫn, ghi nhớ và tài liệu của dự án (trợ lý vẫn giữ vai trò, Model và mức suy luận riêng). Tab Công việc: việc của trợ lý, Đã học, Bộ nhớ riêng. Gợi ý viết System prompt: nêu vai trò, giọng văn, điều được và không được làm, định dạng trả lời.

### Gắn tài liệu và dạy Trợ lý luật riêng thế nào?
Từ khoá: Tài liệu & link, Gắn ghi chú, Gắn link, ghim ghi chú, Đã học, Thêm luật, Luật chủ dặn, Thu hồi bài học.
Cột phải > Tài liệu & link > Gắn ghi chú hoặc dán link https:// > Gắn link. Nút ghim nạp sẵn nội dung ghi chú vào mỗi lượt (tối đa 2.000 ký tự mỗi ghi chú, 6.000 ký tự tổng). Dạy luật: mục Đã học > Thêm luật, hoặc nói trong chat với Trợ lý, ví dụ "từ nay nhắn Zalo thì không dùng markdown"; luật ghi vào mục Luật chủ dặn trong bộ nhớ riêng và có Hoàn tác. Bài học tự rút ra có thể Thu hồi. Hội thoại có nội dung lạ (web, tệp đính kèm) thì Trợ lý không tự học gì từ đó.

### Chia sẻ, xuất, nhập Trợ lý và Quy trình thế nào?
Từ khoá: Xuất .zip, Nhập .zip, chia sẻ trợ lý, gắn tag, Xoá trợ lý, nhập từ người khác an toàn.
Menu ⋮ > Xuất (.zip): xuất trợ lý kèm kỹ năng, hoặc quy trình kèm các trợ lý và kỹ năng nó dùng. Xuất một trợ lý lẻ theo cùng luật với xuất Team (file 13): không kèm trò chuyện, bộ nhớ, khoá hay mật khẩu; văn bản có dạng khoá bí mật thì việc xuất dừng lại. Bên nhận: Nhập (.zip) > xem danh sách > Thêm vào Brain; thứ bộ não đã có thì giữ bản của bộ não. Mục nhập từ .zip bị đánh dấu chưa tin cậy: kỹ năng nhập về ở trạng thái tắt, ghim tài liệu bị bỏ; nên đọc kỹ vai trò, nội dung, tệp trước, rồi bấm Lưu và tin cậy nếu đồng ý. Xoá Trợ lý đang được Chatbot hoặc Team dùng thì chưa xoá được (Eve báo đang dùng ở đâu, gỡ trợ lý khỏi nơi đó rồi xoá lại); bộ nhớ riêng vẫn còn sau khi xoá.

### Menu lệnh "/" trong ô chat dùng thế nào?
Từ khoá: lệnh /, /help, /status, /model, /brain, /retry, /usage, /compact, /new, /export, slash command.
Gõ / ở đầu ô chat hoặc sau một dấu cách để hiện menu (mũi tên lên xuống, Enter hoặc Tab chọn, Esc đóng). Lệnh phiên: /new hoặc /reset (hội thoại mới), /stop (dừng trả lời). Lệnh hệ thống: /help, /status (Model, bộ não, số tin), /model (xem hoặc đổi Model), /brain (xem hoặc chuyển bộ não), /retry, /usage (token đã dùng, Eve chưa tính tiền), /tasks, /compact (nén hội thoại), /memory, /export. /mã-kỹ-năng chèn kỹ năng vào câu. Kết quả lệnh hệ thống chỉ hiện trên màn hình người dùng, không gửi cho Model.

## Quy trình

### Quy trình (workflow) là gì và tạo thế nào?
Từ khoá: Quy trình, workflow, dây chuyền, {{input}}, {{prev}}, Kiểm chứng, Số lần sửa, Lịch sử chạy.
Quy trình nối nhiều Trợ lý thành dây chuyền, ví dụ nghiên cứu rồi viết rồi soát lỗi. Tab Quy trình > Tạo quy trình > Tên, Mô tả, Nhóm > thêm từng bước: chọn Trợ lý, viết Nhiệm vụ (dùng {{input}} là tin người dùng gửi và {{prev}} là kết quả bước trước), tuỳ chọn Kiểm chứng bằng Trợ lý khác và Số lần sửa (0 đến 5) > Lưu. Chạy: chọn quy trình, gửi một tin làm {{input}}; cột phải hiện tiến độ từng bước, Lịch sử chạy cho xem đầu vào, kết quả từng bước và công cụ đã gọi. Lần chạy là việc chạy nền: đóng tab, sang trang khác hay tải lại trang thì nó vẫn chạy tới hết, kết quả nằm trong cuộc trò chuyện và Lịch sử chạy. Muốn dừng: bấm Dừng ở ô chat, hoặc nút Dừng cạnh lần chạy đang chạy trong Lịch sử chạy nếu đã rời trang rồi quay lại. Khi không còn ai ở trang, công cụ cần hỏi ý kiến sẽ bị từ chối. Mỗi cuộc trò chuyện chạy một lần một lúc. Bước Kiểm chứng chỉ đọc, không ghi.

### Quy trình đã duyệt là gì?
Từ khoá: Quy trình đã duyệt, Lưu bản nháp, Áp dụng, Đã đọc và đối chiếu, Hoàn tác quy trình, Đề xuất cho Trợ lý khác.
Mục trong khung phải của Trợ lý để gắn một "cách làm" đã duyệt (10 đến 2.000 ký tự). Lưu bản nháp, chọn nơi dùng (Trò chuyện riêng, Team, Quy trình nhiều bước), đánh dấu Đã đọc và đối chiếu với luật của Trợ lý rồi Áp dụng; Hoàn tác bất cứ lúc nào. Câu bảo bỏ qua luật của người dùng hoặc đổi Model, quyền bị từ chối. Điều Tự học đề xuất cho Trợ lý đó cũng thành bản nháp ở đây để người dùng đọc trước khi dùng.

## Auto và Mục tiêu

### Auto (nhịp chủ động) của Trợ lý là gì, có rủi ro gì?
Từ khoá: Auto, Nhịp chủ động, Bật Auto, tự thức, 12 lần mỗi ngày, ngủ đông, cảm xúc emoji, rủi ro Auto.
Khi bật Auto (hỏi xác nhận mỗi lần), Trợ lý tự thức theo nhịp để xem có gì mới trong vai của mình và chỉ nhắn khi đáng; tối đa 12 lần thức mỗi ngày, nhịp bắt đầu 1 ngày và nhanh nhất 1 giờ; tin ít được đón nhận thì nhịp giãn dần tới 1 tháng rồi ngủ đông cho tới khi người dùng trả lời. Phản hồi bằng emoji dưới tin (❤️ 😮 👍 😂 😢 😡) làm nhịp dày hay giãn; ngoài ra emoji của chủ trên câu trả lời của trợ lý còn thành một bài học khen hoặc chê ngắn (👍 ❤️ 😮 là khen, 😢 😡 là chê, 😂 không tạo bài học), xem ở Tự học > Bài học. Rủi ro: khi tự thức, Trợ lý dùng mọi công cụ đã kết nối ở mức Toàn quyền không hỏi lại, nên chỉ bật cho Trợ lý đáng tin; nếu lần thức đã đọc nội dung bên ngoài thì công cụ cần hỏi không chạy và Eve báo "Cần thêm quyền". Lời nói trong chat không bật được Auto, chỉ nút trên trang.

### Mục tiêu của Trợ lý là gì và làm việc ra sao?
Từ khoá: Mục tiêu, Giao mục tiêu, tiêu chí đạt, Ai kiểm, Code kiểm, Chủ xác nhận, Cho phép ghi, Người review, Theo đuổi tin này.
Giao mục tiêu cho Trợ lý với tên, tiêu chí đạt (tối đa 8), kiểu Đạt một lần hoặc Duy trì, ràng buộc, hạn và số lượt làm tối đa. Trợ lý làm dần trong nền, tự chấm theo tiêu chí và báo trong chat. Mỗi tiêu chí chọn Ai kiểm: Code kiểm (Eve tự đếm ký tự hay tìm cụm từ, không tốn lượt Model) hoặc Chủ xác nhận (người dùng bấm Đạt hoặc Cần chỉnh). Có thể chọn một Người review khác duyệt sản phẩm. Sản phẩm chỉ ghi vào ghi chú sau khi người dùng bấm Cho phép ghi. Có thể giao mục tiêu bằng lời trong chat riêng, hoặc bấm Theo đuổi tin này dưới một tin đã gửi. Các nút: Tạm dừng, Làm tiếp, Huỷ mục tiêu, Nới hạn mức (+3), Góp ý.

### Khi nào nên dùng Quy trình, Auto, Mục tiêu hay Team?
Từ khoá: chọn Quy trình hay Team, Auto hay Mục tiêu, so sánh Trợ lý, khi nào dùng Team, hỏi ngược.
Chỉ để tham khảo: một Trợ lý trả lời theo vai: dùng chat riêng. Việc có nhiều bước cố định, cùng một dây chuyền mỗi lần: Quy trình. Cần Trợ lý tự theo dõi và nhắn khi có điều đáng nói: Auto (cần tin cậy vì tự dùng công cụ). Cần một đầu ra cụ thể có tiêu chí đạt và có thể chạy nền nhiều lượt: Mục tiêu. Nhiều vai cùng bàn, chia việc, duyệt kết quả: Team (tệp 13). Hỏi ngược trước khi gợi ý: Việc lặp lại hằng ngày hay một lần? Bạn muốn tự duyệt từng bước hay để Eve làm nền? Kết quả có gửi ra ngoài (khách, kênh nhắn tin) không?
