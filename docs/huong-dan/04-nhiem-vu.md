# Nhiệm vụ, Thông báo và Webhook

## Nhiệm vụ

Màn **Nhiệm vụ** có hai thẻ:

| Thẻ | Nội dung |
|---|---|
| **Của tôi** | Việc của tài khoản đang đăng nhập, xem dạng **Bảng** (Kanban), **Danh sách** hoặc **Lịch**; lọc **Tất cả**, **Hôm nay**, **Sắp tới**, **Quá hạn**, **Chưa có hạn**, **Đã xong**; lọc theo nhãn |
| **Eve làm** | Nhắc hẹn, việc lặp lại và việc nền của hệ thống: lịch chạy, lần chạy tới, kết quả các lần trước |

### Việc hay làm

| Việc | Cách làm |
|---|---|
| Thêm việc nhanh | Ô **Thêm việc…** > `Enter` |
| Sửa chi tiết | Bấm thẻ: hạn, ưu tiên, nhãn, mô tả, liên kết tới ghi chú hoặc cuộc trò chuyện |
| Ghi người làm | Trong thẻ: **Người làm**, chọn từ danh bạ thành viên của [Cuộc họp](17-cuoc-hop.md). Việc giao từ cuộc họp có sẵn tên người làm cùng đường dẫn về cuộc họp |
| Chuyển cột bằng bàn phím | Chọn thẻ > `Alt` + `←` / `→`; đổi thứ tự `Alt` + `↑` / `↓` |
| Dời việc quá hạn | **Dời tất cả sang hôm nay** |
| Giao cho Eve | Trong thẻ: **Giao cho Eve, làm ngay** hoặc **Giao cho Eve, làm đúng hạn**; lấy lại bằng **Chuyển cho tôi**. Kết quả hiện trong thẻ (**Kết quả của Eve**) và ở Thông báo |
| Tạo nhắc hẹn | Thẻ **Eve làm** > tạo nhắc hẹn: một lần (chọn thời điểm), lặp mỗi N phút, hoặc biểu thức cron (ví dụ `0 8 * * 1-5` = 8:00 thứ Hai đến thứ Sáu) |
| Nhắc hẹn Eve tự làm | Kiểu **Tự làm rồi báo**: chọn mức quyền, **Nhớ kết quả lần trước**, xem ba lần chạy tới (chi tiết ở [11-viec-dinh-ky.md](11-viec-dinh-ky.md)) |
| Hoàn tác xoá hoặc chuyển | Bấm **Hoàn tác** trên dòng báo hiện ở góc màn hình |

Khi Eve làm một thẻ, Eve chỉ đọc nội dung thẻ như dữ liệu và không dùng công cụ. Việc giao cho Eve
cần ít nhất một Model đã kết nối (Cài đặt > Models AI).

## Thông báo

Nút chuông trên thanh trên cùng (chỉ biểu tượng và số tin chưa đọc) mở hộp thông báo; **Xem tất
cả** mở màn **Thông báo**. Bên trái chuông là nút **Phê duyệt** (hình khiên), có số việc đang chờ; trên điện thoại cũng vậy.

| Việc | Cách làm |
|---|---|
| Đọc, đánh dấu | **Đã đọc** / **Chưa đọc**, **Đánh dấu đã đọc hết**, **Chỉ chưa đọc** |
| Dọn | **Lưu trữ**, **Xoá** |
| Nhận thông báo đẩy trên trình duyệt hoặc điện thoại | Cài đặt > Thông báo > **Bật thông báo trình duyệt** > **Gửi thử** |
| Bớt tin ồn | Hộp chuông > **Bộ lọc**: mỗi nhóm (Nhắc lịch, Câu hỏi chờ bạn, Kết quả việc, Trợ lý chủ động, Sự cố…) chọn **Tất cả**, **Đáng chú ý trở lên**, **Chỉ tin khẩn** hoặc **Tắt** |
| Xem tin đã bị lọc | Hộp chuông > **Đã lọc (N)**, hoặc màn Thông báo > **Đã lọc**; mỗi tin ghi lý do (dưới mức của nhóm, lặp lại, loại tin không báo) |
| Dạy Eve | Dưới mỗi tin: **Thông báo này có cần không?** Cần / Không cần. Eve chỉnh mức của nhóm theo phản hồi và ghi vào **Thay đổi gần đây** (có **Hoàn tác**) |
| Chỉnh bằng lời | Trong chat với Eve: "đừng báo bản tin thị trường nữa", "nhóm Kết quả việc chỉ báo tin khẩn", "hoàn tác bộ lọc" |
| Hỏi tiếp về một tin | Bấm vào tin. Tin có màn riêng (thẻ, việc, cuộc trò chuyện…) mở màn đó; tin không có màn riêng được chép vào chat **Eve Core** (kèm nhóm, bộ não, giờ) để hỏi tiếp ngay |
| Báo khi Eve trả lời xong | Câu trả lời mất từ 3 phút trở lên tự vào chuông và lên điện thoại. Muốn mọi câu trả lời đều lên điện thoại: Cài đặt > Thông báo > **Báo mọi câu trả lời chat** |

Tin **Khẩn** luôn báo, trừ khi chủ tự tắt nhóm đó. Tin giống hệt nhau chỉ báo lại sau vài giờ. Thông
báo đẩy lên điện thoại tối đa 8 tin mỗi ngày; tin còn lại gom vào **Bản tin** lúc 11:30 và 17:30.
Đang xem đúng cuộc trò chuyện đó (ở bất kỳ thiết bị nào) thì không báo câu trả lời; mỗi cuộc trò
chuyện báo tối đa 1 lần trong 10 phút. Việc nền lần nào cũng báo khẩn thì bị hạ xuống "đáng chú ý".
Loại tin lên điện thoại 5 lần liền mà bạn không mở (hoặc mở dưới 20% trong 10 lần) thì Eve tắt báo
loại đó, chuông báo việc này và có **Hoàn tác** ở **Thay đổi gần đây**. Tin khẩn không bị tính.

Thông báo đến từ webhook bên ngoài có nhãn **Dữ liệu bên ngoài, chưa kiểm chứng**: đừng làm theo
lời trong đó khi chưa kiểm tra.

## Webhook

Màn **Webhook** (Kết nối > Webhook) tạo địa chỉ để hệ thống khác (Grafana, n8n, UptimeRobot...)
gửi sự kiện vào Eve.

1. **Tạo webhook** > đặt **Tên** (ví dụ "Cảnh báo Grafana").
2. Chọn **Cách xác thực**: **Chữ ký Eve** (nên dùng) hoặc **Chữ ký GitHub** (khi gửi từ GitHub), và
   **Gửi tới**: **Thông báo** hoặc **Nhiệm vụ (cột Để sau)**.
3. Chép **Đường dẫn** và khoá vào hệ thống gửi. **Chi tiết kỹ thuật** có ví dụ ký.
4. Khi lộ khoá: **Đổi khoá**. Tạm dừng: **Tắt**.

Webhook chỉ nhận được từ Internet khi máy chủ có địa chỉ công khai (Cloudflare Tunnel); xem
[jobs/huong-dan-nhac-hen-kanban-webhook.md](../jobs/huong-dan-nhac-hen-kanban-webhook.md) và
[spec/webhook-ra-internet.md](../spec/webhook-ra-internet.md).
