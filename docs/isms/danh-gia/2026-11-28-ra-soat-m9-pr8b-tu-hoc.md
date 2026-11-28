# Rà soát bảo mật độc lập M9 PR8b: trang Tự học (28/11/2026)

- Phạm vi: EVE-088 (M9 PR8b, câu hỏi vòng 11 H1–H8) trên nhánh `claude/project-thread-6h8u1y`, so
  với `eve-dev` tại `faf096b`: `eve.learning` (`service`, `routes`, `sandbox`, `models`, migration
  Brain `0014_learning_settings`), `eve.jobs` (`inbox`, `module`: loại tin Tự học và Tóm tắt Tự
  học), `eve.core.notify`, `eve.state`, `eve.brains.transfer`, giao diện `web/src/features/learning/`,
  `web/src/features/tasks/UndoToasts.tsx`, bảng bên của Trò chuyện và liên kết `/chat?c=&m=`.
- Căn cứ: ISO/IEC 27001:2022 A.5.15 (kiểm soát truy cập), A.5.14 (chuyển giao thông tin), A.8.7
  (chống mã độc, dữ liệu từ bên ngoài), A.8.9 (quản lý cấu hình), A.8.12 (ngăn rò rỉ dữ liệu),
  A.8.15 (ghi nhật ký), A.8.28 (lập trình an toàn).
- Cách làm: một tác tử riêng, chỉ đọc, rà theo các đường tấn công: chữ từ trò chuyện (có thể đã đọc
  trang web hoặc kênh) đi ra màn hình khoá và Telegram/Zalo dưới tên Eve, tệp Brain nhập vào chọn
  thông số Tự học, giá trị lỗi làm hỏng trang hoặc lượt chạy, lệnh xoá bị mất, lỗi git trong bộ đệm
  ký ức đã xoá, tranh chấp khi tạo hàng cài đặt, khác biệt hiển thị sai số dòng, quyền và CSRF, XSS,
  chuyển hướng mở, chèn tham số git.

## Kết quả

Không có phát hiện mức cao. 2 mức trung bình và 5 mức thấp đã sửa trong PR này; 2 ghi chú.

| Mã | Mức | Nhận xét | Xử lý |
|---|---|---|---|
| F1 | Trung bình | Tin "đề xuất mới chờ duyệt" chép tiêu đề đề xuất (viết từ trò chuyện) vào nội dung, không đánh dấu không tin cậy; khi bật `EVE_PUSH_SHOW_BODY` và gửi ra Điện thoại/Kênh, một trang web đã đọc trong trò chuyện có thể hiện chữ lừa đảo dưới tên Eve | Đã sửa: loại `learning` và `learning_digest` thuộc `INBOX_ONLY_BODY`, điện thoại và kênh chỉ nhận tiêu đề chung; nội dung chỉ ở trang Thông báo. Sửa docstring và R77 |
| F2 | Trung bình | Nhập Brain mang theo bảng `learning_settings` không kiểm tra: độ tin cậy âm, số phút quá lớn hoặc chữ trong cột số làm lượt chạy lỗi hoặc trang Tự học trả 500 mà chủ không sửa được | Đã sửa: dọn dẹp khi nhập đưa 3 thông số, `digest_on`, `updated_*` về rỗng, giữ Tạm dừng (giá trị lạ = tạm dừng); `prefs()` bỏ qua số ngoài phạm vi hoặc sai kiểu (R78) |
| F3 | Thấp | Lệnh xoá chờ 8 giây chỉ gửi khi hết giờ hoặc rời màn hình; đóng hoặc tải lại tab làm mất lệnh, ký ức nhạy cảm vẫn ở kho | Đã sửa: `useUndo` gửi ngay khi trang ẩn (`visibilitychange`) hoặc đóng (`pagehide`); lệnh xoá ký ức dùng `fetch(..., {keepalive: true})` |
| F4 | Thấp | Bộ đệm ký ức đã xoá chỉ bắt `EveError`; lỗi git tạm thời bị nhớ mãi, bộ đệm không giới hạn, đọc git trong khoá ghi | Đã sửa: lỗi khác chỉ bỏ qua lượt này và thử lại lượt sau; bộ đệm dựng lại theo cửa sổ 200 hàng; đọc trước khi lấy khoá |
| F5 | Thấp | Tin Tóm tắt hằng ngày liệt kê tên điều đã nhớ; nếu chủ bật Điện thoại/Kênh và máy chủ bật `EVE_PUSH_SHOW_BODY`, dữ liệu cá nhân ra màn hình khoá | Đã sửa cùng F1 (`INBOX_ONLY_BODY`) |
| F6 | Thấp | Hai lần lưu cùng lúc (hoặc lưu trong lúc gửi Tóm tắt) cùng chèn hàng `id=1` gây lỗi 500; giá trị trước/sau của kiểm toán đọc ở hai phiên khác nhau | Đã sửa: một lệnh `INSERT ... ON CONFLICT DO NOTHING` mở lần ghi; trước/sau đọc trong cùng lần ghi; Tóm tắt kiểm tra lại `digest_on` sau khi giữ hàng |
| F7 | Thấp | Ghi chú hiện tại không có xuống dòng cuối thì difflib gộp dòng, hộp xác nhận đếm sai số dòng thêm/bớt | Đã sửa: `_diff_lines` cho mọi dòng kết thúc bằng xuống dòng trước khi so |
| F8 | Ghi chú | `GET /api/learning/memories?conversation_id=` không kiểm tra chủ cuộc trò chuyện (v0 một chủ nên chưa lộ) | Đã sửa luôn: cuộc không thuộc người gọi trả 404 |
| F9 | Ghi chú | Hạ migration `0014` mất công tắc Tạm dừng và `digest_on` | Ghi vào `docs/ops/tu-hoc.md` và bảng rollback của `van-hanh.md` |

Đã kiểm tra, không thấy vấn đề: phiên và CSRF của `PATCH /api/learning/settings`; thân PATCH kiểu
chặt (`extra="forbid"`, NaN, bool cho số, `"true"` cho công tắc đều bị từ chối); `conversation_id`
giới hạn 32 ký tự, truy vấn có tham số; `read_at` chuẩn hoá đường dẫn và kiểm tra sha; liên kết
thông báo và "Học từ" chỉ là đường nội bộ, id được mã hoá, `?c=` và `?m=` kiểm tra bằng regex; không
có `dangerouslySetInnerHTML` trong `features/learning`; chỉ dẫn học được vẫn cần chạy thử đạt và
hộp xác nhận; Tóm tắt không gửi hai lần; Tạm dừng chỉ dừng lượt tự chạy, Học ngay ghi kiểm toán
`learning.extract` dưới tên chủ.

## Kiểm thử

- `pytest`: 1354 đạt, độ phủ 93%; thêm 6 ca trong `tests/test_learning_pr8b.py` (tin Tự học
  không ra điện thoại/kênh, số sai phạm vi, một hàng cài đặt, lỗi git thử lại, khác biệt dòng cuối,
  404 cho cuộc trò chuyện lạ) và kiểm tra `learning_settings` sau khi nhập trong
  `tests/test_brains_2b2.py`.
- `vitest`: 324 đạt (thêm ca ẩn/đóng tab gửi lệnh xoá với `keepalive`).
- Playwright E2E: 26/26 (gồm luồng Tự học: tạo đề xuất, chạy thử, duyệt, hoàn tác, tạm dừng).
- `ruff`, `mypy`, `eslint`, `tsc`: sạch.
