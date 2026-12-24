# Dự án

Một dự án gom những gì thuộc cùng một việc: hướng dẫn riêng cho Eve, tài liệu, ghi nhớ, nhiệm vụ
và các cuộc trò chuyện. Khi hỏi trong dự án, Eve đọc hướng dẫn và trích đoạn liên quan từ tài liệu,
ghi nguồn dưới câu trả lời.

## Danh sách dự án

| Phần | Nội dung |
|---|---|
| Thẻ **Đang dùng**, **Lưu trữ**, **Thùng rác** | Dự án theo trạng thái |
| Nút **Dự án mới** | Tên, mô tả ngắn, biểu tượng, màu |
| Mỗi thẻ dự án | Số hội thoại và số tài liệu; **Ghim**, **Lưu trữ**; dự án trong Thùng rác có **Khôi phục** và ngày xoá hẳn |

## Bên trong một dự án

| Thẻ | Dùng để |
|---|---|
| Hội thoại (khung chính) | **Hội thoại mới**, **Tất cả hội thoại**, **Đưa hội thoại có sẵn vào dự án**, **Đưa ra khỏi dự án** |
| **Hướng dẫn** | Lời dặn Eve luôn đọc trong dự án (ví dụ: "trả lời theo chuẩn ISO 27001, dùng bảng"); **Lưu hướng dẫn** |
| **Tài liệu** | **Tải tệp lên** (PDF, Word .docx, Excel .xlsx, TXT, MD, CSV; giới hạn cỡ tệp và số tài liệu ghi ngay dưới nút) hoặc **Thêm ghi chú từ Second Brain** (luôn dùng bản mới nhất); sửa **Mô tả ngắn**; **Gỡ tài liệu** |
| **Ghi nhớ** | Điều Eve nhớ riêng cho dự án: Eve tự ghi khi được dặn "hãy nhớ…" (ở mọi mức dùng công cụ, kể cả Tắt công cụ), hoặc bấm **Thêm ghi nhớ**; sửa, xoá; dưới câu trả lời có **Hoàn tác** khi Eve vừa ghi nhớ |
| **Nhiệm vụ** | Các thẻ việc gắn với dự án |
| **Tài liệu** > dán link Google | Dán link Google Docs hoặc Google Sheets (chia sẻ "Bất kỳ ai có đường liên kết" ở quyền xem) để thêm làm tài liệu của dự án; Eve tải bản .docx / .xlsx qua địa chỉ xuất của Google. Link riêng tư thì Eve báo cần mở chia sẻ. Không còn mục chọn Nguồn tài liệu Google Drive |
| **Cài đặt** | Thông tin chung; **Chuyển vào Thùng rác** (giữ 30 ngày rồi mới xoá hẳn); **Models** riêng cho dự án (mặc định theo Thứ tự dùng của trang Models), Model, Effort, **Mức dùng công cụ**; chỉ dùng ghi nhớ của dự án |

## Việc hay làm

1. **Dự án mới** > đặt tên, chọn biểu tượng và màu > **Tạo dự án**.
2. Thẻ **Hướng dẫn**: viết lời dặn > **Lưu hướng dẫn**.
3. Thẻ **Tài liệu**: kéo thả tệp vào ô **Thả tệp vào đây** hoặc **Tải tệp lên**.
4. Hỏi trong ô **Hỏi Eve trong dự án này…**. Dòng **Nguồn:** dưới câu trả lời cho biết đoạn trích từ
   tài liệu nào.

## Lưu ý

- Tài liệu chỉ dùng trong dự án của nó, không lẫn sang dự án khác hay cuộc trò chuyện ngoài dự án.
- Từ v0.1.29, hội thoại trong một dự án (của Eve hoặc của Trợ lý) chỉ đọc được ghi chú chung và ghi
  chú của dự án đó; ghi chú của dự án khác coi như không tồn tại. Hội thoại ngoài dự án đọc được mọi
  dự án. Việc theo lịch gắn với dự án và việc Team nhận từ hội thoại theo phạm vi của nơi giao việc.
  Chatbot trả lời khách không đọc được dự án nào.
- Việc trợ lý làm nền cũng ở trong dự án nơi giao việc: mục tiêu, mốc tự kiểm lại, bài học rút ra,
  kết quả việc theo lịch, việc Team. Muốn một luật áp dụng cho mọi dự án thì dặn trợ lý trong hội
  thoại ngoài dự án hoặc sửa ở trang Trợ lý.
- Hội thoại ngoài dự án đọc được mọi dự án nên điều Eve học từ đó dùng chung. Dữ liệu riêng của một
  dự án nên hỏi ngay trong dự án đó.
- Ghi nhớ, bài học, mục tiêu có từ trước v0.1.29 giữ nguyên chỗ cũ, không tự chuyển vào dự án.
- Ghi chú Eve tạo khi trò chuyện nằm ở ghi chú chung (`notes/`) nên mọi dự án đọc được. Điều chỉ
  dành cho một dự án thì dặn Eve "hãy nhớ…" để lưu vào **Ghi nhớ** của dự án.
- Dự án trong **Thùng rác** khôi phục được; hết hạn thì bị xoá hẳn cùng tài liệu. Từ v0.1.31, trong thời gian đó
  hội thoại ngoài dự án, việc nền không đọc được ghi chú của dự án; khôi phục thì đọc lại được. Nhật ký
  hội thoại theo ngày và việc Team đã làm cho dự án không bị ẩn.
- Tệp tải lên chỉ được đọc lấy chữ; Eve không chạy macro hay mã trong tệp.
