# Tệp tin

Trang **Tệp tin** (thanh bên, ngay dưới **Second Brain**) cho xem và quản lý **mọi tệp** trong bộ não
đang mở, không chỉ ghi chú Markdown: ảnh, PDF, tệp chữ, tệp đính kèm của dự án. Chỉ chủ dùng được
trang này. Gốc của trang là thư mục bộ não; không đi ra ngoài được.

## Trên màn hình có gì

| Phần | Nội dung |
|---|---|
| Ô tìm | **Tên** hoặc **Nội dung** (tìm không dấu; nội dung chỉ trong tệp chữ tới 1 MB, từ 2 ký tự) |
| Thanh đường dẫn | Bấm từng cấp để quay lại; **Lên** một cấp |
| Nút trên cùng | **+ Thư mục**, **+ Tệp**, **Tải lên** (chọn nhiều tệp), **Tải thư mục** (tệp `.zip`), **Tải lại** |
| Mỗi dòng | Tên, cỡ, ngày sửa; **Tải về**, **Zip** (thư mục), **Đổi tên**, **Xoá**; ghi chú `.md` có **Mở ghi chú** |
| Khung xem | Tệp chữ: ô sửa, **Lưu** (`Ctrl` + `S`); ảnh: xem tại chỗ; PDF: **Mở PDF trong tab mới**; loại khác: **Tải về** |

## Việc hay làm

| Việc | Cách làm |
|---|---|
| Sửa một tệp chữ | Bấm tệp > sửa > **Lưu**. Rời tệp đang sửa thì Eve tự lưu |
| Hai nơi cùng sửa | Eve báo tệp đã đổi ở nơi khác và không ghi đè; bấm **Tải lại tệp** rồi sửa lại |
| Tải lên | **Tải lên** > chọn tệp. Trùng tên thì Eve thêm `_1`, `_2`. Tối đa 100 MB một tệp (đổi bằng `EVE_FILES_MAX_UPLOAD_MB`, tối đa 500) |
| Tải cả thư mục | **Tải thư mục** hoặc **Zip** trên dòng thư mục. Trên 200 MB Eve hỏi trước; quá 2 GB hoặc 20.000 tệp thì từ chối |
| Xoá nhầm | Ngay sau khi xoá bấm **Hoàn tác** (tệp nằm trong lịch sử git của bộ não). Tệp không vào git, như tệp đính kèm của dự án, xoá là mất: Eve hỏi xác nhận trước |
| Tìm lại vị trí một kết quả tìm | Bấm **Vị trí** trên dòng kết quả |

## Lưu ý

- Mỗi thay đổi (tạo, sửa, tải lên, đổi tên, xoá) là một lần ghi trong lịch sử git của bộ não, trừ
  vùng không vào git như tệp đính kèm của dự án.
- Tệp và thư mục ẩn (bắt đầu bằng dấu chấm, ví dụ `.git`, `.obsidian`) và liên kết tượng trưng không
  hiện và không mở được.
- Tệp tải về luôn được tải xuống, không chạy trong trình duyệt; ảnh (cả SVG) xem tại chỗ trong khung
  bị khoá (không chạy mã); PDF mở ở tab mới.
