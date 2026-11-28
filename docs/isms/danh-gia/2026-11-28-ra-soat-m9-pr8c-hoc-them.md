# Rà soát bảo mật độc lập M9 PR8c: "Học thêm" có danh sách chọn (28/11/2026)

- Phạm vi: EVE-088 (M9 PR8c, ghi chú C1 của bảng giữ/bỏ PR8b) trên nhánh
  `claude/project-thread-6h8u1y`, so với `eve-dev` tại `3292ee7`: `eve.learning` (`service`:
  `preview`, `_hold`, `keep`, `cancel_preview`, `_close_review`, `pending`, `_start_run`,
  `reset_stale_runs`; `routes`: 3 đường API mới), giao diện `web/src/features/learning/`
  (`ChatMemories.tsx`, `LearnPicker.tsx`, `dialog.ts`, `ReviewTab.tsx`) và `web/src/learningApi.ts`.
- Căn cứ: ISO/IEC 27001:2022 A.5.15 (kiểm soát truy cập), A.8.10 (xoá thông tin), A.8.12 (ngăn rò
  rỉ dữ liệu), A.8.15 (ghi nhật ký), A.8.28 (lập trình an toàn).
- Cách làm: một tác tử riêng, chỉ đọc, rà theo các đường tấn công: chọn hộ hoặc đóng hộ danh sách
  của người khác, đoán mã danh sách, CSRF, giá trị `chosen` lạ, tranh chấp giữa ghi nhớ, đóng, hết
  hạn, hỏi lại và tự học nền, khởi động lại máy chủ, dữ liệu cá nhân nằm lại trong bộ nhớ, dấu mốc
  đã đọc bị đẩy sai, XSS, bẫy phím và thao tác ghi điều chủ không thấy. Tác tử viết thêm bài thử
  ngoài kho để xác nhận F1 đến F5.

## Kết quả

Không có phát hiện mức cao. 1 mức trung bình, 6 mức thấp, 7 ghi chú. Đã sửa 12 điểm trong PR này,
2 điểm ghi nhận theo quyết định của chủ dự án.

| Mã | Mức | Nhận xét | Xử lý |
|---|---|---|---|
| F1 | Trung bình | Ghi nhớ lỗi (kho git, tên tệp, ổ đầy, tắt máy giữa chừng) làm lượt chạy thành `error`, dấu mốc không đổi; 30 phút sau tự học nền đọc lại và **tự ghi mọi gợi ý, cả mục chủ không tích** | Đã sửa: lỗi trước khi ghi được mục nào thì lượt chạy là `unsaved` ("Chưa ghi được"); `pending()` không bao giờ tự thử lại cuộc có lượt cuối `unsaved`, chủ bấm Học thêm lại để chọn và ghi. Bài thử `test_a_failed_write_keeps_the_owners_choice` |
| F2 | Thấp | Ghi nhớ không kiểm tra lại cuộc trò chuyện: cuộc bị chuyển vào dự án sau khi hiện danh sách vẫn ghi vào trí nhớ chung của Bộ não (trái vòng 5, W2); không kiểm tra lại kho là git (LRN-01) | Đã sửa: `keep` kiểm tra lại cuộc còn, chưa vào dự án và kho là git; không đạt thì đóng danh sách (`not_learnable` hoặc `no_vault`), không ghi gì |
| F3 | Thấp | Ghi nhớ sát hạn 15 phút: lượt chạy giữ `started_at` cũ nên kiểm tra lượt treo coi là treo, đánh dấu `interrupted` giữa lúc đang ghi và cho phép lượt thứ hai chạy song song | Đã sửa: chuyển sang `running` thì đặt lại `started_at` |
| F4 | Thấp | Khởi động lại máy chủ: danh sách mất nhưng hàng `review` còn, Học thêm báo "đang học" tới 15 phút | Đã sửa: hàng `review` không có danh sách trong bộ nhớ của tiến trình này được đóng là `expired` ngay khi có lượt mới |
| F5 | Thấp | Danh sách hết hạn chỉ được xoá khỏi bộ nhớ bởi vòng tự học nền; Bộ não tạm dừng không chạy vòng này nên nội dung trò chuyện nằm lại trong RAM | Đã sửa: mọi lần dùng danh sách (hiện, ghi, đóng, tra cứu) đều xoá danh sách quá 15 phút; kèm kiểm tra F2 khi ghi |
| F6 | Thấp | Đóng (hoặc bấm nhầm ra ngoài hộp) để nguyên cuộc trò chuyện, sau đó tự học nền ghi mọi gợi ý; câu báo "Eve chưa ghi gì" dễ hiểu là đã bỏ | Đã sửa: câu báo nói rõ "Đoạn này vẫn được tự học như thường sau đó"; bấm ra ngoài hộp không đóng hộp. Hành vi Đóng giữ theo câu hỏi 3 (chủ chọn A) |
| F7 | Thấp | Mục Cao/Vừa tích sẵn; danh sách dài phải cuộn, chủ có thể ghi mục chưa từng xem | Ghi nhận: chủ dự án chọn tích sẵn Cao/Vừa (câu hỏi 2) và hiện tóm tắt kèm "Xem đủ" (bảng PR8c, L3). Giảm thiểu: số mục đã tích hiện trên nút Ghi nhớ, mặc định tối đa 5 gợi ý mỗi lần, mục Chỉ dẫn vẫn phải duyệt; ghi vào R79 |
| F8 | Thấp/Ghi chú | Danh sách không được đóng khi: rời cuộc trong lúc Eve đang đọc, đóng hoặc tải lại tab, cuộc bị chuyển vào dự án | Đã sửa: hủy ngay nếu kết quả về sau khi rời; `pagehide` gửi lệnh đóng `keepalive`; cuộc vào dự án thì đóng danh sách |
| F9 | Ghi chú | Đóng, hết hạn, bị thay không có sự kiện kiểm toán; hai sự kiện không nối được với nhau | Đã sửa: `learning.preview.close` kèm `reason` và số gợi ý; `learning.preview` và `learning.extract` kèm mã lượt chạy `run` |
| F10 | Ghi chú | `keep` thêm và xoá cuộc trong `_running` mà không kiểm tra lượt khác đang giữ | Đã sửa: cuộc đang có lượt khác thì trả `busy`, danh sách vẫn mở |
| F11 | Ghi chú | 15 phút tính từ lúc bắt đầu lượt (trước khi gọi mô hình); `_hold` có thể hồi sinh hàng đã bị đóng | Đã sửa: 15 phút tính từ lúc hiện danh sách; chỉ chuyển sang `review` khi hàng còn `running`, nếu không trả lỗi `interrupted` |
| F12 | Ghi chú | Hộp thoại đọc lại phần tử mở hộp khi `onClose` đổi nên tiêu điểm rơi về trang; khi mọi nút bị khoá, Tab thoát khỏi hộp | Đã sửa: đọc phần tử mở hộp một lần, `onClose` giữ trong ref; khi không còn nút nào bấm được thì Tab giữ tiêu điểm trên hộp |
| F13 | Ghi chú | API cũ `POST /api/learning/extract/{id}` vẫn ghi thẳng, không qua danh sách | Ghi nhận: chỉ dùng qua API (cần phiên chủ và CSRF), giao diện không dùng; ghi vào `docs/ops/tu-hoc.md` |
| F14 | Ghi chú | Lệnh đóng danh sách không kiểm tra chủ cuộc trò chuyện; danh sách gắn tên đăng nhập, không gắn mã người dùng | Đã sửa phần kiểm tra chủ cuộc khi đóng; gắn theo tên đăng nhập giữ nguyên cho v0 một chủ |

Đã kiểm tra, không thấy vấn đề: cả 3 đường API cần phiên (chưa đăng nhập trả 401 trước khi đọc
đường dẫn hoặc thân) và mã CSRF với POST/DELETE; hiện danh sách kiểm tra chủ cuộc trò chuyện trước
khi gọi mô hình; mã danh sách `token_urlsafe(16)` (128 bit), kiểm tra bằng regex 22 ký tự; mã lỗi
410/404/422 chỉ phân biệt được khi đã có mã hợp lệ; `chosen` kiểu chặt (số thực, null, mảng lồng,
số rất lớn, chuỗi, bool đều 422), trùng được gộp, số ngoài danh sách trả 422 và không làm mất danh
sách; ghi hai lần, ghi và đóng, ghi và hết hạn chỉ một bên thắng (lấy ra trong khoá và `UPDATE ...
WHERE status='review'`); hỏi lại thay danh sách cũ; tự học nền bỏ qua cuộc đang `review`; dấu mốc
chỉ tiến với `ok`, `empty`, `partial`; bộ lọc "đã quên" và trùng chạy cả lúc hiện và lúc ghi; mục
Chỉ dẫn vẫn qua đề xuất, chạy thử và duyệt; kiểm toán và nhật ký chỉ ghi số, mã lỗi, mã cuộc; phản
hồi API `Cache-Control: no-store`; không có `dangerouslySetInnerHTML`, chữ hiển thị là nút văn bản
React, `extract._clean` bỏ ký tự điều khiển và đảo chiều.

## Kiểm thử

- `pytest`: 1371 đạt, độ phủ 93%; thêm 7 ca trong `tests/test_learning_pr8c.py` cho F1, F2, F3, F4, F5/F9,
  F10, F11.
- `vitest`: 326 đạt (thêm ca gập gợi ý dài, bấm ra ngoài hộp, `pagehide`, câu báo `unsaved`).
- Playwright E2E: 26/26.
- `ruff`, `mypy`, `eslint`, `tsc`: sạch.
