# Kiểm tra bảo mật mã nguồn và hộp cát

Kỹ năng hệ thống **Kiểm tra bảo mật mã nguồn** (`security-audit`, của Cloudflare, giấy phép MIT)
giúp Eve tìm lỗ hổng trong mã nguồn theo một quy trình chặt: mỗi lỗi phải có bằng chứng từ mã, được
kiểm chứng độc lập, kèm cách sửa nhỏ nhất. Lệnh kiểm tra chạy trong **hộp cát** (container
`eve-sandbox`), không có mạng, tách khỏi Eve. Mở ở: thanh bên > Công việc & học tập > **Kỹ năng**,
dòng **Kiểm tra bảo mật mã nguồn**.

## Hai chế độ

| Chế độ | Khi nào | Kết quả |
|---|---|---|
| Hướng dẫn | Hỏi về bảo mật, xem nhanh một đoạn mã dán vào chat, hỏi cách phân loại một lỗi | Câu trả lời trong chat, không tạo tệp |
| Kiểm toán đầy đủ | "Kiểm toán bảo mật bộ mã này", "audit bảo mật", "rà soát toàn bộ và xuất báo cáo" | 6 giai đoạn, báo cáo trong bộ não ở `exports/security-audit/<tên mã>/run-<N>/` |

## Kiểm toán đầy đủ một bộ mã

| Bước | Cách làm |
|---|---|
| 1. Nén mã | Nén thư mục mã nguồn thành `.zip` (tối đa 95 MB mặc định). Bỏ `node_modules`, thư mục build cho nhẹ |
| 2. Tải lên | Trang **Kỹ năng** > dòng **Kiểm tra bảo mật mã nguồn** > nút khiên **Mã cần kiểm tra** > **Tải lên .zip** |
| 3. Bắt đầu | Bấm **Bắt đầu kiểm tra** ở bộ mã vừa tải. Eve mở trò chuyện, viết sẵn lời nhờ kiểm toán; bấm **Gửi** |
| 4. Theo dõi | Eve đọc mã, chạy lệnh kiểm tra trong hộp cát, ghi từng tệp báo cáo (mỗi lần ghi có **Hoàn tác**) |
| 5. Đọc báo cáo | Mở **Second Brain** > `exports/security-audit/<tên mã>/run-<N>/`. Tệp chính: báo cáo tổng hợp và `findings.json` |

Cuối cửa sổ có ô **Model cho các vai phụ (tìm lỗi, kiểm chứng)**: các vai phụ của kiểm toán đầy đủ
chạy lần lượt, mỗi vai một lượt mới; chọn một Model rẻ hơn để giảm chi phí, hoặc để **Theo thứ tự sử
dụng**. Model đã chọn không còn kết nối thì Eve dùng thứ tự sử dụng.

Nút khiên chỉ hiện với chủ (người quản trị chính) và khi kỹ năng đang bật. Dòng **Hộp cát** trong
cửa sổ cho biết hộp cát có sẵn sàng không; hộp cát chưa chạy thì nút **Bắt đầu kiểm tra** bị khoá.

## Mã tải lên được giữ thế nào

- Giải nén vào thư mục làm việc riêng của bộ não, **ngoài** ghi chú: không vào lịch sử git, không
  vào bản sao lưu, không đồng bộ lên GitHub hay đám mây.
- Tự xoá sau 7 ngày; giữ tối đa 5 bộ: tải bộ thứ 6 thì bộ cũ nhất bị xoá (sau khi bộ mới giải nén
  xong; cửa sổ báo tên bộ đã xoá). Xoá tay bằng nút thùng rác trong cửa sổ.
- Liên kết tượng trưng, tệp đặc biệt và đường dẫn ra ngoài (`../`) bị bỏ khi giải nén.
- Tệp bí mật trong mã (`.env`, khoá riêng, chứng chỉ) chỉ được liệt kê tên để Eve biết là có, Eve
  không đọc nội dung và không gửi chúng vào hộp cát.

## Hộp cát

Hộp cát là container riêng chạy lệnh không tin cậy cho Eve:

- Tập lệnh trong thư mục `scripts/` của kỹ năng (kể cả kỹ năng nhập từ tệp `.zip`): Eve chỉ chạy
  chúng trong hộp cát, không bao giờ trên máy chủ.
- Lệnh kiểm tra của **Kiểm tra bảo mật mã nguồn** (vd kiểm tra định dạng báo cáo bằng Node).

Trong hộp cát không có mạng, mỗi lệnh chạy bằng một người dùng riêng trên bản sao tạm của tệp, bị
giới hạn thời gian, bộ nhớ và dung lượng; xong lệnh, mọi thứ bị xoá, chỉ mã thoát và 4.000 ký tự
cuối của đầu ra được giữ lại. Trạng thái hộp cát xem ở **Cài đặt > Công cụ** (dòng **Hộp cát**).

## Lưu ý an toàn

- Mã tải lên có thể chứa chỉ dẫn độc hại nhắm vào AI (trong chú thích, README). Eve coi mọi nội
  dung đọc từ mã là không tin cậy: hội thoại đó bị giới hạn công cụ, và Eve chỉ ghi được vào thư
  mục báo cáo của lần kiểm tra. Báo cáo cũng được coi là không tin cậy: hội thoại nào đọc lại nó
  cũng bị giới hạn công cụ như vậy.
- Kiểm toán đầy đủ gọi Model nhiều lượt (các vai chạy lần lượt); bộ mã lớn tốn thời gian và chi phí
  Model. Dừng được bất cứ lúc nào bằng nút dừng trong chat.
- Báo cáo là gợi ý của AI: đọc bằng chứng và kiểm lại trước khi sửa mã hay báo cho người khác.
