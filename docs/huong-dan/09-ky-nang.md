# Kỹ năng

Kỹ năng là một trang hướng dẫn cách làm một việc theo ý bạn (vd "Viết báo cáo tuần", "Soạn email
xin nghỉ"). Eve đọc tên và mô tả của mọi kỹ năng đang bật, chọn kỹ năng hợp với câu hỏi rồi nạp
nội dung khi cần. Mở ở: thanh bên > Công việc & học tập > **Kỹ năng**.

## Trên màn hình có gì

| Phần | Nội dung |
|---|---|
| Thanh trên | Ô **Tìm kỹ năng**, số kỹ năng đang bật, **Tạo bằng lời**, **Nhập từ tệp**, **Thêm kỹ năng** |
| Cột nhóm bên trái | **Tất cả** rồi từng nhóm theo thứ tự chữ cái, kèm số kỹ năng; bấm một nhóm để lọc |
| Danh sách | Kỹ năng xếp theo nhóm. Mỗi dòng: tên, mã (`slug`), mô tả, nhãn **Hệ thống** (đi kèm Eve), "đã dùng N lần, gần nhất …" hoặc "chưa thấy dùng" (chưa dùng lần nào sau 30 ngày; chỉ để tham khảo, Eve không tự tắt) |
| Nút trên mỗi dòng | Công tắc bật/tắt, **Sửa** (kỹ năng của bộ não) hoặc **Tạo bản sao để sửa** (kỹ năng hệ thống), **Xuất .zip** và **Xoá** (chỉ kỹ năng của bộ não). Dòng **Kiểm tra bảo mật mã nguồn** có thêm nút khiên **Mã cần kiểm tra** (chỉ chủ), xem [14-kiem-tra-bao-mat.md](14-kiem-tra-bao-mat.md) |

## Việc hay làm

| Việc | Cách làm |
|---|---|
| Thêm kỹ năng | **Thêm kỹ năng** > điền Tên, Nhóm, Mô tả, Nội dung > **Lưu** |
| Nhờ Eve viết kỹ năng | **Tạo bằng lời**: mở trò chuyện, tả việc cần làm; Eve viết và lưu kỹ năng mới (dòng "Đã tạo kỹ năng «…»" có **Hoàn tác**) |
| Tắt một kỹ năng | Gạt công tắc. Kỹ năng tắt không được gợi ý, không được nạp |
| Sửa kỹ năng hệ thống | **Tạo bản sao để sửa**: Eve chép vào bộ não và mở bản sao; tắt bản gốc nếu không muốn dùng nữa |
| Nhập kỹ năng | **Nhập từ tệp** > chọn `.zip`, `.skill` hoặc `SKILL.md` > xem trước > **Thêm vào bộ não**. Nếu bộ não đã có kỹ năng cùng tên, tích ô ghi đè để thay bản cũ (công tắc bật/tắt giữ nguyên), bỏ tích để thêm thành kỹ năng mới |
| Xoá kỹ năng | **Xoá**, rồi xác nhận "Xoá kỹ năng «…»?" (như mẫu). Lỡ xoá: mở lịch sử ghi chú của bộ não để lấy lại |

## Cải tiến một kỹ năng

Nút **Cải tiến** (bình thí nghiệm) có trên kỹ năng của bộ não, không có trên kỹ năng hệ thống.

1. **Cải tiến** > ô **Ví dụ (examples.json)**: dán danh sách JSON 13-40 ví dụ, mỗi ví dụ có
   `prompt` (đề bài đủ dữ kiện) và `expected` (kết quả đúng, chữ hoặc JSON); thêm `family` để gom
   các ví dụ giống nhau > **Lưu ví dụ**. Cũng có thể nhờ Eve viết tệp `skills/<mã>/examples.json`
   trong trò chuyện.
2. Hộp thoại báo số ví dụ để sửa, số ví dụ niêm phong và số lượt Model ước tính.
   **Chạy cải tiến** > xác nhận.
3. Eve viết vài bản mới của phần Nội dung (tên, mô tả giữ nguyên), chạy chữ thuần (không công cụ),
   chấm bằng mã trên ví dụ niêm phong. Có thể đóng hộp thoại; **Dừng** để huỷ.
4. Kết quả: **Tốt hơn** (có nút **Xem bản mới** và **Áp dụng**), **Chưa rõ hơn**, **Kém hơn** hay
   **Làm hỏng ví dụ đang đúng** (giữ bản cũ). Áp dụng xong vẫn **Hoàn tác** được.

Bạn sửa kỹ năng trong lúc chạy thì không áp dụng được nữa (Eve chỉ áp dụng lên đúng bản đã chấm).
Mỗi bộ não chạy một lần cải tiến một lúc. Bộ ví dụ niêm phong đã dùng để chấm thì lần sau không
thể cho kết quả "Tốt hơn" nữa: thêm ví dụ mới (họ `family` mới) trước khi chạy lại.

## Viết mô tả thế nào

- Tối đa 1.024 ký tự. Nói thẳng kỹ năng làm gì và khi nào dùng, vd "Tóm tắt biên bản họp thành
  danh sách việc cần làm, người phụ trách, hạn."
- Không mở đầu bằng cụm sáo rỗng như "Kích hoạt khi…": Eve từ chối mô tả kiểu này.
- Ví dụ câu hỏi và các bước làm đưa vào Nội dung, mục `## Khi nào dùng` và `## Cách làm`.

## Lưu ý an toàn

- Nhập kỹ năng lấy tệp chữ (`.md`, `.txt`, `.json`, `.yaml`, `.csv`, `.toml`) và tập lệnh (`.py`,
  `.js`, `.cjs`, `.mjs`, `.sh`); tệp khác (chương trình, ảnh, tệp ẩn) bị bỏ và được liệt kê ở bước
  xem trước. Tập lệnh của kỹ năng chỉ chạy trong hộp cát không có mạng, không bao giờ trên máy chủ
  (xem [14-kiem-tra-bao-mat.md](14-kiem-tra-bao-mat.md#hộp-cát)). Đọc kỹ nội dung kỹ năng lạ
  trước khi thêm: kỹ năng là lời dặn Eve làm theo.
- Mỗi thay đổi là một lần lưu (commit) trong Second Brain, xem lại được ở lịch sử ghi chú.
- Kỹ năng nằm ở thư mục `skills/<mã>/SKILL.md` của bộ não; kỹ năng hệ thống (nhóm Hệ thống) đi
  kèm Eve, không sửa trực tiếp được.
