# Cuộc họp: ghi âm và lưu trữ

Ghi âm cuộc họp trực tiếp trong Eve hoặc tải lên tệp đã ghi sẵn, giữ riêng theo từng dự án. Mở ở: thanh
bên > Công việc > **Cuộc họp**. Trên điện thoại: **Thêm > Cuộc họp**.

## Trên màn hình có gì

| Phần | Nội dung |
|---|---|
| **Cuộc họp** | Danh sách cuộc họp mới nhất trước: tên, giờ, thời lượng, nơi lưu, trạng thái. Lọc theo Tất cả, Họp chung hoặc từng dự án. **Thùng rác** giữ cuộc họp đã xoá trong 30 ngày |
| **Thành viên** | Danh bạ người dự dùng chung: họ tên, vai trò, email, dự án. Thành viên không cần tài khoản Eve |
| Thẻ **Cuộc họp** trong một dự án | Chỉ các cuộc họp của dự án đó; bấm **Ghi cuộc họp** ở đây thì nơi lưu chọn sẵn dự án |

## Ghi một cuộc họp

1. Bấm **Ghi cuộc họp**, đặt tên, chọn **Họp chung** hoặc **Một dự án**, loại họp, người dự.
2. Đọc câu thông báo cho mọi người, đánh dấu ô xác nhận đã đồng ý. Chưa đánh dấu thì chưa ghi được.
3. Bấm **Bắt đầu ghi**, cho phép dùng micro khi trình duyệt hỏi.
4. Trong lúc họp, bấm **Quan trọng**, **Quyết định** hoặc **Việc cần làm** để đánh dấu đoạn đáng chú ý.
5. Bấm **Kết thúc họp**. Eve ghép ghi âm rồi lưu; có thể đóng trang.

Mở trang khác của Eve thì vẫn ghi tiếp. Trên điện thoại, để máy giữa bàn, giữ màn hình sáng.

## Khi có sự cố

| Tình huống | Eve làm gì |
|---|---|
| Mất mạng | Vẫn ghi; các đoạn chờ được giữ trên máy, tự gửi khi có mạng |
| Lỡ đóng trang | Mở lại cuộc họp, bấm **Ghi tiếp** hoặc **Kết thúc họp**. Có thể mất vài giây cuối |
| Có cuộc gọi đến, rút micro | Trang báo micro không còn tiếng; bấm **Ghi tiếp** khi micro dùng lại được |
| Đang tải tệp thì đứt | Mở lại cuộc họp, bấm **Chọn lại tệp** với đúng tệp đó; Eve chỉ gửi phần thiếu |
| Máy chủ hết dung lượng | Đang ghi thì đoạn mới giữ trên máy; cuộc họp mới bị từ chối cho tới khi có chỗ trống |
| "Chưa đọc được" | Trang cuộc họp nêu lý do, có nút **Thử lại** khi thử lại có ích |

## Tải tệp có sẵn

Nhận M4A, MP3, WAV, OGG, FLAC, AAC, AMR, WebM, MP4. Mặc định dài tối đa 180 phút, lớn tối đa 600 MB
([đổi trong `.env`](../ops/van-hanh.md)).

## Ghi âm được giữ thế nào

- Ghi âm mã hoá trên máy chủ, **tự xoá sau 30 ngày**. Bấm **Giữ lại** để không tự xoá.
- Ghi âm **không có trong bản sao lưu**. Khôi phục từ bản sao lưu thì có lại thông tin cuộc họp, không có âm thanh.
- **Chuyển nơi lưu** chuyển cả ghi âm; nơi cũ không giữ bản sao. Chuyển từ một dự án sang Họp chung thì trợ lý
  của mọi dự án đều đọc được.
- Xoá thành viên khỏi danh bạ: email bị xoá, cuộc họp cũ vẫn giữ tên và vai trò.
- Ghi âm cần mở Eve bằng địa chỉ `https://`.

Quyết định thiết kế: [ADR 0027](../adr/0027-ghi-am-cuoc-hop.md).
