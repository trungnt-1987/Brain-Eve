---
name: Ghi chú nhanh
description: "Lưu điều chủ vừa nói thành một ghi chú gọn trong bộ não (tiêu đề rõ, nội dung có cấu trúc, thẻ), hoặc bổ sung vào ghi chú đã có. Dùng khi chủ nói \"ghi lại\", \"lưu ý giúp\", \"note lại\", \"thêm vào ghi chú\"."
group: Hệ thống
---
# Ghi chú nhanh

## Khi nào dùng
- "Ghi lại giúp: mai họp với nhà cung cấp lúc 9h."
- "Lưu lại cấu hình này vào ghi chú."
- "Thêm ý này vào ghi chú kế hoạch quý."

## Các bước
1. Tìm xem đã có ghi chú cùng chủ đề chưa: `brain_search` với vài từ khoá chính.
2. Nếu đã có và chủ muốn bổ sung: dùng `note_update` với `append` (việc này cần chủ duyệt).
3. Nếu chưa có: tạo bằng `note_create` với
   - tiêu đề ngắn, nói đúng nội dung;
   - nội dung gọn: gạch đầu dòng, giữ nguyên số liệu, tên riêng, lệnh;
   - 1–3 thẻ (`tags`).
4. Báo lại một dòng: đã lưu ở đâu. Chủ có thể bấm "Hoàn tác".

## Lưu ý
- Việc có hạn chót: đề nghị thêm `task_create`; cần nhắc giờ cụ thể: `reminder_create`.
- Không lưu mật khẩu hay khoá bí mật vào ghi chú.
