# 10. Danh sách kiểm thử giao diện (QA)

| Mục | Nội dung |
|---|---|
| Phiên bản tài liệu | 1.0, ngày 15/12/2026 |
| Dùng khi | Trước khi chủ sở hữu duyệt mỗi giai đoạn trong 09. Kết quả ghi vào báo cáo của giai đoạn, có ảnh chụp đã che thông tin nhạy cảm. |
| Môi trường | VM thử nghiệm, tài khoản thử hoặc chỉ đọc. Không thao tác ghi dữ liệu thật khi kiểm tra giao diện. |
| Công cụ | Playwright, axe-core, Lighthouse: chạy ngoài dự án, không ghi vào `package.json`. Lint, kiểm tra kiểu và kiểm thử web có sẵn của dự án. |

Ký hiệu cột "Cách kiểm": **T** = tự động (script), **M** = xem bằng mắt hoặc thao tác tay.

## 1. Chung (mọi giai đoạn)

| # | Kiểm tra | Cách kiểm | Đạt khi |
|---|---|---|---|
| C1 | Lint, kiểm tra kiểu, toàn bộ kiểm thử web | T | 0 lỗi; số bài đạt không giảm so với bản trước |
| C2 | Dựng web và chạy trên VM | T | Container healthy, `/api/health` đúng phiên bản |
| C3 | Lỗi console trên mọi màn đã sửa | T | 0 lỗi |
| C4 | Tương phản chữ (6 bảng màu × Sáng/Tối) | T | 100% phần tử chữ đạt AA (4,5:1; chữ lớn 3:1) |
| C5 | Tương phản viền ô nhập, ô chọn, ô đánh dấu, biểu tượng nút | T | ≥ 3:1 |
| C6 | axe-core | T | 0 lỗi mức serious/critical |
| C7 | Lighthouse máy tính: Accessibility, Best Practices | T | ≥ 95 |
| C8 | Không tràn ngang ở 1.440, 1.024, 768, 390 px | T | `scrollWidth ≤ clientWidth` |
| C9 | Vùng bấm trên màn ≤ 820 px | T | Mọi phần tử bấm được ≥ 44 × 44 px (trừ chữ liên kết trong đoạn văn) |
| C10 | Dùng hoàn toàn bằng bàn phím | M | Tab tới mọi điều khiển theo thứ tự hợp lý, focus luôn thấy rõ, không kẹt focus |
| C11 | Focus không có quầng mờ | M | Chỉ viền đổi màu và đậm lên (quyết định 15/12 08:59) |
| C12 | Giảm chuyển động | M | Bật "reduce motion" của hệ điều hành thì không còn hiệu ứng, kể cả vòng lan của Chuông |
| C13 | Chế độ "Hệ thống" | M | Đổi chế độ Sáng/Tối của hệ điều hành thì Eve đổi theo, không nháy trắng khi tải |
| C14 | Cỡ chữ Nhỏ/Lớn trong Cài đặt | M | Bố cục không vỡ, không cắt chữ |
| C15 | Văn phong | M | Không xưng "anh", dùng "Model" không dùng "Engine", tên hiển thị "Eve" |
| C16 | Không lộ thông tin | M | Ảnh và tài liệu không có mật khẩu, token, khoá API, IP hay đường dẫn nội bộ |
| C17 | Chức năng không đổi | M | Các luồng chính chạy như trước: đăng nhập, trò chuyện, tạo việc, đổi Bộ não, đổi bảng màu, khoá màn hình |

## 2. Giai đoạn 1 (v0.1.8)

| # | Kiểm tra | Cách kiểm | Đạt khi |
|---|---|---|---|
| G1.1 | Thang chữ | T | Chỉ còn các cỡ trong 06 mục 3 ở khung ứng dụng và thành phần dùng chung |
| G1.2 | Chiều cao điều khiển | T | Ô nhập, ô chọn, nút cùng cỡ cao bằng nhau (32/36/44 px) |
| G1.3 | Thanh bên ở 1.440 / 1.024 / 768 / 390 px | M + ảnh | Mở 256 px / dải 72 px / ngăn kéo / ngăn kéo + thanh dưới; không cắt tên nhóm |
| G1.4 | Menu 4 phần | M | Đủ mọi mục cũ, đúng nhóm như 06 mục 9 |
| G1.5 | 4 nút đầu trang | T + M | Đều 36 × 36 px cả trên cảm ứng (vùng chạm 44 px), cách 10 px; số đếm đúng; "99+" khi ≥ 100; mở và đóng bảng nhanh bằng chuột và bàn phím |
| G1.6 | Điện thoại ≤ 480 px | M | Không có nút Khoá màn hình trên thanh đầu; có trong menu tài khoản và dùng được |
| G1.7 | Hộp xác nhận chung | T + M | `grep window.confirm` = 0; focus vào Huỷ khi mở, Esc huỷ, focus trả về nút đã mở |
| G1.8 | Danh sách thả xuống | M | Thẻ bo 12 px, mục có biểu tượng, mục chọn chữ đậm; phím ↑ ↓ Enter Esc và gõ chữ để nhảy hoạt động |
| G1.9 | Màu nguy hiểm ở chế độ Tối | T | Mọi chữ và nút nguy hiểm ≥ 4,5:1 |
| G1.10 | Ảnh đại diện thành viên nhóm Zalo | M (Zalo thật) | Trong hội thoại nhóm, mỗi thành viên có ảnh đại diện; không có ảnh thì hiện chữ cái đầu |
| G1.11 | Kích thước JS lần tải đầu | T | ≤ 450 KB gzip |

## 3. Giai đoạn 2 đến 4

| # | Kiểm tra | Cách kiểm | Đạt khi |
|---|---|---|---|
| G2.1 | Bảng dữ liệu dùng chung | M | Sắp xếp, lọc, chọn nhiều, phân trang, trạng thái trống, đang tải, lỗi |
| G2.2 | Mật độ bảng | M | Mặc định Vừa; đổi sang Gọn, tải lại trang vẫn là Gọn, riêng từng bảng |
| G2.3 | Thứ tự tiêu đề | T | Lighthouse heading-order đạt ở Trò chuyện và Nhiệm vụ |
| G3.1 | Màn có dữ liệu thật | M | Thống kê Chatbot, Mức dùng, Hoạt động Tự học, Lịch sử sao lưu, hội thoại Zalo/Telegram hiển thị đúng với dữ liệu thật |
| G4.1 | Mã màu viết thẳng | T | 0 ngoài `tokens.css` |
| G4.2 | Chấm lại điểm theo 04 | M + T | ≥ 88/100 |

## 4. Mẫu báo cáo kết quả

| Mục | Ghi |
|---|---|
| Giai đoạn, phiên bản, commit | |
| Người kiểm, ngày | |
| Kết quả từng mục | Đạt / Không đạt / Không áp dụng, kèm bằng chứng |
| Lỗi tồn tại | Mã lỗi, mức độ, quyết định (sửa ngay / để giai đoạn sau) |
| Đề nghị | Phát hành / Chưa phát hành |
| Chủ sở hữu duyệt | |
