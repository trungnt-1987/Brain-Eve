---
name: Rà soát wiki
description: "Kiểm tra sức khoẻ của wiki trong bộ não: trang mồ côi, liên kết hỏng, nguồn chưa xử lý, trang trùng chủ đề, thông tin mâu thuẫn; báo danh sách và đề xuất sửa. Dùng khi chủ nói \"rà soát wiki\", \"dọn wiki\", \"lint wiki\", \"kiểm tra bộ não\"."
group: Hệ thống
---
# Rà soát wiki

## Khi nào dùng
- Định kỳ, hoặc khi chủ thấy wiki rối, trùng lặp.

## Các bước
1. `eve_wiki` `action: "map"` lấy danh sách trang và nguồn.
2. Kiểm tra:
   - nguồn có `status: unprocessed` (chưa rút ý);
   - trang wiki không có liên kết nào trỏ tới (mồ côi);
   - liên kết `[[...]]` trỏ tới trang không tồn tại;
   - hai trang cùng chủ đề (tên hoặc nội dung gần giống);
   - thông tin mâu thuẫn giữa các trang (số liệu, ngày tháng khác nhau).
3. Báo cáo theo bảng: vấn đề, trang, đề xuất sửa.
4. Chỉ sửa khi chủ đồng ý; sửa bằng `wiki_write`, không xoá trang.
