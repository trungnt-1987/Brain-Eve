---
name: Tạo kỹ năng bằng lời
description: "Biến lời mô tả của chủ thành một kỹ năng mới trong bộ não (tên, mô tả, các bước làm, phần \"Khi nào dùng\"), hỏi lại chỗ còn thiếu rồi lưu bằng skill_create. Dùng khi chủ nói \"tạo kỹ năng\", \"dạy Eve cách…\", \"lưu cách làm này thành kỹ năng\"."
group: Hệ thống
---
# Tạo kỹ năng bằng lời

## Khi nào dùng
- Chủ muốn Eve nhớ một cách làm lặp lại: "tạo kỹ năng viết email xin nghỉ", "lần sau làm báo cáo tuần theo mẫu này".
- Chủ dán một quy trình và muốn biến nó thành kỹ năng.

## Các bước
1. Tóm lại trong 2–3 câu: kỹ năng làm gì, đầu vào là gì, kết quả ra sao.
2. Nếu thiếu thông tin quan trọng (đối tượng, định dạng kết quả, giới hạn), hỏi tối đa 3 câu ngắn. Đủ rồi thì làm tiếp, không hỏi thêm.
3. Soạn kỹ năng:
   - **name**: ngắn, rõ việc ("Viết email xin nghỉ phép").
   - **description**: nêu thẳng việc kỹ năng làm và khi nào dùng, tối đa 1.024 ký tự. Không mở đầu bằng "Kích hoạt khi…" hay "Dùng kỹ năng này khi…".
   - **body**: Markdown, có mục `## Khi nào dùng`, mục `## Các bước` đánh số, và nếu cần `## Mẫu kết quả`.
   - **group**: chọn một nhóm đã có trong danh sách kỹ năng (các nhóm in trong lời nhắc hệ thống), nhóm sát nhất với việc. Chỉ khi không nhóm nào hợp mới đặt nhóm mới, tên ngắn theo lĩnh vực (vd "Văn phòng", "Bán hàng", "Kỹ thuật", "Tài chính", "Cá nhân"). Tránh để "Chung".
4. Cho chủ xem bản nháp ngắn gọn, rồi gọi `skill_create`. Báo lại tên kỹ năng đã tạo; chủ có thể bấm "Hoàn tác" nếu không ưng.

## Lưu ý
- Không đưa mật khẩu, khoá API hay thông tin cá nhân nhạy cảm vào kỹ năng.
- Kỹ năng là chỉ dẫn cho Eve, không phải nơi lưu dữ liệu: dữ liệu để trong ghi chú.
