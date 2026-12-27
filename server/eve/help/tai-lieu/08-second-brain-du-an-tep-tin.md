# 08. Second Brain, Bộ não, Dự án và Tệp tin

Nơi Eve lưu kiến thức: Second Brain (ghi chú Markdown tương thích Obsidian, quản lý bằng git), Bộ não (nhiều không gian tách biệt), Dự án (tài liệu, hướng dẫn, ghi nhớ riêng) và Tệp tin (quản lý mọi tệp). Phiên bản áp dụng: v0.1.34. Từ khoá: Second Brain, ghi chú, Obsidian, Đồ thị, Bộ não, Brain, Dự án, Hướng dẫn, Tài liệu, Ghi nhớ, Tệp tin, Dataview, Task, Lịch sử ghi chú, Thùng rác.

## Second Brain

### Second Brain là gì và dữ liệu nằm ở đâu?
Từ khoá: Second Brain là gì, ghi chú Markdown, Obsidian, git, kho ghi chú, dữ liệu ở đâu.
Second Brain là kho ghi chú Markdown của bộ não đang mở, tương thích Obsidian và được quản lý bằng git: mọi lần sửa đều có lịch sử và khôi phục được. Eve đọc ghi chú làm ngữ cảnh khi trả lời và ghi những gì tự học được vào đây. Dữ liệu nằm trên máy của chính người dùng (trong volume dữ liệu của Eve), không gửi lên đám mây của Eve vì không có đám mây của Eve.

### Tạo, soạn và liên kết ghi chú thế nào?
Từ khoá: tạo ghi chú, Ghi chú mới, Nhật ký hôm nay, liên kết wiki, [[ ]], tự lưu, Ctrl S.
Bấm Ghi chú mới > đặt tên, thư mục > Tạo; hoặc Nhật ký hôm nay. Chọn ghi chú > Soạn: Eve tự lưu ("Đang chờ lưu…", "Đã lưu"); Ctrl+S lưu ngay, Ctrl+B đậm, Ctrl+I nghiêng, Ctrl+K liên kết. Gõ [[Tên ghi chú]] để liên kết (tên hiện trên ghi chú hoặc tên tệp đều được); liên kết tới ghi chú chưa có thì bấm để tạo. Ảnh nhúng kiểu Obsidian ![[ảnh.png]] hiện ngay trong ghi chú khi tệp ảnh nằm trong bộ não. Khi hai nơi cùng sửa (Eve, máy khác hoặc Obsidian), Eve báo "Ghi chú vừa được sửa ở nơi khác" và cho chọn Dùng bản mới trên máy chủ hoặc Giữ bản bạn đang gõ.

### Lấy lại bản cũ hoặc ghi chú đã xoá bằng cách nào?
Từ khoá: Lịch sử ghi chú, Khôi phục bản này, xoá nhầm ghi chú, git history, quay lại bản cũ ghi chú.
Chọn ghi chú > Lịch sử ghi chú > chọn bản > Khôi phục bản này (lưu thành một lần sửa mới, không mất bản hiện tại). Xoá ghi chú xong, dòng báo có nút Hoàn tác để lấy lại ngay; nút còn đó cho tới khi mở ghi chú khác hoặc rời trang. Sau đó ghi chú đã xoá vẫn nằm trong lịch sử git của bộ não: mở lại liên kết cũ của ghi chú (trong khung chat, lịch sử trình duyệt hoặc gõ địa chỉ /brain?note=đường-dẫn-ghi-chú), bấm Xem lịch sử cạnh dòng "Ghi chú này không còn" rồi Khôi phục bản trước khi xoá. Nên tránh ghi mật khẩu hoặc khoá API vào ghi chú vì Eve đọc ghi chú làm ngữ cảnh và gửi cho Model.

### Đồ thị của Second Brain xem thế nào?
Từ khoá: Đồ thị, graph, Quả cầu 3D, Phẳng 2D, nhãn thư mục, Dự án trên đồ thị, tắt đồ thị, đồng hồ.
Cách xem Đồ thị có hai kiểu: Quả cầu 3D hoặc Phẳng 2D, kèm Phóng to, Thu nhỏ, Vừa khung; hoặc chuyển sang Danh sách. Có thể lọc theo nhóm (Ghi chú, Eve đã học, Kỹ năng, Agent, Quy trình, Dự án, Khác). Mặc định hiện nhóm Ghi chú và Eve đã học; bộ não chưa có gì trong hai nhóm này (kho nhập từ Obsidian hoặc thư mục mở từ ngoài) thì hiện sẵn nhóm Khác. Góc trái hiện tối đa 8 thư mục lớn nhất và nhãn màu cho từng dự án đang hoạt động; bấm nhãn để rọi sáng cụm tương ứng. Nút con mắt ẩn hiện nhãn; nút đồng hồ chiếu lại quá trình bộ não lớn lên. Máy yếu có thể tắt tại Cài đặt hệ thống > Hiển thị > Đồ thị bộ não > Tắt đồ thị.

### Việc cần làm (Task) và truy vấn kiểu Dataview trong ghi chú?
Từ khoá: Task, việc cần làm, Dataview, tasks, TASK LIST TABLE, Bullet Journal, Dashboard, Task Inbox.
Viết việc như Obsidian: - [ ] Gọi khách 📅 2026-12-10 ⏫. Ở chế độ Xem, bấm ô vuông để đánh dấu xong, Eve lưu vào đúng ghi chú. Khối tasks hoặc dataview (TASK, LIST, TABLE, với FROM, WHERE, SORT, LIMIT) hiện danh sách việc từ nhiều ghi chú. Mỗi bộ não có sẵn bộ sổ Bullet Journal: 00 - Dashboard, 01 - Daily Log, 02 - Weekly Log, 03 - Monthly Log, 04 - Future Log. Khối dataviewjs (chạy JavaScript) không được hỗ trợ.

## Bộ não (nhiều Brain)

### Bộ não (Brain) là gì, khi nào nên tạo thêm?
Từ khoá: Bộ não, Brain, nhiều bộ não, tạo bộ não, tách dữ liệu, Tạm dừng, Đặt mặc định, Xuất, mã hoá.
Mỗi bộ não là một không gian tách biệt: ghi chú, trò chuyện, dự án, nhiệm vụ, kênh và khoá riêng. Hữu ích khi muốn tách việc cá nhân với công việc, hoặc dùng cho các mục đích khác nhau. Đổi bộ não ở nút bộ não trên thanh trên cùng; Cài đặt > Hệ thống > Bộ não cho tạo, đổi tên, sắp xếp, Đặt mặc định, Tạm dừng/Chạy lại, Xuất, nhập và Xoá (vào Thùng rác 30 ngày). Đây vẫn là một chủ sở hữu duy nhất trên một máy, không phải đa người dùng.

### Xuất bộ não để mang sang nơi khác thế nào?
Từ khoá: xuất bộ não, .eve-brain, .zip, mật khẩu tệp, nhập bộ não, chuyển bộ não.
Cài đặt > Hệ thống > Bộ não > Xuất, hai kiểu: Chỉ tri thức (.zip) hoặc Toàn bộ (.eve-brain, mã hoá). Kiểu Toàn bộ có thêm hội thoại, công việc và cài đặt, cần mật khẩu tệp và mã xác thực; tệp không chứa khoá, token hay mật khẩu nào nên sau khi nhập phải nhập lại các mục đó. Cả hai kiểu có ghi chú, ảnh, âm thanh, video, tài liệu và tệp của kỹ năng; mục không đi theo (tệp ẩn, chương trình, loại tệp lạ) được liệt kê ở hộp Xuất. Tệp tự xoá khỏi máy chủ sau 30 phút. Sau khi nhập, những gì tự chạy (việc lặp, nhắc hẹn, Auto, kênh, kỹ năng có kèm tệp mã) đều tắt sẵn, Eve liệt kê để bật lại. Cất tệp nơi an toàn, không gửi qua chat hoặc email. Chuyển cả hệ thống sang máy mới thì dùng Khôi phục từ bản sao lưu (tệp 16).

### Tải lên bộ não (.zip) và Mở thư mục ngoài dùng thế nào?
Từ khoá: Tải lên bộ não, zip Obsidian, Mở thư mục ngoài, EVE_BRAIN_OPEN_ROOTS, kho Obsidian có sẵn, dùng tại chỗ.
Nút bộ não trên thanh trên cùng có Tạo bộ não, Tải lên bộ não (.zip), Mở thư mục ngoài và Quản lý. Tải lên bộ não (.zip) nhận tệp do Eve xuất hoặc một thư mục Markdown nén lại (ví dụ kho Obsidian) và luôn tạo bộ não mới. Mở thư mục ngoài dùng một thư mục có sẵn trên máy chủ làm ghi chú của bộ não mới, dùng tại chỗ: sửa trong Eve hay bằng Obsidian, Syncthing đều thấy nhau. Tính năng này chỉ có khi người quản trị đặt EVE_BRAIN_OPEN_ROOTS; chưa đặt thì nút báo "Chưa bật". Khi mở, Eve thêm vào thư mục những thư mục và tệp cần để chạy nếu chưa có (memory, skills, agents, workflows, notes, sources, wiki, năm thư mục nhật ký từ "00 - Dashboard" đến "04 - Future Log", README.md và .gitignore), giữ nguyên tệp có sẵn và không đổi quyền truy cập của thư mục. Lịch sử git nằm ở thư mục dữ liệu của Eve, không nằm trong thư mục đó. Xoá bộ não này không xoá thư mục.

## Dự án

### Dự án trong Eve dùng để làm gì?
Từ khoá: Dự án, Project, Hướng dẫn dự án, Tài liệu dự án, Ghi nhớ, nguồn trích dẫn, Dự án mới.
Một dự án gom những gì thuộc cùng một việc: hướng dẫn riêng cho Eve, tài liệu, ghi nhớ, nhiệm vụ và các cuộc trò chuyện. Khi hỏi trong dự án, Eve đọc hướng dẫn và trích đoạn liên quan từ tài liệu, ghi nguồn dưới câu trả lời (dòng "Tài liệu đã đưa cho Eve tham khảo:"). Tài liệu chỉ dùng trong dự án của nó, không lẫn sang dự án khác. Mỗi dự án có thể có Models riêng, Effort và Mức dùng công cụ riêng. Từ v0.1.16, dưới ô chat của một hội thoại trong dự án có nút chọn Model, Mức suy nghĩ (Effort) và vòng tròn mức dùng ngữ cảnh như ở Trò chuyện cùng Eve; lựa chọn chỉ áp dụng cho hội thoại đang mở, hội thoại mới bắt đầu từ cài đặt của dự án. Hội thoại của Trợ lý cũng xếp được vào dự án (xem tệp 12); trang Dự án không liệt kê các hội thoại này nhưng số hội thoại của dự án có tính.

### Trợ lý ở dự án này có đọc được dữ liệu của dự án khác không?
Từ khoá: tách dự án, lẫn dữ liệu dự án, dự án khác, ghi chú chung, phạm vi đọc, v0.1.29.
Không (từ v0.1.29). Hội thoại nằm trong một dự án, của Eve hoặc của Trợ lý, chỉ đọc được ghi chú chung và ghi chú của chính dự án đó. Hỏi tới ghi chú của dự án khác thì Eve trả lời như ghi chú không tồn tại. Hội thoại không thuộc dự án nào đọc được mọi dự án. Việc theo lịch gắn với dự án và việc Team nhận từ một hội thoại có cùng phạm vi đọc với nơi giao việc. Chatbot trả lời khách không đọc được dự án nào. Việc trợ lý làm nền cũng ở trong dự án nơi giao: mục tiêu, mốc tự kiểm lại, bài học, kết quả việc theo lịch. Muốn một luật dùng cho mọi dự án thì dặn trợ lý trong hội thoại ngoài dự án hoặc sửa ở trang Trợ lý. Ghi nhớ, bài học, mục tiêu có từ trước bản này giữ nguyên chỗ cũ. Lưu ý: ghi chú Eve tạo khi trò chuyện nằm ở ghi chú chung (thư mục notes/), kể cả khi tạo từ hội thoại của dự án; điều chỉ dành riêng cho một dự án thì dặn Eve "hãy nhớ…" để lưu vào Ghi nhớ của dự án. Máy chủ MCP hoặc Plugin do người dùng tự thêm mà đọc thẳng thư mục bộ não thì không theo giới hạn này.

### Tạo dự án và nạp tài liệu thế nào?
Từ khoá: tạo dự án, tải tài liệu lên dự án, Hướng dẫn, Ghi nhớ, Thêm ghi chú từ Second Brain, Lưu trữ, Thùng rác dự án.
Dự án mới > đặt tên, biểu tượng, màu > Tạo dự án. Thẻ Hướng dẫn: viết lời dặn Eve luôn đọc (ví dụ "trả lời theo chuẩn ISO 27001, dùng bảng") > Lưu hướng dẫn. Thẻ Tài liệu: kéo thả hoặc Tải tệp lên (PDF, Word .docx, Excel .xlsx, TXT, MD, CSV) hoặc Thêm ghi chú từ Second Brain, hoặc dán link Google Docs hay Google Sheets (chia sẻ "Bất kỳ ai có đường liên kết" ở quyền xem; Eve tải một bản sao qua địa chỉ xuất của Google, không cần nối tài khoản Google; link riêng tư thì Eve báo cần mở chia sẻ). Thẻ Ghi nhớ: điều Eve nhớ riêng cho dự án, Eve tự ghi khi được dặn "hãy nhớ…". Dự án xoá vào Thùng rác 30 ngày rồi mới xoá hẳn cùng tài liệu; có thể Ghim và Lưu trữ.

## Tệp tin

### Trang Tệp tin dùng để làm gì và có an toàn không?
Từ khoá: Tệp tin, quản lý tệp, tải lên, tải về, Zip, đổi tên, xoá tệp, Hoàn tác tệp, giới hạn 100 MB.
Trang Tệp tin (dưới Second Brain) xem và quản lý mọi tệp trong bộ não đang mở: ảnh, PDF, tệp chữ, tệp đính kèm dự án. Chỉ chủ sở hữu dùng được và không đi ra ngoài thư mục bộ não được. Có tìm theo Tên hoặc Nội dung, + Thư mục, + Tệp, Tải lên (tối đa 100 MB mỗi tệp mặc định), Tải thư mục (zip), đổi tên, xoá. Mỗi thay đổi là một lần ghi git nên Hoàn tác được ngay sau khi xoá; riêng tệp lớn hơn 25 MB, tệp đính kèm dự án và các thư mục không ghi lịch sử thì không vào git, xoá là mất hẳn: hộp xác nhận nói rõ điều này trước khi xoá. Tên tệp giữ được chữ tiếng Việt và emoji; các ký tự / \ : * ? " < > | được đổi thành dấu gạch dưới. Tệp ẩn như .git không hiện ra.
