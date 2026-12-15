# 10. Tự học và Cải tiến

Cách Eve tự rút ra điều đáng nhớ từ các cuộc trò chuyện, chế độ ghi, duyệt đề xuất, dặn Eve ghi nhớ ngay trong chat, và tab Cải tiến có kiểm chứng. Phiên bản áp dụng: v0.1.10. Từ khoá: Tự học, ghi nhớ, Eve đã nhớ, Chờ duyệt, Bài học, Học thêm, Vòng tự học, Tự ghi, Đề xuất, Chạy thử, Curator, Học từ lỗi, Cải tiến, wiki, tự động ghi nhớ.

## Tự học

### Tự học là gì, có an toàn không?
Từ khoá: Tự học là gì, Eve tự nhớ, ký ức, hoàn tác ghi nhớ, tắt tự học, quyền riêng tư tự học.
Eve có thể tự rút ra điều đáng nhớ từ các cuộc trò chuyện (sở thích, hồ sơ, dự án, dữ kiện) và lưu thành ghi chú trong Second Brain; mỗi ký ức là một lần sửa git nên hoàn tác được. Chỉ dẫn lâu dài cho Eve luôn chờ người dùng duyệt. Công tắc Tự học bật hoặc tắt việc tự học; tắt thì Eve ngừng tự đọc và ghi nhớ, nút Học thêm trong chat vẫn dùng được. Mỗi lần học dùng thêm lượt của Model nền (có thể tốn hạn mức). Việc học che các bí mật trước khi ghi.

### Màn Tự học có những thẻ nào?
Từ khoá: Chờ duyệt, Eve đã nhớ, Bài học, Hoạt động, Thu hồi, nhóm ký ức.
Chờ duyệt: đề xuất ghi hoặc sửa ghi chú, kèm lý do và kết quả kiểm tra tự động. Eve đã nhớ: ký ức đã lưu theo nhóm Sở thích, Hồ sơ, Dự án, Dữ kiện, Chỉ dẫn; sửa hoặc bỏ từng ký ức. Bài học: bài học các Cộng sự đang dùng (tự rút ra, chủ dặn, đồng đội góp ý, emoji khen hoặc chê của chủ), lọc theo Cộng sự và nơi dùng, Thu hồi từng bài học. Hoạt động: các lần Eve đọc hội thoại và học, kèm kết quả.

### Vòng tự học có những chế độ nào?
Từ khoá: Vòng tự học, Tự ghi, Đề xuất, Chạy thử, Ghi nhớ, Wiki, Kỹ năng, Cộng sự, Quy trình, Việc, Hoàn tác lần học gần nhất.
Ở tab Hoạt động, thẻ Vòng tự học chọn: Tự ghi (ghi ngay, hoàn tác được), Đề xuất (mọi điều học được chờ duyệt) hoặc Chạy thử (chỉ ghi nhật ký). Có công tắc theo loại: Ghi nhớ và Wiki mặc định bật; Kỹ năng, Cộng sự, Quy trình mặc định tắt và chỉ đề xuất (không ghi đè, không đụng kỹ năng hệ thống); Việc mặc định tắt. Có nút Dừng và Hoàn tác lần học gần nhất. Gợi ý cho người mới: để Đề xuất để tự xem trước những gì Eve muốn nhớ.

### Làm sao dặn Eve nhớ hoặc quên điều gì ngay trong chat?
Từ khoá: nhớ giúp, hãy nhớ, quên điều đó, sửa lại ký ức, Eve học sai rồi, Hồ sơ người dùng.
Gõ trong chat: "Nhớ giúp: văn phòng dùng FortiGate 60F" thì Eve ghi nhớ ngay (có nút Hoàn tác); "Sửa lại: giờ dùng FortiGate 100F" hoặc "Quên điều đó đi" thì sửa hoặc bỏ; "Eve học sai rồi" thì bỏ ghi nhớ và lần học sau dùng Model mạnh hơn. Cài đặt > Tài khoản > Hồ sơ người dùng cho viết vài dòng về bản thân để Eve luôn biết. Trong Dự án, ghi nhớ nằm riêng cho dự án đó.

### Duyệt một đề xuất tự học thế nào?
Từ khoá: duyệt đề xuất, kiểm tra tự động, không chứa bí mật, câu lệnh chèn, từ chối đề xuất, Chờ duyệt.
Thẻ Chờ duyệt > mở đề xuất > xem các dòng kiểm tra (Ghi chú gốc chưa bị sửa, Đọc được frontmatter, Không chứa bí mật, Không có câu lệnh chèn, Không làm hỏng ca đánh giá) > đọc nội dung mới và lý do > duyệt hoặc từ chối. Đề xuất có dòng kiểm tra không đạt (nhất là bí mật hoặc câu lệnh chèn) thì nên từ chối. Duyệt xong là một lần commit, hoàn tác được ở Lịch sử ghi chú.

### Hướng dẫn cho Eve khi học, Curator và Học từ lỗi là gì?
Từ khoá: Hướng dẫn cho Eve khi học, Curator, dọn dẹp định kỳ, Học từ lỗi, learn_lock, nhật ký hội thoại.
Hướng dẫn cho Eve khi học: tối đa 12 dòng cho biết điều nên học hoặc bỏ qua. Curator (mặc định tắt): mỗi 24 giờ sắp lại mục lục bộ nhớ và soát wiki (trang trùng, liên kết hỏng, mâu thuẫn), chỉ gợi ý, không tự sửa. Học từ lỗi (mặc định tắt): Model nền chấm đúng/sai sau mỗi lượt dùng kỹ năng, Cộng sự hoặc quy trình; sai đủ 3 lần thì chạy thử bản sửa và đưa vào Chờ duyệt, không tự áp dụng. Muốn Eve không sửa một kỹ năng, Cộng sự hay quy trình, thêm learn_lock: true vào frontmatter của tệp. Hội thoại được ghi nhật ký che bí mật ở memory/conversations/<ngày>.md, không lên GitHub, có trong sao lưu.

### Cập nhật dự án EveOne từ eveone.vn là gì, bật thế nào?
Từ khoá: Cập nhật dự án EveOne, eveone.vn, lấy thông tin tự động, wiki/eveone, không duyệt.
Tự học > tab Hoạt động > khung "Cập nhật dự án EveOne", mặc định tắt. Bật thì mỗi ngày lúc 03:00 Eve đọc trang chủ eveone.vn và tối đa 19 trang cùng trang web được liên kết từ đó, chép nguyên văn mô tả từng dự án vào wiki/eveone/du-an.md, không qua Model và không chờ duyệt. Rủi ro: trang web ghi sai thì wiki sai theo, và trang này sửa tay sẽ bị ghi đè. Dòng chứa khoá bí mật hoặc giống câu lệnh cho Eve bị bỏ và ghi vào wiki/_open-questions.md. Lỗi mạng thì giữ tệp cũ. Lịch sử từng lần chạy nằm ở trang Nhiệm vụ, việc "Cập nhật dự án EveOne" (đổi được giờ chạy ở đó). Mỗi lần đổi là một commit, hoàn tác được. Trang này được đánh dấu là nội dung từ ngoài, nên cuộc trò chuyện đọc nó sẽ hỏi trước khi gửi dữ liệu ra ngoài (trừ khi đặt quyền Toàn quyền).

### Bảo Eve "học về X" rồi ghi thẳng vào wiki thì làm sao?
Từ khoá: học về, tìm hiểu rồi ghi vào wiki, Ghi thẳng vào wiki, không cần duyệt, học từ web.
Bật Tự học > tab Hoạt động > "Ghi thẳng vào wiki, không cần duyệt" (mặc định tắt). Sau đó trong chat (với Eve hoặc Cộng sự) bảo "học về X" hay "tìm hiểu X rồi ghi vào wiki": Eve tìm trên web, đọc trang, ghi ngay trang wiki kèm địa chỉ nguồn, có nút Hoàn tác. Điều không có nguồn đã đọc thì không ghi, chỉ thêm câu hỏi mở; trang Eve đã viết từ web thì bổ sung hoặc ghi vào mục "Mâu thuẫn", không ghi đè; trang khác (bạn tự viết, trang đang là tài liệu của Cộng sự) được giữ nguyên, Eve ghi sang trang mới với tên khác; nội dung chứa khoá bí mật hoặc giống câu lệnh bị từ chối. Rủi ro: trang web nguồn sai thì wiki sai theo. Chỉ dẫn và bài học vẫn qua duyệt. Cần công cụ chat từ mức An toàn trở lên và Model hỗ trợ công cụ. Ở mức An toàn, sau khi tìm hay đọc web Eve có thể hỏi trước khi đọc trang tiếp theo, bấm Cho phép lần này là được. Qua Telegram hay Zalo không có chỗ hỏi nên Eve không đọc được trang web: muốn học từ web thì dùng ứng dụng web. Tạm dừng Tự học thì cũng tạm dừng ghi thẳng. Trang ghi theo cách này được đánh dấu là nội dung từ web, nên cuộc trò chuyện đọc nó sẽ hỏi trước khi gửi dữ liệu ra ngoài (trừ khi đặt quyền Toàn quyền).

## Cải tiến

### Tab Cải tiến (Cải tiến có kiểm chứng) làm gì?
Từ khoá: Cải tiến, Cải tiến có kiểm chứng, Đang áp dụng, Tạm dừng tất cả, Nên cải tiến trước, Xuất gói quy trình, Nhập gói.
Cải tiến có kiểm chứng cho Eve gợi ý cải tiến kỹ năng, mô tả, quy trình; mọi thay đổi đều chờ duyệt. Công tắc Bật (gợi ý) hoặc Tắt; tự chạy thử và tự kích hoạt luôn tắt. Đang áp dụng liệt kê các bản đang dùng, có Tạm dừng tất cả. Nên cải tiến trước xếp hạng theo lỗi lặp lại. Xuất gói quy trình tải tệp JSON (không mang kết quả thử, số điện thoại, email, khoá bí mật); Nhập gói vào là bản nháp "chưa thử". Đây là tính năng nâng cao; người dùng mới có thể bỏ qua.
