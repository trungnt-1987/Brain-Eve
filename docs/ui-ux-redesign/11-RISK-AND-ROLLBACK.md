# 11. Rủi ro, sao lưu và quay lại

| Mục | Nội dung |
|---|---|
| Phiên bản tài liệu | 1.0, ngày 15/12/2026 |
| Phạm vi | Các giai đoạn trong 09 |
| Căn cứ | ISO/IEC 27001:2022: A.8.32 (quản lý thay đổi), A.8.13 (sao lưu), A.8.29 (kiểm thử bảo mật khi phát triển và chấp nhận), A.5.37 (quy trình vận hành có văn bản) |

## 1. Đánh giá rủi ro

Thang: Khả năng (K) và Ảnh hưởng (A) từ 1 đến 3. Mức = K × A. Từ 6 trở lên là cao.

| # | Rủi ro | K | A | Mức | Biện pháp giảm | Còn lại |
|---|---|---|---|---|---|---|
| R1 | Đổi token làm màn chưa sửa bị lệch màu hoặc mất viền | 3 | 2 | 6 | Giữ bí danh tên cũ đến giai đoạn 4; chụp ảnh so sánh 34 màn trước và sau giai đoạn 1 | 2 |
| R2 | Gom menu làm người dùng không tìm thấy chức năng | 2 | 2 | 4 | Bảng đối chiếu mục cũ sang mới, chủ sở hữu duyệt; không bỏ mục nào; ghi "Có gì mới" trong trang Cập nhật | 2 |
| R3 | Thay `window.confirm` làm thao tác xoá chạy mà không hỏi | 1 | 3 | 3 | Kiểm thử tự động cho từng chỗ: bấm Huỷ thì không gọi API xoá; rà mã từng chỗ thay | 1 |
| R4 | Danh sách thả xuống tự vẽ hỏng trên trình duyệt cũ | 2 | 1 | 2 | `base-select` có dự phòng là menu gốc; thành phần `Dropdown` dùng phần tử HTML chuẩn | 1 |
| R5 | Bản phát hành lỗi làm VPS (máy dùng thật) không vào được | 1 | 3 | 3 | Thử trên VM trước; trình cập nhật tự quay lại khi kiểm tra sức khoẻ không đạt; nút "Quay lại bản trước" | 1 |
| R6 | Ảnh đại diện Zalo: tải ảnh từ máy chủ Zalo làm lộ địa chỉ hoặc chậm trang | 2 | 2 | 4 | Sidecar tải và lưu đệm ảnh phía máy chủ, giao diện chỉ đọc từ Eve; giới hạn kích thước; có chữ cái đầu dự phòng | 2 |
| R7 | Lộ thông tin nhạy cảm trong ảnh chụp kiểm thử | 2 | 3 | 6 | Chỉ dùng dữ liệu thử; làm mờ tên, số điện thoại, IP, đường dẫn nội bộ trước khi đưa vào tài liệu (10 mục C16) | 2 |
| R8 | Hai nơi cùng sửa một tệp giao diện gây xung đột | 2 | 2 | 4 | Chỉ một nhánh `claude/uiux-thanh-tren` viết mã giao diện; tài liệu thiết kế chỉ nằm trong `docs/ui-ux-redesign/` | 1 |
| R9 | Tách mã theo màn (`lazy`) gây trang trắng khi mạng chập chờn | 1 | 2 | 2 | Bọc `Suspense` có trạng thái đang tải và `ScreenBoundary` có nút "Thử lại" | 1 |

## 2. Sao lưu trước mỗi giai đoạn

| Bước | Nội dung | Kiểm tra |
|---|---|---|
| 1 | Ghi lại phiên bản và commit đang chạy trên VM (`/api/health`) | Có số phiên bản trong báo cáo |
| 2 | Sao lưu dữ liệu và khoá: tệp `eve-truoc-<phiên bản>-<ngày>.tgz` trong thư mục nhà của người vận hành, quyền 600, giữ 5 bản mới nhất | Tệp tồn tại, kích thước khác 0, quyền 600 |
| 3 | Sao lưu `.env` và cấu hình Zalo (tên tệp có ngày), quyền 600 | Như trên |
| 4 | Gắn nhãn image đang chạy `:rollback-<commit>` | `docker image ls` thấy nhãn |
| 5 | Không chụp snapshot VM khi đang chạy (quy tắc 28/11). Chỉ chụp khi VM đã tắt. | |

Giai đoạn giao diện không đổi cơ sở dữ liệu, nên thường chỉ cần dựng lại phần web. Riêng việc 1.7 (Zalo) có đổi sidecar: phải sao lưu thêm dữ liệu Zalo.

## 3. Quay lại

| Tình huống | Cách quay lại | Thời gian |
|---|---|---|
| Chỉ phần web lỗi trên VM (đang thử, chưa phát hành) | Chuyển về commit trước trên nhánh, dựng lại riêng `eve-web`, `up -d` | Khoảng 5 phút |
| Bản đã phát hành lỗi trên VPS | Trong Eve: Cập nhật › "Quay lại bản trước" (dùng được 7 ngày). Trình cập nhật tự quay lại nếu kiểm tra sức khoẻ không đạt. | Khoảng 5 phút |
| Nút quay lại không dùng được | Làm theo `docs/ops/van-hanh.md` mục 5.3: checkout tag trước, gắn lại image `:rollback-<commit>`, khôi phục tệp sao lưu nếu cần, `up -d --force-recreate` | 15–20 phút |
| Lỗi chỉ ở một màn | Sửa tiếp trong giai đoạn đó, không phát hành đến khi đạt 10 | |

Sau khi quay lại: kiểm tra C2, C17 trong 10 và ghi nguyên nhân vào báo cáo giai đoạn.

## 4. Phân quyền và phê duyệt

| Việc | Ai làm | Ai duyệt |
|---|---|---|
| Viết mã, dựng lại trên VM | Claude (phiên trên máy chủ sở hữu) | Chủ sở hữu xem trên VM |
| Đẩy nhánh, mở PR, gộp, gắn tag phát hành | Chỉ làm khi chủ sở hữu ra lệnh rõ ràng. Câu hỏi không phải là lệnh. | Chủ sở hữu |
| Ký tag phát hành | Chủ sở hữu, bằng khoá ký trên máy của mình | |
| Cập nhật VPS | Chủ sở hữu bấm "Cập nhật ngay" | |
