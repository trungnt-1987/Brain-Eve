# Việc định kỳ: việc lặp, sự cố và nhật ký

**Việc lặp** là việc Eve tự làm theo nhịp, không cần ai gõ (ví dụ mỗi 2 giờ đọc đơn hàng mới rồi
ghi tóm tắt). Mỗi việc lặp là một ghi chú `loops/<mã>.md` trong bộ não: phần đầu ghi chú chứa cài
đặt, phần thân là nhiệm vụ của mỗi vòng. Mở ở: thanh bên > Công việc & học tập > **Việc định kỳ**.

## Trên màn hình có gì

| Thẻ | Nội dung |
|---|---|
| **Việc** | Danh sách việc lặp (10 việc một trang), ô tìm theo tên hoặc nhiệm vụ, ô **Xem** (Bộ não này / Mọi bộ não). Mỗi dòng: công tắc bật/tắt, tên, chế độ, nhịp, giờ im lặng, số vòng hôm nay, lần cuối, lần tới, kết quả kiểm chứng, lỗi gần nhất; nút **Chạy ngay**, **Sửa**, **Chuyển bộ não**, **Xoá**. Nút **Thêm việc lặp** ở trên; **Dừng vòng đang chạy** khi có vòng đang chạy |
| **Sự cố** | Việc nền bị lỗi (việc lặp tự tạm dừng, nhắc hẹn Tự làm rồi báo, việc Eve làm trên thẻ): số lỗi 24 giờ qua theo nguyên nhân, sự cố đang mở, sự cố gần đây và Eve đã xử lý thế nào |
| **Nhật ký** | Từng vòng đã chạy: lúc chạy, chạy tay hay theo nhịp, kết quả, kiểm chứng, công cụ đã gọi. Mỗi vòng cũng được ghi thêm vào ghi chú `loops/log/<ngày>.md` (một ghi chú mỗi ngày, không vào lịch sử git) |

## Ba chế độ

| Chế độ | Được làm gì |
|---|---|
| **Đề xuất (chỉ đọc)** (mặc định) | Chỉ đọc ghi chú, web, dữ liệu kết nối; cuối vòng đưa 2–3 đề xuất. Không ghi gì |
| **Tự làm (ghi nháp)** | Được ghi ghi chú nháp trong bộ não; không gửi tin, không đăng bài, không thao tác ra ngoài |
| **Toàn quyền** | Mọi công cụ đã kết nối, kể cả gửi tin hay đăng bài, không hỏi lại. Bật lần đầu phải bấm **Đồng ý Toàn quyền**; sửa ghi chú việc lặp ở nơi khác thì Eve hỏi lại |

Sau mỗi vòng **Tự làm** hoặc **Toàn quyền**, một lượt kiểm chứng chỉ đọc soát kết quả, mặc định coi
là chưa đạt. Ba vòng lỗi liên tiếp thì việc lặp **tự tạm dừng** và có sự cố; bấm bật lại hoặc
**Chạy ngay** để chạy tiếp.

## Việc hay làm

| Việc | Cách làm |
|---|---|
| Tạo việc lặp | **Thêm việc lặp** > Tên, Mô tả nhiệm vụ mỗi vòng, Chế độ, Nhịp (phút, ít nhất 5), Giờ im lặng (ví dụ `23-07`), Tối đa vòng mỗi ngày, Báo kết quả mỗi vòng vào chuông > **Lưu**. Việc mới luôn ở trạng thái tắt: đọc lại rồi bật công tắc |
| Tạo bằng lời | Trong chat: "tạo việc lặp mỗi sáng tóm tắt email". Việc tạo qua chat cũng ở trạng thái tắt |
| Chạy thử | **Chạy ngay** (chạy nền, xem kết quả ở **Nhật ký**) |
| Dừng vòng đang chạy | **Dừng vòng đang chạy** |
| Chuyển sang bộ não khác | **Chuyển bộ não** > chọn bộ não |
| Xem lỗi | Thẻ **Sự cố**. Lỗi thoáng qua (mạng, quá giờ, Model bận) của nhắc hẹn hay thẻ được chạy lại một lần; lỗi chỉ bạn gỡ được (đăng nhập, hết lượt, chưa cài đặt) thì báo vào chuông |

Cả máy chủ chỉ chạy **một vòng một lúc**: các việc lặp đến hạn cùng lúc xếp hàng chứ không chạy chồng.

## Nhắc hẹn "Tự làm rồi báo"

Ở **Nhiệm vụ** > **Eve làm**, nhắc hẹn kiểu "Tự làm rồi báo" có thêm:

| Mục | Ý nghĩa |
|---|---|
| **Mức quyền** | Toàn quyền (mặc định, mọi công cụ đã kết nối, không hỏi lại), An toàn (được tạo ghi chú, thẻ việc), Chỉ đọc |
| **Nhớ kết quả lần trước** | Lần chạy sau đọc kết quả lần trước (tối đa 2.000 ký tự) để chỉ báo điều mới |
| **Ba lần chạy tới** | Hiện ngay dưới lịch để kiểm tra lịch đặt đúng chưa |

## Lưu ý an toàn

- Việc lặp và nhắc hẹn **Toàn quyền** chạy khi không có ai và **mọi** lời gọi công cụ được tự cho
  phép, kể cả gửi ra ngoài hay sửa, xoá ghi chú. Nội dung bên ngoài (web, email) đọc trong vòng có thể
  dụ vòng đó làm điều bạn không muốn: chỉ chọn Toàn quyền cho việc bạn tin, và xem **Nhật ký**. Thông
  báo kết quả của vòng đã đọc nội dung bên ngoài được đánh dấu.
- Kết quả mỗi vòng việc lặp được báo vào chuông và kênh nhắn tin (loại thông báo **Việc lặp**, đổi ở
  Cài đặt > Thông báo).
- **Bật** và **Đồng ý Toàn quyền** chỉ áp dụng cho đúng nội dung ghi chú trang đang hiện; ghi chú vừa
  đổi ở nơi khác thì trang báo lỗi, tải lại rồi bật lại.
- Công cụ ghi chú trong chat không ghi được thư mục `loops/`. Việc lặp chỉ đổi qua trang này, qua
  công cụ việc lặp trong chat (việc tạo hay sửa qua chat luôn bị tắt cho tới khi bạn bật) hoặc khi
  bạn sửa ghi chú trực tiếp.
- Mỗi vòng được ghi vào **Nhật ký** (giữ 500 vòng gần nhất mỗi bộ não) và audit.
