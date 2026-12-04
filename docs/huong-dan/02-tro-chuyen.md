# Trò chuyện cùng Eve

Hỏi Eve bằng chữ. Eve trả lời bằng Model đã kết nối, dùng ghi chú trong Second Brain làm ngữ
cảnh, và có thể dùng công cụ trong giới hạn quyền đã chọn.

## Trên màn hình có gì

| Phần | Nội dung |
|---|---|
| Danh sách bên trái | **Cuộc trò chuyện mới** (`Alt` + `N`), ô **Tìm trong lịch sử**, các nhóm Đã ghim, Chưa đọc, Hôm nay, Hôm qua, 7 ngày qua, 30 ngày qua, Cũ hơn |
| Khung giữa | Các tin nhắn; ô **Nhắn cho Eve**; chọn **Model** và mức suy nghĩ (Effort); nút **Gửi** hoặc **Dừng** |
| Khung phải **Thông tin cuộc trò chuyện** | **Ký ức đang dùng** (ghi chú Eve đã đọc cho câu trả lời gần nhất), **Kỹ năng đang dùng**, **Công cụ** và **Quyền công cụ** |
| Nút "+" cạnh ô nhắn | **Chọn ghi chú trong bộ não** (gắn một ghi chú vào câu hỏi đầu), **Kết nối**; các dòng mờ "Sắp có" là tính năng của bản sau |

Hai khung bên ẩn/hiện và kéo đổi độ rộng được.

## Việc hay làm

| Việc | Cách làm |
|---|---|
| Gửi câu hỏi | Gõ, `Enter`. Xuống dòng: `Shift` + `Enter` |
| Dừng câu trả lời đang viết | **Dừng** |
| Sửa câu hỏi đã gửi | Di chuột vào tin nhắn > **Sửa** > **Gửi lại**. Câu trả lời và các tin sau câu đó bị xoá |
| Lưu câu trả lời thành ghi chú | **Lưu thành ghi chú** dưới câu trả lời; ghi chú vào Second Brain |
| Biến tin nhắn thành việc | **Tạo việc**; thẻ mới nằm ở Nhiệm vụ, bấm **Mở thẻ** để xem |
| Ghim, đổi tên, chuyển vào dự án, xuất, lưu trữ hoặc xoá | Menu "..." của cuộc trò chuyện trong danh sách bên trái |
| Tìm lại cuộc cũ | Ô **Tìm trong lịch sử** (tìm cả nội dung) |

## Quyền công cụ

| Mức | Eve được làm |
|---|---|
| **Tắt công cụ** | Chỉ trả lời, không chạy công cụ nào |
| **Chỉ đọc** | Chỉ công cụ đọc dữ liệu (đọc trang web, đọc tin Zalo...) |
| **An toàn (mặc định)** | Công cụ đọc và công cụ an toàn; công cụ rủi ro cao sẽ hỏi trước |
| **Toàn quyền (hỏi từng lần)** | Mọi công cụ; mỗi công cụ Toàn quyền hiện hộp **Cho phép Eve chạy "..."?** với **Cho phép lần này**, **Cho phép N phút**, **Từ chối** |

Đọc kỹ tên công cụ và nội dung trong hộp hỏi trước khi cho phép, nhất là công cụ gửi dữ liệu ra
ngoài (gửi tin Zalo, gọi web). Mức trên máy chủ (`EVE_CHAT_TOOLS_ENABLED`, `EVE_TOOLS_DEFAULT_MODE`)
có thể giới hạn thêm; xem [tools/huong-dan-cong-cu.md](../tools/huong-dan-cong-cu.md).

## Lưu ý

- Eve không tải hình ảnh từ địa chỉ bên ngoài trong câu trả lời, để không lộ địa chỉ IP của người dùng.
- Cuộc trò chuyện dài được tự tóm tắt phần cũ ("Đang tóm tắt phần trò chuyện cũ…") để vừa với Model.
- Báo "Model này chưa được kết nối" thì vào Cài đặt > Models AI.
