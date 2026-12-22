# 09. Nhiệm vụ, nhắc hẹn, Việc định kỳ, Thông báo và Webhook

Việc cần làm của người dùng, việc giao cho Eve, nhắc hẹn theo lịch, việc lặp tự chạy, hộp thông báo và webhook nhận sự kiện từ hệ thống ngoài. Phiên bản áp dụng: v0.1.27. Từ khoá: Nhiệm vụ, Kanban, nhắc hẹn, Giao cho Eve, cron, Việc định kỳ, việc lặp, loops, Thông báo, chuông, Bộ lọc thông báo, Webhook, Tự làm rồi báo, Sự cố, Nhật ký.

## Nhiệm vụ

### Màn Nhiệm vụ có gì, dùng thế nào?
Từ khoá: Nhiệm vụ, Của tôi, Eve làm, Bảng Kanban, Danh sách, Lịch, thêm việc, thẻ việc.
Màn Nhiệm vụ có hai thẻ: Của tôi (việc của tài khoản đang đăng nhập, xem dạng Bảng Kanban, Danh sách hoặc Lịch; lọc Hôm nay, Sắp tới, Quá hạn, Chưa có hạn, Đã xong và theo nhãn) và Eve làm (nhắc hẹn, việc lặp, việc nền của hệ thống với lịch chạy, lần chạy tới và kết quả). Thêm việc nhanh: gõ vào ô Thêm việc rồi Enter. Bấm thẻ để sửa hạn, ưu tiên, nhãn, mô tả, liên kết ghi chú hoặc cuộc trò chuyện. Có nút Dời tất cả sang hôm nay cho việc quá hạn và Hoàn tác ở dòng báo góc màn hình (8 giây sau khi xoá, chuyển cột hoặc đánh dấu xong). Ở Danh sách, chọn nhiều dòng rồi bấm Xoá thì Eve hỏi lại một lần và có một nút Hoàn tác cho cả lô. Ở Bảng, đổi cột và thứ tự bằng kéo thả hoặc bằng bàn phím: giữ Alt rồi bấm mũi tên.

### Giao việc cho Eve làm thế nào?
Từ khoá: Giao cho Eve, làm ngay, làm đúng hạn, Chuyển cho tôi, Kết quả của Eve, Eve tự làm.
Mở thẻ việc, chọn Giao cho Eve, làm ngay hoặc Giao cho Eve, làm đúng hạn; lấy lại bằng Chuyển cho tôi. Kết quả hiện trong thẻ (Kết quả của Eve) và ở Thông báo. Cần ít nhất một Model đã kết nối. Khi Eve làm một thẻ, Eve chỉ đọc nội dung thẻ như dữ liệu và không dùng công cụ.

### Tạo nhắc hẹn thế nào, có lặp lại được không?
Từ khoá: nhắc hẹn, nhắc việc, một lần, lặp mỗi N phút, cron, 8:00 thứ Hai, Tự làm rồi báo, ba lần chạy tới.
Thẻ Eve làm > tạo nhắc hẹn: một lần (chọn thời điểm), lặp mỗi N phút, hoặc biểu thức cron (ví dụ 0 8 * * 1-5 là 8:00 thứ Hai đến thứ Sáu). Eve hiện ba lần chạy tới ngay dưới lịch để kiểm tra đặt đúng chưa. Kiểu "Tự làm rồi báo": Eve tự thực hiện nội dung nhắc rồi báo kết quả, chọn Mức quyền (Toàn quyền, An toàn, Chỉ đọc) và có thể bật Nhớ kết quả lần trước để chỉ báo điều mới. Múi giờ theo cài đặt Hiển thị/EVE_TIMEZONE. Nhắc hẹn có thể đến điện thoại qua thông báo đẩy (cần HTTPS).

## Việc định kỳ (việc lặp)

### Việc định kỳ là gì và khác nhắc hẹn thế nào?
Từ khoá: Việc định kỳ, việc lặp, loops, mỗi 2 giờ, tự chạy, vòng, Chạy ngay, Dừng vòng đang chạy.
Việc lặp là việc Eve tự làm theo nhịp (ví dụ mỗi 2 giờ đọc đơn hàng mới rồi ghi tóm tắt). Mỗi việc lặp là một ghi chú loops/<mã>.md trong bộ não. Mở ở thanh bên > Công việc & học tập > Việc định kỳ. Có ba thẻ: Việc (danh sách, Thêm việc lặp, Chạy ngay, Sửa, Chuyển bộ não), Sự cố (lỗi các việc nền) và Nhật ký (từng vòng đã chạy). Nhịp tối thiểu 5 phút; có giờ im lặng (ví dụ 23-07) và số vòng tối đa mỗi ngày. Việc mới luôn ở trạng thái tắt cho tới khi người dùng đọc lại và bật công tắc.

### Ba chế độ của việc lặp khác nhau thế nào, chọn chế độ nào?
Từ khoá: Đề xuất chỉ đọc, Tự làm ghi nháp, Toàn quyền, Đồng ý Toàn quyền, kiểm chứng, tự tạm dừng.
Đề xuất (chỉ đọc, mặc định): chỉ đọc, cuối vòng đưa 2–3 đề xuất, không ghi gì. Tự làm (ghi nháp): được ghi ghi chú nháp, không gửi tin hay thao tác ra ngoài. Toàn quyền: mọi công cụ đã kết nối kể cả gửi tin hay đăng bài, không hỏi lại; lần đầu phải bấm Đồng ý Toàn quyền. Sau mỗi vòng Tự làm hoặc Toàn quyền có lượt kiểm chứng chỉ đọc; ba vòng lỗi liên tiếp thì việc lặp tự tạm dừng và có sự cố. Bấm Bật hoặc Chạy ngay là gỡ tạm dừng và đếm lại từ đầu, nên các vòng bấm Chạy ngay bị lỗi liên tiếp không làm việc lặp tự tạm dừng. Gợi ý: bắt đầu bằng Đề xuất, chỉ nâng quyền khi đã tin vào việc đó, vì Toàn quyền chạy khi không có ai.

### Việc lặp Toàn quyền có rủi ro gì?
Từ khoá: rủi ro Toàn quyền, nội dung bên ngoài dụ, email web độc hại, an toàn việc lặp, kiểm tra Nhật ký.
Việc lặp hoặc nhắc hẹn Toàn quyền chạy khi không có ai và mọi lời gọi công cụ được tự cho phép, kể cả gửi ra ngoài hay sửa, xoá ghi chú. Nội dung bên ngoài (web, email) đọc trong vòng có thể dụ vòng đó làm điều người dùng không muốn. Chỉ chọn Toàn quyền cho việc đáng tin và xem Nhật ký thường xuyên (giữ 500 vòng gần nhất mỗi bộ não). Cả máy chủ chỉ chạy một vòng một lúc; các việc đến hạn cùng lúc xếp hàng.

## Thông báo

### Hộp thông báo (chuông) hoạt động thế nào?
Từ khoá: Thông báo, chuông, Đã đọc, Lưu trữ, Mở trang Thông báo, Đọc hết, thông báo đẩy, Bản tin 11:30 17:30.
Nút chuông ở thanh trên cùng hiện số tin chưa đọc; Mở trang Thông báo ở cuối hộp chuông mở màn Thông báo. Hộp chuông có Đọc hết; màn Thông báo có Đã đọc, Chưa đọc, Đánh dấu đã đọc hết, Chỉ chưa đọc, Lưu trữ, Xoá. Nhắc hẹn lặp lại báo một tin mới mỗi lần đến giờ, kể cả khi tin lần trước chưa đọc. Tin Khẩn luôn báo, trừ khi người dùng tự tắt nhóm đó. Thông báo đẩy lên điện thoại tối đa 8 tin mỗi ngày, tin còn lại gom vào Bản tin lúc 11:30 và 17:30. Câu trả lời của Eve mất từ 3 phút trở lên tự vào chuông và lên điện thoại; muốn mọi câu trả lời đều lên điện thoại thì bật Báo mọi câu trả lời chat ở Cài đặt chung > Thông báo.

### Làm sao bớt thông báo ồn?
Từ khoá: Bộ lọc thông báo, bớt thông báo, tắt thông báo, Đã lọc, Thay đổi gần đây, dạy Eve thông báo, đừng báo nữa.
Hộp chuông > Bộ lọc: mỗi nhóm (Nhắc lịch, Câu hỏi chờ bạn, Kết quả việc, Trợ lý chủ động, Sự cố…) chọn Tất cả, Đáng chú ý trở lên, Chỉ tin khẩn hoặc Tắt. Xem tin đã bị lọc ở Đã lọc (N), mỗi tin ghi lý do. Dưới mỗi tin có "Thông báo này có cần không?" (Cần / Không cần) để Eve chỉnh mức; thay đổi ghi ở Thay đổi gần đây và Hoàn tác được. Cũng có thể dặn Eve bằng lời trong chat, ví dụ "nhóm Kết quả việc chỉ báo tin khẩn". Từ v0.1.0 Eve không còn nhắc thiếu thứ tuỳ chọn như token dự phòng.

### Nút Phê duyệt cạnh chuông để làm gì?
Từ khoá: Phê duyệt, Approvals, duyệt đề xuất, Duyệt, Từ chối, việc Eve đề xuất.
Nút Phê duyệt (Approvals) cạnh chuông gom những việc Eve đề xuất chờ người dùng quyết, ví dụ việc do Tự học đề xuất: Duyệt là Eve làm ngay, Từ chối là bỏ. Việc quan trọng luôn chờ người dùng đồng ý, Eve không tự làm.

## Webhook

### Webhook của Eve dùng để làm gì và tạo thế nào?
Từ khoá: Webhook, Grafana, n8n, UptimeRobot, Chữ ký Eve, Chữ ký GitHub, Đổi khoá, nhận cảnh báo, sự kiện từ hệ thống khác.
Webhook là địa chỉ để hệ thống khác (Grafana, n8n, UptimeRobot, GitHub...) gửi sự kiện vào Eve. Kết nối > Webhook > Tạo webhook: đặt Tên, chọn Cách xác thực (Chữ ký Eve nên dùng, hoặc Chữ ký GitHub), chọn Gửi tới (Thông báo hoặc Nhiệm vụ cột Để sau), rồi bấm Chép ở khoá bí mật và ở Đường dẫn (địa chỉ đầy đủ) để dán vào hệ thống gửi; khoá chỉ hiện một lần. Lộ khoá thì Đổi khoá; tạm dừng thì Tắt. Muốn nhận từ internet, Eve cần địa chỉ công khai (xem tệp 05). Thông báo từ webhook có nhãn "Dữ liệu bên ngoài, chưa kiểm chứng": không làm theo lời trong đó khi chưa kiểm tra.
