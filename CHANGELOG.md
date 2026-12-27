# Nhật ký thay đổi (Changelog)

Định dạng theo [Keep a Changelog](https://keepachangelog.com/vi/1.1.0/), đánh số theo
[Semantic Versioning](https://semver.org/lang/vi/). Bản 0.x: giao diện và API còn có thể đổi.

## [Unreleased]

## [0.1.35] - 2026-12-27

Eve tạo được Google Doc và chatbot gửi link tài liệu cho khách. Có đổi cơ sở dữ liệu (thêm bảng, tự chạy khi cập nhật). Chi tiết ở [docs/release/v0.1.35.md](docs/release/v0.1.35.md).

### Thêm

- **Tạo Google Doc từ chat.** Eve soạn văn bản (thư, đơn, mô tả công việc, báo cáo, công văn) rồi tạo Google Doc trong thư mục **Eve** của Google Drive. Ai có link chỉ xem được; có thể để riêng tư. Dưới câu trả lời có nút **Mở Google Doc** và **Sao chép link**. Chưa nối Google thì Eve nhắc một lần và chỉ đường nối.
- **Chatbot gửi link tài liệu cho khách** (Messenger và Zalo cá nhân, chat riêng). Mục **Tài liệu gửi cho khách** của từng bot do chủ chỉnh; công tắc **Cho bot gửi link tài liệu cho khách**; tối đa 2 link mỗi câu trả lời, không gửi lại một link trong 10 phút, tối đa 10 link mỗi khách mỗi ngày. Bot chỉ chọn tài liệu theo số, không tự viết link.

### Không thay đổi

- Không thêm thư viện, không đổi bộ cài Windows và ảnh Docker. Phần xuất PDF và Word đã huỷ theo yêu cầu.

## [0.1.34] - 2026-12-27

Bản rà soát toàn bộ mã nguồn: sửa lỗi, tăng bảo mật, chạy nhẹ hơn. Có đổi cơ sở dữ liệu (thêm chỉ mục, tự chạy khi cập nhật). Chi tiết ở [docs/release/v0.1.34.md](docs/release/v0.1.34.md).

### Sửa lỗi

- **Zalo và Telegram không mất tin của khách.** Trước đây khi có hơn 100 tin chờ hoặc Eve dừng đúng lúc đang đọc thì một phần tin mất hẳn.
- **Chatbot không gửi hai lần cho khách** khi hàng đợi Zalo dài. Tin có thêm trạng thái "Đang chờ tới lượt gửi" và "Chưa rõ đã gửi hay chưa". Câu trả lời hỏng vì mất mạng được gửi lại, có nút **Gửi lại**.
- **Tin khách tới trễ** đứng đúng giờ gửi; tin cũ hơn 24 giờ vào "Cần bạn", bot không tự trả lời.
- **Zalo cá nhân tự nối lại** sau khi mất mạng, không bắt quét lại mã QR. Khởi động lại nhanh cũng đọc bù tin khách. Gỡ tài khoản thì tin còn chờ không gửi nữa.
- **Khôi phục bản sao lưu và khởi động lại** xong ngay cả khi còn trang Eve đang mở. **Bản sao lưu** tạo trong lúc đang ghi dữ liệu luôn khôi phục được.
- **Team:** bấm **Yêu cầu sửa** thì kế hoạch cũ không còn chạy; vòng sửa của nghiệm thu giao cho người có công cụ; lỗi cơ sở dữ liệu không làm việc kẹt "đang chạy". **Huỷ** hoặc sửa một việc thì công cụ đang chạy dừng ngay, việc kế tiếp không phải chờ.
- **Thẻ xin phép** trong Trò chuyện luôn được cuộn tới; lời cảnh báo hiện đúng ngôn ngữ giao diện.
- **Thông báo:** thẻ chờ duyệt và sự kiện webhook khác nhau không còn bị coi là tin lặp.
- **Model việc nền** dùng đúng Model đang chọn trên thẻ. Tắt key duy nhất của thẻ thì vẫn bật lại được.
- **Nút Dừng** dừng cả công cụ đang chạy. Mất kết nối giữa câu trả lời thì khung chat tự về trạng thái đúng.
- **Máy chủ MCP** chưa lên lúc Eve khởi động được tự nối lại; nhiều cuộc chat dùng chung một máy chủ không chặn nhau.
- **Ghi chú, kỹ năng, gói Eve Store đã xoá** có nút Hoàn tác và lịch sử để lấy lại. Chữ vừa gõ trong ghi chú không mất khi chuyển màn.
- **Xuất bộ não** mang theo tệp của kỹ năng, âm thanh, video, dự án chưa có tệp; tệp không mang theo được liệt kê.
- **Nút Chép** dùng được khi mở Eve qua `http` trong mạng nội bộ.
- Hơn 60 lỗi nhỏ khác về chữ, biểu mẫu, màn hình điện thoại và mã lỗi.

### Thay đổi

- **Chạy nhẹ hơn:** lần tải đầu giảm từ khoảng 1 MB xuống khoảng 0,26 MB nhờ nén; mở ghi chú trong bộ não 3.000 ghi chú nhanh hơn khoảng 5 lần; sao lưu nhanh hơn 40 %; bộ nhớ lúc chờ giảm khoảng 15 MB; việc nền lúc rảnh giảm gần một nửa.
- **Dọn mã:** bỏ các hàm, chuỗi giao diện và kiểu hiển thị không còn nơi dùng.
- **Mức 1 của Team** đổi tên từ "Hỏi tôi trước" thành **"Chỉ mở việc bạn nhờ"** cho đúng cách chạy.
- **Tệp log của mỗi container** giữ tối đa 30 MB. Giới hạn bộ nhớ và CPU của `eve-server` đặt được trong `.env`, mặc định không giới hạn.

### Bảo mật

- **Bộ não nhập vào** luôn về ở trạng thái tắt: việc lặp, Tự động, mục tiêu phòng ban, kỹ năng có mã chạy.
- **Đăng nhập OAuth của máy chủ MCP** không dẫn được Eve gửi dữ liệu tới mạng nội bộ.
- Hộp cát dọn sạch cả khi lệnh dùng hết số tiến trình. Tệp nhập lồng quá sâu không còn làm hỏng danh sách.

## [0.1.33] - 2026-12-25

Bản đầu tiên của Eve cho Windows 10 và 11: một phần mềm có cửa sổ riêng, cài bằng tệp `.exe`. Không đổi cơ sở dữ liệu. Chi tiết ở [docs/release/v0.1.33.md](docs/release/v0.1.33.md).

### Thêm

- **Eve cho Windows** 10 (22H2) và 11, 64 bit: cửa sổ riêng, biểu tượng ở khay, thông báo của Windows, không cần Docker. Tải `EveBrain-Setup-Web.exe` (dưới 1 MB, tự tải phần còn lại) hoặc `EveBrain-Setup.exe` (khoảng 500 MB) ở trang [Releases](https://github.com/trungnt-1987/Brain-Eve/releases).
- **Bộ cài song ngữ** Việt, Anh: đọc và đồng ý điều khoản, tự chọn nơi lưu phần mềm và dữ liệu. Không cần quyền quản trị.
- **Vào thẳng bằng tài khoản Windows**, đặt thêm mã PIN 6 số nếu muốn. Chọn được mức dùng máy: Tiết kiệm, Cân bằng, Mạnh.
- **Tự cập nhật** từ trong cửa sổ, chỉ nhận bản do chủ dự án ký.
- Hướng dẫn: [docs/deploy/cai-dat-windows.md](docs/deploy/cai-dat-windows.md).

### Thay đổi

- **Khôi phục bản sao lưu** làm tiếp được khi máy tắt giữa chừng.
- **cloudflared** của Truy cập từ xa lên 2026.12.2.

### Bảo mật

- Từ chối yêu cầu có hai dòng `Host`. Tên tệp không hợp lệ được báo rõ.

### Cần biết

- Bộ cài Windows chưa có chữ ký số nên Windows cảnh báo khi mở.
- Gỡ Eve trên Windows: **Settings > Apps > Installed apps > EveBrain > Uninstall**.

## [0.1.32] - 2026-12-25

Chatbot xem được ảnh, video ngắn và nghe được tin thoại khách gửi. Dữ liệu hội thoại không còn lên GitHub. Không đổi cơ sở dữ liệu. Chi tiết ở [docs/release/v0.1.32.md](docs/release/v0.1.32.md).

### Thêm

- **Chatbot xem ảnh** khách gửi trên Zalo cá nhân, Telegram, Messenger: đọc chữ, mã lỗi, giá trong ảnh, tìm tài liệu phù hợp rồi trả lời. Khách hỏi tiếp thì bot còn nhớ ảnh vừa gửi.
- **Chatbot xem video** tới 3 phút (hình và lời nói), **nghe tin thoại** tới 10 phút.
- **Trong nhóm**, bot chỉ xem ảnh của chính người gọi bot, gửi trong 3 phút trước câu hỏi.
- **Hội thoại** hiện ảnh, phát video, phát tin thoại của cả ba kênh ngay trong khung chat.
- Tệp khách gửi tự xoá sau 24 giờ. Nội dung đọc được lưu thành chữ trong Second Brain, chỉ dùng cho đúng cuộc chat đó. Xoá dữ liệu khách thì xoá cả hai.
- **Xuất dữ liệu khách** có thêm nội dung đọc được từ ảnh, video, tin thoại của họ.

### Bảo mật

- **Dữ liệu hội thoại không bao giờ lên GitHub.** Các bản trước có đồng bộ nhật ký trò chuyện, ghi chép của chatbot, câu và bài học của bot, tệp tải từ Zalo lên repository riêng tư. Lần đồng bộ đầu sau khi cập nhật sẽ gỡ các tệp này; lịch sử commit cũ trên GitHub chỉ mất khi xoá repository ([hướng dẫn](docs/huong-dan/13-sao-luu.md)).

### Sửa lỗi

- **Xoá dữ liệu khách** xoá cả ghi chép bot đã lưu từ tin của khách đó. Trước đây các ghi chép này còn lại.
- **Lưu câu trả lời cho bot học:** câu hỏi chỉ có ảnh không còn được lưu, địa chỉ ảnh của khách không còn lọt vào tài liệu của bot.
- Chưa có Model nào dùng được thì khách nhận lời xin lỗi thay vì không có trả lời.
- Ảnh, video Zalo vừa gửi chưa tải được ngay (Zalo trả lời "đang chuẩn bị") thì Eve chờ rồi tải lại.

## [0.1.31] - 2026-12-24

Bản chỉnh giao diện trên điện thoại theo góp ý khi dùng thật, đổi cách ghi "chưa chính thức", sửa các lỗi mức Low còn lại của v0.1.30. Không đổi cơ sở dữ liệu. Chi tiết ở [docs/release/v0.1.31.md](docs/release/v0.1.31.md).

### Thay đổi

- **Điện thoại, thanh dưới** cao 70 px, nút và biểu tượng lớn hơn, nội dung nút sát mép trên.
- **Điện thoại, nút Phê duyệt** nằm ở thanh trên cạnh chuông, có số việc đang chờ. Bảng chuông chỉ còn Thông báo, số trên chuông chỉ đếm thông báo.
- **Điện thoại, menu "Thêm":** ô, biểu tượng, chữ lớn hơn; hàng tài khoản cao 70 px, bốn nút bên phải lớn hơn, nút Cài đặt không còn sát mép.
- **Điện thoại, Trợ lý** mở ra danh sách đầy đủ có tìm, lọc, Tạo trợ lý, Nhập (.zip); chạm một dòng mới vào chat.
- **Điện thoại, trang nhiều tab** (ví dụ Team) chia tab thành từng trang. Ba mũi tên sáng lần lượt báo còn tab phía sau, chạm vào cũng chuyển trang; máy đặt giảm chuyển động thì mũi tên đứng yên.
- Các ghi chú, cảnh báo về Zalo, ChatGPT, WhatsApp, Microsoft, Meta trong Eve và tài liệu ghi **"chưa chính thức"** thay cho cách ghi cũ (tiếng Anh: "not yet official").

### Sửa lỗi

- Nút ở góc trên trong khung điện thoại rộng 44 px, dễ chạm hơn. Menu bên cuộn được khi màn hình thấp (điện thoại để ngang).
- **Dự án trong Thùng rác:** hội thoại ngoài dự án, việc theo lịch, Team không còn đọc được ghi chú của dự án đó. Khôi phục dự án thì đọc lại được.
- **Cuộc họp, hạn của việc:** hiểu thêm "mai em gửi", "nộp 28 tháng này", "ngày mười tháng sau", "thứ sáu, không được trễ nữa". Câu còn ngờ như "thứ sáu khó kịp", "thứ sáu, chưa chắc", "không ai rảnh ngày mai" thì để trống thay vì điền ngày.
- **Cuộc họp:** emoji ghép trong tên người, vai trò, tên cuộc họp giữ nguyên hình. Tên dài không có dấu cách xuống dòng trong ô Người làm.

## [0.1.30] - 2026-12-24

### Thêm

- **Cuộc họp:** ghi âm ngay trong Eve hoặc tải tệp có sẵn, lưu vào Họp chung hoặc một dự án. Gửi từng đoạn trong lúc họp nên mất mạng, đóng trang hay khoá màn hình không làm mất phần đã ghi. Đánh dấu Quan trọng, Quyết định, Việc cần làm; nghe lại từ đoạn đã đánh dấu.
- **Lời họp:** Eve chuyển ghi âm thành văn bản bằng Gemini, tách từng người nói, tự nghe lại khoảng trống. Bấm vào giờ để nghe lại đúng câu; sửa hoặc sao chép từng câu. Hết lượt miễn phí trong ngày thì cuộc họp xếp hàng chờ, khởi động lại máy chủ thì làm tiếp.
- **Xác nhận người nói:** nghe thử từng giọng rồi chọn tên. Eve gợi ý khi có căn cứ, không tự điền.
- **Tóm tắt, quyết định, việc cần làm:** Eve đọc lời họp rồi viết bản nháp, mỗi mục dẫn về câu nói làm căn cứ. Sửa, chọn người, chọn hạn rồi bấm **Duyệt, giao việc**; mỗi việc thành một thẻ trong Nhiệm vụ. Không có việc nào được giao trước khi duyệt.
- **Biên bản:** hai mẫu Doanh nghiệp, Hành chính; xem trước ngay trên trang, tải Word, PDF hoặc lưu thành ghi chú trong Second Brain. Thẻ việc đổi sau khi duyệt thì trang báo, nút **Lấy theo Nhiệm vụ** cập nhật biên bản theo thẻ.
- **Gửi biên bản** qua Zalo, Email hoặc cả hai, có xem trước, xác nhận, kết quả từng người cùng nút gửi lại. Người thiếu một kênh thì nhận qua kênh còn lại.
- **Ghi âm chưa gửi không mất:** cuộc họp bị kết thúc hoặc xoá từ máy khác thì máy đã ghi vẫn tải về được phần còn lại, danh sách cuộc họp báo khi còn phần như vậy.
- **Chữ chưa lưu** trong trang Cuộc họp còn nguyên khi chuyển trang rồi quay lại.
- **Người làm** trên thẻ của Nhiệm vụ, chọn từ danh bạ thành viên; thẻ giao từ cuộc họp có đường dẫn về cuộc họp.
- **Từ điển** tên riêng, dùng chung hoặc theo dự án, để Eve nghe đúng.
- **Danh bạ thành viên** dùng chung, mỗi dự án chọn người của mình; thành viên không cần tài khoản Eve.
- Thẻ **Cuộc họp** trong từng dự án.
- Image máy chủ có thêm **ffmpeg** để đọc tệp ghi âm, phông **Liberation** để tạo PDF. Thư viện mới: python-docx, ReportLab.

### Bảo mật

- Đăng xuất ở một thẻ thì mọi thẻ của trình duyệt đó dừng ghi. Phiên tự hết hạn thì vẫn ghi, trang đăng nhập báo micro đang mở cùng nút **Dừng ghi**.
- Chỉ ghi khi đã xác nhận mọi người đồng ý. Ghi âm mã hoá bằng khoá riêng từng cuộc họp, tự xoá sau 30 ngày, không có trong bản sao lưu ([ADR 0027](docs/adr/0027-ghi-am-cuoc-hop.md)).
- Từ điển và tên thành viên của một dự án chỉ gửi kèm cuộc họp của dự án đó. Khoá Gemini không vào địa chỉ yêu cầu hay nhật ký.
- Model đọc lời họp không có công cụ, không nhận email hay dữ liệu khác của Bộ não; câu nói trong cuộc họp được xử lý như dữ liệu.
- Biên bản chỉ gửi được sau khi duyệt nội dung, do chủ bấm gửi, tới người dự có trong danh bạ. Tin chưa rõ kết quả không tự gửi lại.
- Nhập một Bộ não: email, Zalo của thành viên phải nhập lại; cuộc họp hay lượt gửi đang chờ không tự chạy tiếp.
- Lỗi cơ sở dữ liệu không còn ghi giá trị của dòng dữ liệu vào nhật ký.
- Cơ sở dữ liệu: migration `0044_meetings`.

## [0.1.29] - 2026-12-23

Bản làm lại giao diện trên điện thoại (khung hẹp từ 720 px trở xuống) và chặn trợ lý đọc ghi chú của dự án khác. Bố cục trên máy tính và máy tính bảng giữ nguyên. Chi tiết ở [docs/release/v0.1.29.md](docs/release/v0.1.29.md).

### Bảo mật

- **Trợ lý không đọc được dữ liệu của dự án khác.** Hội thoại trong một dự án (của Eve hoặc của Trợ lý) chỉ tìm và đọc được ghi chú chung cùng ghi chú của chính dự án đó. Trước đây công cụ tìm và đọc ghi chú đi qua thư mục của mọi dự án. Ghi chú bị chặn trả lời như không tồn tại; việc lọc nằm ở máy chủ nên Model không đổi được.
- Hội thoại ngoài dự án vẫn đọc được mọi dự án. Việc theo lịch theo dự án của việc. Việc giao cho Team theo hội thoại đã giao. Chatbot trả lời khách không đọc được dự án nào.
- Cùng giới hạn cho công cụ đọc tệp, gửi tệp qua Zalo, đăng ảnh hoặc video lên Trang Facebook, chạy mã trong hộp cát, báo cáo rà soát bảo mật, tiêu đề luật thông báo. Nhật ký Eve tự ghi (hội thoại theo ngày, lần chạy của trợ lý, việc lặp) cũng ẩn với hội thoại của dự án.
- **Việc chạy nền giữ dự án của nơi giao:** tin, việc của Team, mục tiêu, mốc tự kiểm lại. Bài học của trợ lý có thêm phạm vi "Trong dự án". Tự học đọc mỗi lượt một dự án; điều học được từ dự án vào Ghi nhớ của dự án đó, không vào wiki chung.
- Đường dẫn ghi chú có ký tự NUL bị từ chối.
- Cơ sở dữ liệu: migration `0043_goal_project` thêm cột dự án cho mục tiêu và mốc tự kiểm lại.

### Đổi (chỉ trên điện thoại)

- **Thanh trên một hàng 48 px:** tên màn hình, bên dưới là tên Bộ não đang mở (chạm để đổi), tối đa bốn biểu tượng: tìm kiếm, tạo mới, chuông và "⋯". Màn hình con có mũi tên quay lại.
- **Ít nút hơn trên mỗi màn hình:** mỗi màn hình có một thao tác chính trên thanh trên, các thao tác còn lại nằm trong "⋯" của trang hoặc của từng dòng và mở thành bảng trượt từ dưới lên. Mục xoá luôn đứng cuối, màu đỏ. Tin nhắn và cuộc chat có thể chạm giữ để mở cùng bảng.
- **Chữ giải thích không còn chiếm chỗ:** phần mô tả và ghi chú của trang chuyển vào "⋯ > Giải thích trang này". Cảnh báo còn một dòng kèm nút Xem.
- **Danh sách chạy sát hai mép, dòng cao 44 đến 58 px;** nút, chip và ô nhập thấp hơn trong khi vùng bấm vẫn cao 44 px. Bộ lọc nằm trên một hàng chip vuốt ngang.
- **Menu Thêm:** bảng trượt có mọi màn hình ngoài thanh dưới; hàng cuối có nút sáng hoặc tối, ngôn ngữ, Khoá và Cài đặt hệ thống.
- **Chuông:** một bảng hai thẻ Thông báo và Phê duyệt; số trên chuông gồm tin chưa đọc cùng việc chờ duyệt.
- **Chatbot:** danh sách hội thoại mỗi dòng một cuộc chat, trong cuộc chat thanh dưới ẩn đi để nhường chỗ cho tin nhắn. Chọn ai trả lời, thông tin khách, bàn với Trợ lý, thẻ phân loại nằm trong bảng trượt. Bot, Kênh, Thống kê đều là danh sách gọn.
- **Trò chuyện và Trợ lý:** Model và mức suy nghĩ chọn ở dòng dưới tên cuộc trò chuyện; lịch sử và cột bên mở thành bảng trượt.
- **Nhiệm vụ, Dự án, Second Brain, Tệp tin, Việc định kỳ, Tự học, Team, Kỹ năng, Eve Store, Kết nối MCP, Kênh nhắn tin, Webhook, Thông báo, Phê duyệt, Tổng quan và toàn bộ Cài đặt** được bố trí lại theo cùng một bộ thành phần.

### Thêm (chỉ trên điện thoại)

- Tìm nhanh trên thanh trên của Nhiệm vụ, Dự án, Kết nối MCP. Ghim và lưu trữ dự án ngay từ danh sách. Nút chép mã ghép ở Kênh nhắn tin. Tìm ghi chú trên Đồ thị của Second Brain. Chọn thứ tự danh sách ghi chú trong "⋯" của Second Brain.
- Kéo tay nắm của bảng trượt xuống để đóng. Đổi khoá Webhook có hỏi trước.
- Bảng nhập và biểu mẫu đang có chữ chưa lưu thì hỏi trước khi đóng, kể cả khi máy chủ vừa từ chối. Nút Back của điện thoại đóng bảng đang mở, trang bên dưới giữ nguyên. Xoay ngang màn hình không làm mất chữ đang nhập hay câu báo lỗi.
- Câu báo lỗi hiện ngay trong bảng đang mở và không theo sang biểu mẫu mở sau.

### Sửa

- **Trợ năng trên điện thoại:** tên đọc lên của mỗi dòng khớp với chữ đang hiện; ô chọn Model mặc định của trợ lý Eve có tên.
- **Tài liệu hướng dẫn:** mô tả đúng vị trí các nút trên điện thoại.
- **Câu báo trên cả máy tính:** Team > Mục tiêu giữ câu từ chối trên màn hình; Dự án > Hướng dẫn báo "Đã lưu."; ghi chú khách trong Chatbot chưa lưu được thì có dòng báo để lưu lại hoặc bỏ; câu lỗi cũ mất khi đóng biểu mẫu Webhook hoặc khi mở Đổi tên tài khoản Zalo cá nhân khác; tạo xong một thử nghiệm cải tiến thì hai ô nhập được xoá trống.
- **Chữ đổi trên cả máy tính do phần phạm vi dự án:** hai đoạn giải thích ở Team > Tài liệu, câu hỏi khi hoàn tác lần học gần nhất ở Tự học, mục "Trong dự án" ở bộ lọc bài học, mục "Chỉ trong một dự án" ở phạm vi bài học của trợ lý. Tên đọc của nhóm nút cuối thanh bên là "Ngôn ngữ".
- **Không mất chữ vừa nhập (cả máy tính):** hướng dẫn của dự án đang viết dở còn nguyên khi mở phần khác của dự án rồi quay lại; tên cuộc trò chuyện mới và nhiệm vụ thêm nhanh mà máy chủ từ chối thì trở lại ô nhập để gửi lại.
- **Cài đặt > Hiển thị:** đổi ngôn ngữ xong, dòng "Đã lưu" hiện bằng ngôn ngữ vừa chọn.

### Kiểm thử

- Thêm kiểm thử phạm vi dự án cho từng nơi gọi: hội thoại, Trợ lý, việc theo lịch, Team, chatbot, công cụ đọc tệp.
- Rà soát độc lập lần cuối toàn bộ bản này: 1 lỗi High, 1 Medium, 18 Low; đã sửa và kiểm lại đạt (mục 3 của docs/release/v0.1.29.md).
- Thêm kiểm thử giao diện điện thoại cho từng màn hình. Kiểm thử toàn trình trên điện thoại quét thêm 10 màn hình về trợ năng (axe) và vùng chạm.

## [0.1.28] - 2026-12-23

Bản sửa lỗi sau đợt kiểm thử QA và bảo mật toàn bộ Eve v0.1.27 (102 phát hiện: 0 Critical, 12 High, 32 Medium, 58 Low). Chi tiết ở [docs/release/v0.1.28.md](docs/release/v0.1.28.md).

### Đổi

- **Tài liệu API mặc định tắt:** `/api/docs`, `/api/redoc` và `/api/openapi.json` không còn mở cho người chưa đăng nhập trên bản cài mặc định. Bật lại bằng `EVE_API_DOCS=true` khi cần.
- **Kỹ năng nhập từ tệp về ở trạng thái tắt** như tài liệu đã ghi. Hộp Nhập liệt kê các tệp mã kèm theo để đọc trước khi bật.
- **Quy trình chạy nền:** lần chạy tiếp tục tới hết khi đóng tab, rời trang hay tải lại. Nút Dừng ở Lịch sử chạy dừng được lần chạy nền. Mỗi cuộc trò chuyện chạy một quy trình tại một thời điểm.
- **Chatbot > Hội thoại:** khách đang chờ mà bot không trả lời (bot vừa bật lại, ngoài Giờ trực, câu trả lời gửi không được hoặc chờ quá 2 phút) nay nằm trong "Cần bạn".
- **Nhiệm vụ:** xoá nhiều nhiệm vụ cùng lúc có hỏi xác nhận, một nút Hoàn tác khôi phục cả lô.
- **Mã thiết lập lần đầu:** nhập sai không còn huỷ mã. Thiết bị nhập sai nhiều lần phải chờ, các lần sai được ghi vào nhật ký bảo mật (cập nhật ADR 0015).
- **Trò chuyện:** khi MAIN đang nghỉ, câu trả lời của thẻ dự phòng luôn kèm dòng nói rõ thẻ nào trả lời thay. Team, Mục tiêu và Quy trình cũng ghi rõ khi Model riêng của trợ lý không dùng được và Model khác trả lời thay.
- **Kết nối MCP:** máy chủ không trả lời bị ngắt sau khoảng 20 giây thay vì hơn một phút.
- **API:** xoá ghi chú trả về mã 200 kèm mã lần ghi để hoàn tác (trước là 204); bộ lọc `who=owner` của Hội thoại bị từ chối (nút lọc đã bỏ từ v0.1.27).

### Sửa

- **Google Gemini:** thẻ Gemini dùng được mọi công cụ ở mức An toàn và Toàn quyền, kể cả công cụ từ kỹ năng và máy chủ MCP (trước đây mọi lượt chat có công cụ lỗi HTTP 400). Gemini gọi công cụ xong viết được câu trả lời. Thẻ mới kết nối tự chọn Model mặc định mà tài khoản thật sự dùng được; một Model không còn tồn tại không làm cả key bị ghi là đang nghỉ 6 giờ.
- **Giọng nói:** nói thành chữ bằng Gemini chạy với Model đang chọn trên thẻ, không bị tắt khi Model chat của thẻ đang nghỉ.
- **Trò chuyện:** công cụ ghi nhớ báo lỗi khi lời gọi thiếu thao tác, không còn lặng lẽ liệt kê rồi để Eve nói đã nhớ. Đính kèm được tệp tới 20 MB, tệp quá lớn được báo đúng lý do. Ảnh vừa đính kèm hiện ngay trong ô soạn và trong tin đã gửi. Tìm trong lịch sử gõ "d" tìm được chữ "đ". Ô Model dưới khung chat của trợ lý ghi đúng Model riêng của trợ lý. Dòng báo chưa kết nối tự mất khi đã kết nối lại. Chưa kết nối Model nào thì khung chat không còn nêu tên một Model chưa có. Dòng Model việc nền ở trang Models không còn để trống tên Model.
- **Sao lưu và khôi phục:** nút "Quay lại dữ liệu trước khi khôi phục" chạy được (trước đây báo lỗi rồi âm thầm áp dụng ở lần khởi động sau). Yêu cầu hoàn tác bị treo do bản cũ để lại được bỏ đi khi cập nhật. Khôi phục từ đám mây chưa kết nối báo lỗi rõ ràng thay vì lỗi máy chủ. Bản sao lưu bị cắt cụt (chép dở) báo "Không đọc được bản sao lưu" thay vì lỗi máy chủ; "Kiểm tra khôi phục" báo không đạt cho tệp đó. Trang Sao lưu không còn có lúc hiện một nơi lưu là chưa có bản sao ngay sau khi việc sao lưu vừa xong (trạng thái việc được đọc trước nhật ký).
- **Tài khoản và dòng lệnh:** `eve owner unlock` có hiệu lực ngay trên Eve đang chạy. `eve learn status` chạy được sau khi Eve đã tự học. `eve owner reset-password` nhận `--password-stdin`; các lệnh `eve owner` và `eve secret set` báo một dòng lỗi rõ khi chạy không có terminal. Tên hiển thị nhận emoji ghép. Lời chào ở Tổng quan và màn khoá dùng tên hiển thị khi đã đặt. Nhật ký bảo mật viết chi tiết và tên sự kiện (bật xác thực 2 lớp, khôi phục dữ liệu, ghi và xoá tệp) bằng ngôn ngữ giao diện.
- **Nhắc hẹn và việc định kỳ:** nhắc hẹn lặp lại và việc chạy theo lịch báo một tin mới mỗi lần đến giờ, kể cả khi tin lần trước chưa đọc. Phân loại sự cố việc nền bằng Model chạy lại được. Dòng "Hoàn tác" của thao tác xoá không còn bị đẩy mất khi xoá liên tiếp.
- **Second Brain:** gõ `[[Tên ghi chú]]` trỏ đúng tới ghi chú có tên đó, kể cả tên có dấu hoặc emoji. Xoá ghi chú có nút Hoàn tác. Kho nhập từ Obsidian hoặc mở từ thư mục ngoài hiện ngay trên đồ thị. Ảnh nhúng kiểu Obsidian `![[ảnh.png]]` hiện trong ghi chú. "Mở thư mục ngoài" không còn đổi quyền truy cập của thư mục, hộp thoại nói trước những thư mục và tệp Eve sẽ thêm. Tìm trong nội dung ra kết quả cả khi mới gõ một phần của từ. Bảng nhiều cột trong ghi chú không còn bị ngắt từng vài chữ. Nhập kho ghi chú .zip nén bằng lệnh `zip` trên Linux hoặc macOS giữ đúng tên tệp tiếng Việt (trước đây tên có dấu bị hỏng, liên kết giữa các ghi chú bị gãy).
- **Tệp tin:** trước khi xoá tệp không hoàn tác được (lớn hơn 25 MB hoặc không nằm trong lịch sử), hộp xác nhận nói rõ là mất hẳn. Mở một tệp không còn che mất cột tên của danh sách. Trên điện thoại, bấm vào tệp là khung xem hiện ngay trong tầm nhìn. Tên tệp giữ được emoji. Liên kết tới tệp đã xoá báo đúng là tệp không còn.
- **Nhiệm vụ, Webhook, Tổng quan:** màn Webhook có nút chép khoá bí mật và hiện địa chỉ đầy đủ. Lời gợi ý của bảng Kanban nêu đúng phím tắt Alt + mũi tên. "Ghi chú gần đây" ở Tổng quan không còn bị tệp kỹ năng lấp kín.
- **Kỹ năng, MCP, Eve Store, Tự học:** lỗi kết nối máy chủ MCP hiện bằng câu dễ hiểu; địa chỉ MCP sai dạng bị từ chối thay vì lỗi máy chủ. Nhập được tệp .zip kỹ năng không có thư mục bọc ngoài. Eve Store không còn trả nguyên văn lỗi nội bộ khi không tải được gói. Eve Store nói đúng điều xảy ra với mục đã sửa bằng form; tìm kiếm khi đang ở một nhóm cho biết kết quả ở nhóm khác. Tab Cải tiến hiện tên kỹ năng và trợ lý thay cho mã nội bộ. Cảnh báo ở Tự học > Chờ duyệt hiện theo ngôn ngữ giao diện.
- **Trợ lý, Quy trình, Mục tiêu, Team:** xoá trợ lý đang ở trong Team hoặc Chatbot báo rõ vì sao chưa xoá được. Bấm đúp nút Giao chỉ tạo một Mục tiêu. Lỗi Model trong Quy trình và Team hiện bằng câu tiếng Việt dễ hiểu. Tab duyệt của Team hiện cả việc đang chờ Trưởng nhóm nghiệm thu. "Sửa yêu cầu" của một việc Team đổi luôn tiêu đề việc. Tên tệp Xuất team giữ được chữ có dấu (bỏ dấu). Lưu Quy trình chưa có tên báo đúng lý do. Chọn tệp không phải ảnh làm hình đại diện báo lỗi bằng câu đầy đủ. Liên kết tới team không còn tồn tại hiện câu báo dễ hiểu.
- **Chatbot và Hội thoại:** danh sách Hội thoại không còn dừng ở 50 cuộc chat, cuối danh sách có nút Xem thêm để tới mọi cuộc chat. Các lỗi kết nối và lỗi gửi tin hiện bằng câu dễ hiểu. Tệp có tên dài quá 120 ký tự được báo đúng lý do. Phụ đề trang nêu đủ các kênh đang hỗ trợ. Thẻ WhatsApp không còn hiện "✓" ở chỗ tên tài khoản chủ.
- **Giao diện trên điện thoại:** trang Chatbot bản tiếng Anh không còn tràn ngang; ô nhập của Hội thoại thấp hơn để còn thấy tin gần nhất; menu Phân loại nằm gọn trong màn hình; bảng Mức dùng hiện lại cột Tên; tiêu đề thẻ ở Tự học > Hoạt động không còn bị ép thành cột một chữ.
- **Giao diện chung:** hộp "Đưa hội thoại có sẵn vào dự án" cắt gọn tiêu đề dài, đóng được bằng Esc. Hộp Tạo dự án giữ tiêu điểm bàn phím. Khối mã cuộn ngang dùng được bằng bàn phím. Mở một màn hình lúc mất mạng thì Eve nói rõ là mất kết nối rồi tự mở khi có mạng lại. Giao diện tiếng Anh gọi mục Trợ lý là "Assistants", tên mức quyền của bot và tên kênh hiện bằng tiếng Anh. Bỏ cách gọi người dùng là "anh", "anh chị" ở các chỗ còn sót.
- **Tài liệu hướng dẫn:** ghi đúng quyền công cụ mặc định là Toàn quyền; tên menu, tên nhóm ở thanh bên cùng đường dẫn Cài đặt khớp với giao diện hiện tại.

### Bảo mật

- **Hộp cát:** không còn bị hỏng một slot (báo "Cannot fork") khi một tập lệnh để lại tiến trình con sau khi kết thúc.
- **Đăng nhập:** gửi nhiều lần đăng nhập sai cùng lúc không còn vượt được giới hạn 5 lần thử, cũng không làm thời gian khoá tăng gấp đôi. Thông báo "tài khoản tạm khoá" không còn cho biết tên đăng nhập nào có thật.
- **Nhật ký:** tên đăng nhập gõ sai (có thể là mật khẩu gõ nhầm ô) không còn được lưu nguyên văn; các dòng cũ được che khi cập nhật.
- **Kỹ năng hệ thống** không còn bị đè bằng bản trong Bộ não qua tạo mới, nhập tệp, đề xuất cải tiến, API ghi chú hay màn Tệp tin.
- **Nhập đè kỹ năng đang bật:** kỹ năng chỉ giữ trạng thái bật khi mô tả, nội dung và mọi tệp kèm theo không đổi; có thay đổi thì về trạng thái tắt để đọc lại.
- **Eve đã nhớ:** sửa một ký ức nay qua cùng bước kiểm bí mật như khi thêm; mật khẩu và token bị từ chối.
- **Chatbot:** hai bot dùng chung một Trợ lý không còn đọc tệp trong thư mục riêng của nhau.

### Ghi chú

- Không đổi cơ sở dữ liệu. Không thêm thư viện bên thứ ba.
- Hình ảnh hộp cát (`eve-sandbox`) được dựng lại khi cập nhật.

## [0.1.27] - 2026-12-22

### Đổi

- **Chatbot > Hội thoại, ô soạn tin gửi khách:** thiết kế lại gọn trong một khung giống ô nhập của Trò chuyện. Nút đính kèm (kẹp giấy) nằm bên trái, "A.I. soạn nội dung" và nút Gửi tròn nằm bên phải cùng một hàng. Ô nhập cao một dòng rồi tự cao theo nội dung (khoảng sáu dòng thì cuộn). Tệp đã chọn hiện ngay trong khung. Dòng nhắc về tiếp quản viết ngắn lại. Màn hẹp thì "A.I. soạn nội dung" chỉ còn biểu tượng.
- **Eve Store:** mỗi trang hiện 16 thẻ (4 cột × 4 hàng) thay cho 20 thẻ.

### Thêm

- **Eve Store:** menu thả "Loại" có thêm mục "Tất cả" đứng đầu, gồm cả trợ lý lẫn kỹ năng. Mặc định vẫn là Khuyên dùng.

### Bỏ

- **Chatbot > Hội thoại:** bỏ nút lọc "Bạn xử lý". Các cuộc chat đã tiếp quản vẫn nằm trong "Tất cả" và vẫn có nhãn "Bạn xử lý" trên từng dòng.

### Sửa

- **Chatbot > Hội thoại:** trên màn hình thấp, khi có câu A.I. soạn đang chờ duyệt thì nút Gửi của ô nhập không còn bị đẩy ra ngoài khung. Tên tệp dài được cắt gọn, nhiều tệp thì danh sách tự cuộn.

### Ghi chú

- Chỉ đổi giao diện, không đổi cơ sở dữ liệu hay API.

## [0.1.26] - 2026-12-21

### Thêm

- **Bộ cài cho máy Linux cá nhân có giao diện (Ubuntu Desktop 24.04 và 26.04):** thêm tuỳ chọn `--may-ca-nhan` cho `deploy/eve-cai-dat.sh` (`sudo bash eve-cai-dat.sh --may-ca-nhan`). Eve chỉ mở trên chính máy đó (127.0.0.1), thư mục làm việc chung là `~/Eve` (bộ cài cấp quyền cho cả người dùng lẫn Eve bằng ACL để hai bên đọc và sửa được tệp của nhau), bộ cài hỏi tên đăng nhập và mật khẩu ngay, rồi tạo biểu tượng **Eve Brain** trong menu ứng dụng và trên Desktop. Bấm biểu tượng thì Eve mở thành cửa sổ riêng không thanh địa chỉ (Chrome, Chromium, Edge hoặc Brave; chỉ có Firefox thì mở trong một tab). Eve chưa chạy thì bộ mở bật dịch vụ rồi chờ. Chạy lại lệnh trên máy đã cài Eve (đã lên v0.1.26) thì thêm biểu tượng và đổi thư mục làm việc sang `~/Eve`, Eve được dựng lại và khởi động lại một lần. `--go` gỡ cả biểu tượng và giữ nguyên dữ liệu cùng `~/Eve`. Hướng dẫn: `docs/deploy/cai-dat-may-ca-nhan-linux.md`.

### Ghi chú

- Không đổi cơ sở dữ liệu, API hay giao diện Eve. Bộ cài cho máy chủ (không có `--may-ca-nhan`) chạy y như cũ.
- Bộ mở và biểu tượng nằm ở `/usr/local/lib/eve-desktop` (chủ root) và đọc cổng từ `.env` mỗi lần mở, nên bản cập nhật Eve không cần cài lại chúng.
- Chỉ Ubuntu 24.04 và 26.04. Windows (WSL2) làm ở giai đoạn sau của v0.1.26. Chưa có gói `.deb`.
- Bài thử tự động `tests/installer/chay-thu.sh` thêm phần máy cá nhân (từ chối khi chạy bằng root, chỉ mở trên máy này, quyền ACL của `~/Eve`, bộ mở, chạy lại, gỡ).

## [0.1.25] - 2026-12-21

### Đổi

- **Eve Store, giao diện:** mỗi trang hiện 20 thẻ (4 cột × 5 hàng; màn hẹp hơn còn 3, 2 hoặc 1 cột) kèm thanh số trang ở cuối. Ba tab Khuyên dùng, Trợ lý, Kỹ năng chuyển thành menu thả "Loại" cạnh ô tìm kiếm (mặc định Khuyên dùng). Các tab bên dưới giờ là các nhóm của loại đã chọn: "Tất cả" đứng đầu, các nhóm xếp theo ABC, mỗi tab kèm số gói. Đổi loại, nhóm hoặc từ khoá thì quay về trang 1.

### Thêm

- **Ảnh và tệp trong Hội thoại của Chatbot (Zalo cá nhân):** ảnh khách gửi hiện thẳng trong khung hội thoại (bấm để mở ảnh lớn) thay cho dòng "[photo] liên kết", tệp hiện thành thẻ có tên và nút Tải về. Ô nhập có nút Đính kèm ảnh hoặc tệp (tối đa 10 tệp mỗi lần, 25 MB mỗi tệp, có thể dán ảnh vào ô nhập); lời gõ đi kèm tệp đầu tiên. Gửi tệp cũng là tiếp quản như gõ tay. Ảnh và tệp chủ gửi từ Zalo hay từ Eve đều hiện lại trong hội thoại. Có sẵn trong Eve, không cần cài gói mở rộng.
- Ảnh gửi từ Eve đi kèm chiều rộng và chiều cao (trước đó thư viện không có số đo nên Zalo nhận ảnh không rõ kích thước).

### Sửa

- **Trả lời trong nhóm Zalo báo "invalid text":** khi tin cuối của khách là liên kết hay ảnh thì lời trả lời của chủ không gửi được vì Eve trích dẫn tin đó mà Zalo chỉ cho trích tin chữ. Giờ Eve chỉ trích dẫn tin chữ gần nhất của khách, không có thì gửi trơn. Máy phụ trợ Zalo cũng không bỏ cả lời trả lời của chủ hay của bot khi tin cần trích không dùng được.

### Ghi chú

- Ảnh và tệp được lấy lại từ Zalo mỗi lần mở (qua Eve, có phiên đăng nhập của chủ), kiểu ảnh đọc từ chính nội dung tệp và tệp không bao giờ chạy trong trang. Tin cũ hơn thời gian máy phụ trợ giữ lịch sử (mặc định 30 ngày) báo "Không tải được ảnh". Telegram và Messenger chưa có phần gửi tệp (nút ẩn), giọng nói và video chưa hiện trong khung.
- Trang Eve Store chỉ đổi giao diện: không đổi cơ sở dữ liệu, API hay danh mục gói. Phần ảnh và tệp thêm hai API mới trong Chatbot (xem ảnh hoặc tệp, gửi tệp) và không đổi cơ sở dữ liệu.
- Bảo mật phần tệp: tên tệp bị bỏ ký tự ẩn và ký tự đảo chiều chữ (tránh giả đuôi tệp), nginx của Docker nhận tệp tới 25 MB riêng cho đường gửi tệp, tải về dùng phần mở rộng đã làm sạch. Thẻ tệp không có viền do thiếu màu đã sửa; ảnh chưa tải giữ chỗ để khung vẫn cuộn xuống tin mới nhất; lỗi tệp không hợp lệ hiện bằng tiếng Việt; gửi tệp xoá bản nháp bot đang chờ.
- Trang Eve Store: nút Trước và Sau không mất vị trí bàn phím khi tới trang đầu hoặc trang cuối; nhóm đã chọn mà biến mất sau khi làm mới danh mục thì tự về Tất cả; tên nhóm rất dài được cắt bằng dấu ba chấm.

## [0.1.24] - 2026-12-21

### Thêm

- **Eve Store** (menu Kết nối > Eve Store, địa chỉ `/store`): trợ lý và kỹ năng làm sẵn. Ba tab: Khuyên dùng, Trợ lý (119 gói) và Kỹ năng (38 gói). Mỗi gói chép nguyên văn từ công trình gốc MIT hoặc Apache-2.0 (21 công trình, xem `server/eve/store/bundled/NOTICES.md`), giữ giấy phép của tác giả. Bấm Xem và cài để thấy gói sẽ thêm gì, giấy phép, nguồn và mã kiểm tra sha256; chỉ khi bấm Cài đặt mới ghi, trong một lần ghi của Bộ não nên Hoàn tác được. Có nhãn Đã cài, Có bản mới, nút Cập nhật và Gỡ (không có chuông thông báo).
- **An toàn của Eve Store:** danh mục là một tệp JSON công khai trên GitHub của dự án, tải ở phía máy chủ qua HTTPS với chặn địa chỉ nội bộ (cùng lớp bảo vệ của `web_fetch`), lưu tạm 6 giờ (`EVE_STORE_INDEX_URL`, `EVE_STORE_CACHE_HOURS`). Bản sao danh mục và các gói nhỏ có sẵn trong Eve nên Store mở được khi mất mạng. Gói chỉ được đọc trong bộ nhớ (không giải nén ra đĩa), chỉ nhận tệp văn bản, từ chối liên kết, đường dẫn lạ và tệp quá lớn và so mã sha256 với danh mục trước khi ghi. Đồ bạn đã tự tạo trùng tên được giữ nguyên và bị bỏ qua. Trợ lý cài từ Store được đánh dấu là nội dung bên thứ ba. Kỹ năng có tệp mã (script) được cài ở trạng thái TẮT và màn xác nhận liệt kê các tệp mã.
- **Telegram, kiểm định dạng mã bot:** Eve kiểm tra mã bot dạng `123456789:AAxxxx` khi lưu ở Kênh nhắn tin và khi thêm kênh Telegram cho Chatbot và từ chối mã thiếu phần số trước dấu hai chấm (lỗi đã gặp ngày 20/12). Nút Lấy mã ghép không cấp mã khi bot chưa kết nối được Telegram. Thẻ kênh hiện lý do khi bot không nhận được tin.

### Ghi chú

- Công cụ dựng danh mục nằm ở `scripts/store/` (danh sách gói đã chọn, `build_catalog.py`). Hai gói không được đưa vào vì thiếu bản giấy phép gốc hoặc không có nội dung dùng được: Vercel (React và web) và FlowKit.
- Tên và mô tả tiếng Việt của các gói lấy từ bộ mẫu mà gói được chọn ra (xem `NOTICE.md` trong từng gói).
- Không đổi cơ sở dữ liệu. Gói nào đã cài được nhớ bằng dấu `store` trong chính ghi chú của trợ lý và kỹ năng (không có tệp danh sách riêng), nên Hoàn tác, khôi phục hay sửa tay không làm lệch trạng thái Đã cài.
- Cập nhật một gói có tệp mã mới hoặc đã đổi sẽ tắt lại kỹ năng đó (bạn đọc mã rồi bật lại).
- Trợ lý hoặc kỹ năng cài từ Store mà bạn sửa tên, vai trò hay nội dung trong form trở thành của bạn: Gỡ giữ lại và Cập nhật không ghi đè.
- Kênh nhắn tin: mã bot Telegram sai dạng được báo ngay khi bấm Lưu (trước khi hỏi mật khẩu) với hướng dẫn định dạng. Thẻ kênh chỉ báo lỗi sau 3 lần lấy tin hỏng liên tiếp và phân biệt mã bị từ chối với lỗi mạng. Chỉ Telegram kiểm tra bot trước khi cấp mã ghép.
- Khi danh mục trên mạng chưa mở được, Store báo bằng một câu tiếng Việt và các gói chỉ có trên mạng chưa bấm cài được.
- Nhật ký bảo mật ghi cả lần cài, cập nhật hoặc gỡ gói Store bị từ chối hay thất bại (mã sha256 khác, gói hỏng, không tải được), kèm lý do.
- Màn xác nhận cài của Eve Store có nút Xem nội dung cạnh mỗi trợ lý, kỹ năng và tệp mã: đọc nguyên văn lời dặn, nội dung kỹ năng và script trước khi bấm Cài đặt (đọc từ gói, không ghi gì).

## [0.1.23] - 2026-12-19

### Thay đổi

- **Kênh nhắn tin:** khung các tab và thẻ kênh chỉ rộng tối đa 72rem (khoảng một nửa màn hình rộng), căn trái; phần trống bên phải để dành cho chức năng sau. Trước đây thẻ kênh trải hết chiều ngang màn hình.
- **Kênh nhắn tin, ô Mã bot (token) và Tài khoản chủ:** hai ô nằm ngang nhau trên cùng một hàng. Dòng nhãn hai bên cao bằng nhau và ô Tài khoản chủ cao đúng bằng ô Mã bot, cả khi đã ghép chủ và trên màn hình cảm ứng (dòng "Mã bot" có thêm nhãn "đã lưu" và nút Xoá nên trước đây ô bên dưới bị đẩy lệch xuống).

### Sửa lỗi

- **Chatbot, thêm kênh Telegram:** khi không nhận được trả lời từ Telegram, Eve báo lý do rõ ràng sau tối đa 35 giây (trước đây chờ lâu hơn giới hạn của đường hầm Cloudflare nên màn hình chỉ hiện "Chưa làm được:" mà không có lý do). Lời báo lỗi của mọi màn hình nay luôn có nội dung: nếu câu trả lời không phải của Eve (đường hầm hoặc proxy) thì hiện mã HTTP và ghi "(Cloudflare)".
- **Chatbot, ảnh khách Messenger:** lý do Meta không cho lấy ảnh nay hiện ngay trên dòng kênh Messenger (Chatbot, tab Kênh). Trước đây chỉ có trong nhật ký của bot mà giao diện không có màn hình nào xem nhật ký đó.

### Ghi chú

- Đây là nội dung của PR 172 (đánh số 0.1.21 nhưng chưa từng phát hành), đưa lên trên v0.1.22. Không có bản phát hành v0.1.21.

## [0.1.22] - 2026-12-19

### Sửa lỗi

- **Telegram, lấy mã ghép:** kênh Telegram luôn tự hỏi Telegram xem có tin mới (long polling, chỉ gọi ra ngoài) giống mã nguồn mẫu, kể cả khi Eve có địa chỉ công khai. Không còn phụ thuộc webhook hay Cloudflare nên tin `/pair` luôn đến được Eve. Eve không đăng ký webhook cho Telegram nữa (nút "Lấy mã ghép", đổi token, đổi địa chỉ và lệnh `channel webhook`). Zalo Bot giữ cách cũ.
- **Chatbot, ảnh khách Messenger:** Nhật ký của Chatbot luôn nêu lý do khi không lấy được ảnh: lỗi tải ảnh từ máy chủ của Meta, tệp không phải ảnh hoặc Meta trả lời không kèm ảnh.
- **Thanh mức suy luận:** viền thanh không còn mất ở 4 góc bo (ô trượt mang viền ô nhập chung, bị khung tròn cắt mất góc).
- **Ô màu tròn:** ô màu của ảnh đại diện trợ lý và ô màu của tag Chatbot là hình tròn thật (trước bị nút chuẩn kéo thành hình bầu dục).
- **Menu ba chấm:** bấm ra ngoài menu hoặc nhấn Esc là đóng (trước chỉ đóng khi bấm lại nút ba chấm), ở danh sách Trợ lý / Quy trình, thẻ và tài khoản ở Models AI, bảng chọn biểu cảm ở Team.
- **Nút tròn bị kéo thành hình bầu dục:** ô màu dự án, nút bút sửa ở Chatbot, nút xoá tag ghi chú, nút tích việc, nút (?) chú thích và nút trong thẻ đang làm ở ô chat giữ đúng hình tròn.

### Thay đổi

- **Models AI > Kết nối thêm nhà cung cấp:** tối đa 8 ô mỗi hàng, nhiều hơn thì xuống hàng (11 ô thành 8 + 3); màn hình hẹp thì ít ô hơn mỗi hàng để tên không tràn khỏi ô.
- **Cài đặt trợ lý:** hàng "Quyền dùng công cụ" và "Mức suy luận" có nhãn và ô chọn cùng một hàng; dòng chú thích nằm riêng một dòng bên dưới, chỉ một dòng (cột hẹp thì cắt bằng "…", bấm vào để xem đủ). Dòng "Lưu trợ lý trước rồi mới gắn tài liệu." cũng vậy.
- **Ảnh đại diện trợ lý:** "Tải ảnh lên" và "Đổi hình đại diện" cùng một hàng (nút "Xoá ảnh" thành nút biểu tượng ở góc ảnh); ô màu nhỏ hơn 30%, trên màn hình cảm ứng vẫn có vùng bấm 44px.
- **Kết nối MCP, thẻ Meta và Threads:** nút dài "Đăng nhập lại hoặc thêm Trang" thay bằng "+ Thêm Trang" kèm nút biểu tượng "Đăng nhập lại"; link Tài liệu cùng hàng. Thẻ Threads tương tự ("+ Thêm tài khoản").
- **Kết nối MCP, nhãn trạng thái** ("2 Trang", "Đã thêm"...) về lại dòng riêng dưới tên thẻ, sát lề trái; tên thẻ và nhãn phân loại không còn tràn.
- **Chatbot > Hội thoại, chia đoạn như Zalo:** nhãn ngày ở giữa khi sang ngày mới ("Hôm nay", "Hôm qua", "T2 14/12/2026"); các tin liền nhau của cùng một người trong vòng 5 phút gộp thành một cụm, tên và ảnh chỉ ở tin đầu, giờ chỉ ở tin cuối. Dưới tin chỉ hiện giờ (11:21), không kèm ngày; đưa chuột vào giờ để xem đủ ngày giờ.

### Ghi chú

- Chưa làm trong bản này: Eve Store (đang chờ chọn gói mẫu).

## [0.1.20] - 2026-12-19

### Sửa lỗi

- **Telegram, ghép tài khoản chủ:** bấm "Lấy mã ghép" khi kênh chưa đăng ký webhook (dòng "chưa đăng ký webhook") thì Eve đăng ký webhook trước rồi mới đưa mã. Trước đây mã vẫn hiện nhưng bot không nghe được tin `/pair` nên không bao giờ ghép được; nếu đăng ký lỗi thì lý do hiện ngay thay cho mã.
- **Chatbot, avatar Messenger:** khi Meta trả lời trống cho lời gọi đầu (chỉ có id) thì Eve thử tiếp danh sách trường thứ hai rồi thử cạnh `picture` của khách (bỏ ảnh silhouette mặc định). Khi không lấy được ảnh nào, Nhật ký của Chatbot ghi (tối đa mỗi giờ một lần cho mỗi Page) lý do thật Meta trả về, kèm mã phụ và câu thông báo ngắn của Meta, để biết ngay có phải do thiếu quyền Advanced Access hay không.

## [0.1.19] - 2026-12-19

### Thay đổi

- **Kết nối MCP > Đang kết nối:** mỗi kết nối là một tab con có logo (GitHub, Kết nối Meta, Threads, Google Workspace và từng máy chủ MCP); bấm tab để mở phần thiết lập. Thẻ Meta nhiều Trang xếp 2 cột trong tab nên không còn tràn khổ.
- **Kết nối MCP > Thư viện MCP:** mọi thẻ có logo trước tên (thẻ chưa có logo riêng dùng biểu tượng phích cắm, kể cả thẻ thêm về sau); nhãn phân loại và link "Tài liệu" dồn về mép phải thẻ.
- **Kênh nhắn tin:** trang dùng hết chiều ngang; các tab vẫn căn trái, phần trống để dành cho chức năng sau.
- **Đồ thị Second Brain:** Logo E nét hơn (điểm tròn đặc, đủ độ đậm) ở cả đồ thị 3D lẫn 2D; ánh sáng chạy theo viền logo có thêm ở đồ thị 2D. Phần còn lại giữ nguyên.
- **Logo Zalo:** thay bằng logo Zalo mới (bong bóng và chữ Zalo, vẽ lại thành vector) ở mọi nơi hiện logo kênh Zalo.

### Ghi chú

- Chưa làm trong bản này: Eve Store (thư viện Khuyên dùng và Trợ lý), đang chờ bảng câu hỏi làm rõ.

## [0.1.18] - 2026-12-19

### Bổ sung

- **Models AI, thẻ mới:** Ollama Cloud (khoá API ollama.com, danh sách Model đọc từ `/v1/models` rồi `/api/tags`), Muse (khoá API chính thức dev.meta.ai, `muse-spark-1.3`); thẻ Ollama đổi tên thành Ollama (Local). Hướng dẫn từng bước nằm ngay trong khung kết nối của mỗi thẻ; Ollama (Local) có hướng dẫn cài và mở cổng cho Eve.
- **Danh sách Model Claude** (Claude Code và Anthropic API) đủ hơn: thêm fable-5-2, fable-5-1, opus-5, sonnet-5, opus-4-8, sonnet-4-6, haiku-4-5; giới hạn mỗi nhà cung cấp tăng lên 16 Model.
- **Trợ lý > Hội thoại:** nút "Tạo dự án mới" ra ngoài, thành nút biểu tượng thư mục cạnh danh sách dự án.

### Thay đổi

- **Mức suy nghĩ (Effort):** toàn bộ chữ tiếng Việt (Nhanh hơn, Thông minh hơn, Khuyên dùng, mức Tắt/Nhẹ/Vừa/Cao/Rất cao/Tối đa); thanh trượt có dải màu nhạt đến đậm theo màu thương hiệu của hệ thống; sửa góc "Nhanh hơn" bị cắt (viền focus bị che).
- **Chatbot, bảng khách:** ô Hồ sơ khách hàng và Ghi chú cao hơn; bỏ dòng chú thích "Đã đồng bộ làm tên gợi nhớ trên Zalo".
- **Trợ lý > Cài đặt:** "Quyền dùng công cụ" thành một hàng như các hàng khác.
- **Models AI > Model việc nền:** chữ "Đã lưu." hiện ở góc phải trên của khối thay vì đầu trang.

### Ghi chú

- Rà soát đồng bộ tên Zalo (tên gợi nhớ): không phát hiện lỗi mới ngoài bản 0.1.17.
- Chưa làm: Google Antigravity CLI (cần chương trình `agy` và đăng nhập riêng, sẽ làm thành một đợt riêng); cổng Muse bằng cookie.

## [0.1.17] - 2026-12-18

### Sửa lỗi

- **Chatbot > Hội thoại báo "internal server error":** Zalo trả thời điểm đổi tên gợi nhớ theo micro giây, bản 0.1.16 hiểu là mili giây và lưu một mốc rơi vào năm 58801, nên cả danh sách Hội thoại lỗi 500 với khách có tên gợi nhớ. Nay nhận đúng giây, mili, micro và nano giây, bỏ mốc ngoài khoảng 2000–2100; mốc sai đã lưu không còn làm hỏng danh sách.
- **Trợ lý, danh sách bên trái bị co, tên bị cắt:** lớp CSS của hàng trong tab Cài đặt trùng tên với dòng của danh sách Trợ lý; đã tách riêng.
- **Chatbot, form bot:** "Trong nhóm, bot nói khi" nằm ngay dưới "Ai được bot trả lời" ở cột trái, không còn khoảng trống khi cột nhãn Zalo bên phải cao.
- **Đồng bộ tên Zalo bền hơn:** chạy riêng bên cạnh vòng đọc tin của bot (không làm chậm hay dừng bot, không báo lỗi kết nối cho tài khoản; lỗi chỉ ghi nhật ký); bỏ qua khi chưa có danh sách mới từ Zalo; sidecar cũ chưa có lệnh tên gợi nhớ thì tên chờ gửi lại sau; kênh chỉ ghi nhật ký không xoá bot của hồ sơ khách.

## [0.1.16] - 2026-12-18

### Bổ sung

- **Cài đặt hệ thống > Giới thiệu** trở lại, đứng đầu danh sách (trên Models AI): logo Eve Brain, "Phiên bản X · phát hành ngày …", Website https://eveone.vn, ô "Thông tin bản quyền và Giấy phép" (Phát triển bởi Ngô Thành Trung (Trung NT), Giấy phép MIT, ý tưởng tham khảo ghi trong NOTICE). API mới `GET /api/system/version` cho mọi phiên đăng nhập (`/api/system/about` vẫn chỉ cho chủ).
- **Hội thoại (Chatbot), bảng bên phải:** hai tab Thông tin | Bàn với Trợ lý (bỏ tab Ghi chú). Tab Thông tin chia ba ô nền xám nhạt: Thông tin khách (bút sửa luôn hiện ở từng dòng Tên, Xưng hô, Số điện thoại, Email; sửa ngay tại dòng, Enter/✓ lưu, Esc/✕ huỷ; bỏ hộp sửa chung), Hồ sơ khách hàng (ô nền ấm, nút (i) giải thích, tự lưu khoảng 1 giây sau khi ngừng gõ và khi rời ô, "Đang lưu…/Đã tự lưu"), Ghi chú (ghi chú riêng và "Chỉ dặn cho khách này"). Tab Bàn với Trợ lý: phần trao đổi cuộn ở trên, bốn gợi ý "Nên xử lý sao?", "Vì sao bot nói vậy?", "Soạn tin chốt", "Dạy bot" (bấm chỉ điền vào ô, không tự gửi) và ô nhập ở cuối.
- **Sửa tên khách, đồng bộ hai chiều với Zalo cá nhân:** tên chủ đặt thành tên gợi nhớ (alias) của người bạn đó trên Zalo; sidecar đọc danh sách tên gợi nhớ mỗi 15 phút cho mỗi tài khoản và Eve đọc lại khi mở cuộc chat (tối đa một lần mỗi phút); bên sửa sau cùng thắng; xoá trống tên thì về tên của kênh và gỡ tên gợi nhớ. Khách chưa là bạn, Zalo OA và kênh khác: chỉ đổi trong Eve, ghi rõ dưới tên. Tài khoản Zalo đang ngoại tuyến thì chờ và thử lại (tối đa 3 lần). Bot dùng tên mới khi trả lời. Nhật ký kiểm toán `chatbot.contact.name` chỉ ghi trạng thái, không ghi tên.
- **Dự án:** ô chat của hội thoại trong dự án có nút chọn Model, Mức suy nghĩ và vòng tròn mức dùng ngữ cảnh; lựa chọn chỉ cho hội thoại đang mở.
- **Trợ lý, dự án theo từng trợ lý:** tab Lịch sử có nút lọc Tất cả hội thoại / Chưa xếp nhóm / từng dự án (biểu tượng, số hội thoại, chấm chưa đọc, dự án ghim lên đầu), nút ✕ bỏ lọc, Tạo dự án mới, menu ⋮ của dự án (Ghim, Mở Hướng dẫn, Mở File, Mở Link, Đổi icon, Đổi tên, Xoá: hội thoại của trợ lý chỉ bị gỡ khỏi dự án, xoá cần mã xác minh), thẻ tên dự án trên mỗi dòng, ô "Tìm trong hội thoại của trợ lý này…" (tìm phía máy chủ theo tiêu đề và nội dung). Lựa chọn lọc nhớ theo từng trợ lý; hội thoại mới khi đang lọc vào luôn dự án đó. Dùng Dự án sẵn có của Eve; hội thoại trợ lý trong dự án được nạp Hướng dẫn, ghi nhớ và tài liệu của dự án, vẫn giữ vai trò, Model và mức suy luận riêng. `GET /api/chat/search` nhận thêm `persona`.
- **Trợ lý, nút "…" ở mỗi hội thoại** (dùng chung menu với Trò chuyện cùng Eve): Ghim lên đầu, Chuyển vào dự án, Đổi tên, Xuất .md, Đánh dấu chưa đọc/đã đọc, Lưu trữ, Xoá (thay nút thùng rác); thêm dòng Đã lưu trữ.

### Thay đổi

- **Chatbot, form bot:** "Trợ lý" đổi thành "Chọn trợ lý gắn Bot"; "Ai được bot trả lời" sang cột trái dưới "Trả lời trên kênh"; "Nhãn Zalo bot không tham gia" lên hàng trên ở cột phải, mọi nhãn hiện thành danh sách tích (cuộn khi nhiều), không còn menu thả; vẫn có "Quản lý thẻ phân loại".
- **Trợ lý, tab Cài đặt:** "Quyền dùng công cụ" chuyển từ tab Lịch sử sang tab Cài đặt (trên Skills) và thành mức mặc định của trợ lý, lưu cùng nút Lưu thay đổi; hội thoại với trợ lý dùng mức này. Tên, Vai trò, Tài liệu & link, Model, Mức suy luận mỗi mục một hàng (nhãn trái, ô phải); "Mô tả ngắn" thành chữ gợi ý của ô Vai trò; các nhóm mục cách nhau bằng đường kẻ. Bỏ dòng "Ghi chú, file, link và repository gắn ở đây đi theo trợ lý…".
- Liên kết website ở Giới thiệu đủ 44 px trên màn hình cảm ứng.

### Sửa lỗi (kiểm duyệt QA)

- Trợ lý trong dự án: Hướng dẫn của dự án không thay được tên và vai trò của trợ lý.
- Xoá dự án từ trang Trợ lý: kiểm mã xác minh trước, rồi gỡ mọi hội thoại của trợ lý (kể cả đã lưu trữ) và xoá dự án trong một giao dịch (`POST /api/projects/{id}/trash` nhận `detach_persona`).
- Quyền dùng công cụ lưu riêng cho từng hội thoại trợ lý (cột mới `conversations.meta`, migration 0042); hội thoại mới dùng mức mặc định của trợ lý; lượt hỏi từ kênh (Telegram, Zalo…) chạy theo mức của kênh nhưng không đổi mức đã lưu của hội thoại.
- Số hội thoại, chấm chưa đọc và bộ lọc dự án của trợ lý tính trên toàn bộ hội thoại (API mới `GET /api/chat/persona-projects`), không chỉ 100 hội thoại mới nhất; đổi sang trợ lý khác có cùng bộ lọc vẫn nạp đúng theo bộ lọc.
- Tìm tiêu đề hội thoại trợ lý không phân biệt hoa thường và dấu tiếng Việt.
- Hội thoại workflow và Eve Core không chuyển được vào dự án.
- Zalo: lỗi tạm thời không còn bị coi là "Zalo từ chối" (thử lại sau); tên đồng bộ hỏng được thử lại sau 6 giờ (tối đa 2 lần, kể cả tên đã hỏng từ bản trước); sidecar đọc tên gợi nhớ đúng mỗi 15 phút, nghỉ giữa các trang, danh sách bị cắt không làm xoá tên; cắt tên 60 ký tự giống nhau ở sidecar và máy chủ (không cắt đôi emoji); tên chủ đang chờ đồng bộ không bị tên gợi nhớ cũ ghi đè; lưu hồ sơ khách chống ghi đè đồng thời; làm mới một khách chỉ đọc hồ sơ của khách đó.
- Dự án: Model và Mức suy nghĩ chọn trước câu hỏi đầu tiên được giữ cho cả hội thoại mới.
- Hồ sơ khách hàng: lưu nốt nội dung đang gõ khi đóng bảng; ô hồ sơ đủ tương phản ở chế độ tối.
- Truy cập: nút (i)/(?) mở bằng chạm hoặc bàn phím (thay chú thích khi rê chuột); tab Thông tin | Bàn với Trợ lý đúng chuẩn tab (phím mũi tên, Home/End); trả tiêu điểm về nút sửa sau khi lưu/huỷ; menu lọc dự án đi bằng phím mũi tên, Tab thì đóng; dòng nhãn đủ 44 px trên màn hình cảm ứng; ẩn chọn quyền công cụ khi trợ lý tắt công cụ.

## [0.1.15] - 2026-12-17

### Sửa lỗi

- **Team, bước của bot không sửa được prompt:** `eve_improve` từ chối mọi lượt của Team ngay từ đầu, nên dù Trưởng nhóm đã duyệt, bot vẫn gặp lỗi "a team step or a chatbot cannot change Eve" và không tạo được đề xuất nào. Nay một bước Team có thể đọc `status` và `save`, nhưng `save` chỉ tạo **đề xuất chờ duyệt** trong Tự học > Chờ duyệt (chủ duyệt mới áp dụng), không bao giờ ghi thẳng; `undo`, `report`, `history`, `update` vẫn bị từ chối. Chatbot trả lời khách vẫn bị từ chối hoàn toàn. Chỉ áp dụng cho tệp của Trợ lý, kỹ năng, quy trình và ghi nhớ trong Brain (không phải prompt của Chatbot).
- **Trợ lý, cột phải (tab Lịch sử):** nút "Hội thoại mới" và các dòng hội thoại không còn tràn ra ngoài khung khi tiêu đề dài (cột lưới tự giãn theo chữ dài; nay giới hạn bằng khung). Ngày giờ không bị cắt.
- **Trợ lý, xoá hội thoại:** mỗi dòng hội thoại có nút thùng rác (hiện khi rê chuột, luôn hiện trên màn hình cảm ứng), bấm thì hỏi "Xoá hẳn …? Không khôi phục được." rồi mới xoá.
- **Team, tab "Lên tiếng" và "Mục tiêu":** nội dung dài làm cả cột cuộn và đẩy tiêu đề cùng hàng tab ra khỏi màn hình, hàng tab bị cắt chân chữ. Nay chỉ phần nội dung của tab cuộn, tiêu đề và hàng tab đứng yên (cũng áp dụng cho tab "Phép thử", vốn sát lề trái).
- **Menu bên trái:** thu hẹp từ 248 px xuống 215 px trên máy tính và máy tính bảng (chữ "Cài đặt hệ thống" vẫn hiện đủ, không bị cắt). Điện thoại giữ nguyên 280 px.
- **Menu trên điện thoại:** dòng số phiên bản (v0.1.15) căn thẳng với mép trái ảnh đại diện (trước đây lệch 8 px). Hàng nút dưới cùng (Thêm, Dự án, Nhiệm vụ, Trò chuyện, Tổng quan) nâng lên 3 px (cách mép dưới 8 px thay vì 5 px). Ảnh đại diện ở góc dưới menu lớn hơn 10 px (40 px thay vì 30 px); ảnh đại diện trong Cài đặt > Tài khoản và bảo mật cũng có bán kính tăng 10 px (đường kính 60 px thay vì 40 px).
- **Chatbot, Messenger Facebook:** khi hồ sơ của khách trả về rỗng (ứng dụng Meta chưa có Advanced Access "Business Asset User Profile Access", nên khách ngoài nhóm của ứng dụng không đọc được tên và ảnh), Eve lấy tên khách từ cuộc trò chuyện của Page với khách (chỉ cần quyền cho Page trả lời) thay vì để hiện dãy số. Ảnh đại diện vẫn cần quyền đọc hồ sơ của Meta; chưa có quyền thì khách hiện chữ cái đầu. Eve nay ghi lý do vào nhật ký ở mức cảnh báo ("messenger customer profiles not read for a Page", tối đa 15 phút một lần cho mỗi Page) và thông báo lỗi của Meta kèm mã lỗi (trước đây ghi ở mức thông tin nên không thấy).

## [0.1.14] - 2026-12-17

### Gỡ bỏ

- **Kênh Messenger của chủ (Facebook) đã gỡ.** Fanpage chỉ còn dùng cho Chatbot trả lời khách và cho công cụ Fanpage trong Trò chuyện cùng Eve. Mất: thẻ Messenger ở Kênh nhắn tin, nút "Dùng làm kênh của chủ" ở thẻ Kết nối Meta, nút đăng nhập Facebook của kênh và lệnh `/pair` trên Page. Lỗi cũ "Trang này đang là kênh Messenger của chủ" (hiện cả khi kênh đã tắt) không còn. Địa chỉ webhook Messenger cũ vẫn nhận tin của Page và chuyển cho Chatbot. Page đã gán làm kênh của chủ được giữ lại ở trạng thái "chưa dùng", chọn "Dùng cho Chatbot" nếu muốn. Các thông báo lỗi Meta còn bằng tiếng Anh nay có bản tiếng Việt.

### Sửa lỗi và bổ sung

- **Chatbot, Messenger Facebook:** hội thoại của khách hiện tên và ảnh đại diện thay vì dãy số. Nguyên nhân: tham số `fields=` viết trong đường dẫn bị thư viện HTTP bỏ mất khi gọi Graph API, nên Meta chỉ trả về id và Eve không bao giờ lấy được tên hay ảnh. Nay Eve hỏi đúng `name`, `profile_pic` (rồi `first_name`, `last_name` nếu Page không được đọc `name`), tải ảnh từ máy chủ ảnh của Meta (chỉ https, chỉ các miền của Meta, không gửi token Page, tối đa 2 MB), thu nhỏ thành JPEG 192 px và lưu mã hoá như ảnh Zalo. Mỗi phút Eve tự bổ sung tên và ảnh cho các cuộc chat cũ còn thiếu; lần Meta từ chối chỉ nhớ 15 phút (trước đây nhớ cho đến khi khởi động lại).
- **Chatbot, form "Sửa bot":** "Trong nhóm, bot nói khi" và "Nhãn Zalo bot không tham gia" cùng một hàng hai cột; nhãn chọn trong menu thả xuống kiểu "Phân loại" của Zalo (hộp tích kèm biểu tượng thẻ màu, nút ghi "N thẻ" và dấu x để bỏ hết, cuối menu có "Quản lý thẻ phân loại" mở ngay bảng quản lý thẻ).
- **Thẻ phân loại:** nút "Đồng bộ với Zalo" nay lấy cả màu nhãn Zalo cho thẻ đã có (báo số thẻ được đổi màu). Màu hiện đồng nhất ở bộ lọc hộp thư, hội thoại và form bot.
- **Thông báo:** chữ "Loại", ô chọn, ô tìm kiếm và nút "Đánh dấu đã đọc hết" cùng chiều cao, cùng một hàng.
- **Kết nối MCP:** mọi thẻ cùng kích cỡ trong lưới rõ hàng rõ cột (thẻ đang mở rộng thì hàng đó giãn ra); thêm ô lọc theo loại (Mạng xã hội, Văn phòng, Tài liệu, Lập trình, Hạ tầng, Quảng cáo, Kho ứng dụng...) cạnh nút "Tự thêm máy chủ".
- **Cài đặt:** nút "Đăng xuất" căn trái cùng hàng với các mục menu.
- **Menu chính:** thanh bên rộng 248 px trên máy tính (trước đây 272 px); điện thoại 280 px (trước đây 300 px).
- **Kết nối với Meta, Threads, Google, Zalo OA trong ứng dụng đã cài (PWA):** trang đăng nhập mở ở cửa sổ riêng; khi nền tảng báo lỗi hoặc bấm "Trở về trang chủ" thì chỉ cửa sổ đó đổi, cửa sổ Eve không bị đưa ra facebook.com. Cửa sổ kết quả tự báo cho Eve và đóng. Trình duyệt chặn cửa sổ phụ thì quay lại cách cũ (chuyển trang).
- **Trợ lý, "Đổi hình đại diện":** hình linh vật to hơn (lưới 4 cột, ô vuông có viền, chọn thì tô màu thương hiệu), bảng màu thu nhỏ một hàng 10 màu.

## [0.1.13] - 2026-12-16

### Sửa lỗi và bổ sung

- **Chatbot, form "Sửa bot":** "Tên bot" và "Cộng sự" cùng một hàng; "Trả lời trên kênh" và "Ai được bot trả lời" cùng một hàng; hai ô số (nhường khi chủ tài khoản nhắn tay, chờ khách gõ xong) thẳng hàng cả nhãn lẫn ô nhập.
- **Chatbot, hộp thư:** thanh lọc đổi thứ tự thành tài khoản, loại cuộc chat, ô tìm kiếm.
- **Chatbot, Thêm kênh, Zalo cá nhân:** khi chưa có tài khoản Zalo nào đăng nhập, nút "Thêm" nhường chỗ cho nút "Đăng nhập Zalo cá nhân" đi tới Kênh nhắn tin (trước đây bấm không thấy phản hồi gì).
- **Thẻ phân loại đồng bộ 2 chiều với Zalo:** nút "Đồng bộ với Zalo" trong Quản lý thẻ phân loại lấy nhãn Zalo thành thẻ và gắn đúng hội thoại, rồi tạo ở Zalo những thẻ Zalo chưa có. Thẻ thêm, đổi tên, đổi màu, xoá và gắn vào hội thoại ở Eve cũng được đẩy sang Zalo (nếu Zalo không với tới, thẻ vẫn lưu ở Eve và nút đồng bộ bù lại sau). Cần cập nhật container Zalo cá nhân.
- **"Nhãn Zalo bot không tham gia":** chọn bằng hộp tích từ nhãn Zalo và thẻ phân loại thay vì tự gõ.
- **Đăng xuất** chuyển vào cuối danh sách Cài đặt hệ thống, dưới "Tài khoản và bảo mật"; không còn ở thanh bên.
- **Kết nối MCP:** các thẻ (kể cả Meta, Threads, Google Workspace, GitHub) cùng một lưới, cùng kích cỡ.
- **Chatbot đọc tài liệu hướng dẫn Eve:** câu "Eve là gì?", "Giới thiệu về Eve One" hay "EveBrain" nay tìm ra phần giới thiệu (trước đây không khớp từ khoá nào); "Eve One" được ghi là tên cũ của Eve Brain. Bot chỉ đọc bộ tài liệu này khi bật ô "Dùng tài liệu hướng dẫn Eve để trả lời" trong form Sửa bot.
- **Cách xưng hô của Eve:** Hồ sơ người dùng (Cài đặt, Tài khoản) có hai ô "Eve tự xưng là" và "Eve gọi bạn là". Khi hồ sơ chưa nói gì về xưng hô, Eve hỏi một lần ở cuộc trò chuyện (và lưu nếu có công cụ eve_memory); chưa biết thì xưng "mình", gọi "bạn". Không có cách xưng hô nào được cố định trong mã.
- **Trò chuyện:** khi Eve đang tìm kiếm hay suy nghĩ chỉ hiện ba chấm mờ; không hiện "Đang chạy N công cụ", "Theo hướng dẫn", kế hoạch hay biên nhận cho tới khi câu trả lời xong.
- **Chuông thông báo:** số chưa đọc được hỏi lại máy chủ khi quay lại trang và mỗi phút, không đếm trùng tin đến hai lần, và cập nhật số của Bộ não khác sau khi đọc.
- **Tài liệu của Cộng sự:** giới hạn tệp gắn cho mỗi trợ lý nâng từ 30 lên 100 (giới hạn nạp vào prompt 2.000 ký tự mỗi ghi chú, 6.000 ký tự tổng vẫn giữ). Chọn quá số còn trống thì báo trước bằng tiếng Việt, không gắn dở; danh sách "Đã gắn" luôn làm mới cả khi có lỗi.
- **Đổi tên "Cộng sự" thành "Trợ lý"** ở mọi chỗ hiển thị (menu, nhãn, tài liệu hướng dẫn, thông báo).
- **Quyền công cụ mặc định là "Toàn quyền"** cho mọi cuộc trò chuyện mới (trước là "An toàn"); `EVE_TOOLS_DEFAULT_MODE` mặc định `full`. Kênh nhắn tin của khách vẫn giữ `readonly`.
- **Chatbot trả lời khách gọn hơn:** phần thông tin về Eve đưa cho bot không còn tên tài liệu, đường dẫn hay link, và bỏ các mục về cách Eve hoạt động bên trong (Tự học, quản trị, giới hạn).
- **Hộp thư Chatbot:** bỏ dòng "Bot im: lý do" dưới tin nhắn và các vạch màu bên trái từng hội thoại.

## [0.1.12] - 2026-12-16

### Thay đổi giao diện (hoàn thiện sau giai đoạn 4)

- **Khoảng cách theo token:** mọi khoảng đệm, lề và gap viết bằng px nay lấy từ `--sp-*` (thêm các bước nửa `--sp-hair`, `--sp-1h`..`--sp-4h` cho điều khiển nhỏ). Đã so ảnh 16 màn ở máy tính và điện thoại: giống hệt từng điểm ảnh.
- **Một chiều cao cho cùng loại:** tab 36 px, chip 32 px, nút chuẩn tối thiểu 36 px (nhãn dài vẫn xuống dòng), nhóm menu trái và ô chọn Bộ não 36 px.
- **Điểm ngắt màn hình:** từ 16 giá trị còn 7 (480, 640, 720, 768, 900, 1100, 1199 px); mã JS dùng cùng các mốc. Cách bố trí đổi nhẹ ở các khoảng 560–640, 760–768 và 820–960 px.

## [0.1.11] - 2026-12-15

### Thay đổi giao diện (giai đoạn 4: màn hình còn lại và dọn CSS)

- **Tệp tin:** danh sách thành bảng dùng chung (sắp xếp, 3 mật độ); nút trên thanh công cụ cùng cỡ; ô chọn phạm vi tìm là công tắc phân đoạn. Màn này không còn phụ thuộc kiểu dáng của Trò chuyện và Dự án.
- **Dự án:** tên dự án dài xuống tối đa 2 dòng, không còn bị cắt (UI-031); màu dự án lấy từ bộ màu chung `--cat-0..8`.
- **Việc định kỳ:** bảng dùng chung trên máy tính và máy tính bảng, thẻ trên điện thoại; trạng thái là nhãn màu.
- **Second Brain:** danh sách ghi chú là bảng dùng chung (nhiều liên kết nhất xếp trước); công tắc Đồ thị / Danh sách và chip nhóm dùng kiểu chung.
- **Mức dùng:** chip chọn kỳ, thẻ số liệu, bảng chi tiết dùng chung, báo lỗi trong khung cảnh báo.
- **Cập nhật:** nút và nhãn trạng thái dùng kiểu chung; ô thông tin gọn.
- **Sao lưu:** danh sách bản sao lưu là bảng dùng chung; nút, ghi chú và nhãn Chính / Thiết bị dùng kiểu chung; ô nhập GitHub thẳng hàng.
- **Dọn CSS toàn ứng dụng:** mã màu viết thẳng còn 0 (chuyển vào token); cỡ chữ về thang 7 mức, độ đậm chữ 400 / 500 / 600, line-height 3 mức; bo góc về thang `--r-sm..xl`; bỏ các tên token cũ (`--fg`, `--card`, `--border`, `--accent`, `--error`, `--r`); thay `btn-soft`, `btn-primary`, `sk-badge`, `icon` bằng `secondary`, `sbadge`, `ibtn`; xoá khoảng 95 luật CSS không còn dùng. Chữ có thể lệch tối đa 1 px so với bản trước.

### Sửa lỗi

- **Kiểu dáng phụ thuộc thứ tự mở màn hình:** Tệp tin, Sao lưu (mã QR, ghi chú), Xác thực 2 lớp, Ngăn kéo thẻ Nhiệm vụ và nhãn Dự án dùng kiểu dáng nằm trong phần chỉ tải cùng màn khác; nay tự nạp đủ.

## [0.1.10] - 2026-12-15

### Thay đổi giao diện (giai đoạn 3: trợ lý AI và kết nối)

- **Webhook:** danh sách thành bảng dùng chung (sắp xếp, 3 mật độ); thao tác đổi khoá bí mật, bật/tắt, xoá là nút biểu tượng; ô tìm kiếm; khoá bí mật mới hiện trong khung cảnh báo có nút đóng. Điện thoại không còn cuộn ngang.
- **Kết nối MCP:** trạng thái thành nhãn màu (Sẵn sàng, Lỗi kết nối, Cần đăng nhập…); nút sửa, xoá là nút biểu tượng; thẻ GitHub có nhãn trạng thái một dòng và các nút cùng cỡ.
- **Kênh nhắn tin:** trạng thái thành nhãn màu viết hoa chữ đầu; công tắc 40×24 px; tài khoản chủ chưa ghép có dòng giải thích trung tính và nút «Lấy mã ghép» (UI-042).
- **Kỹ năng:** bảng dùng chung trên máy tính và máy tính bảng (tên, mô tả một dòng, nhóm, bật/tắt và thao tác); điện thoại giữ dạng thẻ; nhóm kỹ năng thành chip trên màn hẹp; phần hướng dẫn thu gọn.
- **Tự học:** bỏ khung bao ngoài; báo «Chưa có điều nào đủ điều kiện để ghi nhớ» sau lượt học đầu (UI-037); thanh tab trên điện thoại mờ dần ở mép phải và tự cuộn tới tab đang mở (UI-038, áp dụng cho mọi thanh tab).
- **Cộng sự:** ô tìm và bộ lọc cao 36 px, thẻ vai trò thành nhãn nhỏ, chỉ danh sách trợ lý cuộn; câu «Chưa có trợ lý riêng nào» không còn mâu thuẫn với Eve Core (UI-032).
- **Trò chuyện và Cộng sự trên máy tính bảng:** từ 1199 px trở xuống khung chat chiếm hết chiều ngang, danh sách và khung bên phải mở đè lên khi bấm.
- **Team:** «Đang dùng / Đã lưu trữ» thành một công tắc phân đoạn; «Tạo team» và «Nhập team» cạnh nhau; «Xuất team» là nút như «Cài đặt Team»; khung giống Trò chuyện, không còn cuộn cả trang; máy tính bảng và điện thoại hiện danh sách hoặc một team.
- **Chatbot:** danh sách và vùng hội thoại dùng màu nền chung (UI-020); hộp thư có khung như các màn chat khác; nút «…» của mỗi dòng không còn che số tin chưa đọc trên màn cảm ứng. Thống kê: «Theo bot» và «Theo kênh» thành bảng dùng chung, 6 thẻ số một hàng, khung xương khi đang tải (UI-035). Thẻ bot và kênh bo góc lớn, trạng thái bot là nhãn.
- **Biểu mẫu báo lỗi ngay tại ô** (tiếp giai đoạn 2): Chatbot › Bot và Kênh, Kết nối MCP › Tự thêm máy chủ, Models (địa chỉ Ollama, cổng API, API key) và Sao lưu › GitHub. Nút Lưu, «Tạo bot», «Thêm» luôn bấm được và nói rõ ô nào thiếu hoặc sai (UI-048, UI-049).

### Sửa lỗi

- **Tab của Team và nút «Đang dùng / Đã lưu trữ» mất kiểu dáng** nếu chưa mở Việc định kỳ, vì kiểu dáng của chúng nằm trong phần chỉ tải cùng màn đó.

## [0.1.9] - 2026-12-15

### Thay đổi giao diện (giai đoạn 2: các màn hình chính)

- **Tổng quan:** hàng 4 thẻ số liệu kiểu Bento luôn hiện ở đầu trang; trên máy tính bảng và điện thoại, thẻ chiếm trọn chiều ngang khi chỉ còn một cột. Nút Hỏi không còn bị làm mờ khi ô trống.
- **Trò chuyện:** cùng một tên «Trò chuyện» ở menu trái, thanh dưới điện thoại và tiêu đề; gợi ý ô nhập ngắn «Nhắn cho Eve…»; trên màn hình cảm ứng các nút của tin nhắn chỉ còn biểu tượng; tên cuộc trò chuyện dài được cắt gọn bằng «…»; tiêu đề các khung dễ đọc hơn.
- **Nhiệm vụ: bảng dùng chung mới** cho chế độ Danh sách trên máy tính và máy tính bảng: sắp xếp theo cột, 3 mật độ (Gọn, Vừa, Thoáng; mặc định Vừa, mỗi bảng nhớ riêng), chọn nhiều việc để đánh dấu xong hoặc xoá, trạng thái đang tải, lỗi và trống rõ ràng. Nút tròn là đánh dấu xong, ô vuông là chọn. Máy tính bảng ẩn bớt cột phụ, việc ưu tiên cao có biểu tượng cạnh tên.
- **Cài đặt:** các mục mở cùng một kiểu (tiêu đề và một dòng giới thiệu, không còn khung bao quanh); tên nhóm viết hoa chữ đầu; bảng màu xếp lưới đều; trên điện thoại các lựa chọn chia ô đều nhau. Mục Tài khoản có tiêu đề và lời giới thiệu; thẻ «PIN mở khoá nhanh» và «Khoá khôi phục sao lưu» nằm cùng hàng, mỗi thẻ một nửa.
- **Số và ngày theo ngôn ngữ giao diện** ở Mức dùng và Tự học (dấu phân cách số, ngày dạng dd/MM).
- **Chatbot › Hội thoại khi khung hẹp và trên điện thoại:** tên nhóm một dòng riêng, 3 chế độ trả lời chia ô đều, công tắc ở dưới; nút quay lại trên điện thoại chỉ còn mũi tên; bộ lọc gọn từng dòng; màn 390 px không còn cuộn ngang.
- **Biểu mẫu báo lỗi ngay tại ô:** nút Lưu luôn bấm được; khi thiếu hoặc sai, ô đó viền đỏ, dưới ô có dòng giải thích tiếng Việt và con trỏ nhảy về ô sai đầu tiên; ô bắt buộc có dấu *. Áp dụng cho Nhiệm vụ (thêm việc), Webhook, Kỹ năng, Việc định kỳ và Cộng sự › Tạo trợ lý. Không còn bong bóng tiếng Anh của trình duyệt.
- **Việc định kỳ:** nhịp phải là số phút nguyên từ 5 đến 10080 (7 ngày); trước đây nhập 1 phút vẫn lưu được và máy chủ tự làm tròn lên 5 mà không báo.
- Tiêu đề màn hình và tiêu đề khung theo đúng thứ bậc (hỗ trợ trình đọc màn hình); tên thẻ dự án đọc đúng chữ hiện trên thẻ.

### Sửa lỗi

- **Hộp thoại mất kiểu dáng (lỗi từ v0.1.8):** hộp thoại của Kỹ năng, Việc định kỳ, Chatbot và Trò chuyện hiện thành chữ trơn nếu mở trước khi vào Cài đặt hoặc Team, vì kiểu dáng của chúng nằm trong phần chỉ tải cùng Cài đặt. Nay kiểu dáng hộp thoại tải cùng ứng dụng.

## [0.1.8] - 2026-12-15

### Tính năng mới (Zalo cá nhân)

- **Ảnh đại diện riêng của từng thành viên trong nhóm Zalo:** trong cuộc chat nhóm, mỗi tin hiện ảnh của đúng người gửi (trước đây chỉ có chữ cái đầu trên nền màu). Eve hỏi Zalo ảnh của từng người đã nhắn trong nhóm (mỗi phút tối đa 8 người, làm mới sau 7 ngày, lỗi thì nghỉ 1 giờ), lưu ảnh nhỏ (tối đa 300 KB) mã hoá trong bộ não (bảng `chatbot_member_avatars`, migration 0041) và tự phát lại, chỉ chủ xem được; xoá khi xoá dữ liệu của người đó hoặc xoá tài khoản kênh. Người chưa có ảnh vẫn hiện chữ cái đầu như cũ.
- **Có đổi cơ sở dữ liệu** (migration 0041: thêm bảng mới, không đổi dữ liệu cũ). Cập nhật bằng nút **Cập nhật ngay** như thường: Eve tự sao lưu trước.

### Thay đổi giao diện

- **Nền thiết kế mới (Cổng 3, giai đoạn 1):** bảng token mở rộng (cỡ chữ, khoảng cách, cỡ nút 32/36/44, bo góc, tầng lớp, thời lượng chuyển động) và màu mới (`--line-strong`, `--surface-3`, `--info`, `--notice-soft`, `--shadow-menu`…) cho cả 3 chế độ sáng/tối và 5 bảng màu. Viền ô nhập, nút viền và công tắc tắt đạt tương phản 3:1; nút mới `btn-danger`, `ghost`, `btn-sm`, `btn-lg`.
- **Menu trái chia 4 phần:** (không tiêu đề) Tổng quan · Trò chuyện · Second Brain · Tệp tin; **Công việc** (Dự án, Nhiệm vụ, Việc định kỳ); **Trợ lý AI** (Cộng sự, Team, Chatbot, Kỹ năng, Tự học); **Kết nối**. Không bỏ mục nào. Chân menu không còn bản sao nút Sáng/Tối và Khoá (chỉ còn ở đầu trang; riêng điện thoại ≤480 px nút Khoá nằm ở chân menu).
- **Mục «Kết nối chatbot» trên Tổng quan gọn hơn:** các kênh đang tắt xếp thành lưới ô đều nhau (3 cột, hoặc 2 cột khi thẻ hẹp), chấm tròn thẳng cột; dòng «Chưa bật kênh nào» cách xa hàng kênh hơn.
- **Một hộp xác nhận chung cho cả ứng dụng**, thay 34 hộp xác nhận của trình duyệt: cùng kiểu, nút «Huỷ» được chọn sẵn, nút nguy hiểm màu đỏ, Esc để huỷ, Tab không ra ngoài hộp.
- **Danh sách thả xuống kiểu mới có icon từng dòng và dòng «Dự án mới…» ở cuối** (thành phần `Dropdown`, dùng trước cho ô chọn dự án trong Trò chuyện; bàn phím, chạm và đọc màn hình đều dùng được).
- **Tải màn hình theo nhu cầu:** trang đầu chỉ tải khung và Tổng quan; mỗi màn hình khác tải khi mở lần đầu (74 tệp mã thay cho một tệp lớn), nhẹ hơn khi mở lần đầu, nhất là trên điện thoại.
- **Bốn nút đầu trang (Phê duyệt, Thông báo, Sáng/Tối, Khoá) cùng một kích thước và kiểu dáng:** cùng cỡ 36 px (cả trên màn hình cảm ứng; vùng chạm vô hình vẫn rộng 44 px), cách nhau 10 px. Phê duyệt và Thông báo là ô vuông bo góc viền mảnh; Sáng/Tối và Khoá chỉ còn biểu tượng, không viền và không nền (viền chỉ hiện khi dùng bàn phím). Nút Phê duyệt không còn lớn hơn các nút khác. Trên điện thoại (màn rộng tối đa 480 px) nút Khoá rời khỏi thanh đầu trang để ba nút còn lại không bị chật; Khoá vẫn có trong menu bên trái.
- **Chuông thông báo và nút Phê duyệt khi có việc chờ:** viền cam, nền cam nhạt, quầng sáng nhẹ, vòng lan ra theo nhịp và huy hiệu số màu cam ở góc trên bên phải (kiểu của mã nguồn mẫu). Hai nút dùng chung một kiểu ở mọi bảng màu.

- **Không còn viền mờ hay vòng sáng quanh ô nhập và nút lựa chọn khi bấm vào:** chính đường viền đổi sang màu đậm và dày hơn. Áp dụng thêm cho các lựa chọn dạng thanh ("Sáng / Tối / Theo máy"), thẻ bảng màu, ô chọn Model trong khung trò chuyện, thẻ đề xuất được mở từ thông báo và bốn nút đầu trang (rê chuột chỉ đổi màu viền). Ô tích, nút gạt và thanh trượt vẫn giữ vòng focus để dễ thấy bằng bàn phím.

- **Danh sách thả xuống (ô chọn) kiểu thẻ bo tròn như mã nguồn mẫu:** trên Chrome và Edge 135 trở lên, danh sách mở ra là một thẻ bo góc có đổ bóng nhẹ; mỗi lựa chọn là một dòng bo tròn, dòng đang chọn đậm chữ theo màu của bảng màu, dòng đang trỏ vào có nền nhạt (thay cho dải xanh đậm của trình duyệt); mũi tên chỉ xuống quay lên khi đang mở và đường viền ô đổi sang màu đậm. Ô vẫn là ô chọn thật (bàn phím, trình đọc màn hình, biểu mẫu giữ nguyên); trình duyệt khác giữ danh sách của chính nó.

### Quy trình phát hành

- **Kiểm số phiên bản ngay trong PR vào `eve`:** CI báo đỏ khi số phiên bản chưa được nâng hoặc không khớp giữa máy chủ, web, tài liệu trợ giúp, CHANGELOG và ghi chú phát hành, để không gộp nhầm một bản mang số cũ (trình cập nhật sẽ coi là lỗi và tự quay lại).
- **Trang GitHub Release tự tạo** khi tag `eve-vX.Y.Z` có chữ ký được đẩy lên (workflow "Phát hành"): kiểm chữ ký bằng khoá ký ghim trong trình cài, kiểm tag nằm trên `eve` và khớp số phiên bản, nội dung lấy từ mục của phiên bản đó trong CHANGELOG. Chỉ dùng token của chính lượt chạy với quyền ghi nội dung repo, không action bên ngoài, không bí mật mới.

## [0.1.7] - 2026-12-15

### Sửa lỗi (Zalo cá nhân)

- **Ảnh đại diện Zalo vẫn là màu nền sau v0.1.6:** máy chủ ảnh của Zalo trả loại tệp `image/jpg` (không phải tên chuẩn `image/jpeg`), nên sidecar coi mọi ảnh là "không phải ảnh" và Eve ghi "không có ảnh". Nay sidecar xác định loại ảnh từ chính nội dung tệp (JPEG, PNG, GIF, WebP), không tin nhãn của máy chủ. Các cuộc chat đã bị đánh dấu sẽ được hỏi lại trong vòng 1 giờ sau khi cập nhật.
- **Nhật ký:** sidecar ghi lý do khi một ảnh có địa chỉ mà không tải được (chỉ ghi tên máy chủ, không ghi địa chỉ ảnh); Eve ghi một dòng mỗi lượt "zalo avatars: asked, kept, none" để biết ảnh có về hay không.

## [0.1.6] - 2026-12-15

### Thay đổi giao diện

- **Chatbot > Kênh:** mỗi tài khoản là một dòng gọn (logo kênh, tên, trạng thái, "Kiểm tra" / "Xoá"), xếp hai cột. Bốn form "Thêm …" gộp thành một thẻ **"Thêm kênh"** có nút chọn loại kèm logo (Telegram, Fanpage, Messenger, Zalo cá nhân), mỗi lần hiện một form; mọi trường và chức năng giữ nguyên.
- **Chatbot > Kênh, trạng thái tài khoản:** một chấm màu kèm chữ ngay trên dòng tên, không thêm hàng: xanh lá "Đang hoạt động", đỏ "Lỗi kết nối" (nội dung lỗi ở dòng thứ hai, rê chuột xem đủ), xám "Chưa kiểm tra".
- **Chatbot > Thống kê** thiết kế lại: chọn kỳ (Hôm nay / 7 ngày / 30 ngày) là một cụm nút liền; sáu thẻ số gọn trên một hàng, "Đang cần bạn" đứng đầu và tô màu khi lớn hơn 0; so với kỳ trước bằng mũi tên ▲▼ (xanh khi tốt hơn, đỏ khi kém hơn, rê chuột xem số kỳ trước); "Theo bot" và "Theo kênh" thành hai khung có logo kênh và thanh chia phần trả lời giữa A.I. và chủ.
- **Chatbot > Hội thoại:** nút "⋯" của cuộc chat chuyển từ đầu khung chat giữa sang **danh sách bên trái**, nằm ở góc trên phải mỗi dòng và chỉ hiện khi rê chuột vào dòng (hoặc khi dùng bàn phím, hoặc đang mở menu; trên màn hình cảm ứng luôn hiện), như Zalo. Menu mở **sang bên phải**, đè lên khung chat như Zalo (không bị danh sách cắt; trên màn hình hẹp tự lùi vào trong). Các chức năng bên trong giữ nguyên (Ghim, Ẩn, Đánh dấu chưa đọc, Chặn, Rời nhóm, Xuất JSON, Xoá, Xoá dữ liệu khách).
- **Chatbot > Hội thoại, nền danh sách:** ở giao diện sáng, danh sách hội thoại (menu trái) có nền xám như Zalo và như khung chat bên cạnh, các dòng vẫn là thẻ trắng; giao diện tối giữ nền riêng.
- **Chatbot > Hội thoại, dòng tin nhắn cuối** ngắn gọn hơn: tin ảnh/video/tệp chỉ còn nhãn ("[photo]", "[video]") thay vì cả đường dẫn dài; đường dẫn dài trong câu rút về tên trang ("zdn.vn/…"); cả dòng cắt ở 45 ký tự bằng "…".
- **Chatbot > Hội thoại, ngày giờ** của mỗi dòng nằm sát lề phải; nút "⋯" khi rê chuột hiện ở góc trên phải dòng, là ô chữ nhật nhỏ vừa dòng tên; lề phải của tên luôn chừa chỗ cho nút nên nút không đè lên tên.
- **Chatbot > Hội thoại, số tin chưa đọc:** huy hiệu nền **đỏ, chữ trắng, số căn giữa**, luôn hiện đủ cỡ, nằm ở hàng dưới cùng hàng với tin nhắn cuối; tên nhóm hoặc tên người dài được cắt bằng "…" thay vì đẩy huy hiệu ra ngoài dòng (nguyên nhân: cột lưới của dòng giãn theo độ dài tên).
- **Toàn bộ giao diện, viền khi bấm vào ô và nút:** ô nhập, ô chọn, ô nhiều dòng, ô tìm kiếm (Trò chuyện, Ghi chú, Kỹ năng, Cộng sự, Chatbot) và các nút khi dùng bàn phím: bấm vào thì **chính đường viền mờ đổi sang xanh đậm**, không còn viền đậm hay vòng sáng bao thêm bên ngoài. Ô tích và nút gạt vẫn giữ vòng focus cũ để dễ thấy bằng bàn phím.
- **Toàn bộ giao diện, kích thước ô:** ô nhập một dòng và ô chọn dùng chung chiều cao chuẩn `--btn-h` (34 px) như nút bấm, nên đặt cạnh nhau thì thẳng hàng; màn hình cảm ứng vẫn giữ tối thiểu 44 px.
- **Trò chuyện và Cộng sự, ô nhập tin:** cách khung nội dung phía trên 8 px (trước đây sát nhau); khi bấm vào ô nhập, viền của ô đổi sang xanh đậm, bỏ vòng sáng bao ngoài.
- **Cộng sự, các ô chọn ("Tất cả trợ lý", "Quyền dùng công cụ" ở cột phải, ô lọc trong tab Công việc) và ô tìm kiếm:** khi bấm vào không còn viền đậm bao ngoài viền mờ; chính viền mờ đổi sang màu đậm, giống ô của Chatbot.
- **Cộng sự:** trợ lý đang chọn có nền tô màu rõ khác các trợ lý còn lại; viền ảnh đại diện không còn đè lên thanh màu bên trái.

### Sửa lỗi (Cộng sự, Chatbot, Zalo cá nhân)

- **Nút "Kiểm tra" của tài khoản Zalo cá nhân báo đỏ "Zalo: logged_in"** dù tài khoản đang chạy bình thường: phép kiểm so với tên trạng thái sai ("connected" thay vì "logged_in"). Nay chỉ tài khoản đã đăng xuất mới báo lỗi. Tài khoản Zalo và Telegram đang chạy cũng tự ghi "hoạt động tốt" mỗi 2 phút, nên không còn hiện "Chưa kết nối".
- **Viền khi bấm vào ô:** hai ô cuối cùng còn vòng sáng bên ngoài (khung soạn Ghi chú, ô tìm Model trong Trò chuyện) đã đổi theo kiểu chung; ô chọn ở mọi màn hình dùng chung chiều cao chuẩn kể cả nơi trước đây đặt riêng 36/40/44 px.
- **"Không tải được danh sách: too many requests":** giới hạn mặc định tăng từ 120 lên 600 yêu cầu/phút cho mỗi địa chỉ máy khách (`EVE_RATE_LIMIT_PER_MINUTE`; giao diện có nhiều vùng tự làm mới, 120 là quá thấp; đăng nhập vẫn giữ giới hạn riêng 10/phút). Ngoài ra khi một lần đọc bị từ chối 429, giao diện chờ số giây máy chủ yêu cầu (tối đa 10 giây) rồi đọc lại một lần thay vì báo lỗi.
- **Ảnh đại diện vẫn là màu nền:** khi sidecar Zalo chưa đăng nhập xong (ngay sau khi cập nhật hoặc khởi động lại), Eve coi nhầm là "cuộc chat này không có ảnh" và không hỏi lại trong 6 giờ. Nay lỗi tạm thời (chưa đăng nhập, không kết nối được sidecar) không còn bị ghi là "không có ảnh"; cuộc chat thật sự không có ảnh được hỏi lại sau 1 giờ (trước đây 6 giờ). Người dùng Zalo: sidecar lấy địa chỉ ảnh bằng hồ sơ người dùng (`getUserInfo`, cả người chưa kết bạn), `getAvatarUrlProfile` chỉ còn là đường dự phòng và đọc được cả hai dạng trả lời.
- **Chat riêng chỉ hiện dãy số thay tên:** cuộc chat mà tài khoản là người nhắn trước (không tin nào mang tên người kia) nay được Eve hỏi tên từ danh sách bạn bè hoặc hồ sơ Zalo (cùng vòng 10 phút với tên nhóm). Tên chủ đã sửa trong Hồ sơ khách luôn đứng trước tên lấy từ Zalo.
- Vòng đặt tên nhóm không còn bị kẹt: nhóm Zalo không trả tên được chờ 6 giờ rồi mới hỏi lại, nên không chiếm chỗ của các nhóm khác; nhóm mới nhất được hỏi trước.

## [0.1.5] - 2026-12-15

### Lưu ý khi cập nhật

- **Có đổi cơ sở dữ liệu** (migration 0040: bảng `chatbot_avatars` giữ ảnh đại diện nhỏ của cuộc chat, mã hoá). Cập nhật bằng nút **Cập nhật ngay** như thường: Eve tự sao lưu trước, sidecar Zalo cá nhân được dựng lại cùng lượt. Tên nhóm và ảnh đại diện của các cuộc chat cũ được Eve hỏi lại Zalo dần (mỗi lượt vài cuộc chat), không cần chờ tin mới.

### Thay đổi giao diện

- **Chiều cao nút bấm là một tham số chung** `--btn-h` (`web/src/ui/tokens.css`, mặc định 34 px, trước đây khoảng 44 px). Đổi một giá trị là mọi nút chuẩn trên toàn giao diện đổi theo. Trên màn hình cảm ứng vẫn giữ tối thiểu 44 px để dễ bấm.
- **Chatbot > Hội thoại vừa một màn hình:** danh sách có thanh cuộn riêng (bộ lọc đứng yên phía trên), khung tin nhắn cuộn riêng và mở ở tin mới nhất, ô soạn tin luôn nằm cuối, bảng Thông tin cuộn riêng. Hàng menu (Ghim, Ẩn, Chặn...) gọn một dòng; nút "Ghim tin" của từng tin chỉ hiện khi rê chuột.

- **Chatbot > Hội thoại, bố cục như Zalo:** ba vùng rõ ràng (tiêu đề nền trắng, hội thoại nền xám với bong bóng trắng/xanh, ô nhập nền trắng); ô nhập 2 dòng, nút "A.I. soạn nội dung" và "Gửi" xếp dọc bên phải; tên cuộc chat, ba nút chọn ai trả lời và công tắc "Cho bot trả lời" gọn trên hai hàng; các thao tác (Ghim, Ẩn, Chặn...) gom vào menu "⋯"; đầu trang Chatbot gọn hơn (mô tả cùng hàng tiêu đề, tab đẩy lên).
- **Thẻ phân loại kiểu Zalo:** nút thẻ dưới tên cuộc chat, bộ lọc "Phân loại" cùng hàng với các nhãn lọc, biểu tượng thẻ có màu ở dòng xem trước, hộp "Quản lý thẻ phân loại". Nhãn "A.I. xử lý" và "Bạn xử lý".
- **Bảng bên phải của Hội thoại:** rộng 380 px, có đường kẻ dọc, nút ẩn/hiện ở góc (nhớ theo trình duyệt), hai tab "Ghi chú" (mặc định) và "Thông tin". Tab Thông tin hiện Tên, Xưng hô, số điện thoại, email và Hồ sơ của khách (chat riêng) dạng chữ; rê chuột vào thì hiện **biểu tượng bút** (như Zalo), bấm để mở bảng **sửa Xưng hô, số điện thoại, email, Hồ sơ** trên nền mờ; Tên lấy từ Zalo, không sửa. Xưng hô do chủ đặt thì Model không ghi đè (xoá ô đó thì Model viết lại); Model nền giữ các thông tin chủ đã sửa trong Hồ sơ.
- **Tin đã ghim kiểu Zalo**, hiện ở đầu vùng hội thoại ở giữa (không còn ở tab Ghi chú): mỗi tin ghim là một thẻ có biểu tượng tin nhắn, chữ "Tin nhắn" đậm, "người gửi: nội dung" và menu "⋯" để bỏ ghim; hiện tin ghim mới nhất, các tin còn lại mở bằng "Xem thêm".
- **Ảnh đại diện thật của Zalo** (nhóm và chat riêng) trong danh sách, tiêu đề và cạnh tin của khách; không có ảnh thì hiện chữ cái đầu trên nền màu (người) hoặc biểu tượng nhóm. Sidecar tìm địa chỉ ảnh, Eve tải qua đường kiểm tra an toàn, lưu ảnh nhỏ (tối đa 300 KB) mã hoá trong bộ não (bảng `chatbot_avatars`, migration 0040) và tự phát lại; xoá cùng cuộc chat. Mỗi phút lấy tối đa 8 ảnh, làm mới sau 7 ngày.

### Sửa lỗi

- **Chatbot Zalo: nhóm hiện tên nhóm thay vì số id.** Tin nhắn nhóm của Zalo chỉ kèm id nhóm, không kèm tên. Zalo cá nhân nay hỏi tên nhóm một lần cho mỗi nhóm (có giới hạn thời gian và tạm nghỉ 10 phút nếu lỗi), nhớ lại và cập nhật khi nhóm đổi tên. Nhóm đã có trong danh sách mà chưa có tên được Eve hỏi lại Zalo theo id (mỗi 10 phút, tối đa 20 nhóm một lượt), không cần chờ tin mới.
- **Chatbot: kéo thanh giữa danh sách và khung chat để đổi độ rộng cột Hội thoại** (240–720 px, nhớ theo trình duyệt; phím mũi tên trái/phải, nhấp đúp để về mặc định).

## [0.1.4] - 2026-12-15

### Lưu ý khi cập nhật

- **Không đổi cơ sở dữ liệu, không phải làm gì tay.** Hình đại diện và mức suy luận của trợ lý nằm trong ghi chú của trợ lý. **Trò chuyện với Cộng sự đổi mặc định sang "Toàn quyền"** (xem mục Thay đổi): nếu muốn như cũ, chọn An toàn ngay trong khung chat.

### Tính năng mới (v0.1.4, Cộng sự)

- **Cột phải của trợ lý chia ba tab: Lịch sử, Công việc, Cài đặt.** Lịch sử mở sẵn. Công việc có danh sách việc của trợ lý (từ Team, Mục tiêu và Quy trình; lọc theo Nguồn và Trạng thái) cùng các mục Quy trình đã duyệt, Đã học, Bài học trình bày, Cách làm đã thử, Người review, Mục tiêu, Nhịp chủ động. Cài đặt có hình đại diện, Tên, Vai trò, Tài liệu, System prompt, Skills, Model, Mức suy luận. Quy trình và Eve Core có hai tab Lịch sử và Cài đặt.
- **Hình đại diện cho trợ lý**: tải ảnh lên hoặc chọn linh vật (hai bộ Thú nhỏ và Robot, 10 màu, 3 biểu cảm); hiện ở danh sách bên trái và trong chat. Ảnh và linh vật không đi theo gói xuất.
- **Mức suy luận theo trợ lý** (Theo Model, Tắt, Thấp, Vừa, Cao, Rất cao, Tối đa).
- **Tài liệu của trợ lý**: ngăn riêng với bốn cách thêm (Tìm trong brain, Tải từ máy lên, Dán link, Repository GitHub). Repo GitHub được chụp vào từng cuộc trò chuyện của trợ lý, chỉ đọc.
- **Danh sách trái**: hàng gọn có hình đại diện, tag, giờ; hai nút Tạo trợ lý và Nhập (.zip) cùng một hàng.
- **Khung chat kiểu Zalo** trong trò chuyện với Cộng sự: bong bóng của chủ bên phải (xanh nhạt), của trợ lý bên trái (trắng, có hình và tên trợ lý), giờ nằm trong bong bóng. Biểu tượng thao tác hiện khi rê chuột bên cạnh bong bóng; nút "thích" ở góc dưới phải mở hàng sáu emoji, emoji đã chọn nằm lại ở góc. "Theo đuổi tin này" là một biểu tượng trong nhóm này, không còn chiếm một dòng.

### Thay đổi

- **Trò chuyện với Cộng sự mặc định quyền "Toàn quyền"** (trước là An toàn); nhãn bỏ chữ "(không hỏi)". Chat chính giữ mặc định An toàn. Rủi ro R180 cập nhật.

## [0.1.3] - 2026-12-15

### Lưu ý khi cập nhật

- **Không đổi cơ sở dữ liệu, không phải làm gì tay.** Kênh Messenger và Chatbot đang chạy được giữ nguyên. Nên đăng nhập Facebook lại một lần ở Kết nối MCP > Kết nối Meta để Eve tự quản lý webhook.
- Các kết nối mới đều tuỳ chọn, tắt cho tới khi đăng nhập. Phần Threads và phần Instagram cần ứng dụng Meta đã Live **chưa được thử với tài khoản thật**.

### Tính năng mới

- **Google Workspace** (Kết nối MCP > Thư viện MCP): Gmail, Lịch, Drive, Docs, Sheets, Slides, Tasks, Chat và Danh bạ bằng một lần đăng nhập, qua máy chủ MCP chính thức của Google. Chọn được từng dịch vụ, nối được nhiều tài khoản.
- **Kết nối Meta:** một lần đăng nhập Facebook cho nhiều Fanpage; mỗi Trang dùng cho Chatbot hoặc làm kênh của chủ; Eve tự đăng ký webhook, có nút Kiểm tra và Sửa webhook.
- **13 công cụ Fanpage** trong trò chuyện: xem bài, bình luận, số liệu, bài hẹn giờ, bài Instagram; đăng bài chữ, ảnh, nhiều ảnh, video hoặc Reel; hẹn giờ, sửa, xoá, trả lời bình luận.
- **Chatbot nhận bình luận Facebook, tin nhắn và bình luận Instagram, bình luận Threads.** Mặc định bình luận chỉ hiện trong Hộp thư; chủ bật thì bot mới trả lời công khai. Gửi thêm tin riêng cho người bình luận là tuỳ chọn, tắt sẵn.
- **Tài liệu hướng dẫn cho Eve:** thêm tệp Kết nối Google Workspace và Kết nối Meta, sửa 8 tệp liên quan.

### Thay đổi

- **Hỏi chủ trước khi gửi, đăng, xoá qua Google và Fanpage khi cuộc trò chuyện đã đọc nội dung bên ngoài**, kể cả ở "Toàn quyền" và trong việc chạy nền. Câu hỏi riêng của Google luôn chuyển tới chủ.
- **Chatbot trả lời khách không bao giờ dùng được công cụ Google và Fanpage của chủ**, ở mọi mức quyền.
- Nhiều công cụ của dịch vụ đã nối thì Eve tìm khi cần thay vì gửi cả danh sách trong mỗi câu hỏi.
- Mỗi Trang hoặc tài khoản Threads chỉ phục vụ một Bộ não. Bot trả lời tối đa 20 bình luận mỗi giờ cho một người và 300 cho một tài khoản.

### Sửa lỗi

- Bật cùng một kênh ở hai Bộ não cùng lúc không còn lọt qua bước kiểm tra trùng.
- Mọi lần ghi wiki không qua duyệt đều có trong nhật ký; Eve nói rõ khi một trang wiki không được thay.
- Địa chỉ webhook cũ của Chatbot Messenger chỉ nhận sự kiện của Trang thuộc đúng ứng dụng đã ký.

## [0.1.2] - 2026-12-14

### Lưu ý khi cập nhật

- **Có đổi cơ sở dữ liệu** (migration 0038, 0039). Cập nhật bằng nút Cập nhật ngay như thường: trình cập nhật tự sao lưu dữ liệu và khoá trước, lỗi thì tự quay lại.
- **"Toàn quyền" không còn hỏi trước khi chạy công cụ**, và chỉ chọn được trong từng cuộc trò chuyện. Dự án đang đặt mức này được đưa về mặc định.

### Tính năng mới

- **Kênh nhắn tin: chọn Cộng sự trả lời.** Mỗi kênh có ô "Cộng sự trả lời kênh này" (mặc định Eve, không đổi gì với bản đang chạy). Cộng sự bị xoá thì Eve trả lời lại và báo một lần.
- **Cộng sự dùng Model không gọi được công cụ** vẫn đọc được wiki: Eve tìm sẵn các đoạn khớp với câu hỏi và đưa vào lời nhắc, dưới dạng dữ liệu, không phải lệnh.
- **Cập nhật dự án EveOne (tắt sẵn).** Công tắc trong Tự học > Hoạt động: mỗi ngày 03:00 chép nguyên văn mô tả các dự án từ eveone.vn vào `wiki/eveone/du-an.md`, không qua duyệt. Rủi ro: trang web sai thì wiki sai theo.
- **Học từ web ghi thẳng vào wiki (tắt sẵn).** Công tắc "Ghi thẳng vào wiki, không cần duyệt" trong Tự học. Bảo "học về X" là Eve đọc web rồi ghi ngay, kèm nguồn đã đọc; không ghi đè trang cũ; từ chối khoá bí mật và câu lệnh. Rủi ro: nguồn web sai thì wiki sai theo.

### Thay đổi

- **Quyền công cụ "Toàn quyền" không còn hỏi từng lần** (nhãn mới "Toàn quyền (không hỏi)"): trong trò chuyện web, mọi công cụ đang bật chạy ngay, kể cả sửa, xoá, gửi ra ngoài và sau khi đã đọc trang web hay tệp. **Rủi ro:** câu lệnh cài trong nội dung bên ngoài không còn bị hộp hỏi chặn lại. Mức mặc định vẫn là An toàn; kênh nhắn tin, chatbot, Team và việc chạy nền không đổi. Nhật ký ghi `approved: full_mode`. Quyền chọn trong khung chat chỉ áp dụng cho cuộc đang mở. **Dự án không còn đặt được Toàn quyền**: dự án đang đặt mức đó được đưa về mặc định khi nâng cấp (và khi nhập từ gói); chọn Toàn quyền trong từng cuộc trò chuyện.
- Ghi chú có nội dung từ web (đính kèm vào câu hỏi hoặc nối vào Dự án) làm cuộc trò chuyện được coi là đã đọc nội dung ngoài; chat nhận tin từ kênh nhắn tin không được đưa vào lượt chạy nền Auto.
- **Trang wiki lấy từ web** (hai công tắc bên dưới) được đánh dấu là nội dung ngoài: cuộc trò chuyện đọc trang đó sẽ hỏi trước khi gửi dữ liệu ra ngoài (trừ khi đặt Toàn quyền). "Học về X" chỉ bổ sung vào trang Eve đã viết từ web, không đụng trang khác; không chạy từ kênh nhắn tin; mỗi lần ghi có trong nhật ký (`wiki.write`).

## [0.1.1] - 2026-12-14

### Thay đổi

- **Zalo cá nhân: bỏ bảng "Bật Zalo cá nhân"** (ô tích "Tôi hiểu rủi ro"). Bật công tắc là Eve hiện ngay mã QR (đã có tài khoản đang đăng nhập thì chỉ bật kênh). Cảnh báo rủi ro vẫn nằm trên thẻ kênh; lệnh CLI vẫn cần `--accept-risk`. Ngay sau khi bật, Eve chờ container Zalo tối đa 20 giây thay vì báo lỗi.
- **Zalo cá nhân khi có nhiều bộ não:** nếu kênh đang bật ở bộ não khác, Eve nói rõ tên bộ não đó thay vì lỗi "sidecar_secret is not set".
- **Zalo cá nhân: xoá tài khoản cuối cùng thì kênh tự tắt**, để bộ não khác dùng được Zalo.
- **Cộng sự trên điện thoại:** bấm "Tạo trợ lý" (hoặc tạo quy trình) giờ mở ngay bảng nhập; trước đây bảng nằm ở cột phải đang đóng.
- **Cài đặt > Cập nhật: "Có gì mới" thành khung riêng** dài hết chiều rộng, ngay trên "Quay lại bản trước", cùng khối "Cần biết trước khi cập nhật"; chỉ hiện khi có bản mới, cập nhật xong tự ẩn.
- **Cài đặt > Cập nhật: hai khung "Bản đang chạy" và "Kiểm tra bản mới" cân nhau:** cùng chiều cao, thẳng hàng trên dưới.

### Sửa lỗi

- **Bộ cài `--chi-cap-nhat` nói đúng tình trạng bản đang chạy:** Eve đã ở bản mới nhất thì báo "không cần bấm Cập nhật ngay" (trước đây vẫn in "nút Cập nhật ngay sẽ lên" cùng bản đó); Eve ở bản cũ hơn thì nói rõ bấm nút để lên bản nào. Dòng Eve đang chạy bản khác không còn hiện như cảnh báo `!` với mã commit dài, mà là một dòng ✓ ghi tên bản.
- **Một bot Telegram chỉ phục vụ một việc:** không còn dùng được cùng lúc cho kênh của chủ và cho Chatbot khách hàng, ở bất kỳ Bộ não nào; Eve báo rõ bot đang dùng ở đâu (trước đây chỉ chặn trong cùng một Bộ não và chỉ một chiều).
- **Ô nhập tin nhắn không còn tràn mép phải trên điện thoại** (trang Cộng sự và các khung chat hẹp).
- **Rà soát trước phát hành v0.1.1:** đóng mã QR Zalo khi chưa quét thì kênh tự tắt (trước đây kênh vẫn bật mà không có tài khoản, chặn các Bộ não khác); có thể đóng hộp đăng nhập Zalo khi Eve đang chờ container (hộp tự đóng và huỷ tài khoản vừa tạo khi có trả lời); đổi ngôn ngữ không còn tự mở lại mã QR; câu báo "Bộ não khác đang bật Zalo / đang dùng bot này" bằng tiếng Việt; lệnh `eve secret set` kiểm tra trùng bot như trên web; bỏ qua token sai dạng và Bộ não vừa đóng khi kiểm tra trùng bot.

### Tài liệu

- **Cấu hình khuyến nghị chính thức:** 2 CPU, 4 GB RAM, 40 GB đĩa trống (README, hướng dẫn cài, tài liệu Chatbot). Mức tối thiểu bộ cài kiểm tra không đổi: 2 GB RAM, 10 GB đĩa.

## [0.1.0] - 2026-12-12

### Lưu ý khi cập nhật

- **Nâng trình cập nhật một lần, bằng một lệnh** (máy cài từ v0.0.3 trở về trước, kể cả máy không cài qua bộ cài): `sudo bash eve-cai-dat.sh --chi-cap-nhat` (thêm `--xem-truoc` để chỉ xem tệp nào sẽ đổi), xem `docs/deploy/cai-dat-mot-lenh.md` mục 4.1. Không build, không khởi động lại Eve, không đụng `.env` và dữ liệu. Từ đó trình cập nhật tự cập nhật chính nó, không phải làm tay nữa. Không làm thì nút Cập nhật ngay vẫn chạy như cũ.
- **Không phải làm gì tay.** Máy đã cài Zalo cá nhân bằng `zalo-personal-setup.sh`: lần chạy đầu, container Zalo tự chép đăng nhập cũ từ `volumes/zalo-personal` sang volume mới, không phải quét QR lại (thư mục cũ giữ nguyên).
- **Build lâu hơn lần đầu:** ảnh `eve-server` có thêm Claude Code (khoảng 430 MB); trình cập nhật build cả container `zalo-personal` và container mới `tunnel` (Truy cập từ xa, khoảng 80 MB, nằm chờ khi chưa bật).

### Thay đổi

- **Tài liệu hướng dẫn cho Eve đi kèm bản cài:** 23 tệp trong `server/eve/help/tai-lieu/` được đóng gói vào ảnh `eve-server` và cập nhật theo từng bản phát hành. Người dùng không xem hay tải được các tệp này (không có đường dẫn nào trả về chúng); chỉ phần trò chuyện của Eve đọc chúng để hướng dẫn, chatbot trả lời khách không đọc. Kiểm thử khẳng định đủ 23 tệp và không có route nào phát chúng.
- **Dòng "Gợi ý câu tiếp theo" và "Kế hoạch việc dài" của menu "+" đã dùng được.** Gợi ý chỉ chạy bằng Model nhẹ (không bao giờ dùng Model chính; chưa chọn Model nhẹ thì không gợi ý), hiện chữ mờ trong ô chat, Tab để dùng, không tự gửi; công tắc nằm trong menu "+", lưu theo trình duyệt. Kế hoạch là công cụ `eve_plan` (chỉ đọc, không lưu gì): Model giữ danh sách bước, chat vẽ thẻ "Kế hoạch 2/5"; bật/tắt trong menu "+" (ghi nhật ký kiểm toán).
- **Cài đặt > Mức dùng** (F12): số token và lượt trả lời theo ngày, tháng, năm; xem theo Model, nhà cung cấp, trợ lý, cuộc trò chuyện hay nguồn. Chỉ là số đếm từ dữ liệu Eve đã lưu, không có tiền (Eve không giữ bảng giá); đếm cả chatbot khách, việc nền và ảnh (xem theo nguồn).
- **Emoji của chủ trong chat Team** (F5): thả một trong 6 cảm xúc lên tin của trợ lý; chọn lại để bỏ; trợ lý tác giả nhận một tín hiệu nhịp như emoji ở chat riêng; không chiếm chỗ emoji của các trợ lý.
- **Hỏi Eve về chính Eve:** Eve có bộ tài liệu hướng dẫn riêng (không nằm trong Bộ não, Tệp tin, tìm kiếm, sao lưu hay GitHub). Với câu hỏi về Eve, Eve tự tìm tối đa 4 đoạn khớp nhất và đưa vào prompt trước mỗi lượt, mọi Model; chỉ trả lời theo đó, thiếu thì nói chưa có thông tin. Công cụ `eve_help` ("Hướng dẫn sử dụng Eve", tắt được ở Cài đặt > Công cụ); dòng "Theo hướng dẫn: …" dưới câu trả lời và mục "Hướng dẫn đã dùng" ở khung phải. Chatbot khách không dùng.
- **Ghim thư mục làm việc và Hoàn tác thay đổi của Eve (menu "+"):** bật bằng `EVE_WORK_ROOTS` (rỗng = tắt). Chọn một thư mục con của thư mục được phép để gắn vào cuộc trò chuyện; Eve có bốn công cụ `folder_list`, `folder_read`, `folder_write`, `folder_edit` chỉ trong chat đó (chỉ đường dẫn tương đối, không theo liên kết, không đụng `.git`/`.env`/khoá, chỉ tệp văn bản ≤ 1 MB, không chạy lệnh). Mỗi thay đổi lưu bản cũ đã mã hoá; "Hoàn tác" dưới câu trả lời hoặc danh sách trong menu chỉ trả lại khi tệp còn đúng như Eve để lại, tệp chủ đã sửa sau đó được giữ nguyên. Chat đã xoá thì các bản lưu cũng xoá; chatbot khách không dùng.
- **Chia sẻ và nhập Team (F9):** Teams > "Xuất team" tải một tệp `.eve-team.zip` (thành viên, hướng dẫn và kỹ năng của họ, tuỳ chọn quyết định đã ghim); "Nhập team" xem trước từng trợ lý và quyết định rồi mới ghi. Không bao giờ kèm trò chuyện, tệp, thư mục, giới hạn, mức duyệt, mục tiêu giao việc, Model hay bộ nhớ; văn bản có dạng khoá bí mật làm việc xuất dừng lại. Khi nhập: trợ lý mới đánh dấu nội dung ngoài, kỹ năng ở trạng thái tắt, cái đã có giữ nguyên, team bắt đầu ở mức an toàn nhất, quyết định đã ghim chỉ nhập khi bạn tích chọn.
- **Kết nối GitHub dùng chung và "Repository GitHub" trong menu "+" (F10):** Kết nối > GitHub dán một token (nên là Fine-grained, chỉ quyền đọc); token nằm cùng chỗ với token Sao lưu lên GitHub nên chỉ kết nối một lần; lưu, thay hay ngắt đều hỏi mật khẩu hoặc PIN, token không bao giờ hiện lại. Trong cuộc trò chuyện, chọn một repository (và nhánh): Eve tải một bản sao chỉ-đọc (zip, tối đa khoảng 150 MB, 5 bản, giữ 7 ngày) vào kho riêng rồi đọc bằng công cụ `eve_repo_read` (cây thư mục, đọc tệp, tìm). Không ghi gì lên GitHub, không có git, tệp bí mật (`.env`, khoá) chỉ liệt kê tên. Token chỉ gửi tới `api.github.com`, không gửi theo lượt tải về; chuyển hướng chỉ theo tới máy chủ tải của GitHub trên địa chỉ công khai. Ngắt kết nối xoá luôn các bản sao của repository riêng tư và tắt Sao lưu lên GitHub.
- **Chatbot trả lời khách trên Messenger** (Page Facebook, như bản mẫu): thẻ Kênh > Thêm Page Messenger (Page access token và App secret cất kín; địa chỉ gọi lại và mã xác minh do Eve cấp). Webhook ký bằng App secret, chống nhận trùng, bot nhường khi nhân viên tự trả lời trong hộp thư Page, trả lời chữ thường chia dưới 1900 ký tự trong khung 24 giờ của Meta. Chưa hỗ trợ bình luận, Instagram, nút bấm, gửi tệp; chưa thử với Page thật.
- **Mã đăng nhập hiện to, đậm, có nút Sao chép mã** ở mọi chỗ cần gõ mã trên trang khác (GitHub, Google Drive, khôi phục khi cài, ChatGPT); tên trang công khai của GitHub App mặc định là `eve-brain-app`.
- **Đăng nhập GitHub bằng mã ngắn** (B8, như bản mẫu): Kết nối > GitHub > **Đăng nhập GitHub bằng mã** (device flow của ứng dụng GitHub Eve Brain; giữ cả cách dán token). Cần mật khẩu/PIN; hỏi đúng nhịp GitHub, hết hạn và huỷ được; token lưu cùng chỗ với Sao lưu lên GitHub và không bao giờ về trình duyệt. Client ID công khai có sẵn trong mã (`EVE_GITHUB_CLIENT_ID`, rỗng thì ẩn nút; `EVE_GITHUB_APP_SLUG` cho liên kết chọn repository).
- **Lệnh `/plan` và `/goal` trong chat** (B4): `/plan` là một lượt chỉ đọc (công cụ ghi không được đưa cho Model), `/goal` làm từng vòng tối đa 5 vòng, Model chỉ đề xuất xong hay chưa còn việc chạy tiếp do mã quyết định (dừng khi đạt, bị chặn, cần hỏi chủ, hai vòng thiếu y hệt nhau, hết vòng); thanh mục tiêu có nút Tắt. Xem `docs/huong-dan/02-tro-chuyen.md`.
- **Thư mục làm việc chung có sẵn** (B2): bộ cài và trình cập nhật tạo `volumes/work`, mount vào Eve, không cần đặt `EVE_WORK_ROOTS`; hộp chọn thư mục có nút "Thư mục mới" và cảnh báo khi thư mục chưa ghi được.
- **Mức dùng đếm cả chatbot khách, việc nền và ảnh** (B7), xem theo nguồn.
- **Emoji của chủ thành bài học khen/chê** cho trợ lý (B6); **xuất một trợ lý lẻ theo luật xuất Team** (B5); **dán link Google Docs/Sheets làm tài liệu dự án**, bỏ mục Nguồn tài liệu Google Drive (B9).
- **Quên mật khẩu bằng mã khôi phục** (B10): màn hình đăng nhập > Quên mật khẩu?; mã dùng một lần, giới hạn số lần thử, kết thúc mọi phiên, ghi nhật ký và báo cho chủ; đăng nhập sau đó vẫn cần mã 6 số khi tài khoản đang bật xác thực 2 lớp. Mã khôi phục là cách duy nhất để đặt lại mật khẩu từ trang đăng nhập và tạo được cả khi xác thực 2 lớp đang tắt (Tài khoản và bảo mật > Tạo bộ mã khôi phục mới); tắt xác thực 2 lớp không xoá bộ mã.
- **Xác thực 2 lớp hoàn toàn do người dùng quyết định:** bật hoặc tắt lúc nào cũng được khi đã đăng nhập (đều cần mật khẩu; tắt cần thêm mã 6 số hiện tại hoặc một mã khôi phục; ghi vào Nhật ký bảo mật, không có thông báo chuông). Đăng nhập khi đang tắt chỉ cần mật khẩu. Đã bỏ dải nhắc "Nên bật xác thực 2 lớp" và nút "Để sau"; chỉ còn một dòng nhỏ trong Tài khoản và bảo mật.
- **Eve tự nhận địa chỉ truy cập** (`docs/ops/dia-chi-truy-cap.md`): ngoài chế độ prod, Eve nhận thêm Host là địa chỉ IP, tên một từ, tên `.local`, nhận Origin bằng đúng Host của yêu cầu, và cookie phiên `Secure` theo http/https của trang. Đổi IP máy hay đổi sang https không phải sửa `EVE_ALLOWED_HOSTS`, `EVE_ALLOWED_ORIGINS`, `EVE_COOKIE_SECURE` (vẫn đọc nếu có; `EVE_STRICT_HOSTS=true` tắt phần tự nhận). Bộ cài mới mặc định mở mạng LAN như bản Docker của mã nguồn mẫu; Eve vẫn luôn đòi đăng nhập. Máy đã có `.env` giữ nguyên.

- **Google Drive báo ngay khi Client secret sai:** trước mỗi lần sao lưu lên đám mây, Eve hỏi Google một token mới; nếu Google trả `invalid_client` thì thẻ Google Drive hiện ngay "Client secret Google không đúng (hoặc Client ID sai)" và rclone không chạy (trước đây thử lại khoảng 3,5 phút rồi chỉ báo "copy failed"). Đăng nhập thiết bị gặp lỗi này cũng báo đúng câu đó. Đăng nhập bị thu hồi (`invalid_grant`) cũng được phát hiện ngay. OneDrive làm tương tự với Client ID.
- **Bộ cài chỉ nâng trình cập nhật cho máy cài từ trước:** `sudo bash eve-cai-dat.sh --chi-cap-nhat [--xem-truoc] [--thu-muc ĐƯỜNG_DẪN]`. Tự tìm thư mục Eve và tài khoản sở hữu, lấy script và unit từ tag đã ký (git show), chạy thử bản mới rồi mới thay, giữ bản cũ `*.prev`. Bộ kiểm thử bộ cài thêm một ca cho máy cài từ trước.
- **Máy ít RAM (dưới khoảng 5 GB):** bộ cài đặt sẵn `EVE_SANDBOX_MEMORY=512m`, `EVE_SANDBOX_DISK=256m`, `EVE_SANDBOX_SLOTS=1` trong `.env` mới; máy đủ RAM giữ mặc định. Tiến trình Codex giữ sẵn vốn đã tự co theo RAM trống.
- **Nút Cập nhật ngay luôn nằm cạnh Kiểm tra lại** trong khung Kiểm tra bản mới, cùng hàng và cùng kích thước; khi đang là bản mới nhất thì nút mờ, không bấm được, rê chuột vào thấy lý do.
- **Trình cập nhật tự cập nhật chính nó:** sau mỗi lần cập nhật thành công, script và unit của trình cập nhật được lấy từ tag đã kiểm chữ ký, chạy thử rồi mới thay (giữ bản cũ `*.prev`; tệp đã sửa tay để nguyên; quay lại bản trước không hạ trình cập nhật). Bỏ bước chép tay mục 7.6.
- **Cài đặt gọn hơn:** lệnh cài luôn lấy bộ cài mới nhất (`https://raw.githubusercontent.com/trungnt-1987/Brain-Eve/eve/deploy/eve-cai-dat.sh`), không phải tra số bản; bộ cài có sẵn khoá ký bản phát hành nên tự ghim, không còn hỏi so dấu vân tay.
- **Truy cập từ xa bật ngay trên giao diện**, giống bản mẫu: **Cài đặt > Hệ thống > Truy cập từ xa**, chọn **Nhanh** (không cần tài khoản Cloudflare, địa chỉ `...trycloudflare.com`) hoặc **Tên miền riêng** (dán token tunnel hoặc cả dòng lệnh Cloudflare đưa), bấm **Bật**, nhập mật khẩu hoặc mã PIN. Eve tự nhận địa chỉ mới cho Host/Origin, webhook các kênh, nút đăng nhập kênh và MCP OAuth; Telegram, Zalo Bot tự đăng ký webhook lại khi địa chỉ đổi. Không còn phải sửa `cloudflared.env`, `EVE_PUBLIC_URL`, `EVE_ALLOWED_HOSTS`. Container mới `tunnel` nằm chờ, không kết nối khi chưa bật; cách cũ (profile `tunnel`, `EVE_PUBLIC_URL`) vẫn chạy và được ưu tiên nếu đã đặt.
- **Zalo OA và Messenger kết nối bằng nút đăng nhập**, giống bản mẫu: Kênh nhắn tin > Zalo OA (hoặc Messenger) > **Kết nối nhanh**: nhập App ID, App secret, bấm **Kết nối với Zalo** / **Đăng nhập Facebook**, cho phép trên trang của nền tảng. Zalo: Eve tự lấy access token và refresh token (không còn chép từ API Explorer). Messenger: chọn Page, Eve tự lấy Page token dài hạn, tự tạo verify token và tự đăng ký webhook. Cần địa chỉ công khai HTTPS; nhập tay vẫn có trong mục **Nhập tay (nâng cao)**. Bắt đầu cần mật khẩu hoặc mã PIN; token không bao giờ về trình duyệt.
- **Tìm kiếm web bật sẵn, không cần khoá** (rà soát so với bản mẫu 10/12): như bản mẫu, Eve tìm bằng nguồn tốt nhất đang có (nguồn chọn trong `EVE_WEB_SEARCH_PROVIDER`, Brave nếu có khoá, SearXNG tự dựng), nguồn nào lỗi thì tự chuyển sang nguồn kế, cuối cùng là DuckDuckGo (không khoá). `EVE_WEB_SEARCH_PROVIDER=none` để tắt.
- **Bớt dòng `.env`:** thông báo đẩy trên Safari và máy chủ MCP có OAuth tự dùng `EVE_PUBLIC_URL`; không cần đặt `EVE_PUSH_SUBJECT` hay `EVE_MCP_OAUTH_REDIRECT_URL` nữa (vẫn ghi đè được).
- **Sao lưu bằng tay không bị cảnh báo:** màn hình Sao lưu chỉ cảnh báo khi lịch tự động đang bật mà không chạy; chưa bật lịch là lựa chọn của người dùng.
- **Tài liệu kênh nhắn tin:** các bước Telegram, Zalo Bot làm trên web; lệnh `eve secret set` chỉ còn là cách dự phòng.
- **Bỏ mọi lời nhắc "chưa có token dự phòng" của Claude Code** (yêu cầu 10/12): không còn thông báo chuông, không còn dòng cảnh báo trên thẻ. Token dự phòng là tuỳ chọn, ai cần thì lấy ở menu ⋯ của tài khoản.
- **Zalo cá nhân không cần cài**, giống bản mẫu: container `zalo-personal` có sẵn trong bộ Docker và nằm chờ (không kết nối Zalo) cho tới khi bật kênh; Eve tự tạo khoá nội bộ và tự nối với container. Chỉ còn: Kết nối > Kênh nhắn tin > Zalo cá nhân > Bật (đánh dấu "Tôi hiểu rủi ro") > quét mã QR. Bỏ cờ `EVE_ZALO_PERSONAL_ENABLED=true` và script `zalo-personal-setup.sh`; `EVE_ZALO_PERSONAL_ENABLED=false` vẫn tắt hẳn Zalo cá nhân. Công cụ Zalo chỉ hiện trong chat sau khi đã thiết lập Zalo trong bộ não đó.

- **Claude Code luôn có sẵn trong bản build**, giống bản mẫu: đăng nhập Claude bằng tài khoản Pro/Max ở trang Models dùng được ngay sau khi cài hoặc cập nhật, không phải thêm `EVE_EXTRAS=claude-code` vào `.env` nữa (bỏ quyết định D4). Ảnh `eve-server` nặng thêm khoảng 430 MB (SDK 0.2.190) với máy chưa bật trước đây; dòng `EVE_EXTRAS=claude-code` cũ để lại không sao.

## [0.0.3] - 2026-12-10

Bản phát hành thứ tư và là bản đầu tiên mở cho người thử nghiệm: kho mã công khai, cài bằng một lệnh, cập nhật bằng nút "Cập nhật ngay". Gồm toàn bộ phạm vi v0.0.3 (Đợt 1 đến Đợt 5). Chi tiết phát hành: `docs/release/v0.0.3.md`. Bản này vẫn đang thử nghiệm: chưa dùng cho dữ liệu quan trọng.

### Lưu ý khi cập nhật

<!-- Đặt đầu mục: trang Cập nhật chỉ đọc 12 mục ### đầu tiên của mỗi bản (MAX_SECTIONS). -->

- **Từ v0.0.2 lên: 19 migration** (Bộ não `0018_agents` đến `0034_improvement`, lõi `c0007_notify_state`, `c0008_two_factor`), chạy tự động khi khởi động; lần khởi động đầu lâu hơn thường lệ. Kỹ năng dạng ghi chú phẳng được chuyển vào thư mục một lần (một commit trong mỗi bộ não). Sao lưu trước như mọi lần cập nhật.
- **Container mới `eve-sandbox`** chạy thường trực (không mạng, mặc định tối đa 1 GB RAM và 1 CPU); `docker compose up -d` tự tạo nó. Trình cập nhật mới theo dõi cả container này.
- **Build cần mạng và lâu hơn.** Ảnh `eve-server` tải chương trình Codex (GitHub) và giọng đọc Piper (huggingface.co) lúc build; kiểm tra đĩa trống trước khi cập nhật (`df -h`).
- **Máy ít RAM** (khoảng 4 GB, chạy chung dịch vụ khác): hộp cát tối đa 1 GB và tiến trình Codex giữ sẵn tối đa 1,2 GB. Có thể hạ `EVE_SANDBOX_MEMORY` (ví dụ `512m`) và `EVE_CODEX_POOL_MB` trong `.env`; tính năng không đổi.
- **Chép lại trình cập nhật sau khi cập nhật** (bản này sửa trình cập nhật: theo dõi `eve-sandbox`, báo khi thiếu Docker buildx): làm theo `docs/ops/trinh-cap-nhat.md` mục 7.6 với `eve-v0.0.3`. Không chép thì nút Cập nhật ngay vẫn chạy như cũ.
- **Sao lưu đám mây cần ứng dụng Google của chính máy chủ:** đặt `EVE_CLOUD_GOOGLE_CLIENT_ID` và `EVE_CLOUD_GOOGLE_CLIENT_SECRET` trong `.env` theo `docs/ops/sao-luu-khoi-phuc.md`; chưa đặt thì dòng Google Drive không hiện. **OneDrive chưa được thử thật** và chỉ hiện khi đặt `EVE_CLOUD_MICROSOFT_CLIENT_ID`.
- **Sao lưu theo lịch:** bật ở **Sao lưu > Lịch sao lưu tự động** (hoặc cài `eve-backup.timer` như trước); không bật thì chỉ có bản sao lưu khi bấm Sao lưu ngay.
- **Micro (Giọng nói) và thông báo đẩy cần HTTPS** (tên miền qua Cloudflare Tunnel); qua `http://<IP>:8080` hai phần này không chạy.
- **Xác thực 2 lớp:** tài khoản đã bật giữ nguyên; người dùng có thể tắt trong Cài đặt > Tài khoản và bảo mật.

### Tính năng chính

- **Cộng sự, Kỹ năng và Quy trình.** Trợ lý riêng có vai trò, Model, tài liệu và bài học; trang Kỹ năng và Quy trình nhiều bước; menu "/" trong chat; công cụ chat bật sẵn với dòng "Hoàn tác".
- **Chatbot cho khách.** Bot trên Telegram và Zalo cá nhân nói bằng giọng một Cộng sự, có Hộp thư (Hội thoại, Kênh, Thống kê), bộ phán xử nhóm và nút **Phê duyệt** dùng chung cạnh chuông.
- **Team.** Nhóm chat giữa người dùng và các trợ lý, có Điều phối, giao việc, tài liệu của team, trợ lý tự lên tiếng và nghiệm thu kết quả.
- **Sao lưu đám mây bấm nút.** Sao lưu mã hoá lên Google Drive, tệp khoá khôi phục, lịch sao lưu tự động có chạy bù, khôi phục ngay từ trang thiết lập lần đầu; đồng bộ bộ não lên kho GitHub riêng.
- **Chuông thông báo Đợt 2.** Bộ lọc 13 nhóm tin, tin đã lọc, tóm tắt 11:30 và 17:30, báo khi câu trả lời chat dài xong.
- **Thẻ ChatGPT chạy qua Codex.** Dùng được công cụ của Eve, ghi nhớ dự án, nói thêm khi đang trả lời.
- **Ảnh trong chat và Tạo ảnh.** Gửi kèm ảnh cho mọi Model đọc được ảnh (ảnh được làm sạch, bỏ thông tin vị trí); tạo ảnh bằng tài khoản ChatGPT.
- **Giọng nói.** Micro trong ô chat (chuyển giọng nói thành chữ) và đọc to câu trả lời; micro cần HTTPS.
- **Tự học mức 2 và Cải tiến có kiểm chứng.** Bộ nhớ có mục lục, ghi nhớ trong chat, wiki học, Curator, học từ lỗi, cải tiến kỹ năng có bộ ca kiểm tra.
- **Tệp tin, Việc định kỳ, Auto và Cộng hưởng.** Trang Tệp tin, Task và Dataview trong ghi chú, việc lặp có Sự cố, trợ lý tự thức theo nhịp, mục tiêu theo đuổi đến khi đạt.
- **Zalo cá nhân đầy đủ.** Đọc mọi loại tin, lịch sử, tìm kiếm, nhãn, gửi tệp; mỗi lần gửi vẫn chờ chủ xác nhận.
- **Cài đặt và tài khoản.** Bộ cài một lệnh, trang Cập nhật theo mẫu, tạo tài khoản ngay khi cài, xác thực 2 lớp tuỳ chọn, hộp Chào mừng.

### Sửa lỗi (rà soát trước phát hành, 09/12)

- **Trang Sao lưu không còn hứa một lần chạy khi chưa có lịch.** Khi Lịch sao lưu tự động đang tắt và máy chủ chưa từng sao lưu bằng `eve-backup.timer` trong 7 ngày qua, ô "Lần chạy tiếp theo" ghi **Chưa bật** kèm cách bật, và cảnh báo 26 giờ chỉ nhắc bấm Sao lưu ngay hoặc bật lịch, không còn nhắc `eve-backup.timer` hay `systemctl`. API `GET /api/backup` thêm trường `timer_seen`.

### Phụ thuộc (09/12)

- Công cụ build của web: `cross-spawn` 7.1.2 và `minimatch` 11.0.12 (đóng 4 cảnh báo Dependabot; chỉ dùng lúc phát triển, không nằm trong ảnh Docker).

### v0.0.3 Sao lưu đám mây: ẩn đích chưa có ứng dụng (09/12)

- Trang **Sao lưu**: một đám mây mà máy chủ chưa có ứng dụng (client ID) thì **không hiện dòng** nữa (hiện nay là OneDrive); khi máy chủ có ứng dụng, dòng tự hiện lại. Đám mây đã kết nối vẫn hiện để có thể ngắt kết nối. Chỉ đổi phần hiển thị, toàn bộ mã OneDrive giữ nguyên.
- Trang **Khôi phục từ bản sao lưu** lúc thiết lập lần đầu cũng chỉ cho chọn đám mây máy chủ có ứng dụng (`GET /api/auth/setup` thêm trường `clouds`; máy chủ cũ không gửi trường này thì trang hiện đủ như trước).

### v0.0.3 Đợt 5, phần 5H: Cải tiến có kiểm chứng (07/12)

- **Kho phiên bản và bộ ca** (M0-M1, như mẫu): trên trang Kỹ năng, nút **Cải tiến có kiểm chứng** lưu bản gốc bất biến của kỹ năng, rồi viết ca kiểm tra chấm bằng mã (có chứa, không chứa, biểu thức, bằng đúng, khoá JSON, số ký tự, chủ tự xác nhận); như mẫu, chủ chọn loại ca (ca luyện, ca niêm phong, ca giữ nguyên) và khoá nguồn cho từng ca (bảng giữ/bỏ 5H, I7). Tệp được nhận diện theo inode như mẫu: lưu kỹ năng là tệp mới, theo dõi lại từ đầu (I5).
- **Thử nghiệm** (M2): tối đa 2 bản sửa (tự viết hoặc **Eve viết giúp**), vùng cho sửa theo byte UTF-8. Như mẫu trên máy chủ, không có trình chạy thử (không nút So sánh, bảng giữ/bỏ 5H I1): áp dụng là "thử thủ công, chưa chứng minh tốt hơn".
- **Áp dụng cho một Cộng sự** (M2E-M3): duyệt đúng thay đổi, áp dụng cho một Cộng sự (tệp kỹ năng không đổi), tuỳ chọn theo tỉ lệ cuộc trò chuyện, chấm Đạt/Không đạt, 2 lần không đạt là tạm dừng, đủ 7 ngày và 10 lần chấm mới dùng cho tất cả; Hoàn tác bất cứ lúc nào.
- **Mô tả kỹ năng** (M4): thử mô tả mới bằng bộ chọn kỹ năng của Eve, chỉ dùng ở cuộc trò chuyện chính.
- **Quy trình đã duyệt của Cộng sự** (M5-M6): đoạn quy trình thêm vào lời dặn ở nơi chọn (trò chuyện riêng, Team, Quy trình nhiều bước), gói kỹ năng + quy trình tất cả hoặc không gì, đề xuất cho Cộng sự khác.
- **Team > Phép thử** (M7): chụp cấu hình Team trước và sau một thay đổi, ghi kết quả.
- **Tự học > Cải tiến** (M8): bật/tắt, những gì đang áp dụng, **Tạm dừng tất cả**, nên cải tiến gì trước, xuất/nhập gói quy trình.
- Tự chạy thử và tự kích hoạt luôn tắt như mẫu. Tệp phiên bản ở thư mục chung `<data>/improvement/` như mẫu (mỗi Brain một thư mục con, khoá chính, có trong bản sao lưu ở `core/improvement/`, `eve keys rotate` xoay); mỗi loại con trỏ một bảng như mẫu; bản xuất bộ não không mang dữ liệu Cải tiến.
- ADR 0026. ISMS: tài sản TS85; rủi ro R176-R179.

### v0.0.3 Đợt 5, phần 5G: Tự học mức 2 (07/12)

- **Wiki học như mẫu** (bảng giữ/bỏ 5F, F5; H12): Eve gộp điều mới vào trang có sẵn (tên trùng hoặc gần trùng), ghi nguồn `[[conversations/<ngày>]]` (bảng giữ/bỏ 5G, G1), điều trái với trang vào mục **Mâu thuẫn**, điều chưa chắc vào `wiki/_open-questions.md`; trang mới vào `wiki/index.md` (mục **Tự học**), mỗi lần ghi thêm một dòng `wiki/log.md`. Cả mẻ là một commit, Hoàn tác được.
- **Hướng dẫn cho Eve khi học** (H9): Tự học > **Hoạt động**, tối đa 12 dòng Eve đọc trước mỗi lần học.
- **Curator** (H13), mặc định tắt: bật thì mỗi 24 giờ sắp lại mục lục bộ nhớ và soát wiki (trang trùng, trang lẻ, liên kết hỏng, mâu thuẫn còn mở), đưa tối đa 8 gợi ý vào Hoạt động và chuông; không tự sửa gì. Nút **Chạy ngay**.
- **Kỹ năng, Cộng sự, Quy trình, Việc** học từ trò chuyện (H5, H20): mỗi loại có công tắc riêng, mặc định tắt. Bật thì Kỹ năng, Cộng sự, Quy trình thành đề xuất chạy thử rồi **Chờ duyệt**; Việc thành thẻ **Chưa làm** và chờ ở nút **Phê duyệt**: Duyệt là Eve làm ngay, Từ chối là xoá thẻ (G2; tối đa 3 mỗi mẻ). Nút **Học thêm** cũng học các loại này như mẫu (G7). Không ghi đè, không đụng kỹ năng hệ thống, kỹ năng đã tắt hay tệp có `learn_lock: true`; Cộng sự chỉ được thêm luật.
- **Bài học trong Team** (H6): bài học Cộng sự rút ra khi làm việc trong team chỉ dùng trong đúng team đó. Cộng sự góp ý cho tin của đồng đội (`peer_feedback`, tối đa 3 mỗi lượt); người nhận đọc góp ý một lần ở lượt sau, như lời tham khảo, không phải yêu cầu của chủ.
- **Nhật ký hội thoại theo ngày** (G1, như mẫu): mỗi lượt chat ghi thêm vào `memory/conversations/<ngày>.md` (che bí mật, tin dài bị cắt giữa), không vào git, không lên GitHub, có trong bản sao lưu.
- Theo bảng giữ/bỏ 5G (cả 7 điểm như mẫu): bài học Team ghi cả từ lượt đã đọc nguồn ngoài (G3); góp ý của đồng đội không đóng khung, không mang dấu nguồn ngoài (G4); Học từ lỗi chấm mọi chat trên Model nền, bản chép tự hết hạn (G5); không giới hạn số đề xuất mỗi mẻ và tệp phụ của Wiki (G6).
- **Tab Bài học** (K5) ở trang Tự học: mọi bài học đang dùng của các Cộng sự (chat riêng, Team, với khách), nguồn, nút **Thu hồi**.
- **Cải tiến kỹ năng** (H7): Kỹ năng > nút **Cải tiến** trên kỹ năng của bộ não. Dán 13-40 ví dụ có đáp án (`skills/<slug>/examples.json`); Eve thử viết bản tốt hơn, chấm bằng mã trên ví dụ niêm phong; chỉ kết quả **Tốt hơn** mới có **Áp dụng** (một commit, **Hoàn tác** được).
- **Học từ lỗi** (H8, lựa chọn 1), mặc định tắt: Model nền chấm lượt có dùng Kỹ năng, Cộng sự hay Quy trình (tối đa 40 lần mỗi ngày); đủ 3 lỗi thì Eve chạy thử bản sửa trên ca kiểm thử kín (tối đa 1 lần mỗi ngày), bản tốt hơn vào **Chờ duyệt**, không tự áp dụng.
- API mới: `GET /api/learning/curator`, `POST /api/learning/curator/run`, `GET /api/learning/lessons`, `GET /api/learning/skill-runs/{slug}`, `PUT /api/learning/skill-runs/{slug}/examples`, `POST /api/learning/skill-runs/{slug}`, `POST /api/learning/skill-runs/run/{id}/{cancel|apply|undo}`, `GET /api/learning/auto`; `PATCH /api/learning/settings` nhận thêm `guidance`, `curator_on`, `auto_fix`. Migration Brain `0033_learning_l2`.
- ADR 0025. ISMS: tài sản TS84; rủi ro R171-R175.

### v0.0.3 Đợt 5, phần 5D: Ảnh trong chat và Tạo ảnh (07/12)

- **Gửi kèm ảnh** (bảng Đợt 5, G3): "+" > **Đính kèm file**, `Ctrl` + `U`, kéo thả hoặc dán ảnh vào ô nhắn; JPG, PNG, WebP, GIF, tối đa 4 ảnh một câu hỏi, có ảnh xem trước. Mọi Model đọc được ảnh nhận ảnh (ChatGPT qua Codex, Claude API, Claude Code, Gemini, OpenAI và máy chủ tương thích, Ollama); Model không xem được ảnh nói rõ điều đó. Ảnh chỉ đi kèm câu hỏi hiện tại.
- **Làm sạch ảnh** (K1): ảnh được đọc và ghi lại bằng Pillow 13 ngay trong máy chủ như mẫu (bảng giữ/bỏ 5D, D4), bỏ EXIF (vị trí, máy chụp), xoay đúng chiều, cạnh dài tối đa 1.568 điểm ảnh, tối đa 4,5 MB; chặn bom giải nén.
- **Mắt mượn** (D2, như mẫu): Model không xem được ảnh nhận mô tả ảnh do thẻ khác đã kết nối viết (thẻ CHÍNH, rồi ChatGPT, rồi Claude Code); không thẻ nào xem được thì Model nói rõ là không xem được.
- Ảnh người dùng gửi không đánh dấu cuộc trò chuyện "đã đọc nguồn ngoài" (D3, như mẫu); tệp đính kèm vẫn đánh dấu.
- **Lưu ảnh trong bộ não** (G4): `attachments/YYYY-MM/`, ngoài git, có trong bản sao lưu, lên GitHub chỉ khi bật đồng bộ ảnh. Xoá cuộc trò chuyện hoặc sửa câu hỏi thì ảnh của các tin bị bỏ cũng bị xoá. Ảnh hiện trong tin nhắn, bấm để mở cỡ đầy đủ. **Dọn ảnh cũ** như mẫu (D1): ảnh quá 30 ngày, hoặc khi ảnh của một bộ não vượt 300 MB thì ảnh cũ nhất, bị xoá (không dọn khi bật đồng bộ ảnh lên GitHub); tin có ảnh đã dọn hiện "Ảnh cũ đã được dọn khỏi bộ não".
- **Tạo ảnh** (G5) bằng tài khoản ChatGPT đã đăng nhập: công cụ `eve_generate_image` (mức An toàn, chạy cả trong việc lặp và Team như mẫu (D6), ảnh mẫu là ảnh của cuộc trò chuyện) và nút **Tạo ảnh** trong menu "+" (mô tả, khung Vuông/Ngang/Dọc, chất lượng, tối đa 4 ảnh mẫu). Gói Free có thể bị từ chối: Eve hiện lý do.
- **Cài đặt > Tạo ảnh**: số ảnh mỗi ngày cho mỗi bộ não (mặc định 30, 0 là tắt, K2), chất lượng mặc định. Nhật ký `image.generate` không ghi mô tả ảnh (K3).
- API mới: `GET /api/chat/conversations/{id}/images/{image}`, `GET|PUT /api/images/settings`, `POST /api/images/generate`; sự kiện chat `image`. Biến mới: `EVE_IMAGE_MODEL`, `EVE_MEDIA_MAX_AGE_DAYS`, `EVE_MEDIA_MAX_MB`.
- Phụ thuộc mới: Pillow 13 (MIT-CMU). ADR 0024. ISMS: tài sản TS83; rủi ro R167-R170.

### v0.0.3 Đợt 4, phần 4E: Nghiệm thu việc của Team (07/12)

- **Nghiệm thu** (bảng Đợt 4 F1, S1-S3, như team acceptance của mẫu): tab **Việc** > mở việc > **Nghiệm thu** để đặt tiêu chí: **Có file**, **File có nội dung** (số ký tự, cụm phải có), **File JSON có khoá**, **Lệnh kiểm tra chạy đạt**, **Trưởng nhóm tự xác nhận**; tối đa 12 tiêu chí, 0–5 vòng sửa (mặc định 2). Chỉ chủ đặt được, trợ lý không có lệnh nào đặt tiêu chí.
- Việc có tiêu chí: team gửi kết quả thì Eve kiểm sản phẩm trong nền (**Đang kiểm sản phẩm**). Đạt thì xong; chưa đạt thì team nhận bước sửa với đúng các dòng chưa đạt rồi kiểm lại; hết vòng sửa thì dừng ở **Chưa đạt nghiệm thu** (đặt lại tiêu chí để kiểm lại sản phẩm đó, hoặc **Thử lại**); có điều chưa rõ hoặc cần chủ xác nhận thì **Chờ nghiệm thu** với thẻ **Đạt** / **Chưa đạt** trong chat và chuông báo.
- Lệnh kiểm tra chạy trong hộp cát `eve-sandbox` không mạng, trên bản sao (thư mục làm việc của team, file của tiêu chí, file lệnh nhắc tới), giữ mã thoát và 4.000 ký tự cuối đầu ra. Quyết định của chủ gắn với lần sửa yêu cầu, lần kiểm và SHA-256 của sản phẩm đã kiểm, mỗi khoá chỉ quyết một lần; mục Nghiệm thu báo file đổi sau khi đã nghiệm thu.
- Bảng giữ/bỏ 7: E1 giữ (khoá bộ kiểm lúc lưu tiêu chí). E2 như mẫu: chưa đạt thì người đã nộp kết quả nhận lại đúng bước đó (thường là Tổng hợp). E3 như mẫu: không còn bỏ tệp bí mật khỏi lần kiểm và hộp cát. E4 như mẫu: **Cài đặt Team** > **Chất lượng và nghiệm thu** (Nghiệm thu mặc định, cách áp dụng giới hạn lượt cũ, mức tham khảo USD chỉ để theo dõi, mẫu nghiệm thu có phiên bản, mức dùng Model của team và của việc). E5 như mẫu: nghiệm thu đạt, chưa đạt cuối cùng và chủ bấm Đạt ghi tín hiệu vào nhịp của trợ lý.
- API mới: `GET|PUT /api/teams/{id}/jobs/{job}/acceptance`, `POST /api/teams/{id}/jobs/{job}/acceptance/decide`, `GET /api/teams/{id}/quality`, `PUT /api/teams/{id}/quality-policy`, `PUT /api/teams/{id}/acceptance-template`, `GET /api/teams/{id}/jobs/{job}/usage`. Migration `0032_team_acceptance`.
- ISMS: tài sản TS77; rủi ro R144, R145, R146.

### v0.0.3 Đợt 5, phần 5F: Bộ nhớ có mục lục, ghi nhớ trong chat và vòng tự học (07/12)

- **Mục lục bộ nhớ** `memory/MEMORY.md` (ADR 0023): Eve tự dựng sau mỗi lần ghi, gom theo loại, dài quá `EVE_MEMORY_INDEX_MAX` thì rút gọn và tách sang `memory/muc-luc-*.md`. Model có công cụ chỉ nhận mục lục và tự đọc ghi nhớ cần dùng; Model không có công cụ nhận mục lục và 8 ghi nhớ khớp nhất.
- **Loại ghi nhớ mới** như mẫu: Về người dùng, Sở thích, Công việc, Quyết định, Nơi tra cứu (Chỉ dẫn vẫn chờ duyệt). Sở thích và Quyết định có "Vì sao" và "Áp dụng". Ghi nhớ Eve đã học được chuyển một lần sang loại mới (một commit, có Hoàn tác); tệp người dùng tự viết không bị sửa.
- **Ghi nhớ trong chat** (công cụ `eve_memory`): dặn "nhớ giúp", "sửa lại", "quên điều đó đi" là Eve làm ngay, kèm nút Hoàn tác dưới câu trả lời. Câu trả lời nói đã ghi nhớ mà không ghi thì có dòng cảnh báo. Việc nền chỉ đọc được; team và chatbot không dùng.
- **Hồ sơ người dùng** (Cài đặt > Tài khoản): một tệp `user_profile.md` trong thư mục dữ liệu như mẫu (mỗi bản cài là của một người, dữ liệu độc lập), tối đa 4.000 ký tự, Eve đọc trong mọi cuộc trò chuyện và sửa được khi được dặn. Tệp có trong bản sao lưu (`core/user_profile.md`).
- **Sửa trợ lý, kỹ năng, quy trình bằng lời** (công cụ `eve_improve`): mỗi lần sửa có mã `#N`, Hoàn tác được; sửa được mọi tệp chữ trong các khu vực cho phép; lượt không phải của chủ (trừ việc lặp chủ đã đặt) chỉ tạo đề xuất chờ duyệt. **Báo lỗi**: Eve soạn link GitHub Issue điền sẵn (kho `EVE_REPORT_REPO`), người dùng tự bấm gửi.
- **Vòng tự học** (Tự học > Hoạt động): chế độ **Tự ghi**, **Đề xuất**, **Chạy thử**; công tắc Ghi nhớ và Wiki (Kỹ năng, Cộng sự, Quy trình, Việc có ở bản sau); bỏ qua lời chào và "ok"; ngưỡng số tin tự chỉnh 1-4 (báo khi đổi); mẻ tối đa 48.000 ký tự, mỗi tin cắt 3.000 ký tự và che bí mật; hai mẻ cách nhau ít nhất 90 giây; chờ khi Model học đang nghỉ; nút **Dừng**, **Hoàn tác lần học gần nhất**; chỉ số, nhật ký theo ngày và danh sách commit.
- **Nguồn học mới**: chat trong dự án (điều về dự án vào ghi nhớ của dự án; chế độ Đề xuất tạo đề xuất loại "Ghi nhớ dự án"), kết quả việc lặp (ghi thẳng như mẫu), trang Wiki mới trong `wiki/`. Chat từ kênh và chatbot được học như chat thường (như mẫu). Sau khi người dùng nói Eve "học sai", mẻ kế tiếp dùng Model chính của thẻ.
- Mặc định mới: chờ 15 phút im lặng (`EVE_LEARNING_IDLE_MINUTES`), từ 1 tin (`EVE_LEARNING_MIN_USER_MESSAGES`), mẻ 48.000 ký tự (`EVE_LEARNING_TRANSCRIPT_CHARS`). Biến mới: `EVE_LEARNING_MESSAGE_CHARS`, `EVE_LEARNING_MIN_INTERVAL_SECONDS`, `EVE_MEMORY_INDEX_MAX`, `EVE_REPORT_REPO`.
- Migration Brain `0031_learning_modes`. ISMS: tài sản TS82; rủi ro R162-R166.
- Bảng giữ/bỏ 5C, C3 (như mẫu): khi thẻ Model lỗi lúc chưa có chữ nào tới người dùng, Eve chuyển sang thẻ kế tiếp kể cả khi thẻ đó đã tự chạy công cụ (Codex, Claude Code).

### v0.0.3 Đợt 4, phần 4D: Trợ lý tự lên tiếng, emoji và Mục tiêu phòng ban (07/12)

- **Tự lên tiếng** (bảng Đợt 4 M1, như bộ xét của mẫu): tin chủ nhắn không gọi `@` ai thì ngoài người trả lời chính, Eve dùng Model nền xét các trợ lý còn lại theo dấu hiệu (được gọi tên, việc đang mở, từ khoá vai trò, câu hỏi cho cả team, vừa góp lời) và độ hăng hái: tối đa 1 người tự lên tiếng mỗi tin (nhãn **tự lên tiếng**), có thể "chờ thêm" rồi xét lại (tối đa 30 phút, sau đó hỏi lại cho rõ hoặc thôi); xét cả tin trợ lý trả lời nhau (sâu 2 tầng). Giới hạn mới trong **Cài đặt Team**: lượt xét mỗi ngày (40), số trợ lý tự lên tiếng mỗi tin (1), số emoji mỗi tin (2), **Khi Auto của trợ lý tắt** (vẫn xét bằng Model / chỉ xét bằng mã, như mẫu). Đặt hai số về 0 thì vẫn xét như mẫu, chỉ không ai nói hay thả emoji.
- **Emoji của trợ lý** (M1): trợ lý thả 👍 ❤️ 😂 😮 😢 😡 dưới tin, do bộ xét chọn hoặc tự thả trong lượt trả lời và khi làm việc; trợ lý cũng hỏi được đồng đội (`ask_peer`). Emoji của chủ để bản sau (F5).
- **Tab Lên tiếng**: độ hăng hái từng trợ lý (Ít nói, Vừa, Hăng hái), quyết định gần đây với lý do và điểm, nút **Lẽ ra nên nói** / **Lẽ ra nên im**; đánh giá đổi ngưỡng khi Auto của trợ lý bật (như mẫu), không thì chỉ lưu. Hỏi "sao @Tên không trả lời?" thì tin có link tới quyết định đó.
- **Mục tiêu phòng ban** (bảng Đợt 4 M2, như mandate của mẫu, mặc định tắt): tab **Mục tiêu** đặt mục tiêu, nguồn theo dõi (`folder:`, `kanban`, `mcp:`, `test:` chạy trong hộp cát), cách đo, phạm vi, chu kỳ, giới hạn mỗi ngày và mức tự quyết cho từng loại cơ hội (tự mở việc, mở việc chờ duyệt, chỉ đề xuất, chỉ theo dõi). Thẻ **Cơ hội** trong chat với **Tạo việc** / **Bỏ qua**; các phiên bản; **Bật**, **Tạm dừng**, **Tắt**, **Thu hồi**.
- API mới: `GET /api/teams/{id}/judge`, `PUT /api/teams/{id}/judge/members/{slug}`, `POST /api/teams/{id}/judge/decisions/{id}/label`, `GET /api/teams/{id}/reactions`, `GET|PUT /api/teams/{id}/mandate`, `POST /api/teams/{id}/mandate/status`, `POST /api/teams/{id}/mandate/revoke`, `POST /api/teams/{id}/opportunities/{id}`. Migration `0030_team_judge`.
- ISMS: tài sản TS75, TS76; rủi ro R142, R143.

### v0.0.3 Đợt 5, phần 5E: Giọng nói (07/12)

- **Micro trong ô chat**: bấm để nói (tối đa 5 phút), bấm lần nữa để chuyển thành chữ. Chữ vào ô chat để đọc và sửa trước khi gửi. Eve dùng tài khoản đã kết nối ở Models AI theo thứ tự ChatGPT (đăng nhập) → OpenAI → Groq → Gemini (ADR 0022). Micro chỉ chạy trên trang HTTPS (hoặc localhost).
- **Đọc to** dưới mỗi câu trả lời (bấm lần nữa để dừng), và tuỳ chọn **Tự đọc câu trả lời mới**.
- **Cài đặt > Giọng nói**: bật/tắt từng dịch vụ nói thành chữ, ngôn ngữ, **Sửa câu sau khi nghe** (Model chạy nền thêm dấu câu, tắt mặc định), giọng đọc (**giọng trình duyệt** mặc định, **FPT.AI** với khoá riêng, **Piper** chạy ngay trong máy chủ), giọng và tốc độ, **Nghe thử**.
- Bản ghi âm chỉ nằm trong bộ nhớ của một yêu cầu, không ghi đĩa, bỏ ngay khi có chữ. Nhật ký chỉ ghi dịch vụ đã dùng và số ký tự, không ghi nội dung.
- Image máy chủ có thêm **Piper** (`piper-tts` 1.9.0, GPL-3.0, chạy như chương trình riêng) và giọng tiếng Việt `vi_VN-vais1000-medium` (dữ liệu VAIS-1000, CC BY 4.0), ghim SHA-256, khoảng 250 MB. Không dùng Edge TTS hay OpenAI TTS.
- nginx: `Permissions-Policy` cho phép micro trên chính trang Eve (`microphone=(self)`), CSP thêm `media-src 'self' blob:`; đường `/api/voice/transcribe` nhận tối đa 26 MB.
- Biến mới: `EVE_VOICE_PER_MINUTE`, `EVE_VOICE_OPENAI_MODEL`, `EVE_VOICE_GROQ_MODEL`, `EVE_PIPER_BIN`, `EVE_PIPER_VOICES_DIR`.
- ISMS: tài sản TS81; rủi ro R158-R161.

### v0.0.3 Đợt 5, phần 5C: thẻ ChatGPT chạy qua Codex, dùng được công cụ (07/12)

- **Thẻ ChatGPT** (đăng nhập gói ChatGPT) nay chạy qua chương trình **Codex** chính thức của OpenAI (như mẫu, ADR 0021): dùng được công cụ của Eve, ghi nhớ dự án, Cộng sự, Team, Việc lặp, Quy trình. Codex chỉ làm "bộ não": không chạy lệnh, không sửa tệp, không tìm web riêng; mọi công cụ đi qua MCP Hub của Eve với cùng mức quyền và cùng hộp hỏi **Toàn quyền**.
- **Nói thêm khi đang trả lời**: khi ChatGPT đang viết, gõ thêm rồi bấm nút gửi (**Gửi thêm vào câu trả lời đang chạy**) hoặc `Enter` thì câu đó đi thẳng vào câu trả lời đang chạy (tin hiện dòng "Nói thêm khi đang trả lời"). Không đưa vào kịp thì Eve gửi thành câu hỏi kế tiếp.
- **Ghi nhớ dự án luôn có** trong chat dự án (bảng Đợt 5, G2): Eve ghi nhớ khi được dặn "hãy nhớ…" ở mọi mức dùng công cụ, kể cả Tắt công cụ và khi máy chủ tắt công cụ chat; chat đã đọc dữ liệu bên ngoài thì vẫn hỏi trước.
- **Chatbot** dùng ChatGPT gọi công cụ kiểu hàm (không qua Codex). Codex không chạy được thì thẻ ChatGPT vẫn trả lời bằng chữ như trước.
- Tiến trình Codex được **giữ sẵn** 5 phút sau mỗi câu (câu sau trả lời nhanh hơn), trong giới hạn RAM. Đường WebSocket hỏng thì tự dùng HTTPS 3 ngày; ô chat hiện "Đang kết nối lại".
- Eve vẫn là bên duy nhất làm mới đăng nhập ChatGPT (Codex không bao giờ nhận refresh token). Xoá tài khoản hoặc Ngắt kết nối thẻ ChatGPT xoá luôn thư mục Codex của tài khoản.
- Image máy chủ có thêm chương trình `codex` 0.174.0 (Apache-2.0, khoảng 290 MB), tải lúc dựng image và kiểm SHA-256; giấy phép ở `licenses/` và trong image. Biến mới: `EVE_CODEX_MODE`, `EVE_CODEX_TRANSPORT`, `EVE_CODEX_IDLE_SECONDS`, `EVE_CODEX_POOL_MB`, `EVE_CODEX_BIN`.
- Phụ thuộc mới: `h11` (MIT) cho cổng MCP nội bộ của từng câu trả lời (chỉ `127.0.0.1`).
- ISMS: tài sản TS80; rủi ro R153-R157.

### v0.0.3 Đợt 5, phần 5B: tài khoản ngay khi cài, xác thực 2 lớp tuỳ chọn, Chào mừng (07/12)

- **Trình cài** hỏi cài để tự dùng hay cho người khác. Tự dùng: hỏi tên đăng nhập (mặc định `admin`) và mật khẩu; bấm Enter (hoặc `--tu-dong`) thì Eve tự tạo mật khẩu 20 ký tự và in ra **một lần** (không ghi nhật ký, không vào `.env`). Cho người khác (`--cho-nguoi-khac`): in mã thiết lập dùng một lần như trước.
- **Xác thực 2 lớp không còn bắt buộc** (ADR 0020). Tài khoản chưa bật chỉ cần tên và mật khẩu; tài khoản đã bật thì trang đăng nhập hỏi thêm mã 6 số (hoặc mã khôi phục) sau khi mật khẩu đúng.
- **Cài đặt > Tài khoản và bảo mật > Xác thực 2 lớp**: **Bật** (mật khẩu, quét mã QR, nhập một mã, nhận 10 **mã khôi phục** hiện một lần), **Tắt** (mật khẩu và mã hiện tại hoặc mã khôi phục), **Tạo bộ mã khôi phục mới**. Mọi thay đổi và mỗi lần đăng nhập bằng mã khôi phục đều báo lên chuông.
- Khi chưa bật 2 lớp, các bước nhạy cảm (xoá dự án, Toàn quyền, quay lại bản cũ, đặt PIN, đăng xuất thiết bị mới hơn...) hỏi **mật khẩu hoặc PIN** thay cho mã 6 số.
- Trang **Thiết lập lần đầu**: ô "Bật xác thực 2 lớp ngay" (mặc định không tích).
- Sau lần đăng nhập đầu: hộp **Chào mừng** (tên hiển thị, Model chính, múi giờ; Bỏ qua được). Sau đó dải nhắc **Nên bật xác thực 2 lớp** (Để sau = 30 ngày) và nhắc đổi mật khẩu do trình cài tạo.
- Dòng lệnh: `eve owner create --password-stdin [--2fa] [--generated]`, `eve owner exists`, `eve owner reset-totp <tên> --off` (tắt 2 lớp khi mất cả điện thoại và mã khôi phục).
- CSDL lõi: migration `c0008_two_factor`. Sổ rủi ro R150-R152.

### v0.0.3 Đợt 5, phần 5A: sửa lỗi "Nguồn" trong chat dự án (07/12)

- Sửa: câu trả lời lấy từ ghi nhớ của dự án vẫn ghi "Nguồn" là một tệp PDF. Danh sách dưới câu trả lời là mọi tài liệu đã đưa cho Eve, nên nay ghi đúng là **"Tài liệu đã đưa cho Eve tham khảo"**.
- Lời nhắc tách riêng **Ghi nhớ của dự án** (khối rào riêng, ghi rõ không phải tài liệu) và từng tài liệu (đúng tên tệp). Khi được hỏi thông tin lấy từ đâu, Eve nói đúng tên tài liệu, hoặc nói rõ là từ ghi nhớ của dự án, hoặc từ hiểu biết chung; không đoán tên tài liệu.
- Ghi nhớ của dự án trong lời nhắc nay cũng qua bộ rào dữ liệu (NFKC, đổi `<` `>`) như tài liệu.

### v0.0.3 Đợt 4, phần 4C: Tài liệu của team, kỹ năng "/" và việc trợ lý tự mở (07/12)

- **Tab Tài liệu** của mỗi team (bảng Đợt 4 F4, như khung thông tin team của mẫu): **Tải tệp lên** (lưu ở `team-files/<mã team>/` của Brain), tìm và **Gắn** tệp hay thư mục của Brain, **Gắn link**; **Thư mục làm việc** của team. Mọi lượt của team đọc các tài liệu (tệp chữ, `.pdf`, `.docx`, `.xlsx` đọc phần đầu, tối đa 6.000 ký tự mỗi tệp, 24.000 mỗi lượt), thấy cây thư mục làm việc (2 tầng), tên ảnh và địa chỉ link. Tối đa 50 tài liệu mỗi team; bỏ khỏi team không xoá tệp; xoá team xoá danh sách.
- **Nguồn ngoài**: tệp tải lên, tệp lấy từ web, tin Zalo đã lưu, tệp trích chữ và link được đặt trong khung dữ liệu riêng, lượt đọc chúng được coi là "đã đọc nội dung ngoài" (cổng duyệt của team giữ hành động ra ngoài và lần ghi ở các chế độ duyệt thường).
- **Nút đính kèm trong ô nhắn của team** (bảng 5 F3, như mẫu): gửi tối đa 10 tệp kèm một tin; tệp vào thư mục tải lên của team và vào tab Tài liệu. **Trong chat của team** (bảng 5 F4, như mẫu): tab Tài liệu tự liệt kê tệp trợ lý đã tạo hay nhắc tới và link đã gửi trong chat, chỉ để xem (không nạp vào lời nhắc của team). Theo bảng 5, giữ như Eve: tệp tải lên là nguồn ngoài (F1), lưu ở `team-files/` (F2), chữ PDF/Word/Excel lưu trong CSDL (F5), mô tả ảnh làm ở Đợt 5 (F6), tab Tài liệu (F7).
- **Kỹ năng "/"** trong ô nhắn của team (F11): gõ `/` để chọn kỹ năng của Brain; `/ten-ky-nang` trong tin hay mô tả việc đưa hướng dẫn của kỹ năng vào lượt của trợ lý (tối đa 3 mỗi lượt).
- **Việc trợ lý tự mở** (F7, như mẫu 0.452): nhắn nhờ làm việc trong chat, trợ lý đang trả lời mở một việc cho team (một việc mỗi tin của chủ, Điều phối và thành viên cùng trả lời một tin chỉ mở một lần). Mặc định 5 việc mỗi ngày (theo múi giờ của Brain), đổi ở **Cài đặt Team** > **Giới hạn** (0 = tắt); hết lượt thì Điều phối gửi **Đề xuất việc**.
- **Sửa theo rà soát bảo mật độc lập 4C** (1 Cao, 1 Trung bình, 3 Thấp): tệp trong `team-files/` là nguồn ngoài với mọi công cụ đọc, tìm của Eve (cả chat chính); tài liệu nguồn ngoài, link, ảnh chỉ được liệt kê (chưa nạp chữ) vẫn đánh dấu lượt "đã đọc nội dung ngoài", thư mục làm việc trong vùng nguồn ngoài cũng vậy; tên tệp, thư mục, link không xuống dòng được trong lời nhắc (link có dấu cách, xuống dòng bị từ chối); `/kỹ năng` trong các bước của việc chỉ lấy từ lời của chủ (không từ mô tả việc trợ lý viết); team đã lưu trữ không đổi tài liệu, thư mục; ghi nhật ký cả bỏ tài liệu, đặt thư mục (kèm đường dẫn, link); cây thư mục chỉ xem tối đa 1.000 mục mỗi thư mục. Trợ lý tự mở việc ở mọi mức tự quyết, kể cả "Hỏi tôi trước", giữ như mẫu (đặt 0 ở **Việc trợ lý tự mở mỗi ngày** để tắt).
- Migration `0029_team_docs` (bảng `team_docs`, cột `teams.folder`). ISMS: tài sản TS74, rủi ro R140-R141. Hướng dẫn: `docs/huong-dan/15-team.md`.

### v0.0.3 Đợt 4, phần 4B: Team dùng nút Phê duyệt, giao việc và quản lý team bằng lời (06/12)

- **Thẻ duyệt của Team vào nút Phê duyệt** dùng chung của Đợt 3: mỗi lời gọi bị giữ là một mục riêng (đúng công cụ và tham số sẽ chạy), cùng kế hoạch, kết quả bước, câu hỏi của trợ lý. Quyết ở nút **Phê duyệt** hay tab **Chờ duyệt** của team đều đi qua một chỗ (so-và-đặt, khoá mỗi lần bấm), chạy đúng một lần; **Thu hồi** thẻ đã duyệt chưa chạy. Thẻ của Team không hết hạn (như mẫu, bảng 4 P7). Sửa yêu cầu, huỷ việc, lưu trữ, xoá team rút các mục còn chờ khỏi Phê duyệt. Quyết thẻ Team chỉ chủ Brain.
- **Giao việc từ chat** (bảng Đợt 4 F2): trong chat chính, Telegram, Zalo cá nhân, "giao cho team … làm …" thành một việc của team như **Giao việc** (nhắm một người: "Giao cho @Tên"); gửi lại cùng yêu cầu không tạo việc thứ hai. Việc báo về đúng chat đã giao một lần cho mỗi trạng thái (xong kèm kết quả, chờ Phê duyệt, dừng, huỷ); việc giao từ kênh thì kênh chỉ nhận dòng trạng thái, kết quả xem ở trang Team (bảng 4 P2).
- **Quản lý team bằng lời** (F3), công cụ `eve_team` (như `javis_team` của mẫu), dùng được cả từ Telegram, Zalo: xem team, trợ lý, tạo team (kèm tạo trợ lý mới), đổi tên, mục tiêu, Điều phối, thêm thành viên, lưu trữ, khôi phục, hỏi việc tới đâu; bớt thành viên và xoá team (chỉ team đã lưu trữ) cần chủ đồng ý rõ. Trợ lý trong team và Chatbot không dùng được; việc hẹn giờ, lời nhắc chỉ xem và giao việc (bảng 4 P5).
- **Sửa theo rà soát bảo mật độc lập 4B** (1 Cao, 3 Trung bình, 4 Thấp): việc hẹn giờ không tạo, sửa, xoá team được; kênh đọc trạng thái việc mà không đọc được nội dung; mỗi thẻ là một mục Phê duyệt riêng (không gộp thẻ của hai việc); quyết định bị lỡ do lỗi được áp lại, thẻ không vào được Phê duyệt vẫn báo chuông; báo cáo chạy riêng, mỗi lần gửi kênh tối đa 20 giây; mã yêu cầu gắn theo từng chat. Theo bảng 4, chủ chọn làm như mẫu ở bốn điểm còn lại (P1 kênh quản lý được team, P3 team "tự làm, không hỏi" chạy luôn cả việc giao từ kênh, P4 không giới hạn số việc giao bằng lời, P6 không giới hạn số thẻ mỗi bước): rủi ro R137 ghi nhận mức còn lại.
- Migration `0028_team_queue` (`team_approvals.queue_id`, `team_jobs.origin`). ISMS: tài sản TS73, rủi ro R137-R139. Hướng dẫn: `docs/huong-dan/15-team.md`.

### v0.0.3 Đợt 3, phần 3C: Bộ phán xử nhóm (06/12)

- **Tự đánh giá** trong nhóm nay đi qua **Bộ phán xử** như mẫu: nhận ra bot được gọi (tag, trả lời, tên khác do chủ đặt, tên tài khoản), lọc thô không tốn Model, Model nền cho điểm so với ngưỡng của từng nhóm (mặc định 0,60, tự chỉnh trong ±0,25), chờ 20 giây khi tự lên tiếng, không có tài liệu thì im, lỗi thì im.
- **Học**: hỏi lại sau khi bot im, "đừng chen", cảm ơn, thả cảm xúc Zalo vào câu bot, Tiếp quản, Nhờ A.I. trả lời, nút **Đúng/Sai**; **chủ bot** dạy bài học và tên gọi ngay trong nhóm; giới hạn 3 nhãn/giờ mỗi người lạ, 50 ca/ngày mỗi bot.
- **Hồ sơ vai** và 12 ca khởi đầu soạn từ Cộng sự (Model nền), soạn lại khi Cộng sự đổi; chủ sửa được.
- **Tự soát hằng ngày** bằng Model chính: tối đa 3 thay đổi có bằng chứng, chuông báo, tự hoàn lại khi tệ hơn; **Hoàn lại** bằng tay.
- Bảng **Bộ phán xử** ở thẻ Bot; lý do im ở Hội thoại; hai công cụ chat chỉ của chủ `eve_chatbot_judge`, `eve_chatbot_judge_tune` (bot khách không có).
- Sửa: tin chủ nhắn tay trên Zalo có thể được ghi trước tin khách ở Hội thoại (nay ghi đúng thứ tự).
- Cơ sở dữ liệu: migration `0027_chatbot_judge` (10 bảng, chữ thường như mẫu, bảng 3C C1). Xuất dữ liệu khách có thêm phần bộ phán xử.
- **Bản sao "đã học"** trong bộ não (bảng 3C, C8, như mẫu): `memory/learned/bots/<bot>.json` (hồ sơ vai, núm chỉnh, bài học, ngưỡng từng nhóm, ca khởi đầu; theo bộ não lên GitHub) và `<bot>.private.json` (ca học từ chat của khách; không vào git, không lên GitHub). Chép bộ não sang máy khác hoặc khôi phục: bot cùng tên nhận lại những phần còn trống. Xoá khách, Quên hết, xoá bot cập nhật bản sao ngay.
- Theo bảng 3C: chữ lưu thường, ca của chủ và nhật ký thay đổi giữ mãi (C1); không giới hạn lượt hỏi Model (C2); học như mẫu, đếm trong bộ nhớ, 50 ca/ngày mỗi bot (C3); tên gọi dạy trong nhóm nhận mọi tên (C5); thả cảm xúc chỉ dặn Model (C6).
- Rà soát bảo mật độc lập 3C (0 Cao, 4 Trung bình, 5 Thấp, đã sửa hết): xoá dữ liệu khách xoá cả ca chủ/tự soát thêm từ tin của họ và chữ trong nhật ký thay đổi; dọn dữ liệu mỗi giờ; thay đổi sai khuôn của tự soát không làm hỏng cả lần; khối dữ liệu không giả được (NFKC, đổi `<` `>`), vai người nói do Eve đặt; tự soát đổi ngưỡng cần nhãn; nhóm bị chặn không học. (Giới hạn lượt hỏi Model, tên gọi ≥ 4 chữ cái và giới hạn thả cảm xúc đã bỏ theo bảng 3C.)
- ISMS: tài sản TS72; rủi ro R134-R136.

### v0.0.3 Đợt 3, phần 3B: Hộp thư Chatbot (Hội thoại, Kênh, Thống kê) (06/12)

- Sửa: "Kết nối Claude" / đăng nhập Claude Code trên máy chủ đang mở nhiều tệp (trên 1024) kết thúc ngay, không có đường dẫn đăng nhập (theo dõi terminal bằng `poll` thay cho `select`).
- **Hội thoại** (thẻ mặc định của trang Chatbot, số "Cần bạn" trên thẻ): mọi cuộc chat của các kênh, chia **Cần bạn**, **A.I. đang xử lý**, **Bạn đang xử lý**, **Chỉ ghi lại** (máy chủ tính, như mẫu); lọc theo tài khoản, thẻ, trạng thái, loại chat; tìm theo tên, số điện thoại, email, tin cuối. Ba chế độ mỗi chat: **A.I. tự trả lời**, **A.I. soạn, tôi duyệt** (nháp mã hoá; Gửi, Bỏ, Viết lại theo ý), **Tôi trả lời**. Gửi tay ở chat A.I. đang trả lời là **tiếp quản**. **Nhờ A.I. trả lời tin này**, **A.I. soạn theo ý này**. Câu chủ duyệt có thể cho bot học (`chatbot/<tên-bot>/da-xac-nhan.md`, 300 câu).
- **Thông tin** mỗi chat: số điện thoại và email bot tự nhận ra, hồ sơ, ghi chú riêng của chủ (mã hoá), thẻ màu, tin đã ghim (tối đa 20), **Chỉ dặn cho khách này** (tối đa 10 câu, đưa vào lời dặn bot). Ghim, ẩn, chưa đọc, chặn (Zalo chặn luôn trên Zalo), rời nhóm Zalo, xoá, xuất JSON, xoá dữ liệu khách.
- **Bàn với Cộng sự**: hỏi riêng Cộng sự về một khách, nhận tin gợi ý và bài học; lưu bài học cho mọi khách (phạm vi "customers" của Cộng sự) hoặc chỉ khách này.
- **Kênh**: kênh chưa gắn bot vẫn ghi lại hội thoại (chỉ ghi lại); **Không cần bot**; số cuộc chat và số cần bạn. Xoá bot giữ hội thoại; xoá kênh xoá hội thoại của kênh.
- **Thống kê**: hôm nay / 7 / 30 ngày, theo tài khoản; tin khách, câu A.I., câu chủ, thời gian chờ trung bình, so với kỳ trước, theo bot và theo kênh.
- **Zalo**: câu trả lời trong nhóm gắn tên người vừa nhắn; chủ trả lời từ Hội thoại tới mọi người đã có trong lịch sử (không tính vào giới hạn của công cụ); bot tự nhận lời mời kết bạn khi bật (tắt mặc định, tối đa 10 mỗi giờ).
- API `/api/chatbot-inbox/*` (chỉ chủ). Cơ sở dữ liệu: migration `0026_chatbot_inbox`.
- ISMS: tài sản TS71; rủi ro R130-R133; TS69, R126 cập nhật.

### v0.0.3 Đợt 3, phần 3A: Chatbot, Telegram và Zalo cá nhân, nút Phê duyệt (06/12)

- **Nút Phê duyệt** cạnh chuông (câu Q3 ngày 05/12): hàng chờ dùng chung cho Chatbot (và các bước Team của Đợt 4). Mỗi mục hiện đúng thao tác và đối số sẽ chạy; **Duyệt** chạy đúng một lần, **Yêu cầu sửa** (cần ghi chú), **Từ chối** (lý do tuỳ chọn), **Thu hồi**; hết hạn sau 72 giờ; mục mới vào chuông nhóm "Câu hỏi". API `GET /api/approvals`, `GET /api/approvals/count`, `POST /api/approvals/{id}/decide`.
- **Trang Chatbot** (thanh bên > Công việc & học tập > **Chatbot**, câu Q10): thẻ **Bot** và **Kênh** (Hội thoại, Thống kê ở 3B). Bot nói bằng giọng một Cộng sự, chỉ đọc tài liệu của Cộng sự đó và thư mục `chatbot/<tên-bot>/` (Eve tạo sẵn và thêm vào Tài liệu của Cộng sự, câu Q1); tài liệu trong `rieng-theo-nhom/<mã chat>/` chỉ cho đúng chat đó. Bốn mức quyền Chỉ đọc, Đọc tài liệu, Được ghi (lưu ghi chép cho chủ vào `ghi-chep/` của bot), Toàn quyền (mọi công cụ khác, kể cả tạo việc và lời nhắc, vào Phê duyệt; tối đa 20 việc chờ mỗi bot). Phạm vi trả lời, khi nào nói trong nhóm (gọi tên/tag/trả lời tin, mọi tin, tự đánh giá), giờ trực, nhường khi chủ tự nhắn tay, chờ khách gõ xong, nhãn Zalo bỏ qua, **Chờ cho phép**, **Bot bí**, **Thử**. Bot mới luôn tắt; nâng mức hoặc "mọi cuộc chat" cần xác nhận rủi ro.
- **Hồ sơ khách** (câu Q6): tên, **Xưng hô**, ghi chú ngắn; Model nền viết lại khi khách im 15 phút; xưng hô chủ đặt không bị ghi đè. Tin nhắn, hồ sơ, câu Bot bí mã hoá; xuất và xoá theo từng khách (câu Q5). API `/api/chatbots`, `/api/chatbots-accounts`.
- **Telegram cho Chatbot**: mỗi bot một luồng hỏi tin (long polling), `/id` trả mã nhóm, nhận biết tag, trả lời tin của bot, lệnh `/lệnh@tên_bot`; từ chối token trùng bot kênh của chủ.
- **Zalo cá nhân cho Chatbot**: chạy theo tín hiệu tin mới của 3D; bỏ tin cũ phát lại, sticker, cảm xúc, thu hồi; người đã ghép đôi với Eve vẫn nói chuyện với Eve (câu Q7); tin chính tài khoản tự gõ thì bot nhường; tài khoản mới chỉ trả lời tin từ lúc thêm. Sidecar: tin, "đang soạn", cảm xúc của bot không tính vào giới hạn gửi theo giờ (câu Q4), vẫn giãn cách, chỉ tới chat đã nhắn trong 24 giờ (bảng 3A A3).
- ISMS: tài sản TS69, TS70; rủi ro R125-R129.
- Hướng dẫn: `docs/huong-dan/16-chatbot.md`.

### v0.0.3 Đợt 4, phần 4A: Team (06/12)

- **Team** (thanh bên > Công việc & học tập > **Team**, ngay sau Nhiệm vụ; bảng Đợt 4 U1): nhóm chat giữa người dùng (**Trưởng nhóm**) và các trợ lý của Cộng sự, một trợ lý làm **Điều phối** (R1). Không gọi `@` thì Điều phối trả lời; `@Tên` gọi đúng người, `@all` gọi cả team, tối đa 3 người mỗi tin; lượt trò chuyện chỉ chữ; tin trùng (bấm hai lần) chỉ lưu một lần; **Dừng trả lời**.
- **Giao việc:** Điều phối lập kế hoạch và giao từng phần (`<!-- EVE_TEAM: {"op": "assign", ...} -->`), thành viên làm phần của mình với công cụ của Eve, nhờ đồng đội (`request_help`), xin ý kiến (`ask_approval`), Điều phối tổng hợp **Kết quả việc**. Tab **Việc**: **Ưu tiên lên đầu**, **Sửa yêu cầu**, **Huỷ việc**, **Thử lại**, **Cho thêm lượt**, xem từng bước. Chuông báo khi xong việc, khi việc dừng, khi Điều phối gọi `@Trưởng nhóm` hay đề xuất việc.
- **Cài đặt Team** trong mỗi team (R2-R5, V1): 4 chế độ duyệt (**Chỉ hành động ra ngoài** mặc định, **Thêm duyệt kế hoạch**, **Duyệt mọi bước**, **Team tự làm, không hỏi** phải xác nhận); 3 mức của Điều phối (**Hỏi tôi trước** cho team mới, **Tự làm, báo tôi**, **Tự quản cả team** phải xác nhận); giới hạn lượt, bước, độ sâu nhờ nhau mặc định **Không giới hạn**; thành viên; **Quyết định đã ghim** (tối đa 20, mọi lượt đọc); lưu trữ, xoá (xác nhận).
- **Cổng duyệt của team:** đọc, tìm, ghi ghi chú, tạo thẻ việc chạy tự do; gửi tin, gọi dịch vụ ngoài, xoá dữ liệu bị giữ trước khi chạy thành thẻ ở tab **Chờ duyệt** (**Duyệt**, **Yêu cầu sửa**, **Từ chối**), quyết một lần; Eve chạy đúng lời gọi đã duyệt một lần. Phần 4B chuyển các thẻ này sang nút **Phê duyệt** dùng chung của Đợt 3.
- **Khởi động lại** (V4): lượt chưa gọi Model chạy lại, phần đang làm tự chạy tiếp (tối đa 2 lần), hành động ra ngoài đã chạy không lặp lại. **Model không dùng được công cụ** (V3): việc dừng và báo đổi Model trong Cộng sự. Mỗi Model tối đa 3 lượt cùng lúc (gói thuê bao) hoặc 6 (khoá API); tạo từ team thứ 5 trở lên thì trang báo nguy cơ quá tải (V2).
- API mới `/api/teams*` (chỉ phiên của chủ, có CSRF), nhật ký kiểm toán `team.*`; migration `0023_teams`. Trợ lý đang ở trong team thì chưa xoá được ở Cộng sự.
- ADR 0018; ISMS: tài sản TS68, rủi ro R122-R124. Hướng dẫn: `docs/huong-dan/15-team.md`.

### v0.0.3 Đợt 3, phần 3D: Zalo cá nhân đầy đủ (06/12)

- **Zalo cá nhân đầy đủ như javis-zalo** (câu Q11 ngày 05/12): sidecar giữ mọi loại tin (ảnh, tệp, tin thoại, video, sticker, liên kết, tin của chính tài khoản, tin trả lời kèm tin được trích, nhắc tên, cảm xúc, thu hồi, vào/rời nhóm, xin vào nhóm) trong lịch sử mã hoá 30 ngày; sau mỗi lần kết nối lấy lại tin trong lúc mất kết nối; nhật ký đồng bộ cho biết khoảng nào có thể thiếu tin (`sync` trong mọi kết quả đọc); báo Eve khi có tin mới (chỉ tín hiệu, không nội dung) cho Hộp thư Chatbot.
- **15 công cụ Zalo** (thêm 11): `zalo_history`, `zalo_search`, `zalo_group_joins`, `zalo_labels`, `zalo_join_requests` (chỉ đọc); `zalo_mark_read`, `zalo_typing`, `zalo_media` (an toàn; media vào `zalo-media/` của bộ não, ngoài git, tự xoá sau 30 ngày, đọc luôn chữ PDF/Word/Excel); `zalo_send_file`, `zalo_react`, `zalo_review_join_requests` (toàn quyền, chủ xác nhận từng lần). `zalo_send` thêm trả lời trích tin và định dạng chữ; `zalo_threads` thêm nhóm và lọc theo loại.
- Như mẫu (bảng giữ/bỏ 3D, D2): công cụ gửi tin, tệp, cảm xúc, "đang soạn" tới được mọi cuộc chat của tài khoản, không giới hạn số lần mỗi giờ; mỗi lần gửi vẫn chờ chủ xác nhận và sidecar vẫn giãn cách 3 giây, tối đa 60 tin mỗi giờ. Tải media chỉ từ máy chủ Zalo qua `https`, chặn địa chỉ nội bộ, tối đa 25 MB.
- **Sửa theo rà soát bảo mật độc lập 3D** (0 Cao, 4 Trung bình, 4 Thấp, đã sửa hết): tệp tải từ Zalo không thành ghi chú tin cậy (thư mục `zalo-media/` bị loại khỏi ghi chú, đọc lại thì đánh dấu không tin cậy, `.md` lưu thành `.txt`); tải media dùng đúng cách phân giải tên trên Node 20+ và từ chối nếu có bất kỳ địa chỉ nội bộ nào, chỉ `zdn.vn`/`zadn.vn`, tối đa 60 giây; báo tin mới tối đa 5 giây một lần cho mọi tài khoản, lùi lại khi Eve bận; thân lớn chỉ đọc khi có tiêu đề ký hợp lệ, tối đa 2 cùng lúc; "đang soạn" tối đa 60 lần/giờ; `zalo_mark_read` hỏi khi chat không tin cậy; xoá tài khoản xoá luôn media; dừng nối lại lịch sử ngay khi đăng xuất.
- ISMS: tài sản TS67; rủi ro R119-R121; R02 cập nhật.
- Hướng dẫn: mục "Zalo cá nhân đầy đủ" trong `docs/channels/zalo-ca-nhan.md`.

### v0.0.3 Đợt 2, phần 2F: hộp cát dùng chung, Kiểm tra bảo mật mã nguồn (06/12)

- **Hộp cát `eve-sandbox`** (container mới, bảng 4 V5): chạy lệnh không tin cậy cho Eve, không có mạng, gốc chỉ đọc, mỗi lệnh một người dùng riêng trên bản sao tạm, giới hạn thời gian, bộ nhớ, CPU, dung lượng, số tiến trình; giữ mã thoát và 4.000 ký tự cuối của đầu ra. Dùng chung cho cả máy chủ (Team của Đợt 4 dùng lại). Biến `.env`: `EVE_SANDBOX_MEMORY`, `EVE_SANDBOX_CPUS`, `EVE_SANDBOX_DISK`, `EVE_SANDBOX_SLOTS`, `EVE_SANDBOX_MAX_TIMEOUT`, `EVE_SANDBOX_TIMEOUT_S`. Trình cập nhật theo dõi thêm container này. Trạng thái ở **Cài đặt > Công cụ**; API `GET /api/sandbox/status`.
- **Tập lệnh của kỹ năng** (bảng 2A K4): nhập kỹ năng nay giữ tập lệnh (`.py`, `.js`, `.cjs`, `.mjs`, `.sh`) và tệp chữ (`.txt`, `.json`, `.yaml`, `.csv`, `.toml`); Eve chạy chúng chỉ trong hộp cát (công cụ `eve_sandbox_run`).
- **Kỹ năng hệ thống Kiểm tra bảo mật mã nguồn** (`security-audit` của Cloudflare, MIT; bảng 3 G3): hai chế độ hướng dẫn và kiểm toán đầy đủ 6 giai đoạn. Tải mã lên dạng `.zip` từ nút **Mã cần kiểm tra** trên dòng kỹ năng (chỉ chủ; bảng 4 V4): thư mục làm việc ngoài bộ não, tự xoá sau 7 ngày, tối đa 5 bộ (`EVE_AUDIT_MAX_UPLOAD_MB`, mặc định 95); **Bắt đầu kiểm tra** mở chat với lời nhờ viết sẵn. Công cụ mới: `eve_audit_read` (đọc, tìm trong mã; tệp bí mật chỉ liệt kê tên), `eve_audit_report` (ghi báo cáo vào `exports/security-audit/<tên>/run-<N>/`, kiểm định dạng bằng tập lệnh Node của kỹ năng trong hộp cát), `eve_audit_delegate` (vai kiểm chứng chạy lượt mới, chỉ đọc mã và chạy hộp cát). API `GET/POST /api/audit/workspaces`, `DELETE /api/audit/workspaces/{id}`.
- **Theo bảng giữ/bỏ 2F (chủ chọn 06/12):** tải bộ mã thứ 6 thì bộ cũ nhất tự bị xoá (A2); chọn **Model cho các vai phụ** của kiểm toán đầy đủ trong cửa sổ Mã cần kiểm tra, API `PUT /api/audit/settings` (A4); `eve_audit_read` tìm bằng biểu thức chính quy Python, chạy ở tiến trình con giới hạn 10 giây, dòng cắt ở 1.000 ký tự (A6). Các câu còn lại giữ như đề xuất.
- CI: chạy thử ảnh hộp cát (không mạng, uid riêng, hết giờ) với BuildKit và trình build cũ.
- ISMS: tài sản TS66; rủi ro R115-R118. THIRD_PARTY_NOTICES: mục 6 (security-audit, Cloudflare, MIT), ghi chú Node.js trong ảnh hộp cát.
- Hướng dẫn: `docs/huong-dan/14-kiem-tra-bao-mat.md`, mục Lưu ý an toàn của `09-ky-nang.md`, mục 4.5 của `docs/ops/van-hanh.md`.

### v0.0.3 Đợt 2, phần 2E (06/12)

- **Đồ thị: nhãn Dự án** (chủ yêu cầu 06/12): dưới nhãn thư mục lớn nhất có một nhãn cho mỗi dự án đang hoạt động (màu của dự án, số ghi chú); bấm để rọi sáng các ghi chú gắn với dự án và ghi chú trong thư mục riêng của dự án. API `GET /api/projects/graph`.
- **Chuông thông báo:** nút chỉ còn biểu tượng chuông và số tin chưa đọc, chuông to hơn 5% (chủ yêu cầu 06/12); bên trái chuông có chỗ sẵn cho nút **Phê duyệt** (Đợt 3 gắn vào).
- **Bộ lọc thông báo** (theo mã nguồn mẫu): 13 nhóm tin, mỗi nhóm một mức **Tất cả**, **Đáng chú ý trở lên**, **Chỉ tin khẩn**, **Tắt**; tin dưới mức vào **Đã lọc** (kèm lý do), tin lặp lại chỉ báo lại sau vài giờ; **Thông báo này có cần không?** dưới mỗi tin để Eve chỉnh mức từng nhóm, **Thay đổi gần đây** có **Hoàn tác**; luật riêng **Không báo** / **Luôn báo** cho từng loại tin; thông báo đẩy tối đa 8 tin mỗi ngày, phần còn lại gom vào **Bản tin** 11:30 và 17:30; thống kê 7 ngày. Chủ chỉnh bộ lọc bằng lời trong chat (`eve_notify`). Tin khẩn Eve không bao giờ tự giấu. Công tắc "chuông" cũ theo từng loại được chuyển một lần sang mức nhóm.
- **Chuông, phần mẫu có thêm** (bảng 2E, N1-N4): bấm một tin không có màn riêng thì tin được chép một lần (kèm nhóm, bộ não, giờ) vào chat **Eve Core** để hỏi tiếp ngay (`POST /api/inbox/{id}/ask-core`); việc nền báo khẩn hơn nửa số lần chạy gần đây bị hạ xuống "đáng chú ý"; **Eve trả lời xong** sau từ 3 phút (`EVE_LONG_TURN_NOTIFY_S`) thì vào chuông và lên điện thoại, công tắc **Báo mọi câu trả lời chat** cho mọi câu trả lời, không báo khi đang xem đúng cuộc trò chuyện đó ở bất kỳ thiết bị nào (`POST /api/push/presence`), mỗi cuộc trò chuyện tối đa 1 lần trong 10 phút; Eve học từ việc chạm hay vuốt bỏ thông báo đẩy (`POST /api/push/engage`): loại tin 5 lần liền không mở, hoặc mở dưới 20% trong 10 lần, bị Eve tắt báo (có Hoàn tác, chuông báo việc này), tin khẩn không bao giờ bị tính.
- **Đồng bộ với GitHub (2 chiều)** trên màn Sao lưu (theo mã nguồn mẫu): mọi bộ não vào một repository riêng tư (bộ não mặc định ở thư mục `main`), token fine-grained, tự đồng bộ mỗi 1-24 giờ, **Đồng bộ ngay**, **Kiểm tra kết nối**, tuỳ chọn đồng bộ ảnh; bộ não mới hoặc bị xoá ở máy khác được tạo / đưa vào Thùng rác; xung đột giữ cả hai bản (`.conflict-*`); lỗi 2 lần liên tiếp thì chuông báo.
- **Sao lưu lên đám mây bấm nút** (thiết kế A1-D2 ngày 03/12): kết nối Google Drive (đích chính, thư mục `Eve Brain Backup` đổi tên được) và OneDrive (đích dự phòng, thư mục ứng dụng) bằng link, mã ngắn và mã QR; **Tệp khoá khôi phục** (mã + khoá) phải tải và nhập lại mã trước khi kết nối; mã hoá bật sẵn, tắt cần TOTP và tích ô rủi ro; **Lịch sao lưu tự động** chạy trong máy chủ, lỡ giờ thì chạy bù; **Mở thư mục**; `eve backup create --push` cũng gửi lên các đám mây đã kết nối. Người quản trị đặt `EVE_CLOUD_GOOGLE_CLIENT_ID`, `EVE_CLOUD_GOOGLE_CLIENT_SECRET`, `EVE_CLOUD_MICROSOFT_CLIENT_ID`.
- **Khôi phục từ giao diện:** nút **Khôi phục** cho bản trên máy chủ và bản trên đám mây (TOTP), Eve khởi động lại với dữ liệu đã chọn, dữ liệu cũ giữ lại và có **Quay lại dữ liệu trước khi khôi phục**; **Khôi phục từ bản sao lưu** ở màn **Thiết lập lần đầu** của máy mới (mã thiết lập + Tệp khoá khôi phục). Lệnh mới `eve backup apply-restore` chạy khi khởi động, trước migration.
- **Tài khoản và bảo mật > Khoá khôi phục sao lưu:** xem mã, tải lại tệp khoá (mật khẩu + TOTP).
- ISMS: tài sản TS63 (sao lưu đám mây), TS64 (đồng bộ GitHub), TS65 (bộ lọc thông báo); rủi ro R110-R114.
- Hướng dẫn: `docs/huong-dan/13-sao-luu.md`, mục Thông báo trong `04-nhiem-vu.md`, bước 3 và mục 5 của `docs/ops/sao-luu-khoi-phuc.md`.

### v0.0.3 Đợt 2, phần 2D: Tệp tin, Task và Dataview, Đồ thị (05/12)

- **Tệp tin** (trang mới ngay dưới Second Brain, theo mã nguồn mẫu): mọi tệp trong bộ não; tìm theo tên hoặc nội dung (không dấu); tạo thư mục, tệp; sửa tệp chữ có chống ghi đè; xem ảnh và PDF; tải lên nhiều tệp (`EVE_FILES_MAX_UPLOAD_MB`, mặc định 100); tải về; nén thư mục thành `.zip` (hỏi trước khi trên 200 MB, tối đa 2 GB / 20.000 tệp); đổi tên; xoá có **Hoàn tác**. Mỗi thay đổi là một commit git.
- **Task và Dataview:** bấm ô vuông ở chế độ Xem để đánh dấu việc (thêm/bỏ `✅ ngày`), menu gợi ý ngày và ưu tiên khi gõ việc, khối ` ```tasks ` và ` ```dataview ` (TASK, LIST, TABLE; FROM, WHERE, SORT, LIMIT) chạy trong ghi chú trên chỉ mục ghi chú của máy chủ (`/api/brain/mdindex`, ETag, tối đa 20.000 ghi chú); không chạy `dataviewjs`; nút **+ Việc** ghi vào `Task Inbox.md`; bộ sổ Bullet Journal `00 - Dashboard` … `04 - Future Log` cho mọi bộ não (chỉ tạo khi chưa có thư mục cùng loại).
- **Đồ thị:** nhãn 8 thư mục lớn nhất (số ghi chú, % bộ não, bấm để rọi sáng cụm), dải Cộng sự · Kỹ năng · Quy trình, nút con mắt ẩn lớp phủ, timelapse theo ngày ghi chú vào bộ não; **Cài đặt > Hiển thị > Đồ thị bộ não** bật/tắt cho mọi thiết bị.
- ISMS: tài sản TS62; rủi ro R108 (trang Tệp tin), R109 (Task và Dataview).
- Hướng dẫn: `docs/huong-dan/12-tep-tin.md`, mục Đồ thị và Task/Dataview trong `05-second-brain.md`.

### v0.0.3 Đợt 2, phần 2C: Việc định kỳ, Auto, Cộng hưởng (05/12)

- **Việc định kỳ** (trang mới trong Công việc & học tập, ba thẻ Việc | Sự cố | Nhật ký, theo mã nguồn mẫu): việc lặp ở `loops/<mã>.md` với nhịp (ít nhất 5 phút), giờ im lặng, số vòng tối đa mỗi ngày, báo vào chuông; ba chế độ **Đề xuất** (chỉ đọc, mặc định), **Tự làm** (ghi nháp), **Toàn quyền** (xác nhận một lần cho đúng nội dung ghi chú); kiểm chứng chỉ đọc sau mỗi vòng, mặc định coi là sai; 3 vòng lỗi liên tiếp thì tự tạm dừng; cả máy chủ một vòng một lúc; **Chạy ngay**, **Dừng vòng đang chạy**, chuyển bộ não, xem mọi bộ não; việc mới (cả tạo qua chat bằng `eve_loop_save`) luôn tắt cho tới khi chủ bật.
- **Sự cố:** lỗi của việc lặp, nhắc hẹn Tự làm rồi báo và việc Eve làm trên thẻ được gom theo nguyên nhân; lỗi thoáng qua chạy lại một lần, lỗi chỉ chủ gỡ được thì báo chuông.
- **Nhắc hẹn Tự làm rồi báo:** chọn mức quyền (Toàn quyền mặc định như mẫu, An toàn, Chỉ đọc), **Nhớ kết quả lần trước** (kết quả cũ là một phần lời nhắc như mẫu), hiện ba lần chạy tới.
- **Nhật ký việc lặp theo ngày** `loops/log/<ngày>.md` (không vào git) và loại thông báo mới **Việc lặp** (chuông và kênh nhắn tin bật sẵn) như mẫu.
- **Auto** (theo pulse của mã nguồn mẫu): trợ lý tự thức theo nhịp 15 phút … 1 tháng (bắt đầu 1 ngày, nhanh nhất 1 giờ, tối đa 12 lần một ngày), chỉ nhắn khi đáng, tự đặt **mốc kiểm lại** (`eve_checkback`); nhịp dày lên hay giãn ra theo 6 biểu tượng cảm xúc dưới câu trả lời và tin bị bỏ qua, ngủ đông khi im lặng lâu. Bật Auto hỏi xác nhận mỗi lần; khi tự thức trợ lý dùng mọi công cụ ở mức Toàn quyền, không hỏi lại; Auto chỉ tắt khi chủ tắt. Lần thức có thêm **cơ hội**: mục tiêu chờ chủ, tạm dừng hay bị chặn quá 24 giờ được nhắc một lần.
- **Cộng hưởng:** **Mục tiêu** có tiêu chí đạt, trợ lý làm trong nền, tự chấm, báo kết quả, chỉ ghi ghi chú kết quả khi được cho phép và không ghi đè bản chủ đã sửa (`eve_goal` trong chat luôn chờ cho phép ghi); **Tin này thế nào?** (Hữu ích / Chưa ổn kèm lý do) dưới tin báo; chê cùng kiểu hai lần thì trợ lý đề xuất **Bài học trình bày** (ngắn gọn hơn / nhắn ít hơn), chỉ áp dụng khi chủ bấm, tự hết hạn sau 14 ngày.
- **Cộng hưởng đủ như mẫu (bảng giữ/bỏ 2C K7):** khung mục tiêu (cách hiểu, lời của chủ, thời hạn, giai đoạn Tìm hiểu trước / Làm sản phẩm, kiểu Đạt một lần / Duy trì, giả định, ràng buộc, chỉ tiêu, câu hỏi còn mở; hạn chót và chỉ tiêu từ chat phải trích đúng lời chủ); tiêu chí theo người kiểm (**Code kiểm** số ký tự và cụm từ bắt buộc, **Chủ xác nhận** với nút Đạt / Cần chỉnh, như mẫu; tiêu chí kiểu "Model chấm" cũ chuyển thành Chủ xác nhận); **Điều kiện phải giữ** do code kiểm, vi phạm thì dừng và báo; sản phẩm đã nộp có mã sha256 và **Xem trước**, trợ lý nộp từ chat bằng `eve_submit_deliverable`, ghi lại khi ghi chú kết quả bị xoá; mục tiêu Duy trì kiểm định kỳ, lệch thì làm lại; **Người review** là trợ lý khác (hạn mức chia đôi, tối đa 2 vòng sửa, **Bỏ yêu cầu review**); **Cách làm đã thử**: làm mãi chưa đạt thì thử cách "Rà đủ ý trước khi trả" trên trường hợp cũ và mới, chỉ áp dụng khi tốt hơn, **Quay lại cách cũ**.
- **Theo bảng giữ/bỏ 2C (chủ chọn như mẫu, 05/12):** việc nền Toàn quyền (việc lặp, nhắc hẹn, Auto) tự cho phép mọi lời gọi (K1), thông báo của vòng đã đọc nội dung bên ngoài vẫn mang dấu đó; Auto không tự tắt khi trợ lý bị sửa (K9).
- **Sau rà soát bảo mật độc lập:** mốc kiểm lại đặt từ hội thoại có nội dung lạ giữ dấu đó; Bật việc lặp kèm băm nội dung đang hiện; mục tiêu không ghi đè ghi chú có sẵn (nút Ghi bản nháp); Làm tiếp không trả lại quyền ghi đã thu hồi; chạy lại sau sự cố nay chạy thật sau khi lần lỗi kết thúc.
- **Theo bảng 2C bảng 2 (chủ chọn 06/12):** bỏ loại tiêu chí "Model chấm" như mẫu (chỉ còn Code kiểm và Chủ xác nhận; tiêu chí cũ kiểu Model chấm chuyển thành Chủ xác nhận, B2); nút **Theo đuổi tin này** dưới tin của chủ trong chat với trợ lý: trợ lý lập một mục tiêu từ tin đó bằng một lượt gọi Model chỉ chữ, cách hiểu phải trích đúng lời trong tin, mỗi tin một mục tiêu (bấm lại trả mục tiêu đã có), API `POST /api/goal-requests`; API `POST /api/goals/{id}/assign` gán một lần mục tiêu của trợ lý đã xoá cho trợ lý khác (so revision, không mang người review, quyền ghi phải cho lại) (B5); migration `0021_goal_source`.
- ISMS: tài sản TS61; rủi ro R105 (việc lặp và nhắc hẹn Toàn quyền chạy không người xem), R106 (Auto), R107 (Cộng hưởng đủ như mẫu).
- Hướng dẫn: `docs/huong-dan/11-viec-dinh-ky.md`, mục Auto và Cộng hưởng trong `10-cong-su.md`.

### v0.0.3 Đợt 2, phần 2B: Cộng sự, Eve Core, Quy trình, menu "/" (05/12)

- **Cộng sự** (trang mới trong Công việc & học tập, hai tab Trợ lý | Quy trình như mẫu): trợ lý ở `agents/<mã>.md` (tên, vai trò, system prompt, skills, Model, tag, tài liệu & link có ghim nội dung tối đa 2.000 ký tự mỗi ghi chú, 6.000 tổng); chat riêng với từng trợ lý, không lẫn vào danh sách chat chính; số tin chưa đọc, ghim, tắt thông báo (1 giờ, 4 giờ, đến 8:00 sáng, đến khi mở lại); tìm không dấu, lọc tag, đổi tên và xoá tag; xuất/nhập `.zip` (trợ lý kèm skill, quy trình kèm trợ lý và skill; bên nhận giữ bản của mình khi trùng); xoá hỏi xác nhận như mẫu, trợ lý đang được chatbot dùng thì chưa xoá được.
- **Bài học và luật chủ dặn** (theo `agent_lessons` của mã nguồn mẫu): trợ lý tự ghi bài học theo nơi trò chuyện (riêng, Team, khi trả lời khách, mọi nơi), mỗi lượt nạp tối đa 12 bài học của đúng nơi đó, tối đa 40 bài đang dùng mỗi nơi, mỗi bài tối đa 300 ký tự; tab **Đã học** để thêm luật, sửa, thu hồi (có Hoàn tác; bài đã thu hồi không tự học lại); luật nói thẳng trong chat vào mục `## Luật chủ dặn` của `memory/agents/<mã>/MEMORY.md` (một commit, có Hoàn tác). Không học gì từ hội thoại có nội dung lạ hoặc khi Tự học đang tạm dừng.
- **Eve Core:** trợ lý điều phối ghim đầu danh sách, biết mọi trợ lý và quy trình, tạo hay sửa chúng bằng lời (công cụ `eve_agent_save`, `eve_workflow_save` ở mức An toàn, có Hoàn tác); Model riêng của Core.
- **Quy trình** ở `workflows/<mã>.md`: các bước giao cho từng trợ lý với `{{input}}`, `{{prev}}`; bước kiểm chứng bằng trợ lý khác, mặc định coi kết quả là sai, trả JSON, đóng-khi-lỗi, sửa lại 0–5 lần; trình sửa có ↑ ↓ ✕ và gập/mở bước; tiến độ từng bước khi chạy; **Lịch sử chạy** ghi mọi lời gọi công cụ; lần chạy bị ngắt do khởi động lại được đánh dấu "Đã dừng"; nhật ký chạy của từng trợ lý ở `memory/agents/<mã>/runs/` (không vào git).
- **Menu "/"** trong ô chat (như mẫu): lệnh phiên `/new` `/reset` `/stop` và lệnh hệ thống `/help` `/status` `/model` `/brain` `/retry` `/usage` `/tasks` `/compact` `/memory` `/export` (chỉ ở đầu ô, kết quả chỉ hiện trên màn hình, không lưu), Cộng sự, Quy trình, Kỹ năng; `/mã-kỹ-năng` gọi kỹ năng cả ở giữa câu. "+" > **Lệnh và kỹ năng** và **Gọi trợ lý hoặc quy trình** dùng được.
- **An toàn khi có nội dung lạ:** lần chạy quy trình không tự cho phép công cụ bị chặn vì nội dung lạ mà hỏi chủ (không ai trả lời thì từ chối), và không tự học sau khi một bước đọc nội dung lạ; trợ lý, quy trình, kỹ năng nhập từ `.zip` hoặc tạo trong hội thoại có nội dung lạ mang dấu chưa tin cậy (kỹ năng nhập tắt sẵn, bỏ ghim tài liệu, xem trước vai trò và nội dung trước khi nhập) đến khi chủ bấm **Lưu và tin cậy**.
- ISMS: tài sản TS60 (Cộng sự, quy trình, bài học); rủi ro R103 (chạy quy trình bằng tay tự cho phép công cụ), R104 (bài học tự học bị đầu độc).
- Hướng dẫn: `docs/huong-dan/10-cong-su.md`.

### v0.0.3 Đợt 2, phần 2A: công cụ chat, Kỹ năng, Wiki (05/12)

- **Công cụ chat bật sẵn** (`EVE_CHAT_TOOLS_ENABLED=true`): Eve tìm, đọc ghi chú; ở mức An toàn tạo ghi chú, trang wiki, thẻ việc, lời nhắc, kỹ năng mới; sửa và xoá ghi chú là Toàn quyền, hỏi từng lần (`EVE_TOOL_GRANT_MAX_MINUTES` mặc định 0). Thư mục `memory/`, `skills/`, `agents/`, `workflows/`, `projects/` không ghi được qua công cụ.
- **Dòng "Đã tạo … · Hoàn tác"** dưới câu trả lời cho mỗi thay đổi công cụ làm; hoàn tác qua máy chủ (git revert, xoá thẻ, xoá lời nhắc), chỉ đúng thay đổi đã ghi.
- **Claude Code dùng công cụ của Eve** qua máy chủ MCP nội bộ `eve` (công cụ riêng của Claude Code tắt); cùng mức quyền, hộp hỏi và Hoàn tác như Model khác.
- **Việc nền theo lịch** được dùng công cụ Chỉ đọc; cần quyền cao hơn thì báo chuông "Cần thêm quyền".
- **Kỹ năng** (trang mới trong Công việc & học tập, cột nhóm bên trái như mẫu): kỹ năng ở `skills/<mã>/SKILL.md` (tệp phẳng cũ được chuyển tự động, một commit); bật/tắt, thêm, sửa, sao chép kỹ năng hệ thống, xoá sau khi hỏi xác nhận (như mẫu), xuất `.zip`, nhập `.zip`/`.skill`/`SKILL.md` sau khi xem trước (chỉ lấy `.md`; trùng tên thì chọn ghi đè hoặc thêm mới), "Tạo bằng lời" trong chat. Eve chọn kỹ năng theo tên và mô tả như mã nguồn mẫu (gợi ý tối đa 3, tự nạp khi rõ ràng, công cụ `eve_use_skill`), đếm lượt dùng ("đã dùng N lần, gần nhất …", "chưa thấy dùng" khi chưa dùng lần nào sau 30 ngày); câu hỏi tiếng Việt tìm được cả kỹ năng viết bằng tiếng Anh (bảng khái niệm). 5 kỹ năng hệ thống: eve-builder, ghi-chu, ingest-source, query-wiki, lint-wiki.
- **Wiki:** thư mục `sources/` và `wiki/` cho mọi bộ não; công cụ `eve_wiki` (bản đồ, tìm, đọc; chỉ mục FTS riêng); nội dung `sources/` luôn được coi là dữ liệu bên thứ ba.
- **Đính kèm file trong chat** ("+" > Đính kèm file, `Ctrl`+`U`): PDF, Word, Excel, TXT, MD, CSV, tối đa 5 tệp một câu, đọc chữ trên máy chủ, giữ 3 ngày. Viết "lưu vào nguồn" để Eve chép tệp vào `sources/` (một commit, có Hoàn tác) rồi viết trang `wiki/`. Ảnh để bản sau.
- ISMS: tài sản TS58 (tệp đính kèm), TS59 (kỹ năng); rủi ro R100 (công cụ chat bật sẵn), R101 (tệp đính kèm), R102 (kỹ năng nhập).

### Công khai kho (05/12)

- **Kho Brain-Eve chuyển sang công khai** trong giai đoạn thử nghiệm (ADR 0017). Bộ cài mặc định lấy mã qua https, không cần deploy key; deploy key chỉ còn dùng khi cài từ một kho riêng (`--repo git@github.com:…`).
- **Báo lỗi:** mẫu báo lỗi trong Issues (phiên bản, máy, các bước, ảnh; nhắc không dán bí mật); lỗ hổng bảo mật báo kín theo `SECURITY.md`.
- **README:** khung "Đang thử nghiệm, chưa dùng cho dữ liệu quan trọng", cách cài một lệnh, nơi báo lỗi.
- **Thống kê lượt tải:** workflow hằng ngày lưu số lượt clone và lượt xem vào `thong-ke/luot-tai.csv` trên nhánh `thong-ke` (GitHub chỉ giữ 14 ngày); cần secret `EVE_TRAFFIC_TOKEN`.

### Nền phát hành v0.0.3 Đợt 1 (05/12)

- **Thiết lập lần đầu bằng mã một lần:** khi Eve chưa có tài khoản chủ, trang đăng nhập thành trang "Thiết lập lần đầu". Người cài Eve tạo mã thiết lập (`eve owner setup-code`, dùng một lần, hết hạn sau 24 giờ, nhập sai 5 lần thì mã bị huỷ); người dùng nhập mã, tự đặt tên đăng nhập, mật khẩu và quét mã QR vào ứng dụng xác thực ngay trên trình duyệt. Người cài không biết mật khẩu và khoá xác thực. Lệnh `eve owner create` cũ vẫn dùng được.
- **Trang Cập nhật theo mẫu:** khung "Kiểm tra bản mới" có "Có gì mới" (2 bản mới nhất, mỗi bản 3 dòng), ô "Cần biết trước khi cập nhật", nút **Kiểm tra lại** và **Cập nhật ngay** cạnh nhau và tiến trình ngay bên dưới. **Cập nhật ngay** chạy luôn, không còn hộp hỏi lại (máy chủ vẫn sao lưu, kiểm tra sức khoẻ và tự quay lại; "Quay lại bản trước" vẫn cần mã TOTP). "Lịch sử phiên bản" là một dòng thời gian gồm mọi bản (chấm xanh dương nhãn Mới, chấm xanh lá nhãn Đang dùng, nhóm thay đổi có biểu tượng, 20 bản một trang), bản đang dùng ghi lúc máy này cập nhật lên nó. Nhật ký các lần chạy gập lại ở cuối trang.
- **Cài bằng một lệnh** (`sudo bash eve-cai-dat.sh`): bộ cài kiểm tra máy, tự cài gói còn thiếu từ kho apt chính thức (Docker kèm buildx, compose), lấy mã qua https (kho riêng thì tạo deploy key chỉ đọc riêng cho máy, xem mục "Công khai kho"), lấy bản phát hành đã ký mới nhất, ghim khoá ký sau khi so dấu vân tay, hỏi mở Eve cho mạng LAN hay chỉ máy này, dùng cổng 8080 hoặc tự đề xuất cổng trống nếu 8080 bận, build, chạy, cài trình cập nhật và in mã thiết lập. Khoá ký chỉ nhận một khoá `ssh-ed25519` và phải ký hợp lệ một tag trước khi được ghim; tag được kiểm như trình cập nhật. Chạy lại không hỏng và không đổi phiên bản; bản mới đến qua nút Cập nhật ngay; ngừng cho một máy bằng cách xoá deploy key của máy đó; `--go` gỡ (giữ dữ liệu). Hướng dẫn: `docs/deploy/cai-dat-mot-lenh.md`, ADR 0016.
- **Docker:** quyền tệp (`eve-entrypoint`, `nginx.conf`) đặt bằng `RUN` trong bước build thay vì `COPY --chmod`, để build đúng cả khi Docker không có buildx và khi thư mục mã có quyền 0700/ACL chặt (lỗi cập nhật VPS 04/12).
- **Trình cập nhật báo khi máy chủ thiếu Docker buildx** (không chặn cập nhật): trang Cập nhật hiện một dòng nhắc cài gói buildx.
- **Quét bí mật toàn bộ lịch sử Git** (gitleaks, mọi nhánh và PR): 1 cảnh báo sai (tên tham số `password`), đã ghi vào `.gitleaksignore`.

### Giao diện điện thoại (04/12)

- Thanh menu dưới: bỏ nút Thông báo (vẫn có chuông ở thanh trên), thêm Dự án; thứ tự từ trái sang phải: Thêm, Dự án, Nhiệm vụ, Làm việc, Tổng quan. Thanh được nâng cao thêm 5 px so với mép dưới màn hình.
- Nhiệm vụ trên điện thoại sắp xếp như mã nguồn mẫu: hai thẻ "Của tôi" / "Eve làm" thành một công tắc; mỗi danh sách (Tất cả, Hôm nay, Sắp tới, Quá hạn, Chưa có hạn, Đã xong, Lịch; bên Eve làm: Lời nhắc, Việc định kỳ, Chạy lỗi, Việc nền của hệ thống, Lịch) là một hàng có số đếm, chạm vào mở riêng danh sách đó với nút quay lại; các dự án đang mở có nhóm "Dự án" riêng. Máy tính giữ nguyên.
- Menu trên điện thoại rộng hơn (300 px); tên nhóm dài như "CÔNG VIỆC & HỌC TẬP" xuống dòng thay vì bị cắt chữ.
- Tài liệu (05/12): hướng dẫn sử dụng và bảng kiểm điện thoại ghi đúng thanh dưới mới.

### Phụ thuộc (EVE-120, 04/12)

- Gộp các PR Dependabot #93 (`@axe-core/playwright` 4.14.1), #95 (`highlight.js` 11.12.0), #96 (`react-router` 8.5.3, không cần sửa mã) và phần `vite` 8.4.0, `vitest` 5.1.2 của #94.
- Giữ TypeScript 5.9: TypeScript 7 chưa hợp với `typescript-eslint` (cần <6.1). Dependabot bỏ qua bản lớn của TypeScript cho đến khi `typescript-eslint` hỗ trợ.
- Sửa test Dự án chập chờn ("no socket"): chờ kết nối chat mở xong rồi mới dùng.

## [0.0.2] - 2026-12-04

Bản phát hành thứ ba: gồm M12 (kiểm thử và sửa v0.0.1) và M12a (giao diện Đợt 3, Zalo cá nhân nhiều tài khoản, cập nhật phụ thuộc). Chi tiết phát hành: `docs/release/v0.0.2.md`.

### Thay đổi (M12, yêu cầu 02/12/2026)

- **"Trò chuyện" đổi thành "Làm việc cùng Eve"** (thanh dưới điện thoại: "Làm việc"); bỏ dòng phụ dưới tiêu đề. Menu có nhóm mới **"Công việc"** gồm Dự án và Nhiệm vụ.
- **Ô nhập chat gọn như mẫu:** một dòng, tự cao lên khi gõ (tối đa 260 px); hàng nút dưới ô gồm nút **"+"**, chọn Model/Effort và Gửi. Menu "+" theo thứ tự của mẫu; chạy được "Chọn ghi chú trong bộ não" (tìm theo tên hoặc nội dung, chỉ cho cuộc trò chuyện mới) và "Kết nối"; các dòng khác ghi "Sắp có".
- **Chân thanh bên:** bỏ "Ẩn nội dung" (và Ctrl+Shift+H); khoá màn hình, ngôn ngữ (nút VI/EN) và sáng/tối thành nút biểu tượng cùng một hàng; dòng phiên bản chỉ ghi số phiên bản (commit và giờ build ở chú thích khi rê chuột), nút **Đăng xuất** nằm cùng hàng.
- **Cài đặt:** bỏ hẳn mục "Giới thiệu" khỏi giao diện (chọn 03/12; ghi công và giấy phép vẫn ở `README`, `NOTICE`, `THIRD_PARTY_NOTICES.md` và `/licenses/`; `/settings/about` chuyển về trang Cập nhật); "Tài khoản và bảo mật" xuống cuối nhóm trên. Thẻ tài khoản gộp nút **Đổi mật khẩu** (mở hộp riêng, nền phía sau mờ đi); bỏ "Khoá ngay". Các thẻ rộng bằng nhau.
- **Tự động khoá:** chọn thời gian bằng hàng nút radio, thêm công tắc bật/tắt ở cuối hàng. Tắt = không bao giờ tự khoá (`lock_minutes = 0`, không cần migration), không cần mã và không có cờ máy chủ (chọn 03/12); phiên mở đến khi hết hạn, không bị giới hạn bởi `EVE_SESSION_IDLE_MINUTES`. Bật lại thì về 15 phút.
- **Thanh trên cùng có nút sáng/tối** cạnh nút khoá (yêu cầu 03/12); nút ở chân thanh bên vẫn giữ.
- **Chân thanh bên không còn menu tài khoản** (yêu cầu 03/12): bấm **"Cài đặt hệ thống"** mở thẳng trang Cài đặt (chấm đỏ khi có bản mới vẫn ở trên nút này). Ảnh đại diện + tên đứng riêng một hàng ngay trên dòng phiên bản, ba nút Khoá, Ngôn ngữ, Sáng/tối dồn sang phải cùng hàng, phía trên nút Đăng xuất. Khi thu gọn thanh bên chỉ còn ảnh đại diện, các nút xếp dọc.
- **Icon theo màu chủ đề** (yêu cầu 03/12): rê chuột vào icon ở menu bên, mục Cài đặt, "Cài đặt hệ thống", các nút Khoá/Ngôn ngữ/Sáng-tối, nút thu gọn thanh bên và nút trên thanh trên cùng thì icon đổi sang màu của bảng màu đang chọn; mục đang mở (hoặc thanh bên đang thu gọn) thì icon luôn mang màu đó. Chữ giữ nguyên màu. Trên điện thoại không đổi màu khi chạm.
- **"Kết nối" tách thành ba trang** (yêu cầu 03/12): nhóm menu "Học và kết nối" nay có **Kết nối MCP**, **Kênh nhắn tin** (`/channels`) và **Webhook** (`/webhooks`), mỗi trang một mục. Trang "Kết nối MCP" có hai tab: **"Đang kết nối"** (số máy chủ đã thêm, chấm đỏ khi một máy chủ đang bật bị lỗi) và **"Thư viện MCP"** (`/connections/library`, trước là "Danh mục máy chủ chính thức"). Link cũ `/connections/channels`, `/connections/webhooks` tự chuyển sang trang mới.
- **Nhóm menu đổi lại** (yêu cầu 03/12): "Tự học" chuyển vào nhóm **"Công việc & học tập"** (trước là "Công việc"), cạnh Dự án và Nhiệm vụ; nhóm "Học và kết nối" đổi thành **"Kết nối"** (Kết nối MCP, Kênh nhắn tin, Webhook).
- **Cài đặt:** mục **"Models AI"** (trước là "Models") lên đầu danh sách, trên Hiển thị. `/settings` vẫn mở Hiển thị.
- **Trang Models, tab Nhà cung cấp, bố trí lại theo mẫu** (yêu cầu 03/12): "Kết nối thêm nhà cung cấp" là một hàng ô, mỗi ô có **logo và tên** nhà cung cấp (màn hình hẹp thì cuộn ngang). Chọn một ô thì khung bên dưới hiện tên, trạng thái và **các cách kết nối**: Claude Code có "Đăng nhập tài khoản" (Kết nối Claude) và "Dán token"; ChatGPT có "Đăng nhập tài khoản"; nhà API có "Khoá API"; cổng tương thích có "Địa chỉ cổng". Thẻ trong Thứ tự dùng cũng có logo. Logo lấy từ Simple Icons (CC0-1.0, ghi trong `THIRD_PARTY_NOTICES.md`); OpenAI, ChatGPT, Groq không có trong bộ này nên dùng chữ hoặc icon thay. Hai tab giữ nguyên.
- **Thẻ mới "ChatGPT": đăng nhập bằng tài khoản ChatGPT** (yêu cầu 03/12, làm giống bản mẫu). Eve One xin một mã ngắn từ OpenAI, người dùng mở auth.openai.com/codex/device và nhập mã; máy chủ tự kiểm tra mỗi 5 giây và lưu tài khoản khi xong (token mã hoá trong kho bí mật, không bao giờ tới trình duyệt). Eve One tự làm mới token trước khi hết hạn (một lần cho mỗi tài khoản, kể cả khi nhiều cuộc trò chuyện chạy cùng lúc). Trả lời qua `chatgpt.com/backend-api/codex/responses`; model có sẵn gpt-5.5 (mặc định), gpt-5.4, gpt-5.5-codex; có Effort, không có công cụ. **Chưa chính thức:** đây là cách đăng nhập OpenAI làm cho Codex; OpenAI có thể đổi hoặc chặn, trang Models ghi rõ. Nhiều tài khoản trên một thẻ, "Đăng nhập lại" trong menu tài khoản. API: `POST/GET/DELETE /api/models/chatgpt/signin` (trả thêm `user_code`, `reason`; trạng thái `done` khi đã lưu), thẻ có trường `oauth`.
- **ChatGPT giống bản mẫu mới nhất (D2-39, yêu cầu 03/12):** (1) **danh sách model lấy trực tiếp từ tài khoản** (`chatgpt.com/backend-api/codex/models`, bỏ model "-pro"); lỗi thì dùng danh sách có sẵn như trước, và "Kiểm tra lại" khi lấy danh sách lỗi (trừ đăng nhập bị từ chối) thì thử một câu trả lời ngắn. (2) **Cách đăng nhập thứ hai "Qua trình duyệt"**: người dùng đăng nhập ChatGPT trên trang của OpenAI (PKCE S256 + state), trình duyệt chuyển tới `localhost:1455/auth/callback` (không mở được, bình thường), người dùng chép địa chỉ đó dán vào Eve; máy chủ kiểm tra state, đổi mã lấy token và lưu mã hoá. Dán sai thì báo và chờ dán lại; địa chỉ chỉ dùng một lần, không lưu. Khung đăng nhập có nút radio chọn "Bằng mã thiết bị" hoặc "Qua trình duyệt"; "Đăng nhập lại" không tự bắt đầu nữa để người dùng chọn cách. API: `POST /api/models/chatgpt/signin/browser`, `POST /api/models/chatgpt/signin/callback` (`{url, run}`), trường `way`. Đợt 2+3 (MCP, gửi ảnh, tạo ảnh, giọng nói) để v0.0.3 theo lựa chọn đã chốt.
- **Tên tab trình duyệt "Eve Brain"** (yêu cầu 03/12): tiêu đề tab, ví dụ "Tổng quan · Eve Brain", và tên trên trang đăng nhập đổi từ "Eve" thành "Eve Brain", khớp tên app khi cài.
- **Bảng chọn bộ não:** "Quản lý" và "Mở thư mục ngoài" đổi chỗ cho nhau; icon và chữ trong 4 nút căn trái.
- **Tên hiển thị "Eve"** (yêu cầu 03/12): mọi chữ trên giao diện, tin nhắn kênh, thông báo đẩy, tiêu đề tab và tên app cài đặt dùng "Eve" thay cho "Eve One". Logo góc trên đọc **"Eve Brain"** (biểu tượng giữ nguyên, chữ "Brain" đặt cạnh chữ "Eve"). Mã TOTP mới tạo hiện tên "Eve" trong ứng dụng xác thực (mã cũ vẫn dùng được). Dòng bản quyền, giấy phép, tài liệu không đổi.
- **Menu bên:** "Làm việc cùng Eve" đổi thành **"Trò chuyện cùng Eve"**; icon mới cho Second Brain (bộ não), Dự án (thư mục mở) và Kênh nhắn tin (hai bong bóng chat). Tên nhóm "Công việc & học tập", "Kết nối" in đậm và cùng cỡ chữ với mục con; thanh bên rộng 272 px (trước 256 px) để tên nhóm nằm một dòng.
- **Trang Models, ô nhà cung cấp:** thứ tự mới Claude Code, ChatGPT, Google Gemini, DeepSeek, Anthropic API, OpenAI, OpenRouter, Groq, Anthropic Compatible, OpenAI Compatible (chỉ thứ tự ô, Thứ tự dùng không đổi). ChatGPT và OpenAI dùng logo của OpenAI (ChatGPT nền đen như icon app).
- **Kênh nhắn tin:** tab và tiêu đề mỗi kênh dùng logo của Telegram, Zalo, Messenger, WhatsApp (Simple Icons, CC0-1.0).
- **Kết nối Claude 2 bước** (yêu cầu 03/12, làm theo bản mẫu mới nhất trên GitHub): bước 1 đăng nhập đầy đủ claude.ai (`claude auth login --claudeai` chạy trên máy chủ Eve, người dùng dán mã trang claude.ai đưa), bước 2 tự mở ngay để lấy token dài hạn (`claude setup-token`) làm dự phòng. Câu hỏi chạy bằng phiên claude.ai trước; Claude từ chối phiên thì chạy lại bằng token và dùng token tới khi người dùng đăng nhập lại. Thẻ hiện email và gói của tài khoản, cảnh báo khi chưa có token dự phòng hoặc phiên đã hết; menu ⋯ có **Đổi tài khoản claude.ai** và **Lấy token dự phòng**; bước 1 lỗi thì có **Dùng token thay**. Phiên lưu ở `data/claude-sessions/<tài khoản>/` (quyền 700, tệp của Claude Code, Eve không mã hoá, không nằm trong bản sao lưu), xoá khi xoá tài khoản. API mới: `POST/GET/DELETE /api/models/claude_code/login`, `POST .../login/code`; tài khoản có thêm `session`, `email`, `plan`, `session_lost`.
- **Kênh mới WhatsApp** (yêu cầu 03/12, làm theo bản mẫu): dùng WhatsApp Business Cloud API chính thức của Meta, không dùng thư viện chưa chính thức. Cần Phone number ID, access token (System User), App Secret và Verify token; Meta gửi tin vào webhook có chữ ký `X-Hub-Signature-256`. Chỉ đọc tin chữ trong chat riêng tới đúng số đã cấu hình; bỏ tin nhóm, tin không có mã hoặc cũ hơn 24 giờ. Eve chỉ trả lời trong 24 giờ sau tin của người dùng (luật của WhatsApp). Hướng dẫn: `docs/channels/huong-dan-kenh.md` mục 4b. Rà soát bảo mật: `docs/isms/danh-gia/2026-12-03-ra-soat-m12-whatsapp.md`.
- **Ảnh đại diện và tên hiển thị** (yêu cầu 03/12): trong Cài đặt > Tài khoản và bảo mật, bấm vào ảnh hoặc tên để mở menu **Thay ảnh đại diện / Bỏ ảnh đại diện / Sửa tên hiển thị**; nút mới **"Sửa thông tin"** đứng trước "Đổi mật khẩu" và "Đăng xuất". Bỏ dòng "Chủ sở hữu" dưới tên. Trình duyệt cắt phần giữa ảnh thành hình vuông 256 x 256 và vẽ lại thành PNG (bỏ thông tin ẩn của ảnh); máy chủ chỉ nhận PNG vuông 64 đến 512 px, tối đa 512 KB, lưu trong thư mục riêng `data/avatars` (quyền 700) với tên ngẫu nhiên, chỉ phát cho phiên đã đăng nhập, kèm `nosniff` và CSP chặn mọi thứ. Tên hiển thị tối đa 60 ký tự, không nhận ký tự điều khiển hay ký tự ẩn; tên đăng nhập không đổi. Ảnh và tên hiện cả ở chân thanh bên. Ghi nhật ký bảo mật `account.avatar`, `account.display_name`. Migration core `c0006_profile` (thêm 2 cột, không đổi dữ liệu cũ). Ảnh đại diện không nằm trong bản sao lưu: khôi phục xong thì hiện lại chữ cái đầu.
- **Trang Models, "Cách kết nối"** (yêu cầu 03/12): các cách kết nối là **nút radio** nằm cùng hàng với chữ "CÁCH KẾT NỐI" (chữ này lớn hơn 0,5 px); "Dán token" đổi thành **"Nhập token key"**.
- **Thẻ Claude Code:** bỏ dòng "Chỉ dùng cho cá nhân chủ máy…" (yêu cầu 03/12: cách kết nối này dành cho mọi người dùng Eve, mỗi người dùng gói Claude của chính mình).
- **Icon app (cài Eve lên máy):** hai icon chính 192 px và 512 px có **nền trong suốt** (trước là nền sáng #F5F9FF); icon "maskable" cho Android và icon iPhone vẫn giữ nền vì hệ điều hành tự cắt hình. Windows chỉ đổi icon lối tắt khi gỡ app rồi cài lại.
- **Thanh bên:** rê chuột lên ảnh và tên ở chân thanh bên không còn hiện ô gợi ý (bỏ hẳn chữ "Chủ sở hữu"); yêu cầu 03/12.
- **Kết nối MCP:** "Dán token" đổi thành **"Nhập token key"** cho đồng bộ với trang Models.
- **Claude Code chưa có token dự phòng:** ngoài dòng cảnh báo trên thẻ, Eve gửi **một thông báo chuông** 15 phút sau khi đăng nhập claude.ai mà vẫn chưa có token dự phòng, như bản mẫu (bảng giữ/bỏ E2, chọn 03/12). Mỗi tài khoản chỉ báo một lần; lượt kiểm tra nhắc token chạy 5 phút một lần (trước 1 giờ).
- **Chuông thông báo như bản mẫu** (duyệt Đợt 1 ngày 03/12): số tin chưa đọc là viên cam phát sáng (cam đậm ở giao diện sáng, cam sáng chữ tối ở giao diện tối, đủ tương phản), nút chuông sáng lên kèm vòng lan ra khi còn tin chưa đọc (tắt khi máy bật giảm chuyển động); trên màn hẹp số nổi ở góc icon; thanh dưới điện thoại cùng kiểu. Hộp chuông: dòng "N tin chưa đọc", mở ra chỉ hiện tin chưa đọc (30 tin) với nút "Xem N tin đã đọc", nút X xoá từng tin (có Hoàn tác 8 giây), thời gian "vừa xong / 5 phút / 2 giờ". Máy chủ: cùng một thông báo (cùng nguồn, loại, tiêu đề, nội dung) khi tin trước còn chưa đọc thì không lưu lần hai và không rung lại.
- **Icon app mới** (gửi 03/12, EveOne_ECore_AppIcon_Transparent_1024.png): favicon.ico, favicon-32, icon 192 và 512 vẽ lại từ tệp này, nền trong suốt; icon maskable (Android) và apple-touch (iPhone) giữ nền sáng #F5F9FF vì hai hệ này tô vùng trong suốt thành đen hoặc cắt theo hình. Windows chỉ lấy icon mới khi gỡ app rồi cài lại.
- **Icon app lớn hơn, không viền, tên app "Eve Brain"** (gửi 03/12, EveOne_ECore_AppIcon_Full_Transparent_1024.png): favicon và icon cài app vẽ lại từ tệp này, logo kín khung; tên app khi cài (manifest, iPhone) là "Eve Brain". Tiêu đề tab vẫn là "Eve" như quy tắc hiển thị.
- **Thẻ ChatGPT:** cảnh báo rút gọn đúng theo câu đã duyệt (03/12): "Cách đăng nhập này CHƯA CHÍNH THỨC, OpenAI có thể đổi hoặc chặn bất cứ lúc nào và có thể khoá tài khoản dùng sai điều khoản." Bỏ phần "như bản mẫu", "chỉ dùng cho cá nhân chủ máy" và dòng MCP.
- **Logo ChatGPT trên trang Models:** bỏ ô nền đen; logo OpenAI màu xám đậm trên ô sáng như các nhà cung cấp khác (yêu cầu 03/12).
- **Ô nhập tin nhắn (Trò chuyện cùng Eve)** theo bản mẫu: nút "+", ô nhập và nút Gửi tròn nền màu chủ đề nằm cùng một hàng trong khung bo tròn; Model, Effort và vòng ngữ cảnh ở hàng dưới, căn phải. Khi ô trống, nút Gửi mờ đi thay vì chuyển xám.
- **Bảng chọn bộ não, chân bảng** (yêu cầu 03/12): bốn nút **Tạo bộ não**, **Tải lên bộ não (.zip)**, **Mở thư mục ngoài**, **Quản lý** xếp thành khối 2 x 2 bằng nhau, thấp hơn khoảng 10% (38 px); rê chuột thì icon đổi sang màu chủ đề. Khung nhập của nút đang mở hiện ngay dưới khối. "Mở thư mục ngoài" báo "Chưa bật" là đúng khi máy chủ chưa đặt `EVE_BRAIN_OPEN_ROOTS` (sổ tay vận hành mục 4.4).
- **Bảng chọn bộ não, chế độ Sắp xếp:** mũi tên lên/xuống màu xanh lá đậm khi bấm được (mũi tên không bấm được vẫn mờ).
- **Favicon** (icon trên tab trình duyệt): logo xanh **nền trong suốt** thay cho nền đen (`favicon.ico` và `app-icons/favicon-32x32.png`, vẽ lại từ bản logo trong suốt của bộ nhận diện). Icon cài app (Android, iOS, Windows) giữ nền sáng vì hệ điều hành cần nền.
- **Cài đặt:** "Tài khoản và bảo mật" nằm hàng cuối cùng của danh sách, dưới nhóm Hệ thống (trước nằm cuối nhóm trên).
- **Trang một dự án:** trên màn hình rộng, khung "Hội thoại của dự án" và khung bên phải (Hướng dẫn, Tài liệu, Ghi nhớ, Nhiệm vụ, Cài đặt) kéo dài tới đáy cửa sổ, chỉ phần tin nhắn và nội dung tab cuộn. Ô nhập của hội thoại còn một dòng, cao bằng nút "Gửi", tự cao lên khi gõ (tối đa 160 px).
- **Cập nhật:** "Bản đang chạy" và "Kiểm tra bản mới" chung một hàng hai cột.
- **Công cụ:** chip, ô chọn mức và công tắc căn giữa theo chiều dọc mỗi dòng.
- **Bảng chọn bộ não theo mẫu:** số Node của bộ não đang mở trên nút; mỗi dòng có ô chữ màu, "N Node · M Link", và nút Tải về, Đổi tên, Đặt mặc định (sao), Xoá; nút Sắp xếp; cuối bảng có Tạo, Tải lên (.zip), Mở thư mục ngoài và "Quản lý".
- **Tự học:** công tắc bật/tắt nằm cùng hàng trạng thái (chấm xanh khi bật, chấm đỏ khi tắt); tab Hoạt động gọn lại, "Các lần học gần đây" thành bảng **"Nhật ký học gần đây"**.
- **Sao lưu:** ô "Lần chạy tới" đổi màu và nói rõ khi lần chạy theo lịch bị lỡ (thường do `eve-backup.timer` chưa cài); thêm dòng cho biết đang có bao nhiêu bản và Eve tự xoá bản cũ hơn bản thứ `EVE_BACKUP_KEEP` sau mỗi lần sao lưu. **`EVE_BACKUP_KEEP` mặc định 10** (trước là 14); máy đã ghi 14 trong `.env` thì sửa tay.
- **Bớt mã TOTP (chọn 03/12).** Chỉ cần **mật khẩu hoặc mã PIN** thay cho mã TOTP khi: lưu/thay/xoá khoá bí mật ở trang Kết nối, bật công cụ ở mức Toàn quyền, thêm/sửa máy chủ MCP stdio hoặc làm máy chủ MCP rộng quyền hơn (kể cả thêm từ danh mục và kết nối lại). Nhập sai được tính vào số lần sai của tài khoản. Mã lỗi mới `secret_required`, `wrong_secret` (thay `totp_required`, `wrong_totp` ở các API này). **Không cần mã nữa:** bật plugin (vẫn phải tích ô xác nhận), xoá vĩnh viễn bộ não trong thùng rác, tải về bản sao lưu (vẫn có link một lần 60 giây và giới hạn số lần), mở khoá màn hình bằng mật khẩu (chỉ mật khẩu), tắt mã PIN. Vẫn cần TOTP: đăng nhập, đổi mật khẩu, đặt/đổi PIN, đăng xuất thiết bị khác, xuất bộ não đầy đủ, chuyển bộ não hoặc dự án vào thùng rác, quay lại bản trước.

### Sửa lỗi (M12, 03/12)

- **Logo "Eve Brain" cân đối hơn** (yêu cầu 03/12, M12a): chữ "Brain" đứng cùng chân chữ với "Eve" (trước bị căn giữa nên cao hơn), "Eve" vẫn ở giữa so với biểu tượng; "Brain" dùng màu Electric Blue của biểu tượng ECore (#0A93F0, bộ nhận diện V1.3), giống nhau ở mọi giao diện và bảng màu.
- **Ảnh Docker không còn phụ thuộc quyền tệp lúc lấy mã** (D2, M12a): kho lấy về với `umask 077` (như trên VPS) làm `nginx.conf`, tệp web và `server-entrypoint.sh` thành 600/700, nginx báo 403 hoặc container không đọc được, nên VPS phải sửa tay `COPY --chown/--chmod` sau mỗi lần lấy mã. Nay Dockerfile tự đặt quyền: `nginx.conf` 644, thư mục web 755 và tệp 644, `eve-entrypoint` 755, mã sidecar Zalo đọc được bởi user `node`; tất cả vẫn thuộc root nên container không sửa được. Bỏ được phần sửa tay trên VPS, điều kiện để trình cập nhật chạy (kho phải sạch).
- **Icon ứng dụng thiếu logo Eve khi cài qua tên miền có Cloudflare Access** (máy tính và điện thoại hiện một chữ cái trên nền xám). Trình duyệt tải manifest và icon không kèm cookie đăng nhập nên nhận trang đăng nhập của Access. Manifest nay tải kèm cookie (`crossorigin="use-credentials"`, chỉ cùng tên miền), còn icon của app (192, 512, maskable) và icon màn hình chính iPhone được nhúng sẵn vào manifest và `index.html` lúc build (data URL), nên không phải tải riêng và **không cần mở thêm gì trên Access**. Icon tab trình duyệt chuyển vào `/app-icons/`; thêm icon cỡ 192 và 512 cho shortcut tạo khi trình duyệt không đọc được manifest. App đã cài trước đó phải gỡ và cài lại để lấy icon mới.

### Giao diện Đợt 3 (D1, M12a; duyệt 30/11 theo đề xuất rà soát M9.2)

- **Một kiểu thẻ chuyển cho mọi màn (F1):** Dự án, Công cụ, Kênh nhắn tin, Models, Nhiệm vụ và Tự học cùng dùng thẻ gạch chân; bỏ kiểu khung viền và nút viền. Bỏ luôn quy tắc `.seg` của Dự án vốn đè lên hàng chọn tự động khoá trong Cài đặt.
- **Màn trống có hướng dẫn (F3):** Dự án, Kết nối MCP, Webhook, Tự học, Plugin và Thùng rác bộ não hiện khung giữa trang có biểu tượng, một câu và nút làm ngay ("Tạo dự án đầu tiên", "Mở Thư viện MCP", "Tạo webhook đầu tiên").
- **Bớt nhãn kỹ thuật (F4):** "Mã bot (token)" thay "Bot token", "Gửi tin thử" thay "Gửi test"; Webhook ghi "Chữ ký Eve"/"Chữ ký GitHub", chi tiết HMAC vào mục "Chi tiết kỹ thuật" thu gọn; Nhật ký bảo mật gọi tên tiếng Việt cho mọi loại sự kiện và các khoá chi tiết hay gặp.
- **Thuật ngữ thống nhất (F5):** "mã TOTP", "mã xác thực 2 lớp" đều thành "mã xác thực"; bộ não mặc định của bản cài mới tên "Bộ não chính" (bộ não đã có giữ tên cũ, người dùng đổi tên được ở Cài đặt › Bộ não).
- **Form tạo webhook rõ ràng (F7):** danh sách ở trên, nút "Tạo webhook" mở form dọc có nhãn và một dòng giải thích cho "Cách xác thực" và "Gửi tới".
- **Đoạn giới thiệu ngắn (F9):** Kênh nhắn tin, Kết nối MCP, Bộ não, PIN và Nhật ký bảo mật còn một câu, phần còn lại trong "Tìm hiểu thêm".
- **Loại thông báo lạ hiện "Khác" (F12)**, không bao giờ lộ mã nội bộ.
- **Cấp tiêu đề trong Cài đặt:** thẻ bên trong mỗi mục là tiêu đề cấp 3 dưới tiêu đề mục, đúng thứ tự cho trình đọc màn hình.
- Kênh Telegram/Zalo Bot khi máy chủ tắt tự lấy tin (`EVE_CHANNEL_POLLING=false`) nay nói đúng lý do, không còn câu "Telegram không cần" mâu thuẫn.

### Zalo cá nhân nhiều tài khoản (M12a, chọn "Cả hai" 03/12)

- **Nhiều tài khoản Zalo cá nhân** (không giới hạn số lượng), làm theo "Zalo Agent MCP" của ma_nguon-mau: mỗi tài khoản có tên gợi nhớ (đổi được), tên Zalo, trạng thái đăng nhập và dữ liệu đăng nhập mã hoá riêng. Bản cài cũ (một tài khoản) tự chuyển thành tài khoản "Chat với Eve".
- **Đăng nhập trong hộp thoại nền mờ**: cảnh báo, "Tên gợi nhớ (tuỳ chọn)", "Tôi hiểu rủi ro, hiện mã QR", mã QR, "Đã quét", "Đã kết nối" rồi tự đóng. Đóng hộp thoại là huỷ đăng nhập chưa xong; quét trùng một tài khoản đã có thì bị chặn ngay.
- **4 công cụ Zalo cho Eve**: `zalo_accounts`, `zalo_threads`, `zalo_messages` (chỉ đọc, nội dung đánh dấu không tin cậy) và `zalo_send` (toàn quyền: mỗi tin cần xác nhận; kênh nhắn tin không gửi được).
- **Chat với Eve qua Zalo** vẫn giữ: một tài khoản mang nhãn "Chat với Eve", đổi bằng nút "Dùng để chat với Eve"; mục Tài khoản chủ (`/pair`) giữ nguyên.
- **Cảnh báo mới** theo đúng nội dung đã duyệt: "API Zalo hiện Eve đang sử dụng hiện tại là chưa chính thức: Tuyệt đối không sử dụng với mục đích Spam hoặc vi phạm chính sách, điều khoản zalo không cho phép."
- **Ẩn Sidecar secret và Webhook (nâng cao)** của Zalo cá nhân: lệnh cài sidecar tự đặt cả hai; đổi đường dẫn webhook trên giao diện từng làm sidecar mất kết nối.
- API mới (chủ, có CSRF, ghi nhật ký `channel.zalo_account.*`): `/api/channels/zalo_personal/accounts`. Lệnh ký HMAC mới tới sidecar: `/accounts/*`.
- **Kênh nhắn tin** (yêu cầu 03/12): thứ tự tab Telegram, Zalo cá nhân, Zalo OA, Zalo Bot, Messenger, WhatsApp; icon Zalo mới (ô xanh, bong bóng chat trắng có chữ Z) thay chữ "Zalo"; khung kênh rộng bằng thanh tab, nội dung bên trong co theo.
- **Lịch sử tin Zalo 30 ngày, mã hoá**: mỗi tài khoản mỗi ngày một tệp, mỗi tin mã hoá AES-256-GCM riêng (khoá dẫn xuất từ bí mật sidecar), tin cũ hơn 30 ngày tự xoá mỗi giờ, xoá tài khoản hoặc đăng nhập lại bằng tài khoản Zalo khác là xoá lịch sử, tối đa 16 MB mỗi ngày mỗi tài khoản. `ZALO_HISTORY_DAYS` đổi số ngày (0 = chỉ bộ nhớ 2 giờ). Mỗi lúc chỉ một tài khoản mới chờ quét QR.
- **Sửa theo rà soát bảo mật độc lập M12a** (0 Cao, 1 Trung bình, 4 Thấp): sidecar tự chặn `zalo_send` chỉ tới bạn bè hoặc người/nhóm đã nhắn trong 24 giờ, tối đa 20 tin công cụ mỗi giờ mỗi tài khoản (M1, đúng cả khi Eve bị chiếm); `zalo_send` hỏi mỗi tin, không có "cho phép N phút" (cờ mới `confirm_each` của công cụ); tin cũ hơn 2 giờ bị bỏ cả khi đọc (L1); lưu danh sách tài khoản tuần tự, danh sách hỏng được cất riêng và dựng lại từ thư mục (L2); tên tài khoản trùng thì công cụ không đoán (L3); huỷ lúc sidecar đang tự đăng nhập lại thì không bị đăng nhập đè (L4); danh sách bạn bè hỏi Zalo tối đa 10 phút một lần.

### Tài liệu và kiểm thử giao diện (D12, M12a)

- **Hướng dẫn sử dụng từng màn hình** (EVE-090): `docs/huong-dan/` gồm Tổng quan, Trò chuyện, Dự án, Nhiệm vụ (kèm Thông báo, Webhook), Second Brain và bộ não, Tự học, Kết nối MCP và Kênh nhắn tin, Cài đặt; tên nút đúng như giao diện tiếng Việt.
- **Kiểm thử giao diện**: axe-core (WCAG 2.1 A/AA) chạy thêm trên danh sách tài khoản và hộp đăng nhập Zalo cá nhân; bảng kiểm trợ năng cập nhật. Bộ E2E 42/42 đạt (máy tính, điện thoại, trợ năng, ảnh mọi màn hình).

### Phụ thuộc (D13, M12a, chọn 03/12)

- **Gộp 15 PR Dependabot** (#25–#31, #65, #67, #76–#81), đã chạy lại test máy chủ, web, e2e và sidecar Zalo:
  - **Node.js 26 LTS** cho image web, sidecar Zalo và CI (thay Node 22; không lấy Node 25 vì hết hỗ trợ 06/2026).
  - **nginx 1.30** (nhánh ổn định) cho image web, thay 1.28 đã ngừng vá; không lấy 1.31 (mainline).
  - **React 19** (react, react-dom và @types), @testing-library/jest-dom 8, typescript-eslint 8.74, lucide-react, i18next, react-i18next.
  - **TypeScript giữ 5.9**: typescript-eslint chưa hỗ trợ TypeScript 7, sẽ nâng thẳng khi có.
  - pypdf cho phép bản 7, zca-js 2.4.0, Playwright 1.65.1, axe-core 4.14.1.
  - GitHub Actions lên v7 (checkout, setup-node, setup-python, upload-artifact), vẫn ghim theo SHA.
- **Dependabot bỏ qua bản Node lẻ và nginx mainline**, và theo dõi thêm Dockerfile của sidecar Zalo.

### Tính năng

- **MCP: thêm Composio và Meta Ads vào danh mục.** Composio (cổng hơn 500 app, khoá `ck_...` trong header `x-consumer-api-key`) và Meta Ads (máy chủ MCP chính thức của Meta, access token). Cả hai mặc định Toàn quyền, không tin nhãn của máy chủ: Eve hỏi trước mỗi lần gọi; thêm cần mật khẩu hoặc mã PIN.
- **Zalo cá nhân cài bằng một lệnh:** `deploy/zalo-personal-setup.sh` làm bước 1 đến 4 của `docs/channels/zalo-ca-nhan.md` (sao lưu `.env`, bật cờ, tạo và lưu bí mật dùng chung, ghi `zalo-personal.env` chmod 600, build và chạy container; không cần sudo khi chạy từ xa). `eve secret set ... --stdin` đọc giá trị từ đường ống cho script.

### Bảo mật (rà soát độc lập M12)

- Rà soát đề xuất bắt nhập mã khi tắt tự động khoá và cờ máy chủ cấm tắt; đã chọn bỏ cả hai (03/12), chấp nhận rủi ro người ngồi vào máy đang mở có thể tắt khoá.
- Bỏ TOTP ở các thao tác mở rộng quyền (xem mục Thay đổi): chủ sở hữu chấp nhận rủi ro (03/12) là ai biết mật khẩu (hoặc PIN) mà không có điện thoại TOTP vẫn mở rộng quyền được sau khi đã đăng nhập. Sai mật khẩu/PIN vẫn khoá tài khoản như đăng nhập sai.
- `zalo-personal-setup.sh`: bỏ dấu nháy quanh giá trị trong file env, kiểm tra đường dẫn thư mục dữ liệu, chỉ giữ một bản sao lưu `zalo-personal.env.bak` (chmod 600), `sed --follow-symlinks`; `.gitignore` bỏ qua mọi `zalo-personal.env*` trừ file mẫu.
- Bộ chọn Brain giữ số ghi chú/liên kết 5 phút (cả khi tải lại trang) để không dựng lại đồ thị mọi Brain mỗi lần mở.

### Lưu ý khi cập nhật

- **Từ v0.0.1 lên: một migration lõi mới** (`c0006_profile`, ảnh đại diện và tên hiển thị), chạy tự động khi khởi động. Sao lưu trước như mọi lần cập nhật.
- **Bỏ sửa tay trong Dockerfile trước khi cập nhật.** `server/Dockerfile` và `web/Dockerfile` nay tự đặt quyền tệp (`COPY --chmod`, `chmod` bản build), nên máy chủ nào đã sửa tay hai tệp này phải trả về bản gốc (`git checkout -- server/Dockerfile web/Dockerfile`). Trình cập nhật từ chối cập nhật khi thư mục mã có thay đổi chưa commit.
- **`EVE_BACKUP_KEEP` mặc định đổi từ 14 thành 10** trong `deploy/.env.example`. Tệp `.env` đang dùng không bị đổi; sửa tay nếu muốn giữ ít bản sao lưu hơn.
- **Zalo cá nhân (tuỳ chọn):** chạy `deploy/zalo-personal-setup.sh` một lần rồi bật profile `zalo-personal` theo `docs/channels/zalo-ca-nhan.md`. Bản cài cũ một tài khoản tự chuyển thành tài khoản "Chat với Eve".

## [0.0.1] - 2026-12-01

Bản phát hành thứ hai: gom các PR đã merge vào `eve-dev` từ 20/11 đến 01/12/2026 (giao diện
Eve One mới, nhiều Bộ não, Dự án, Models, Kênh, Sao lưu Google Drive/OneDrive, trang Cập nhật).
Ghi chú phát hành: [docs/release/v0.0.1.md](docs/release/v0.0.1.md).

### Thay đổi

- **"Engine" đổi thành "Models"** (EVE-100, ADR 0014). Trên giao diện, chỗ nói về nhiều AI ghi "Models", chỗ nói về một AI ghi "Model"; mục menu "Engine AI" thành "Models" (`/models`).
  - Tên kỹ thuật đổi theo: `/api/engines` thành `/api/models`; cột `engine` thành `provider` (migration Brain `0015_provider_names`); khoá `engine.*` thành `models.*` (migration lõi `c0004_models_names`, khoá đã lưu tự đổi tên); `EVE_ENGINE_DEFAULT`, `EVE_ENGINE_TIMEOUT_SECONDS`, `EVE_LEARNING_ENGINE` thành `EVE_MODELS_DEFAULT`, `EVE_MODELS_TIMEOUT_SECONDS`, `EVE_LEARNING_PROVIDER`.
  - Tên biến cũ trong `.env` **không còn được đọc** (bảng (a) câu C2, 29/11): đổi tên trong `.env` trước khi cập nhật; máy chủ chỉ ghi cảnh báo nếu còn thấy tên cũ. `eve secret set engine.*` bị từ chối và chỉ tên mới.
- **Claude Code không còn mượn khoá Anthropic API** (EVE-100, như mã nguồn mẫu). Thẻ Claude Code chỉ dùng token gói Claude (`claude setup-token`); khoá Anthropic API là thẻ riêng.
- **Cuộc trò chuyện chưa chọn model đi theo thứ tự của trang Models** (EVE-100, câu D2 vòng 14). Migration Brain `0016_models_routing` cho `conversations.provider` để trống: chat cũ đang ở thẻ mặc định (`EVE_MODELS_DEFAULT`, thường là Anthropic) mà chưa từng chọn model, và không nằm trong dự án có thẻ riêng, chuyển sang "theo Models"; chat ở thẻ khác (Ollama...) hoặc đã chọn model giữ nguyên. Rollback (`downgrade`) trả các chat này về thẻ mặc định.

### Tính năng

- **Dòng phiên bản cuối thanh bên ghi kèm mã commit** (Hỏi đáp 01/12): "Eve One v0.0.1 · 1a2b3c4",
  rê chuột thấy giờ build, nên biết chính xác máy chủ đang chạy bản build nào giữa hai lần phát
  hành. Lấy từ `GET /api/system/update/brief` (chỉ owner, có thêm trường `running`); máy chủ build
  không có `EVE_COMMIT` thì chỉ hiện số phiên bản.
- **Trang Models, phần máy chủ** (EVE-100 phần (a), câu hỏi vòng 14, theo trang Models của mã nguồn mẫu):
  - **10 thẻ:** Claude Code (token gói), Anthropic API, OpenAI, OpenRouter, Google Gemini, Groq, DeepSeek, Ollama (offline), OpenAI Compatible, Anthropic Compatible.
  - **Nhiều khoá trên một thẻ** (không giới hạn số khoá, như mẫu; thẻ gateway và Ollama một khoá như mẫu). Dùng lần lượt: khoá 1 tới khi hết lượt rồi sang khoá 2. Khoá đặt bằng `eve secret set models.<thẻ>.api_key` hiện thành tài khoản đầu tiên.
  - **Kiểm tra trước khi lưu** (câu B3): Eve đọc danh sách model của khoá (không tốn lượt); thẻ không có danh sách thì gửi một câu rất ngắn. Lỗi thì không lưu và báo lý do (`auth`, `limit`, `down`, `model`, `request`); như mẫu, lần thử lỗi không ghi nhật ký (bảng (a) câu A2). Có nút "Kiểm tra lại".
  - **Thứ tự dùng:** thẻ đầu là MAIN, các thẻ sau là dự phòng. Chat tự chuyển sang khoá hoặc thẻ kế tiếp khi gặp hết lượt hoặc khoá bị từ chối (như mẫu), chỉ khi câu trả lời chưa bắt đầu, tối đa 3 lần (sự kiện `reroute`; sự kiện `done` ghi thẻ đã trả lời). Việc nền chuyển thêm khi nhà cung cấp không trả lời hoặc thiếu model. Chat hay dự án gắn với một thẻ chưa kết nối (hoặc đang nghỉ) thì lùi về thứ tự dùng và hiện một dòng báo (câu D1); gắn với Ollama thì không bao giờ tự chuyển sang thẻ đám mây, Ollama chưa kết nối thì báo lỗi. Mỗi model trên mỗi khoá nghỉ riêng: hết lượt 5 phút, không trả lời 30 phút, bị từ chối hoặc không có model 6 giờ, hoặc đúng thời gian nhà cung cấp báo (`Retry-After`).
  - **Model và Effort riêng của từng thẻ.** Chip Effort trong chat áp cho thẻ trả lời đầu tiên; thẻ dự phòng chạy Effort của nó. Effort dịch đúng cho từng nhà: OpenAI chỉ model suy luận, Groq, OpenRouter, DeepSeek (Off là tắt hẳn), Gemini (ngân sách suy nghĩ), Ollama (`think`).
  - **DeepSeek:** model mặc định `deepseek-flash`, chọn được `deepseek-v4-pro`, danh sách đọc trực tiếp. Lần đầu thêm khoá phải tích "Tôi đã hiểu" dưới lời nhắc dữ liệu xử lý tại Trung Quốc; lần xác nhận ghi vào nhật ký bảo mật.
  - **Model việc nền:** Tự động (MAIN tự chọn một model nhẹ và một model vừa từ danh sách của chính nhà cung cấp, xem lại mỗi ngày) hoặc cố định. Việc nền chạy model nền, rồi MAIN, rồi các thẻ dự phòng. Thẻ gói (Claude Code) chỉ thử một lần.
  - **Dự án có Effort riêng** (cột `projects.effort`). Tự học vẫn ở lại đúng thẻ đã trả lời cuộc trò chuyện, không gửi sang nhà khác (rủi ro R52).
  - **Địa chỉ Ollama và gateway** được kiểm tra: chỉ http(s), không chứa mật khẩu, không trỏ vào địa chỉ link-local hay dịch vụ metadata của đám mây, không theo chuyển hướng. Đổi địa chỉ sang máy chủ khác thì phải nhập lại khoá.
  - **API mới** `/api/models/page`, `/api/models/{thẻ}/models`, `/accounts`, `/endpoint`, `/card`, `/test`, `/wake`, `/disconnect`, `/api/models/order`, `/api/models/background`. Cài đặt lưu ở bảng mới `models_settings` (migration lõi `c0005_models_settings`), dùng chung cho mọi Brain. Mọi thay đổi ghi nhật ký bảo mật. Không cần mã TOTP (câu B2). Như mẫu, không giới hạn số lần thử khoá hay đọc lại danh sách model (bảng (a) câu A2); nội dung gửi lên có trường lạ thì bị từ chối.
  - **Ollama lỗi trong chat** (bảng (a) câu B2): ô chat hỏi "Chuyển cuộc trò chuyện này sang Model chính hoặc thẻ dự phòng trên đám mây?". Có thì chọn một thẻ đám mây và câu hỏi vừa lỗi được hỏi lại ở đó; Không thì cuộc đó vẫn ở Ollama. Eve thử lại Ollama mỗi 2 phút, trả lời được 5 lần liền thì báo trong chuông và trong cuộc chat, kèm nút "Chuyển về Ollama" (bảng (b) câu K2). Migration Brain `0017_chat_left_local` thêm cột `conversations.left_local`.
  - **Địa chỉ Ollama điền sẵn** như mẫu (bảng (a) câu A1): trong Docker là cổng mặc định của mạng Docker, ngoài Docker là `localhost`, cổng 11434.
- **Trang Models, phần giao diện** (EVE-100 phần (b)): hai tab Nhà cung cấp và Ollama; Thứ tự dùng kéo thả hoặc ▲▼; mỗi thẻ có chip Model và Effort, danh sách key (thêm, đổi, đổi tên, tắt, gỡ), menu ⋯ (Đặt làm MAIN, Dùng lại ngay, Dùng cho việc nền, Ngắt kết nối); khối Model việc nền; tab Model của dự án; ô chat có dòng "Theo thứ tự Models" và Effort theo thẻ.
- **Kết nối Claude** (EVE-100 phần (c), câu B1 vòng 14, như mẫu): nút "Kết nối Claude" trên thẻ Claude Code chạy `claude setup-token` ngay trong container Eve, hiện link đăng nhập claude.ai, anh dán mã trang đó đưa, Eve lưu token (mã hoá, hạn 1 năm). Thêm tài khoản thứ hai cũng đi đường này; mỗi tài khoản có "Lấy token mới". Vẫn dán được token làm ở máy khác.
  - Link dùng 15 phút (như mẫu, phiên quá hạn dừng khi trang hỏi lại hoặc khi bắt đầu phiên mới; rời trang không dừng phiên, bảng (c) câu V2), mỗi lúc một phiên; Claude không nhận mã thì phiên dừng và anh lấy link mới. Lệnh chạy với thư mục cấu hình tạm (xoá khi xong), không nhận biến `EVE_*` hay khoá nào; chỉ hiện link claude.ai, claude.com, anthropic.com; mã có ký tự điều khiển bị từ chối (rủi ro R95).
  - Nhắc hạn: từ 7 ngày trước khi token hết hạn, chuông của Brain mặc định báo mỗi ngày một lần cho từng tài khoản, bấm vào mở trang Models.
  - API mới `POST/GET/DELETE /api/models/{thẻ}/signin` và `POST /api/models/{thẻ}/signin/code`; mỗi phiên có mã riêng (`run`) mà trang gửi kèm khi dán mã, hỏi trạng thái hay huỷ. Nhật ký bảo mật ghi `models.signin_start`, không bao giờ ghi token hay mã.
  - Sau rà soát bảo mật độc lập: một luồng duy nhất giữ terminal và thư mục tạm, đóng đúng một lần (trước đây bấm Huỷ lúc đang kiểm mã có thể đóng nhầm một tệp khác của máy chủ); hai lần bắt đầu cùng lúc không còn để lại lệnh chạy ngầm; câu lỗi không hiện tên/mật khẩu proxy; lệnh chạy với tắt tự cập nhật và lưu lượng phụ. Khi thêm tài khoản có ô Tên như mẫu.
- **Ollama lỗi trong chat, chỉnh thêm** (rà soát bảo mật phần (c)): chỉ lỗi của chính Ollama mới hỏi chuyển sang đám mây và đánh dấu Ollama lỗi (lỗi công cụ hay lỗi của Eve thì không); Ollama đặt sau proxy có khoá được thử lại bằng khoá đã lưu; cuộc chat ở Ollama luôn tự học bằng Ollama, kể cả khi `EVE_LEARNING_PROVIDER` chỉ một thẻ đám mây (rủi ro R52). Số ngày còn lại của token đếm theo ngày lịch (token mới hiện "còn 365 ngày").
- **Trang Cập nhật** (M9 PR11a, câu hỏi vòng 13 U1–U10, ADR 0013): mục mới **Hệ thống > Cập nhật**, chỉ chủ xem được.
  - **Bản đang chạy**: phiên bản, mã commit, ngày build, kèm "Đang là bản mới nhất" hoặc "Có bản mới".
  - **Bản mới**: ngày phát hành và ô "Trước khi cập nhật" (số thay đổi cơ sở dữ liệu, thời gian ngừng ước tính, các mục "Lưu ý khi cập nhật"). Các chức năng sẽ cập nhật được nhóm theo Tính năng, Sửa lỗi, Bảo mật. Nút "Cập nhật ngay" đã có nhưng còn tắt cho tới PR11b.
  - **Kiểm tra bản mới**: lần kiểm tra gần nhất, lỗi ghi bằng lời, cảnh báo khi quá hai ngày chưa kiểm tra, nút "Kiểm tra lại".
  - **Các bản trước**: ghi chú của các bản đã phát hành, mới nhất ở trên. Trang giữ 10 bản gần nhất; máy chủ chậm hơn cả 10 bản đó thì ô "Trước khi cập nhật" nhắc đọc `CHANGELOG.md` cho lưu ý của các bản cũ hơn.
  - **Chấm đỏ** ở mục "Cập nhật" (và ở nhóm "Hệ thống" khi nhóm đang gập) khi có bản mới. Mỗi bản mới có đúng một thông báo chuông ở Brain mặc định, bấm vào thì mở trang Cập nhật.
  - **Trình cập nhật trên máy chủ** (`deploy/updater/eve_updater.py`, unit `eve-updater-check.service`, `.timer`, `.path`): dịch vụ systemd, không chạy trong container và không dùng `docker.sock`. Nó `git fetch` nhánh `eve` cùng các tag, đọc `CHANGELOG.md` của từng tag `eve-vX.Y.Z` nằm trên nhánh `eve`, rồi ghi `status.json` cho Eve đọc (chỉ đọc). Kiểm tra mỗi ngày lúc 03:00 và khi chủ bấm "Kiểm tra lại": Eve chỉ để lại một tệp yêu cầu, không tự hỏi Internet. Cách cài: `docs/ops/trinh-cap-nhat.md`.
  - API `GET /api/system/update`, `GET /api/system/update/brief`, `POST /api/system/update/check` (202; 409 `updater_not_installed`; 429 khi vừa hỏi trong 30 giây). Kiểm toán `system.update_check` và `system.update_available`.

- **Cập nhật ngay và Quay lại bản trước** (M9 PR11b, vòng 13 U4, U5, U9; ADR 0013 mục 9):
  - **Cập nhật ngay** ở trang Hệ thống > Cập nhật: chỉ chủ, bấm xác nhận (không hỏi mã TOTP, theo yêu cầu của chủ dự án), chỉ lên bản mới nhất có **tag ký bằng khoá SSH của chủ** (khoá công khai ghim trên máy chủ). Hộp xác nhận ghi rõ sao lưu, thời gian ngừng, số migration và việc tự quay lại. Nút tắt thì ghi lý do bằng lời.
  - **Trình cập nhật làm**: kiểm lại bản phát hành từ kho, build bản mới trong lúc Eve vẫn chạy, dừng Eve, sao lưu dữ liệu và khoá (giữ 3 bản, quyền `600`, chỉ root đọc), chạy bản mới, kiểm tra sức khoẻ 3 phút (kể cả số phiên bản). Lỗi thì tự quay lại mã, image và dữ liệu.
  - **Tiến trình** từng bước trên trang, tự nối lại khi Eve khởi động lại; xong thì có nút "Tải lại trang". Mỗi lần chạy xong có một thông báo chuông.
  - **Quay lại bản trước** trong 7 ngày: không có migration thì chỉ đổi mã, có migration thì dữ liệu hiện tại được sao lưu riêng rồi mới trả dữ liệu lúc trước khi cập nhật.
  - **Lịch sử cập nhật**: kết quả, người bấm, lỗi bằng lời; lời từ chối lặp lại được đếm.
  - Bước cập nhật là dịch vụ riêng chạy bằng root (`eve-updater-apply.service`, `.path`), chạy bản sao của root ở `/usr/local/lib/eve-updater`, không chạy bản trong kho mã; lệnh git trong đó vẫn chạy bằng tài khoản sở hữu kho. Eve vẫn không có quyền gì trên máy chủ.
  - API `POST /api/system/update/apply` và `POST /api/system/update/rollback` (202; 409 `update_blocked` kèm lý do; quay lại cần mã TOTP). Kiểm toán `system.update` và `system.update_result`.

- **Gom menu** (M9.2, rà soát giao diện G1–G5 và F11, chủ dự án duyệt 30/11):
  - **Cột trái gọn còn 7 dòng**: Tổng quan, Trò chuyện, Dự án, Nhiệm vụ, Second Brain và nhóm "Học và kết nối" (Tự học, Kết nối).
  - **Nút "Cài đặt hệ thống"** ở chân cột trái mở menu: Cài đặt chung, Chuyển sang chế độ Sáng/Tối, Ẩn nội dung (Ctrl+Shift+H), Ngôn ngữ, tên và vai trò tài khoản, Đăng xuất. Ngay dưới là nút **Khoá màn hình**, rồi dòng phiên bản.
  - **Thanh trên cùng** chỉ còn chọn Brain, Thông báo và Khoá màn hình. Ctrl+Shift+H (hoặc Cmd+Shift+H) ẩn nội dung từ mọi màn; có trong Cài đặt › Phím tắt.
  - **Kết nối** là một trang với 3 thẻ MCP, Kênh nhắn tin, Webhook (`/connections`, `/connections/channels`, `/connections/webhooks`); thẻ nào có kết nối cần xem thì có chấm đỏ, kiểm lại mỗi phút. `/channels` và `/webhooks` tự chuyển sang.
  - **Cài đặt › Hệ thống**: Bộ não, Models, Sao lưu, Công cụ, Cập nhật thành mục của Cài đặt (`/settings/brains`, `/settings/models`, `/settings/backup`, `/settings/tools`, `/settings/update`), mỗi mục có một dòng mô tả. Màn nào chưa xong thì hiện mờ trong Cài đặt với nhãn "Sắp có" thay vì nằm trong menu (hiện không còn màn nào). Khi có bản mới, chấm đỏ hiện ở nút "Cài đặt hệ thống", ở mục "Cập nhật" thêm vào menu của nút đó, và ở mục Cập nhật trong Cài đặt. `/brains`, `/tools`, `/models`, `/engine`, `/backup`, `/update`, `/account` tự chuyển sang, giữ phần sau `?` và `#`. Đổi Brain giữ đúng mục Cài đặt hoặc thẻ Kết nối đang mở.
  - **Định dạng ngày** trong Cài đặt › Hiển thị: mỗi lựa chọn hiện 2 dòng (ngày mẫu, kiểu định dạng), dùng được bằng bàn phím.
  - **Rà soát bảo mật độc lập**: màn Ẩn nội dung giờ che cả các hộp nổi ngoài khung chính (thông báo nổi, hộp thoại) và chặn bàn phím tới chúng; menu Cài đặt hệ thống đưa con trỏ vào lựa chọn đầu, đóng khi con trỏ rời đi, Esc chỉ tác dụng khi con trỏ ở trong menu.

- **Eve trên điện thoại, phần 1** (M9 PR10a, câu hỏi vòng 12 P1–P3):
  - **Cài Eve lên máy như một ứng dụng.** Có `manifest.webmanifest` và biểu tượng 192, 512, maskable 512, tạo từ biểu tượng E-Core màu trên nền sáng Soft White `#F5F9FF`; biểu tượng trên iPhone và Android 192 dùng cùng mẫu. Eve mở toàn màn hình, màu thanh trạng thái theo chế độ sáng/tối.
    - "Cài Eve lên máy" ở cuối cột trái, chỉ hiện khi trình duyệt cho cài.
    - Trên iPhone/iPad có thẻ hướng dẫn Chia sẻ > Thêm vào MH chính, tối đa mỗi tuần một lần, kèm nút "Đừng nhắc nữa".
    - Chỉ cài được qua HTTPS hoặc localhost.
  - **Khi mất kết nối.** Service worker giờ chạy ở mọi lần mở qua HTTPS (trước chỉ khi bật thông báo đẩy). Nó chỉ giữ khung trang (`index.html` và `/assets/`), không giữ dữ liệu cá nhân, và không bao giờ đụng `/api`, `/ws`, `/webhooks`.
    - Trang luôn hỏi máy chủ trước. Máy chủ không trả lời hoặc quá 5 giây thì Eve mở khung đã lưu.
    - Dải "Mất kết nối với máy chủ Eve. Đang thử lại…" hiện khi gọi máy chủ thất bại hoặc nginx trả 502/504. Eve tự hỏi lại `/api/health` sau 3, 5, 10 rồi mỗi 30 giây, và có nút "Thử lại ngay".
    - Mở Eve lúc máy chủ chưa chạy thì hiện lời chờ thay cho trang đăng nhập.
  - **Báo bản mới.** Bản build ghi mã của nó vào `<meta name="eve-build">` và `/version.json`. Trang hỏi lúc mở, lúc kết nối lại máy chủ sau khi mất kết nối và lúc 3h sáng mỗi ngày (theo giờ của máy; tab bị ẩn lúc đó thì hỏi bù khi mở lại), rồi hiện "Eve có bản cập nhật mới · Tải lại". Eve không tự tải lại trang.
  - **nginx.** Trả manifest đúng loại `application/manifest+json`, `version.json` không lưu đệm.

- **Eve trên điện thoại, phần 2 và trợ năng** (M9 PR10b, câu hỏi vòng 12 P4–P5):
  - **Thanh dưới trên điện thoại** (màn hình hẹp hơn 720 px): Tổng quan, Trò chuyện, Nhiệm vụ, Thông báo và "Thêm". "Thêm" mở toàn bộ menu và thay nút ☰ cũ. Thanh có chỗ riêng ở cuối màn hình, nên ô gõ của Trò chuyện, ghi chú và thông báo nổi không bị che.
  - **Kiểm tra trợ năng tự động.** axe-core kiểm WCAG 2.0/2.1 mức A và AA trên 19 màn hình, nền sáng và tối, trên máy tính và điện thoại, mỗi lần chạy CI. Trên điện thoại còn đo mọi nút, liên kết và ô nhập phải từ 44 × 44 px; trên màn hình cảm ứng mọi nút, ô nhập, thẻ lọc và công tắc đạt cỡ này (máy tính dùng chuột giữ cỡ cũ). Để tên Brain không bị cắt, lối tắt Cài đặt ở thanh trên ẩn khi màn hình hẹp hơn 720 px (vẫn ở Thêm > Hệ thống > Cài đặt).
  - **Sửa độ tương phản**: chữ mờ (Telegram đang tắt ở Tổng quan, engine đang tắt trong Trò chuyện, ngày ngoài tháng ở lịch Nhiệm vụ, công cụ đang tắt) dùng màu chữ phụ thay cho độ trong suốt, đủ tương phản mức AA.
  - **Giảm chuyển động**: khi máy bật chế độ này, mọi hiệu ứng chuyển động trên mọi màn hình kết thúc ngay.
  - **Bàn phím trên điện thoại** (rà soát bảo mật PR10b): menu mở từ "Thêm" giữ con trỏ bên trong, màn phía sau không với tới được; menu đóng không nhận con trỏ; nút đang chọn không bao giờ nằm dưới thanh trên cùng hay thanh dưới. Màn Ẩn nội dung chặn mọi phần phía sau, kể cả liên kết "Bỏ qua".
  - **Bảng kiểm làm tay** cho bàn phím, giảm chuyển động và điện thoại: `docs/release/bang-kiem-tro-nang.md`.
  - Dependabot cập nhật cả các gói kiểm thử E2E (Playwright, axe).

- **Kiểm thử trên điện thoại** (M9 PR10c, câu hỏi vòng 12 P6–P7):
  - **Ảnh chụp tự động mọi màn hình** bằng tiếng Việt, nền sáng và tối, trên máy tính và điện thoại (thêm trang đăng nhập, menu "Thêm" và hộp Thông báo trên điện thoại), chỉ với dữ liệu thử. Mỗi lần chạy E2E đều chụp và báo lỗi nếu màn nào có lỗi JavaScript; ảnh nằm ở `tests/e2e/screenshots/`. Trên GitHub chỉ lần chạy CI bằng tay mới giữ ảnh (artifact `screenshots`, 7 ngày), để không tốn dung lượng Actions.
  - **Bảng kiểm trên điện thoại** Android, Chrome: 38 mục theo từng màn, cách mở Eve trên điện thoại khi chưa có HTTPS (cáp USB và chuyển cổng của Chrome, kèm cảnh báo, cách quay lại và những gì còn lại trên máy chủ), bảng ghi kết quả: `docs/release/bang-kiem-dien-thoai.md`.

- **Cài đặt** (M9 PR9, câu hỏi vòng 12 S1–S7): trang Cài đặt có cột mục bên trái, mỗi mục một địa
  chỉ riêng (`/settings/display`, `/settings/notify`, `/settings/account`, `/settings/shortcuts`,
  `/settings/about`) để màn khác dẫn thẳng tới; trên điện thoại `/settings` là danh sách mục, bấm
  vào mở riêng mục đó kèm nút quay lại. Cuối cột có lối sang Engine AI và Sao lưu. **Tài khoản và
  bảo mật** thay trang Tài khoản cũ (`/account` tự chuyển sang, mục Tài khoản rời khỏi thanh bên).
  **Đổi mật khẩu** trên web: cần mật khẩu hiện tại và mã xác thực 2 lớp mới, mật khẩu mới từ 12 ký
  tự, có thanh độ mạnh; máy chủ từ chối mật khẩu quá phổ biến (danh sách từ tiếng Anh, tiếng Việt
  như `matkhau`, `anhyeuem`, tên sản phẩm, dãy phím, dãy số), mật khẩu chứa tên đăng nhập hoặc trùng
  mật khẩu cũ. Đổi xong, mọi thiết bị khác bị đăng xuất, thiết bị này nhận cookie và mã CSRF mới
  (các tab khác cùng trình duyệt tự lấy mã mới); nhập sai tính như đăng nhập sai (cùng bộ đếm khoá
  tài khoản); ghi kiểm toán `account.password`. Danh sách mật khẩu phổ biến nhận cả dạng thay chữ
  (`P@ssw0rd`, `Qw3rty`), bỏ dấu (`mậtkhẩu`) và chuỗi lặp từ (`adminadminadmin1`). **Thiết bị đang
  đăng nhập**: mỗi trình duyệt một dòng với tên trình duyệt và hệ điều hành, loại máy, IP, lúc đăng
  nhập, lần dùng gần nhất, nhãn "Thiết bị này" và "Đang khoá"; đăng xuất từng thiết bị hoặc "Đăng
  xuất mọi thiết bị khác" có hộp xác nhận; thiết bị đăng nhập sau máy đang dùng (lần cuối nhập mật
  khẩu và mã) cần thêm mã 2 lớp mới (Trung chốt 28/11: người cầm một phiên cũ không đăng xuất được
  lần đăng nhập mới của chủ; mã sai tính như đăng nhập sai); "Đăng nhập lúc" là lần cuối nhập mật
  khẩu và mã; ghi kiểm toán `account.session_end`, `account.sessions_end_others`, kể cả lần bị
  từ chối vì thiếu mã; giờ đăng nhập mới luôn sau mọi phiên đang sống, kể cả khi đồng hồ máy chủ
  lùi. **Tối đa 5 thiết bị** đăng nhập cùng lúc (Trung 28/11, kể cả thiết bị đang khoá, đổi bằng
  `EVE_SESSION_MAX_PER_USER`): đăng nhập thêm một thiết bị thì thiết bị có giờ "Đăng nhập lúc" xa
  nhất tự bị đăng xuất, ghi kiểm toán `account.session_limit` kèm IP và giờ đăng nhập của máy đó;
  đăng nhập lại trên cùng trình duyệt thì phiên cũ của nó kết thúc luôn. **Nhật ký bảo mật**: 90 ngày gần nhất
  trên mọi Bộ não, lọc theo thời gian (7, 30, 90 ngày), loại (Đăng nhập, Bảo mật tài khoản, Dữ liệu,
  Cài đặt và kết nối) và kết quả (Thành công, Bị từ chối) và ô "Chỉ sự kiện quan trọng" (bật sẵn,
  Trung 28/11: đăng nhập, mọi lần bị từ chối, thay đổi tài khoản và khoá, dữ liệu bị xoá hoặc sửa,
  dữ liệu mang ra hoặc nhập vào, kết nối mới như kênh, webhook, MCP, mức công cụ; tham số
  `important=true`), đăng nhập từ trình duyệt và hệ điều hành chưa gặp trong 90 ngày hiện là "Đăng
  nhập trên thiết bị lạ" (chi tiết `auth.login` giờ ghi `browser`, `os`, `kind`, `new_device`), mỗi
  sự kiện gọn 2 dòng, hiện 10 sự kiện mới nhất, "Xem thêm" mở tới 30, cũ hơn thì tải CSV (Trung
  28/11), chỉ xem; **Tải CSV** đúng các dòng đang lọc (UTF-8 có BOM để Excel đọc đúng tiếng Việt, ô
  bắt đầu bằng `=`, `+`, `-`, `@` được thêm dấu `'` để Excel không chạy công thức, tối đa 50.000
  dòng), mỗi lần tải ghi kiểm toán `audit.export`, có giới hạn số lần tải mỗi phút. Tên đăng nhập
  không tồn tại chỉ hiện chữ đầu và độ dài (`s…(16)`), phòng khi gõ nhầm mật khẩu vào ô tên. **Phím
  tắt**: danh sách phím có sẵn theo màn hình; bấm `?` ở bất kỳ đâu (khi không gõ chữ) mở hộp Phím
  tắt; chưa cho đổi phím. **Giới thiệu**: phiên bản, mã commit, ngày build, giấy phép MIT và dòng
  ghi nhận "tham khảo ý tưởng từ JAVIS OS, không sao chép mã" (quyết định D1=A), thông tin máy chủ
  chỉ đọc (múi giờ, số Bộ não, phiên bản CSDL chung và từng Bộ não, Python, chỉ chủ xem được), thư
  viện bên thứ ba kèm giấy phép (đi kèm, giao diện web, máy chủ kèm phiên bản). Không tự hỏi
  Internet xem có bản mới. Mã commit và ngày build lấy từ lúc build ảnh Docker: `EVE_COMMIT=$(git
  rev-parse --short HEAD) docker compose build` (sổ tay vận hành mục 5.2); không truyền thì hiện
  "Không rõ". API mới: `POST /api/auth/password`, `GET /api/auth/sessions` (trả `{limit,
  sessions}`), `POST /api/auth/sessions/{ref}/end`, `POST /api/auth/sessions/end-others` (hai đường
  này nhận `{"totp": "123456"}` khi cần mã, mỗi thiết bị trong danh sách có `needs_code`), `GET
  /api/auth/security-log`, `GET /api/auth/security-log.csv`, `GET /api/system/about`. Không có
  migration.
- **Học thêm có danh sách chọn** (M9 PR8c, ghi chú C1 của bảng giữ/bỏ PR8b): nút "Học ngay từ cuộc
  này" đổi tên thành **Học thêm** (nút màu vàng cam cùng hàng tiêu đề "Eve đã nhớ" ở cột phải Trò
  chuyện). Bấm vào, Eve mở hộp **Eve gợi ý ghi nhớ** với ô tích cho từng gợi ý (tin cậy Cao/Vừa tích
  sẵn, Thấp để trống; gợi ý dài hiện 2 dòng, bấm "Xem đủ" để mở) và chưa ghi gì; "Ghi nhớ N mục" chỉ
  ghi mục đã tích, mục không tích không được học và cuộc trò chuyện được đánh dấu đã đọc; "Đóng" để
  nguyên cuộc trò chuyện. Danh sách giữ 15 phút, trong lúc đó tự học nền không đọc cuộc này. Ghi lỗi
  thì lượt chạy là "Chưa ghi được" và tự học nền không tự thử lại. API mới `POST
  /api/learning/extract/{id}/preview`, `POST/DELETE /api/learning/previews/{preview_id}`, kiểm toán
  `learning.preview`, `learning.preview.close`. Rà soát bảo mật độc lập: 1 trung bình, 6 thấp, 7 ghi
  chú, đã sửa hoặc ghi nhận (`docs/isms/danh-gia/2026-11-28-ra-soat-m9-pr8c-hoc-them.md`).
- **Tự học** (M9 PR8b, câu hỏi vòng 11 H1–H8): trang làm lại với dòng tóm tắt (Đang bật, Đang
  tạm dừng hoặc Đã tắt trên máy chủ, lần học gần nhất, số điều đang nhớ) và 3 tab. **Chờ anh
  duyệt** (có số, mở trước khi có đề xuất đang chờ): mỗi thẻ có Vì sao, **Thay đổi gì** (dòng thêm
  tô xanh, dòng bớt tô đỏ, "Xem toàn văn trước/sau") và **Kết quả chạy thử** (ca đạt trước/sau,
  từng bước ✓/✗); nút Chạy thử, **Duyệt chỉ bấm được khi chạy thử đạt** và mở hộp xác nhận của Eve
  One nêu tệp thay đổi và số dòng thêm/bớt (không hỏi mã 2 lớp), Từ chối; đề xuất đã áp dụng có
  Hoàn tác; đề xuất đã xử lý gom ở "Đã xử lý (N)"; "Tạo đề xuất thủ công" vẫn giữ, gấp gọn cuối tab.
  **Eve đã nhớ**: thẻ chia theo loại có số đếm, ô tìm không phân biệt dấu, mỗi thẻ có độ tin cậy
  bằng chữ (Cao, Vừa, Thấp), "Học từ: <tên cuộc trò chuyện>" mở đúng tin nhắn được trích
  (`/chat?c=<id>&m=<id tin>`, tin đó được tô viền vài giây) và ngày học; bấm thẻ mở ngăn bên phải
  để sửa (tự lưu sau 2 giây như ghi chú), Hoàn tác hoặc **Xoá có Hoàn tác 8 giây**. **Eve không học
  lại đúng điều anh đã xoá hoặc hoàn tác** (so với 200 ký ức đã bỏ gần nhất). **Hoạt động**: công
  tắc **Tạm dừng tự học** và 3 thông số riêng cho từng Bộ não (thời gian chờ, độ tin cậy tối thiểu,
  số điều tối đa mỗi lần; "Mặc định" dùng biến môi trường), các lần học gần đây kèm tên cuộc trò
  chuyện, thông tin kỹ thuật. Tạm dừng chỉ dừng việc Eve tự đọc; nút **Học thêm từ cuộc này** vẫn
  chạy. Trong **Trò chuyện**, cột phải có mục **Eve đã nhớ** liệt kê điều học từ cuộc đang mở, mỗi
  điều có Hoàn tác, kèm nút Học thêm và lối sang Tự học. **Thông báo**: có đề xuất mới thì Eve gửi
  tin Tự học mở đúng đề xuất (`/learning?proposal=<id>`); mỗi ngày từ 20:00 theo múi giờ của anh,
  nếu hôm đó có nhớ thêm, Eve gửi một tin **Tóm tắt Tự học** "Eve đã nhớ N điều hôm nay" (loại tin
  mới thứ 7 trong Cài đặt > Thông báo, mặc định chỉ Chuông). API mới: `GET/PATCH
  /api/learning/settings` (PATCH chỉ đổi trường được nêu, `null` về mặc định; ghi kiểm toán
  `learning.settings` kèm giá trị trước/sau), tham số `conversation_id` của
  `GET /api/learning/memories`, trường `conversation_title` của ký ức và lượt chạy, các trường
  `paused`, `max_per_run`, `memories_kept`, `last_run_at` của `GET /api/learning/status`. Migration
  Brain `0014_learning_settings` (bảng `learning_settings`, có downgrade). Theo rà soát bảo mật độc
  lập: tiêu đề đề xuất và tên điều đã nhớ chỉ hiện trên trang Thông báo của Eve, điện thoại và
  Telegram/Zalo chỉ nhận tiêu đề chung (kể cả khi bật `EVE_PUSH_SHOW_BODY`); nhập Brain từ tệp
  đưa 3 thông số Tự học về mặc định và giữ công tắc Tạm dừng; số lưu sai phạm vi được coi như
  "Mặc định" để trang vẫn mở được; lệnh xoá đang chờ 8 giây được gửi ngay khi ẩn hoặc đóng tab;
  `GET /api/learning/memories?conversation_id=` chỉ trả cuộc trò chuyện của người gọi.
- **Thông báo** (M9 PR8a, câu hỏi vòng 11): bấm **chuông** mở khung thả xuống ngay dưới chuông
  với 20 tin mới nhất của Bộ não đang mở, nút "Đọc hết", bánh răng tới Cài đặt và "Mở trang Thông
  báo" (trên điện thoại khung phủ toàn màn hình). Số trên chuông **đếm mọi Bộ não**; dưới danh sách
  có dòng "Brain test: 3 tin mới" bấm để chuyển Bộ não, chỉ số đếm đi qua các Bộ não, không có nội
  dung (`GET /api/brains/unread`). **Bấm một thông báo mở đúng nguồn** và đánh dấu đã đọc: thẻ thì
  mở khung chi tiết thẻ, việc của Eve thì mở việc cùng lịch sử chạy ở tab Eve làm
  (`/tasks?tab=eve&job=<id>`), tin không có nguồn thì mở rộng tại chỗ. Thông báo đẩy lên điện
  thoại cũng mở đúng nguồn và đúng Bộ não (`/b/<id>/...`). Đang mở web thì Nhắc hẹn, Việc lỗi và
  tin cảnh báo hiện **toast** góc dưới phải 8 giây (rê chuột hoặc focus thì giữ lại), tin thường
  chỉ tăng số trên chuông; tin từ webhook chỉ hiện câu báo chung, không hiện nội dung. **Trang
  Thông báo** làm lại: Chưa đọc (mặc định) · Tất cả · Đã lưu trữ có số đếm, lọc theo loại (Nhắc
  hẹn, Kết quả việc, Việc lỗi, Webhook, Hệ thống, Tự học), **tìm theo chữ không phân biệt hoa
  thường và dấu** ("hop" tìm được "Họp", như ô tìm của Trò chuyện), chia nhóm Hôm nay, Hôm qua,
  Trước đó theo múi giờ đã chọn, tải thêm khi cuộn (kèm nút "Tải thêm"), nội dung 3 dòng có "Xem
  thêm", Bỏ lưu trữ được, **Xoá có Hoàn tác 8 giây**. **Cài đặt > Thông báo**: bảng 6 loại tin × 3
  công tắc Chuông · Điện thoại · Kênh nhắn tin, lưu ngay từng công tắc trên máy chủ cho tài khoản
  (mọi Bộ não, mọi thiết bị), mặc định Nhắc hẹn và Việc lỗi bật cả 3, Kết quả việc chỉ Chuông,
  Webhook, Hệ thống, Tự học thì Chuông và Điện thoại. Tắt chuông thì tin vẫn lưu ở "Tất cả" nhưng
  không đếm (tính là đã đọc). Kênh nhắn tin nhận mọi loại tin được bật (trước đây chỉ lời nhắc của
  thẻ); như điện thoại, kênh chỉ nhận tiêu đề, trừ khi máy chủ bật `EVE_PUSH_SHOW_BODY` thì Kết quả
  việc và Việc lỗi kèm tối đa 500 ký tự nội dung; tin webhook chỉ nhận câu báo chung; kênh lỗi
  không làm hỏng thông báo. Nút bật thông báo trình
  duyệt và "Gửi thử" chuyển từ trang Thông báo sang đây. **Thời gian giữ tin**: tự xoá tin đã đọc
  sau 90 ngày và tin đã lưu trữ sau 30 ngày (đổi được, hoặc "Không tự xoá"); tin chưa đọc không
  bao giờ tự xoá, kể cả khi đã lưu trữ; máy chủ dọn 6 giờ một lần, mỗi lần có xoá thì ghi kiểm
  toán `inbox.prune` kèm số tin. API mới: `GET/PATCH /api/auth/notify` (PATCH chỉ đổi công tắc
  được nêu; ghi kiểm toán `account.notify` kèm từng công tắc và số ngày trước/sau),
  `GET /api/inbox/counts`, tham số `view`, `category`, `q` của
  `GET /api/inbox`, trường `category` của mỗi tin. Migration lõi `c0003_notify_prefs` (cột
  `users.notify_prefs`, có downgrade).
- **Nhiệm vụ** (M9 PR6, câu hỏi vòng 10): gộp Công việc và Nhắc hẹn thành một trang ở hàng trên
  của menu, cạnh Trò chuyện và Dự án; nhóm "Việc" bỏ đi, **Webhook** thành màn hình riêng trong
  nhóm Kết nối; `/reminders` chuyển sang `/tasks?tab=eve`. Tab **Của tôi**: nút lọc Tất cả, Hôm
  nay, Sắp tới (7 ngày), Quá hạn, Chưa có hạn, Đã xong kèm số đếm, lọc theo dự án và nhãn, "Dời tất
  cả sang hôm nay"; dạng **Bảng** (mặc định trên máy tính, 4 cột Để sau, Cần làm, Đang làm, Xong,
  kéo thả hoặc Alt+mũi tên), **Danh sách** (mặc định trên điện thoại, tick để xong) và **Lịch**
  tháng; lựa chọn nhớ trong trình duyệt. Thẻ gọn: tiêu đề, hạn (đỏ khi quá hạn), việc con n/m,
  ưu tiên cao, liên kết, Eve. **Khung chi tiết** bên phải như Second Brain (toàn màn hình trên điện
  thoại): mô tả Markdown với thanh công cụ, tự lưu sau 2 giây; tối đa 50 **việc con** đổi thứ tự
  bằng kéo hoặc Alt+mũi tên; **hạn** với Hôm nay, Ngày mai, Thứ Hai tới, lịch tháng bắt đầu từ thứ
  Hai, giờ theo bước 30 phút hoặc cả ngày; **nhắc trước** Không, Đúng giờ, 15 phút, 1 giờ, 1 ngày
  vào Thông báo và kênh nhắn tin đã ghép đôi; tối đa 10 **liên kết** tới ghi chú hoặc cuộc trò
  chuyện (mục đã xoá hiện "đã xoá"). Cột Xong hiện 14 ngày gần nhất. **Giao cho Eve** làm ngay hoặc
  đúng hạn: thẻ hiện "Eve đang làm", kết quả vào thẻ và Thông báo, làm được thì sang Xong; Eve chỉ
  đọc thẻ như dữ liệu và không dùng công cụ; chưa có Engine AI thì báo rõ. **Hoàn tác** 8 giây cho
  xoá, chuyển cột và tick; mọi lần xoá thẻ được ghi nhật ký kiểm toán. Tab **Eve làm**: Lời nhắc,
  Việc định kỳ, Việc nền của hệ thống (chỉ xem: Tự học, Nhận tin kênh, Sao lưu "Đang phát triển"),
  Chạy lỗi 7 ngày; Chạy ngay, Dừng, Tạm dừng/Bật lại, và trong menu "...": Bỏ qua lần tới, Sửa,
  Nhân bản, Xoá (có Hoàn tác); **lịch sử chạy** từng việc (giữ 30 ngày, tối đa 200 lần, 2.000 ký tự
  đầu); **bộ sửa lịch dễ đọc** "Mỗi [n] [phút, giờ, ngày, tuần, tháng]" với các thứ và giờ, đọc lại
  thành chữ ("Thứ Hai đến Thứ Bảy, lúc 08:00"; nút "Ngày làm việc" là T2 đến T7), "Nâng cao: cron"
  cho lịch khác. Lịch tháng của hai tab hiện việc tới hạn và các lần Eve sẽ chạy. Trong Trò chuyện
  nút **Tạo việc** dưới mỗi tin nhắn tạo thẻ có liên kết về cuộc trò chuyện (`/chat?c=<id>` mở
  thẳng cuộc trò chuyện); ghi chú trong Second Brain có mục **Công việc liên quan**. Trang dự án
  gộp hai tab thành một tab Nhiệm vụ. Tổng quan đếm quá hạn như trang Nhiệm vụ. API mới:
  `/api/jobs/upcoming`, `/api/jobs/runs/failed`, `/api/jobs/{id}/stop|skip|duplicate|runs`,
  `/api/kanban/done|linked|reschedule-overdue|restore-due`, `/api/kanban/cards/{id}`,
  `.../delegate|undelegate|runs|links`. Migration Brain `0013_tasks` (bảng `card_links`,
  `job_runs`; cột mới của thẻ và việc; có downgrade).
- Màn hình Second Brain làm lại (M9 PR5, câu hỏi vòng 9): **đồ thị lớn** vẽ bằng canvas, bố cục
  tính bằng `d3-force` (ISC), chỉ chạy cho nút mới và có giới hạn thời gian nên Second Brain lớn
  không làm đứng trang. Đồ thị có **hai kiểu, nút chuyển 3D/2D** (27/11, theo hiệu ứng quả cầu +
  logo lưới điểm Eve One v2.0.0 của chủ dự án, bản B được chọn): 3D là quả cầu WebGL, ghi chú là
  chấm sáng nhấp nháy như sao trên mặt cầu bụi điểm, logo E-Core mờ ở lõi, liên kết là cung tròn
  mờ theo mặt cầu; kéo để xoay, mở ghi chú thì quay ghi chú ra trước, ghi chú đang mở sáng đều,
  chấm sáng chạy dọc liên kết; 2D phẳng cùng phong cách, liên kết là đường thẳng mảnh. Máy không có WebGL (hoặc WebGL
  dừng) tự dùng 2D; bật "Giảm chuyển động" thì không có gì tự chuyển động; mỗi nút tô theo thư mục cha gần nhất
  (9 màu cố định, đủ tương phản ở mọi bảng màu sáng và tối); liên kết `[[...]]` tới ghi chú chưa
  có hiện nút rỗng nét đứt, bấm vào thì hỏi tạo ghi chú tên đó; vị trí các nút nhớ trong trình
  duyệt; nút lọc theo nhóm (mặc định chỉ Ghi chú và Eve đã học, lựa chọn được nhớ). **Ô tìm** lọc
  ngay theo tên, thư mục, `#thẻ` (không cần dấu), dòng cuối tìm trong nội dung trên máy chủ; phím
  `/` để vào ô tìm. Chế độ **Danh sách** (bảng sắp xếp được: tên, nhóm, thẻ, sửa lần cuối, số liên
  kết), mặc định trên điện thoại. **Khung ghi chú** kéo đổi độ rộng, mở/đóng được: Xem (Markdown,
  liên kết `[[...]]` bấm được), Soạn (thanh công cụ, Ctrl+B/I/K/S, gợi ý tên ghi chú sau `[[`),
  **tự lưu** sau 2 giây ngừng gõ và giữ bản nháp trong trình duyệt khi chưa lưu được; máy chủ gộp
  các lần tự lưu liên tiếp của cùng ghi chú trong 10 phút thành một commit. Thẻ hiện dạng nhãn,
  thêm/bỏ ngay trên nhãn. **Lịch sử** từng ghi chú, xem bản cũ và "Khôi phục bản này" (lưu thành
  một lần sửa mới, `GET /api/brain/history/version`). **Ghi chú mới** (tên có dấu, tệp không dấu,
  chọn thư mục) và **Nhật ký hôm nay** (`notes/nhat-ky/yyyy-mm-dd.md` theo múi giờ đã chọn). Nút
  **Hỏi Eve về ghi chú này** mở hội thoại mới, ghi chú được gắn vào câu hỏi đầu (trường `note` của
  WebSocket, đưa vào prompt như dữ liệu trong khối `<ghi_chu>`, tối đa 12.000 ký tự) và hiện ở cột
  phải. Trên điện thoại khung ghi chú phủ toàn màn hình. Sau rà soát bảo mật 27/11: chỉ lần đăng
  nhập đã mở phiên soạn mới được gộp vào commit của phiên, mọi lần lưu đều có dòng nhật ký kiểm
  toán; bản trung gian bị thay trong phiên soạn không mở lại được qua lịch sử; "Khôi phục bản này"
  chỉ nhận bản có trong lịch sử ghi chú; ghi chú mới không ghi đè ghi chú đã có (trường `create`,
  409); Đăng xuất xoá bản nháp và vị trí nút đồ thị khỏi trình duyệt; một màn hình lỗi khi hiển thị
  không còn làm trắng cả ứng dụng. Ghi chú mới tạo không còn dòng trống thừa.
- Bộ não, phần 2 (M9 PR 2b-2, EVE-092): **Xoá** Brain vào Thùng rác 30 ngày (cần mã TOTP, xem
  trước những gì sẽ dừng; không xoá được Brain mặc định), **Khôi phục** (Brain trở lại ở trạng
  thái tạm dừng) hoặc **Xoá vĩnh viễn ngay** (cần TOTP); máy chủ tự xoá Brain quá hạn. **Xuất**
  "Chỉ tri thức" (`.zip`: ghi chú, Eve đã học, Dự án) hoặc "Toàn bộ" (`.eve-brain` mã hoá bằng mật
  khẩu, cần TOTP, không chứa secret). **Nhập Brain** từ tệp của Eve hoặc zip Markdown bất kỳ
  (Obsidian), tải theo phần và tải tiếp được; Brain mới tắt sẵn plugin, MCP, việc định kỳ, nhắc hẹn,
  webhook, kênh và báo vào Hộp thư kèm liên kết bật lại. **Mở thư mục** có sẵn trên máy chủ làm
  ghi chú của Brain mới, dùng tại chỗ (lịch sử git nằm ở `brains/<ID>/vault.git`, không trong
  thư mục). Tệp nhập được kiểm tra cấu trúc CSDL và đường dẫn; máy chủ MCP chạy lệnh không được
  xuất hay nhập; Brain nhập "Toàn bộ" ở trạng thái tạm dừng (rà soát bảo mật 27/11). Biến mới
  `EVE_BRAIN_IMPORT_MAX_MB` (mặc định 2048) và `EVE_BRAIN_OPEN_ROOTS` (trống = tắt). Xem `docs/ops/van-hanh.md` mục 4.4.
- Cài đặt › Hiển thị làm lại (M9.2): mỗi mục một hàng, chia nhóm "Giao diện" và "Ngôn ngữ và khu
  vực", đổi là áp dụng ngay và hiện "Đã lưu" (lỗi thì giữ lựa chọn cũ). Chế độ màu thêm "Theo giờ"
  (sáng từ 06:00, tối từ 18:00, tự đặt được). Năm bảng màu mới Rừng, Hổ phách, Tím đêm, Biển sâu, Hoàng hôn bên cạnh Eve
  Xanh, mỗi bảng có cả sáng và tối, mọi cặp chữ/nền đạt WCAG 2.1 AA; logo và màu trạng thái giữ
  nguyên. Cỡ chữ Nhỏ/Vừa/Lớn. Định dạng ngày (4 kiểu), 12/24 giờ và múi giờ dùng chung cho mọi
  màn hình; nhắc hẹn tạo mới lấy múi giờ đã chọn. Ngôn ngữ, ngày giờ, múi giờ và bảng màu lưu trên
  máy chủ cho mọi thiết bị (`GET/PATCH /api/auth/display`, chỉ nhận giá trị đã biết, mỗi lần đổi chỉ gửi mục vừa đổi); sáng/tối, giờ
  đổi chế độ và cỡ chữ lưu theo trình duyệt. Màn hình đăng nhập luôn dùng Eve Xanh. Migration lõi
  `c0002_ui_prefs` (thêm cột `users.ui_prefs`, có downgrade).
- Bảng màu Eve Xanh ở chế độ sáng: làm đậm nhẹ màu "ổn" (#17784a), "cảnh báo" (#8f5600) và xanh
  mòng két (#077480) để chữ đạt độ tương phản 4.5:1.
- Dự án (M10, EVE-093..098): mỗi dự án có hướng dẫn riêng, ghi nhớ riêng và tài liệu tri thức
  (PDF, Word, Excel, TXT, MD, CSV tới 20 MB, hoặc ghi chú Second Brain luôn bản mới nhất). Eve chỉ
  đưa các đoạn liên quan vào câu trả lời và ghi nguồn bên dưới; khi Eve tự ghi nhớ trong hội
  thoại, câu trả lời hiện "Eve đã ghi nhớ: …" kèm nút Hoàn tác. Hướng dẫn và ghi nhớ là tệp
  Markdown trong `projects/<dự án>/` của Second Brain (có trong git); tệp tải lên ở
  `projects/<dự án>/files/`, không đưa vào git. Mỗi dự án chọn được engine, mức công cụ và
  "chỉ dùng ghi nhớ của dự án"; ghim, lưu trữ, xoá vào Thùng rác 30 ngày (cần mã TOTP). Thẻ
  Kanban và nhắc hẹn gắn được vào dự án, có nhãn và bộ lọc ở trang chung. Nguồn Google Drive và
  OneDrive đã có trên giao diện nhưng chưa bật (chờ EVE-099).
- Migration `0008_projects`.
- Khoá phiên và PIN (M9 PR2): sau thời gian không dùng (anh chọn 5–60 phút trong Tài khoản), phiên
  bị khoá ngay trên máy chủ; mọi yêu cầu khác bị từ chối (423) cho tới khi mở bằng PIN 6 số (trong
  7 ngày kể từ lần đăng nhập đầy đủ) hoặc mật khẩu + mã TOTP. Sai PIN 5 lần thì phiên kết thúc, 10
  lần trên các thiết bị thì PIN tự tắt; đặt, đổi, tắt PIN cần mã TOTP mới. Mở khoá cấp cookie và
  CSRF token mới. Thanh trên có nút Khoá và Ẩn nội dung; trang đăng nhập mới có logo và lời chào.
  Migration `0009_session_lock`; biến mới `EVE_SESSION_LOCK_MINUTES_DEFAULT`,
  `EVE_SESSION_QUICK_UNLOCK_DAYS`, `EVE_PIN_MAX_FAILURES`, `EVE_PIN_ACCOUNT_MAX_FAILURES`.
- Tổng quan (M9 PR3, EVE-089): lời chào theo buổi, ô "Hỏi nhanh Eve" (Enter mở Trò chuyện với câu
  hỏi đã điền sẵn), dải việc nền đang bật và các thẻ Việc cần anh xử lý, Nhắc hẹn hôm nay, Kết nối
  chatbot (viền đỏ khi có kênh cần xử lý), Tình trạng hệ thống, Ghi chú gần đây. "Tuỳ chỉnh bố cục"
  cho kéo thả, đổi cỡ, ẩn/hiện thẻ; bố cục lưu trên máy chủ (`GET/PUT /api/auth/layout`, chỉ nhận
  mã thẻ và cỡ đã biết), điện thoại xếp một cột. Trang tự làm mới mỗi phút bằng yêu cầu nền nên
  không cản khoá phiên. Danh sách ghi chú có thêm `modified_at`; kênh có thêm `poll_failures` (số
  lần lấy tin lỗi liên tiếp). Migration `0010_ui_layout`.
- Trò chuyện (M9 PR4, EVE-088): ba cột kéo đổi độ rộng và ẩn từng cột (nhớ trên trình duyệt),
  danh sách nhóm theo Đã ghim, Chưa đọc, Hôm nay, Hôm qua, 7 ngày, 30 ngày, Cũ hơn. Mỗi dòng có menu
  "..." (cả chuột phải, nhấn giữ trên điện thoại; điện thoại hiện dạng tấm dưới đáy): Ghim lên đầu,
  Chuyển vào dự án, Đổi tên ngay trên dòng, Xuất ra file .md (tạo trên trình duyệt), Đánh dấu chưa
  đọc/đã đọc, Lưu trữ, Xoá (hỏi ngay trong menu, gợi ý Lưu trữ thay vì xoá hẳn). Hội thoại lưu trữ
  rời danh sách, xem lại ở mục "Đã lưu trữ" cuối danh sách. Câu trả lời xong ở hội thoại không mở
  trên màn hình thì có chấm Chưa đọc. `PATCH …` nhận `pinned`, `archived`, `unread`;
  `GET /api/chat/conversations?archived=true` liệt kê hội thoại lưu trữ (migration `0011_chat_list`).
  Nút "Brain chính" trên thanh trên rộng bằng nút "Cuộc trò chuyện mới". Câu trả lời
  hiển thị Markdown an toàn (bảng, danh sách, code tô màu có nút chép; không hiện HTML thô, không
  tải ảnh, link mở tab mới không gửi nguồn). Mỗi tin có Chép, Sửa câu hỏi (gửi lại, xoá các tin
  sau), Lưu thành ghi chú (vào `tro-chuyen/` của Second Brain). Khung bên phải cho biết Eve đang
  dùng ghi chú, kỹ năng nào (sự kiện `context` mới); mục Công cụ (quyền công cụ, công cụ đã dùng)
  chỉ hiện khi máy chủ bật công cụ trong trò chuyện. Tên model hiện khi rê chuột lên giờ của câu
  trả lời; dưới câu trả lời chỉ ghi trạng thái khi bị dừng hoặc lỗi. Chấm kết nối chỉ hiện khi mất
  kết nối. Alt+N mở hội thoại mới. Giao thức `/ws/chat` có thêm `replace_from`. Trò chuyện
  trong Dự án cũng hiển thị Markdown. Thêm thư viện react-markdown, remark-gfm, rehype-highlight
  (MIT) và highlight.js (BSD-3-Clause, xem THIRD_PARTY_NOTICES.md).
  Dưới ô nhập, góc phải, bố cục như mã nguồn mẫu: nút model (chấm xanh, tên model, ghim khi cuộc
  trò chuyện có model riêng) mở danh sách có ô tìm, nhóm theo engine đã cấu hình (danh sách theo
  `EVE_<ENGINE>_MODELS`, `GET /api/engines` có thêm `models`); nút Effort mở thanh trượt
  Faster/Smarter 6 mức (Off, Light, Medium, High, Extra, Ultra; nhớ trên trình duyệt), gửi qua
  `/ws/chat` trường `effort` và chỉ engine Claude (Anthropic API, Claude Code) dùng
  (`GET /api/engines` có thêm `effort`); vòng token cho biết ngữ cảnh hội thoại đã dùng bao nhiêu. Dòng "Dùng ghi chú" và "Đã dùng công
  cụ" không còn nằm trong hội thoại, chỉ hiện ở khung bên phải. Thanh cuộn mảnh, theo màu giao
  diện sáng/tối.
  Menu dự án trên danh sách trò chuyện: xem tất cả, chỉ cuộc trò chuyện chưa thuộc dự án, hoặc của
  một dự án; nút tạo dự án ngay tại chỗ; mỗi dòng có menu chuyển vào dự án. Cuộc trò chuyện mới
  tạo khi đang chọn một dự án sẽ thuộc dự án đó; trò chuyện của dự án mở được ngay ở trang Trò
  chuyện (kể cả từ kết quả tìm kiếm).
- Công tắc `EVE_CHAT_TOOLS_ENABLED`, mặc định tắt: Eve không gọi công cụ khi trò chuyện (web, kênh,
  dự án) cho tới khi bật lại; khi tắt, khung bên phải ẩn mục Công cụ. `GET /api/engines` có thêm
  `tools_enabled`.
- Màn hình Công cụ (M11, EVE-103), trong nhóm Hệ thống dưới Sao lưu: tab Công cụ có tìm kiếm, lọc
  theo nguồn và mức quyền, đổi mức Chỉ đọc/An toàn/Toàn quyền và bật/tắt từng công cụ; tab Plugin
  có bật/tắt, duyệt lại khi mã plugin đổi và Quét lại. Kết nối MCP và Kênh nhắn tin có trang
  riêng; thanh Trò chuyện bỏ hai nút Công cụ/Kênh, thay bằng biểu tượng mở màn hình Công cụ.
- Màn hình Kết nối MCP (M11, EVE-104): thẻ cho từng kết nối (trạng thái, mã kết nối, mức quyền,
  biểu tượng chìa khoá "Token đã đặt" với tên header khi rê chuột, không hiện giá trị), sửa, xoá có
  xác nhận ngay trên thẻ, đăng nhập OAuth. Thẻ có thêm "Ngắt kết nối" (tắt máy chủ, đóng kết nối,
  bỏ đăng nhập OAuth, giữ token), "Kết nối lại" và "Đăng nhập lại" (OAuth: đăng nhập mới; máy chủ
  dùng token: dán token mới, ô trống giữ giá trị cũ). Danh mục máy chủ chính thức thêm một bước: Microsoft Learn (chỉ đọc, không cần tài
  khoản), GitHub và Cloudflare (dán token), Notion (OAuth). Địa chỉ, header và mức quyền lấy từ
  danh mục trên máy chủ, không lấy từ yêu cầu. Danh mục chỉ có máy chủ HTTP vì image chưa có Node.js
  hay uv cho `npx`/`uvx`.
- Màn hình Kênh nhắn tin (M11, EVE-105): mỗi kênh một thẻ có trạng thái (chưa cấu hình, đang tắt,
  chờ ghép chủ, đang hoạt động), số tin nhận/từ chối, tin cuối, bật/tắt, lấy mã ghép, gỡ ghép,
  địa chỉ webhook có nút chép, đăng ký webhook, đổi đường dẫn (xác nhận ngay trên thẻ) và hướng
  dẫn thiết lập từng bước. Token đặt ngay trên thẻ (trước đây chỉ bằng `eve secret set`); Telegram
  và Zalo Bot có nút Kiểm tra token (hỏi nền tảng `getMe`, hiện tên bot). Messenger có nút tạo
  verify token ngẫu nhiên. API dùng chung cho mọi màn hình nhập bí mật (Engine AI dùng lại):
  `GET /api/secrets`, `PUT`/`DELETE /api/secrets/{name}`, danh sách tên do
  `eve.core.secrets_registry` quản lý. Lệnh mới `POST /api/channels/{id}/check`.

- Telegram và Zalo Bot nhận tin khi chưa có địa chỉ công khai (anh Trung chọn 26/11): không đặt
  `EVE_PUBLIC_URL` thì Eve tự hỏi nền tảng tin mới (long polling, chỉ gọi ra ngoài), gỡ webhook cũ
  trước khi bắt đầu, chống trùng theo mã tin, chờ lâu dần khi nền tảng lỗi (tối đa 60 giây). Tắt
  bằng `EVE_CHANNEL_POLLING=false`. Màn Kênh nhắn tin chỉ cảnh báo thiếu địa chỉ công khai ở
  Zalo OA và Messenger.
- Nhiều bộ não (M9 PR 2b-1, EVE-092, ADR 0012): mỗi Brain có ghi chú, trò chuyện, ghi nhớ tự học,
  công việc, nhắc hẹn, dự án, webhook, kênh nhắn tin, MCP và plugin riêng, trong thư mục
  `brains/<mã>/` với `brain.db` và khoá mã hoá riêng (`keys/brains/<mã>.key`); không Brain nào
  thấy dữ liệu của Brain khác. Tài khoản, phiên, PIN, nhật ký kiểm toán (thêm cột `brain_id`),
  khoá engine AI và đăng ký thông báo đẩy nằm trong `core.db` dùng chung. Địa chỉ trang mang mã
  Brain (`/b/<mã>/chat`), nên mỗi tab mở được một Brain; API thuộc Brain là `/api/b/<mã>/...`,
  `/ws/b/<mã>/chat`, webhook `/webhooks/b/<mã>/in|ch/...`. Ô "Chọn bộ não" trên thanh trên liệt kê
  các Brain, tạo nhanh và mở Brain khác trên cùng màn hình; màn "Quản lý bộ não" (nhóm Hệ thống)
  đổi tên, sắp xếp, đặt mặc định, tạm dừng việc nền. Tối đa `EVE_MAX_BRAINS` (mặc định 10), tạo
  Brain cần còn trống `EVE_BRAIN_MIN_FREE_MB` (mặc định 1024). Một bot chỉ phục vụ một Brain;
  Zalo cá nhân chỉ bật ở một Brain. API mới `GET/POST /api/brains`, `PATCH /api/brains/{id}`,
  `PUT /api/brains/order`, `POST /api/brains/{id}/default`. Lần đầu khởi động trên
  dữ liệu cũ, máy chủ tự chuyển dữ liệu một Brain cũ sang "Brain chính" (sao lưu bắt buộc trước,
  làm trong thư mục tạm rồi mới đổi tên vào chỗ; giữ `eve.db.truoc-tach`; lỗi thì dữ liệu cũ còn
  nguyên và lần khởi động sau làm lại, xem `docs/ops/van-hanh.md` mục 5.4). `eve db upgrade` nâng
  `core.db` rồi mọi Brain; `eve keys rotate` có `--brain` và `--all`; các lệnh `channel`, `secret`,
  `brain`, `learn` có `--brain`. Bản sao lưu nâng lên định dạng 2 (`core/` và `brains/<mã>/`), vẫn
  đọc được định dạng 1. URL webhook cũ không mã vẫn về "Brain chính". Brain tạm dừng trả 503
  (`Retry-After: 300`) cho webhook hợp lệ để bên gửi thử lại sau. Đăng nhập OAuth của máy chủ MCP
  dùng chung một địa chỉ trả về cho mọi Brain. Migration `0012_split_core`
  (cây Brain) và `c0001_core` (cây lõi mới). Xoá Brain, xuất/nhập .zip và mở thư mục có sẵn có ở
  2b-2.

- Màn hình Sao lưu (M11, EVE-106): lần sao lưu gần nhất, lần chạy tiếp theo, kiểm tra khôi phục
  gần nhất; nút Sao lưu ngay và Kiểm tra khôi phục (mỗi lúc một việc, mỗi nút 1 lần trong 10 phút,
  dùng chung khoá với CLI và lịch); đích đám mây Chính / Dự phòng với nhận biết Google Drive hay
  OneDrive; danh sách bản sao lưu và tải về cần mã TOTP (liên kết một lần, 60 giây). Synology hiện
  "Đang phát triển". Biến mới `EVE_BACKUP_PRIMARY_REMOTE`, `EVE_BACKUP_STANDBY_REMOTE` (đích chính
  lỗi thì đích dự phòng vẫn nhận), `EVE_BACKUP_SCHEDULE`; `eve-backup.timer` ghi rõ múi giờ
  Asia/Ho_Chi_Minh. API `/api/backup` là nhóm API chung của máy chủ (không theo Brain, chỉ chủ
  dùng được); mỗi bản sao lưu gồm cơ sở dữ liệu chung và mọi Brain, kể cả Brain trong thùng
  rác (xoá hẳn một Brain chờ khi đang có việc sao lưu). Dòng "Sao lưu" ở Nhiệm vụ >
  Eve làm hiện lần gần nhất, lần tới và mở màn hình Sao lưu.

### Sửa lỗi

- **Rà soát sau khi gộp #64, #70, #71, #72** (01/12): tab của trang Models có lại tên đọc cho trình đọc màn hình (trước đó đọc ra mã `nav.models` vì khoá dịch bị bỏ khi gộp menu). Thông báo chuông về token Claude và bản mới mở thẳng `/settings/models`, `/settings/update`; danh sách "đã tắt sau khi nhập bộ não" trỏ thẳng tới `/settings/brains`, `/settings/tools`, `/connections/webhooks`, `/connections/channels` (trước đây đi qua địa chỉ cũ rồi chuyển hướng). Tài liệu vận hành ghi đường mới **Cài đặt > Hệ thống > …**.
- Nút chuông trên máy tính và nút Thông báo ở thanh dưới điện thoại: chữ hiện trên nút và tên đọc cho trình đọc màn hình khớp nhau khi có tin chưa đọc ("Thông báo 3" và "Thông báo, 3 chưa đọc", WCAG 2.5.3). Khi bật "Ẩn nội dung", số tin chưa đọc không còn hiện hay được đọc ở chuông và thanh dưới, kể cả với trình đọc màn hình không theo `inert`. Hai lỗi lộ ra khi E2E có thông báo bản mới: trước đó các bài kiểm không có tin chưa đọc nào.

- `eve keys rotate` mã hoá lại cả cấu hình MCP và kết quả công cụ đã mã hoá (trước đây bỏ sót, nên
  sau khi xoay khoá những dữ liệu đó không mở được). Danh sách cột mã hoá dùng chung cho xoay khoá
  và tách Brain, có kiểm thử bắt cột mới bị quên.

- Migration không còn làm mất dữ liệu trò chuyện (sửa gấp sau PR4). `0011_chat_list` thêm cột
  bằng `ALTER TABLE ADD COLUMN` thay vì dựng lại bảng `conversations`. Bản đầu dựng lại bảng: khi
  xoá bảng cũ với khoá ngoại bật, SQLite xoá theo dây chuyền toàn bộ `chat_messages`. Trên VM thử
  nghiệm, lần chạy đầu dừng ở lỗi `database table is locked` và để lại bảng tạm rỗng, nên máy chủ
  khởi động lại liên tục. Migration mới tự xoá bảng tạm đó khi bảng `conversations` còn nguyên.
  `eve db upgrade` và `eve db downgrade` giờ chạy với khoá ngoại tắt trên SQLite. Sau mỗi
  revision, lệnh kiểm tra `PRAGMA foreign_key_check`; có dòng trỏ sai mới phát sinh thì lệnh báo
  lỗi và revision đó không được ghi nhận, nên máy chủ không khởi động trên CSDL hỏng. Dòng trỏ sai
  có từ trước chỉ được cảnh báo. Lỗi này cũng có ở các bước hạ 0007–0011 (dựng lại `conversations` hoặc
  `users`, xoá theo dây chuyền hội thoại, dự án, phiên), nên cách B ở mục rollback trước đây không
  an toàn.
- Kênh nhắn tin (kiểm thử lại độc lập 26/11): mất mạng ngắn không còn làm bỏ tin anh gửi trong
  lúc đó (Telegram giữ tin chờ, Zalo Bot giữ mốc thời gian); lưu token khi đang polling không còn
  báo nhầm "chưa đăng ký được webhook"; khung TOTP đóng ngay khi token đã lưu; một update Telegram
  sai kiểu không còn làm mất cả lượt tin; ngày giờ Zalo theo giây cũng được nhận.
- Second Brain: kết quả tìm kiếm cũ trả về chậm không còn ghi đè danh sách sau khi anh đã xoá ô
  tìm kiếm hoặc tìm từ khoá khác; lỗi khi tìm hiện thông báo thay vì im lặng. Đây là nguyên nhân
  kịch bản E2E Second Brain thỉnh thoảng thất bại.

### Bảo mật

- **Rà soát bảo mật độc lập Cập nhật ngay và Quay lại bản trước** (M9 PR11b, `docs/isms/danh-gia/2026-11-28-ra-soat-m9-pr11b-cap-nhat.md`): không có mức cao; đã sửa 3 mức trung bình, 5 mức thấp và 5 ghi chú (một phần nhỏ của một ghi chú được ghi nhận).
  - **Chỉ chữ ký SSH bằng khoá đã ghim được nhận.** Tag ký bằng GPG hay X.509 bị từ chối, vì git sẽ kiểm chúng bằng keyring và cấu hình của tài khoản trên máy chủ.
  - **Mất điện hay systemd dừng giữa chừng**: trình cập nhật ghi lại tiến trình sau từng bước, bắt tín hiệu dừng để đặt lại bản cũ, và sau một lần chạy hỏng thì khoá việc cập nhật (`needs_attention`) tới khi xử lý xong theo sổ tay vận hành 5.6.
  - Lời từ chối lặp lại không đẩy được các lần chạy thật ra khỏi lịch sử. Bản mới đổi chỗ để dữ liệu thì không được nhận. Dữ liệu nằm ngoài kho mã phải được unit cho ghi, nếu không trình cập nhật từ chối trước khi dừng Eve.
  - Unit: tự tạo thư mục sao lưu trước lần chạy đầu, không dừng lần chạy khi Docker khởi động lại, bỏ `RestrictSUIDSGID` (làm hỏng việc đặt lại dữ liệu).
- **Rà soát bảo mật độc lập trang Cập nhật và trình cập nhật** (M9 PR11a, `docs/isms/danh-gia/2026-11-28-ra-soat-m9-pr11a-cap-nhat.md`): không có mức cao; đã sửa 2 mức trung bình, 5 mức thấp và 9 ghi chú.
  - **Tag phát hành lạ không được đưa ra.** Tag `eve-vX.Y.Z` phải nối tiếp bản phát hành trước và có mục `## [X.Y.Z]` trong `CHANGELOG.md` của chính nó; tag số lớn gắn vào commit cũ bị bỏ và trang báo "Có tag phát hành bị bỏ qua". Trình cập nhật chỉ lấy nhánh `eve` và tag `eve-v*`, xoá tag đã xoá trên GitHub, không theo tag bị dời và báo việc đó. Mọi bản mới chưa báo đều có thông báo, nên một tag lạ không chặn thông báo của bản vá sau.
  - **Máy chủ tự giới hạn số lần kiểm tra**: tối đa mỗi 30 giây một lần `git fetch`, dù Eve hỏi bao nhiêu. Mọi tệp khớp mẫu yêu cầu đều bị lấy đi, nên một tên lạ không kích dịch vụ chạy mãi; một mục lỗi không dừng lần chạy. Unit systemd thêm giới hạn CPU, bộ nhớ, số tiến trình, số lần chạy và lọc lời gọi hệ thống.
  - **Ghi chú phát hành**: dòng dài bị cắt trước khi đọc (một dòng 1 MB đọc dưới 1 giây), một tag hỏng không làm trống cả danh sách, tệp trạng thái giữ dưới 800 KB, Eve bỏ riêng bản sai thay vì bỏ cả tệp. Ký tự vô hình bị bỏ theo nhóm Unicode.
  - **Thông báo chuông** chỉ có nhãn cố định của Eve và số mục, không chép chữ từ kho mã (thông báo có thể đi tiếp qua thông báo đẩy, Telegram, Zalo). Thông báo không thêm được thì lần sau báo lại.
  - Trang hỏi trạng thái ở chế độ nền (không tính là anh đang dùng Eve). Thư mục yêu cầu đầy thì báo đúng lỗi `updater_busy`.
  - **Còn lại cho PR11b** (ADR 0013 mục 8): tag phát hành phải có chữ ký hoặc ruleset GitHub cho `eve-v*`, và trình cập nhật cài ra ngoài kho mã, chủ `root`.
- Rà soát bảo mật độc lập của trang **Nhiệm vụ** (M9 PR6): không có lỗi High; đã sửa 2 Medium
  và 8 Low. Thẻ do webhook tạo giữ dấu "nội dung từ bên ngoài": lời nhắc và kết quả Eve làm vào
  Thông báo có dải cảnh báo, thông báo đẩy chỉ ghi tiêu đề chung, kênh nhắn tin chỉ nhận một câu
  báo chung thay vì tiêu đề thẻ (M1). Đổi thẻ không còn để lại lời nhắc thiếu (M2): việc của thẻ
  không tính vào giới hạn 200 việc hẹn giờ (mỗi thẻ tối đa một lời nhắc và một việc của Eve), thẻ
  trong dự án ở thùng rác vẫn giữ lời nhắc (ẩn tới khi khôi phục), hạn ngoài năm 1970 đến 9000 bị
  từ chối, "Dời tất cả sang hôm nay" bỏ qua thẻ của dự án trong thùng rác. Việc của một thẻ không
  còn lại quản lý được (L1); xoá hẳn dự án xoá cả liên kết, việc và lịch sử chạy của thẻ. Lịch các
  lần chạy sắp tới chia một ngân sách cố định cho mọi việc (200 việc chạy mỗi phút: từ 16 giây
  còn 0,35 giây) và không tính quá 20 năm tới (L2). Việc con lưu sai dạng không làm hỏng bảng (L3).
  Các lần tự hỏi lại khi Eve đang làm không giữ phiên thức (L4). "Chuyển cho tôi" lúc Eve vừa bắt
  đầu vẫn dừng được (L5). Liên kết dạng `//trang.khac` hiện tên trang (L6). Nhập Brain từ tệp: lịch
  sử chạy cắt còn 2.000 ký tự (L7), lời nhắc của thẻ được bỏ cùng "Nhắc tôi trước" để thẻ không
  báo sai (L8), việc trỏ tới thẻ không có bị xoá, liên kết loại lạ bị bỏ. Khối rào dữ liệu gửi cho
  AI đổi thêm các dấu ngoặc nhọn giống `<` `>`.
- Nhật ký kiểm toán ghi địa chỉ IP của người thao tác cho mọi sự kiện phát sinh khi máy chủ
  xử lý một yêu cầu (tạo, đổi tên, xoá, xuất, nhập Brain...), không chỉ đăng nhập (ISO 27001
  A.8.15). IP lấy sau bước kiểm tra proxy tin cậy, nên header `X-Real-IP` giả từ máy khác không
  lọt vào. Tải tệp xuất ghi một sự kiện `brain.export_download` cho mỗi phiên: trình quản lý tải
  (ví dụ IDM) hỏi tệp nhiều lần theo từng phần, trước đây sinh hàng chục dòng.
- `tests/security/eve062-vm-check.sh` kiểm tra quyền tệp theo cấu trúc mới từ 2b-1: `core.db`,
  mỗi `brains/<ID>/` (700), `brain.db` (600) và `keys/brains/<ID>.key` (600), thay cho `eve.db`.
- Token kênh chỉ ghi (vòng 6, D1): API không bao giờ trả giá trị, chỉ "đã đặt" và 4 ký tự cuối
  khi giá trị dài từ 16 ký tự; đặt hoặc xoá cần mã TOTP mới. Chỉ ghi được các tên đã đăng ký,
  nên giao diện không đụng được bí mật nội bộ (ví dụ webhook secret Eve tự sinh). Giá trị có ký
  tự xuống dòng hoặc ký tự điều khiển bị từ chối, tối đa 4096 ký tự. Đổi bot token thì Eve bỏ
  webhook secret của bot cũ, nên bot cũ không gửi tin vào được nữa cho tới khi đăng ký lại.
- Lấy mã ghép chủ trên giao diện không cần TOTP (anh Trung chọn 26/11): phiên đăng nhập và CSRF
  bảo vệ, mã dùng một lần trong 10 phút, mỗi lần lấy mã và ghép đều ghi nhật ký. Lệnh CLI
  `eve channel pair` không đổi. Nút Kiểm tra token tối đa 6 lần mỗi phút cho mỗi kênh.
- Màn Kênh nhắn tin chỉ hiện những gì cần thao tác. Telegram và Zalo Bot tự đăng ký webhook khi
  lưu token mới hoặc bật kênh nên không có mục webhook; chỉ hiện dòng "chưa đăng ký webhook" khi
  việc này chưa xong (đổi đường dẫn của hai kênh này dùng `eve channel rotate-path`). Zalo OA, Messenger
  và Zalo cá nhân để địa chỉ webhook và nút Đổi đường dẫn trong mục "Webhook (nâng cao)" thu gọn.
- Zalo cá nhân (vòng 6, D3): kênh có thể dùng khi máy chủ có sidecar và
  `EVE_ZALO_PERSONAL_ENABLED=true`; mỗi lần bật kênh anh phải đánh dấu "Tôi hiểu rủi ro" trên
  giao diện (hoặc `eve channel enable zalo_personal --accept-risk`), không cần TOTP. Nhật ký ghi
  `channel.enable` kèm `accept_risk`. `EVE_ZALO_PERSONAL_ACCEPT_RISK=true` vẫn dùng được để chấp
  nhận một lần trong cấu hình.
- Máy chủ MCP: thêm hoặc sửa máy chủ stdio, đặt mức mặc định Toàn quyền, hoặc bật "Chỉ đọc" (tin
  nhãn chỉ đọc do máy chủ tự khai) đều cần mã TOTP mới (vòng 6, C3). Kết nối lại một máy chủ stdio,
  Toàn quyền hoặc tin nhãn của máy chủ cũng cần mã. Khi sửa, giá trị header/biến bí mật đã lưu chỉ được
  giữ nếu máy chủ vẫn ở cùng origin URL hoặc cùng lệnh; đổi chỗ thì phải nhập lại, và Eve bỏ đăng
  nhập OAuth cùng mức quyền đã chỉnh cho công cụ của chỗ cũ, nên một lần sửa không thể gửi token
  đã lưu tới máy khác. Xoá máy chủ cũng xoá mức quyền đã chỉnh cho công cụ của nó, để máy chủ mới
  trùng mã không thừa hưởng (rà soát EVE-103, F2 và F3).
- Để công cụ ở trạng thái bật với mức Toàn quyền (khi trước đó chưa phải), bật plugin hoặc duyệt
  lại plugin đã đổi mã đều cần mã TOTP mới, kiểm tra trên máy chủ (thiếu mã: 400
  `totp_required`, không tính vào lần khoá; sai mã: `wrong_code`, có tính).
- Tệp tải lên được đọc trong một tiến trình Python riêng (`python -I`) có giới hạn bộ nhớ, CPU và
  thời gian; kiểm tra nội dung khớp đuôi tệp, từ chối macro VBA, giới hạn số mục và dung lượng
  giải nén của tệp Office, chặn thực thể XML (`defusedxml`). Nội dung tài liệu được rào lại và
  đánh dấu là dữ liệu chưa tin cậy (SR-01): công cụ thay đổi dữ liệu cần được xác nhận.
- Thông tin Eve tự rút ra về anh trong hội thoại dự án không ghi thẳng vào bộ nhớ: thành đề xuất
  chờ duyệt ở trang Tự học.
- Rà soát bảo mật độc lập M10 (`docs/isms/danh-gia/2026-11-25-ra-soat-m10.md`): hội thoại bị
  đánh dấu chưa tin cậy ngay khi dự án có tệp tải lên; rào tài liệu chống ký tự giả và ký tự vô
  hình; kiểm tra loại tệp và giới hạn trước khi ghi ra đĩa, tối đa 4 tệp tải cùng lúc; hội thoại
  của dự án trong Thùng rác bị ẩn cho tới khi khôi phục.
- `tests/security/eve062-vm-check.sh`: ô nhập mã TOTP dùng `read -rsp`, không còn hiện mã trên
  màn hình khi gõ (phát hiện N-1, kiểm thử chấp nhận VM v0.0.0 ngày 20/11/2026, EVE-078).

### Lưu ý khi cập nhật

- **Từ v0.0.0 lên: tách dữ liệu nhiều Brain.** Lần đầu bản mới chạy trên dữ liệu cũ, máy chủ tự tách `eve.db` thành `core.db` và "Brain chính", kèm khoá mới `keys/brains/<mã>.key`. Chụp snapshot VM khi đã tắt máy và sao lưu trước, rồi làm theo `docs/ops/van-hanh.md` mục 5.4.
- **Trang Cập nhật cần trình cập nhật trên máy chủ.** Cài một lần bằng `sudo` theo `docs/ops/trinh-cap-nhat.md`. Không cài thì Eve vẫn chạy, trang chỉ ghi "Trình cập nhật chưa được cài".
- **Nút Cập nhật ngay cần bước cập nhật trên máy chủ và khoá ký tag.** Tạo khoá ký trên máy của anh (`docs/ops/ky-tag-phat-hanh.md`), ghim khoá công khai và cài unit `eve-updater-apply.*` theo `docs/ops/trinh-cap-nhat.md` mục 7. Từ bản này cả hai bước chạy bản sao `/usr/local/lib/eve-updater/eve_updater.py`: chép lại unit `eve-updater-check.service` (mục 3.2, 7.3). Mỗi bản phát hành phải có `__version__` trong `server/eve/__init__.py` đúng số của tag.

## [0.0.0] - 2026-11-20

Bản đầu tiên của Eve One (trước đây gọi là Eve / Brain Eve), viết mới hoàn toàn (ADR 0003). Một
người dùng (chủ), tự host bằng Docker Compose. Giấy phép MIT (ADR 0011).

### Tính năng

| Nhóm | Nội dung | Mốc |
|---|---|---|
| Nền tảng | FastAPI modular monolith, SQLite + Alembic (7 migration, nâng/hạ được, `eve db current`), log JSON, cấu hình `EVE_*` | M1, M8 |
| Đăng nhập | Một tài khoản chủ tạo bằng CLI; Argon2id; TOTP bắt buộc, chống dùng lại mã; khoá theo IP và tài khoản; phiên HttpOnly + SameSite=Strict + CSRF token | M1 |
| Bảo vệ web | Danh sách Host/Origin (chống DNS rebinding, CSRF), CSP, header bảo mật, giới hạn tần suất | M1 |
| Bí mật | Kho Fernet với khoá chủ tách riêng, `eve keys rotate`, `eve secret set` (không bao giờ trả giá trị qua API) | M1 |
| Chat | WebSocket stream, lịch sử, tìm kiếm toàn văn (FTS5), tự tóm tắt ngữ cảnh dài | M2 |
| Engines | Anthropic, Claude Code, OpenAI/OpenRouter, Gemini, Ollama (offline) | M2 |
| Công cụ | MCP Hub có mức quyền (off/readonly/safe/full), hỏi xác nhận, công cụ tệp và web (chống SSRF), plugin Python chạy tiến trình riêng, máy chủ MCP ngoài (stdio/HTTP, OAuth) | M3 |
| Second Brain | Vault Markdown tương thích Obsidian, mỗi lần lưu là một commit git, liên kết `[[...]]`, đồ thị, tìm kiếm không dấu | M4 |
| Sao lưu | `eve backup` tạo bản nén, đẩy ra Synology/đám mây qua rclone crypt, kiểm tra khôi phục | M4 |
| Việc nền | Nhắc hẹn (một lần, cron, mỗi N phút), Kanban, Hộp thư trực tiếp, thông báo đẩy Web Push, webhook nhận vào có HMAC | M5 |
| Tự học | Mức 1: rút ký ức từ hội thoại thành ghi chú trong vault (sửa/xoá/hoàn tác được); đề xuất cải tiến chạy thử trong sandbox, chủ duyệt mới áp dụng | M6 |
| Kênh nhắn tin | Telegram, Zalo Bot, Zalo OA, Messenger qua webhook; ghép tài khoản chủ bằng `/pair`; Zalo cá nhân qua sidecar (mặc định tắt, 2 cờ đồng ý rủi ro); Cloudflare Tunnel | M7 |
| Giao diện | React + Vite, tiếng Việt (mặc định) và tiếng Anh, chế độ tối theo hệ điều hành, dùng được trên điện thoại | M1–M8 |

### Kiểm thử và bảo mật (M8)

- Bộ kiểm thử đầu-cuối Playwright (`tests/e2e/`, EVE-054) chạy trong CI: đăng nhập TOTP, chat,
  Second Brain, nhắc hẹn, Kanban, tự học, công cụ, kênh, kiểm thử bảo mật hộp đen, bố cục điện
  thoại, đăng xuất.
- Rà soát bảo mật độc lập toàn sản phẩm theo OWASP ASVS 4.0.3 (EVE-055) và báo cáo đánh giá
  ISO/IEC 27001:2022 Annex A (EVE-056) trong `docs/isms/danh-gia/`.
- Kiểm tra header SPDX trên toàn bộ mã và cấu hình (EVE-057).
- Giấy phép: `NOTICE` và `THIRD_PARTY_NOTICES.md` ghi rõ Eve viết mới hoàn toàn, dự án tham khảo
  chỉ dùng để đọc hành vi, không sao chép mã (D1). v0.0.0 không phát hành image Docker công
  khai, người dùng tự build (D2).
- Giấy phép và tên (ADR 0011, 20/11): dự án dùng **MIT** (không phải Apache-2.0 như bản nháp
  19/11); harness2 giữ Apache-2.0 của Google. Tên hiển thị đổi thành **Eve One** trên giao
  diện, kênh nhắn tin, thông báo đẩy, TOTP (nhà phát hành `Eve One`), User-Agent (`Eve-One`).
  Định danh kỹ thuật (`eve`, `EVE_*`, `eve-server`, `/var/lib/eve`, `eve_session`) giữ nguyên,
  không phải sửa `.env` hay dữ liệu khi cập nhật.

### Bảo mật trong M8 (rà soát độc lập, xem báo cáo EVE-055)

- Sau khi cuộc chat đọc nội dung web/MCP ngoài, hoặc khi chat đến từ kênh nhắn tin, công cụ có
  thể gửi dữ liệu ra ngoài (`web_fetch`, MCP ngoài, plugin) phải được xác nhận từng lần; trên
  kênh nhắn tin các công cụ này bị từ chối. Dấu được lưu ở cột mới `conversations.untrusted`
  (migration `0007_chat_untrusted`).
- Webhook nhận vào: mã lạ không vượt được giới hạn tần suất và không ghi audit; nginx giới hạn
  `/webhooks/in/`; tiêu đề sai định dạng trả 401 thay vì 500.
- Plugin: duyệt theo hash của **cả thư mục**, cấm symlink, giới hạn đầu ra. **Lưu ý khi nâng cấp:**
  plugin đã bật trước đây sẽ chuyển sang *mã đã thay đổi* một lần, cần bấm "Duyệt lại và bật".
- Image web dùng nginx 1.28 (nhánh stable).

### Sửa trong M8

- `<html lang>` không theo ngôn ngữ đã lưu khi tải lại trang (trình đọc màn hình đọc sai giọng).
- Ô tìm kiếm lịch sử chat tràn khỏi khung; ô bật/tắt kênh nằm lệch dòng; thanh tiêu đề chật trên
  điện thoại; thêm viền focus khi dùng bàn phím.
- Xoá ghi chú Second Brain nay hỏi xác nhận như xoá chat và nhắc hẹn.
- Lỗi kiểm tra dữ liệu nhắc hẹn hiện bằng tiếng Việt thay vì câu tiếng Anh của API (phát hiện N-2,
  kiểm thử chấp nhận trên VM). API trả mã lỗi riêng cho từng lý do (`run_at_in_past`,
  `run_at_required`, `invalid_cron`, `interval_out_of_range`, `unknown_timezone`,
  `unknown_schedule_kind`, `unknown_engine`, `job_name_required`, `job_text_length`,
  `too_many_jobs`) thay cho `invalid_schedule`/`invalid_job`; giới hạn số nằm trong `error.details`.

### Giới hạn đã biết

Xem [docs/release/v0.0.0.md](docs/release/v0.0.0.md) mục 4.
