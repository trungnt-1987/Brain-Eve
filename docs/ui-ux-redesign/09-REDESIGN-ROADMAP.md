# 09. Lộ trình thiết kế lại giao diện (phương án A)

| Mục | Nội dung |
|---|---|
| Phiên bản tài liệu | 1.0, ngày 15/12/2026 |
| Cách triển khai | Chia giai đoạn (chủ sở hữu chọn C1, 15/12 09:21). Mỗi giai đoạn là một bản phát hành nhỏ. |
| Quy trình mỗi giai đoạn | Sao lưu VM → làm trên nhánh riêng → dựng lại phần web trên VM → kiểm thử theo 10 → chủ sở hữu xem và duyệt → chủ sở hữu ra lệnh rõ ràng mới đẩy lên GitHub và phát hành → cập nhật VPS bằng nút "Cập nhật ngay" |
| Không đổi | Backend, API, cơ sở dữ liệu, logic nghiệp vụ, xác thực, phân quyền, công nghệ nền (React, Vite, CSS thuần). Không thêm thư viện giao diện. |
| Kiểm soát thay đổi | Theo ISO/IEC 27001:2022 A.8.32 (quản lý thay đổi): mỗi giai đoạn có mô tả thay đổi, đánh giá rủi ro (11), kiểm thử (10), người duyệt và đường quay lại. |

## 0. Đã làm trước Cổng 3 (chủ sở hữu cho phép 15/12 05:59, đang chạy trên VM, chưa đẩy lên GitHub)

| Việc | Trạng thái |
|---|---|
| 4 nút thanh đầu trang bằng nhau, Chuông và Phê duyệt kiểu mẫu (cam, có số đếm) | Xong trên VM: 36 px, cách 10 px (chủ sở hữu chốt giữ nguyên, 15/12 09:35). |
| Bỏ quầng mờ khi focus: ô nhập, thanh chọn, ô chọn Model, thẻ bảng màu, thẻ đề xuất | Xong trên VM |
| Danh sách thả xuống kiểu thẻ (`appearance: base-select`, Chrome/Edge ≥ 135) | Xong trên VM. Chưa có biểu tượng đầu dòng. |
| Ẩn nút Khoá màn hình trên điện thoại (A3) | Xong trên VM |
| Dọn bộ nhớ đệm Docker trên VM (B2) | Xong: ổ đĩa còn 53 GB trống |

Nhánh làm việc: `claude/uiux-thanh-tren` trên máy chủ sở hữu, dựa trên `eve` v0.1.7. Tất cả giai đoạn dưới đây làm tiếp trên nhánh này.

---

## Giai đoạn 1: v0.1.8, phần nền

**Mục tiêu:** có hệ token chung và khung ứng dụng mới. Các màn chưa sửa vẫn chạy bình thường nhờ bí danh tên cũ.

| # | Việc | Tệp chính | Lỗi Cổng 1 | Cỡ |
|---|---|---|---|---|
| 1.1 | Viết lại `ui/tokens.css` theo 08: nền trung tính, `--line-strong`, `--danger`/`--info`/`--notice` đủ cả hai chế độ, thang chữ rem, khoảng cách, bo góc, chiều cao, thời lượng, z-index. Giữ bí danh tên cũ. | `ui/tokens.css` | UI-001, 002, 005, 011, 012, 030 | M |
| 1.2 | Chuẩn hoá thành phần cơ bản trong `styles.css`: nút (4 biến thể × 3 cỡ), ô nhập, ô chọn, ô đánh dấu, công tắc, thanh chọn, chip, badge, thẻ, tab, toast, spinner | `styles.css` | UI-003, 004, 009, 013, 014, 023, 027 | M |
| 1.3 | Khung ứng dụng: thanh bên 256 px, dải 72 px ở 821–1.199 px, ngăn kéo ở ≤ 820 px, thanh dưới; gom menu 4 phần (A2); bỏ nút Khoá và Sáng/Tối trùng ở chân thanh bên; 3 breakpoint | `shell/*`, `shell/nav.ts` | UI-007, 008, 015, 017 | L |
| 1.4 | Thành phần `ConfirmDialog` dùng chung + hàm `confirm()`; thay 34 lệnh `window.confirm` | `ui/ConfirmDialog.tsx`, 19 tệp | UI-006 | M |
| 1.5 | Thành phần `Dropdown` có biểu tượng và dòng "+ Tạo mới" cho ô chọn Bộ não, lọc Dự án và nhóm hội thoại | `ui/Dropdown.tsx`, `shell/BrainPicker.tsx` | Quyết định 09:00 | M |
| 1.6 | 4 nút đầu trang: giữ 36 px, cách 10 px; tắt vòng lan khi giảm chuyển động | `shell/shell.css`, `approvals.css` | Quyết định 05:51 | S |
| 1.7 | Ảnh đại diện từng thành viên trong nhóm Zalo (C2). Đây là phần máy chủ và sidecar, độc lập với giao diện. | `zalo-personal`, `server/eve/channels/*`, màn hội thoại | Yêu cầu riêng | M |
| 1.8 | Tách mã theo màn bằng `React.lazy` cho các màn lớn | `App.tsx`, `vite.config.ts` | UI-026 | M |

**Điều kiện xong:** đạt toàn bộ mục "Chung" và "Giai đoạn 1" trong 10. Lint, kiểm tra kiểu và toàn bộ kiểm thử web đều đạt.

## Giai đoạn 2: v0.1.9, các màn ưu tiên

Tổng quan (thẻ KPI kiểu Bento), Trò chuyện, Nhiệm vụ (bảng dùng chung, mật độ nhớ theo bảng: A4), Cài đặt. Thành phần `DataTable` dùng chung. Sửa thứ tự tiêu đề (UI-025), tên truy cập thẻ Dự án (UI-024), nút gửi không khoá trước (UI-022). Trước khi làm: bảng đối chiếu mục menu cũ sang chỗ mới gửi chủ sở hữu duyệt.

## Giai đoạn 3: v0.1.10, nhóm Trợ lý AI và Kết nối

Cộng sự, Team, Chatbot (bỏ nền riêng UI-020, bảng thống kê), Kỹ năng, Tự học, Kết nối MCP, Kênh nhắn tin, Webhook. Kiểm tra với dữ liệu thật trên VM (B1 đang hoãn).

## Giai đoạn 4: v0.1.11, các màn còn lại và dọn dẹp

Second Brain, Tệp tin, Dự án (UI-031), Việc định kỳ, Sao lưu, Cập nhật, Mức dùng. Xoá bí danh token cũ, xoá mã màu viết thẳng còn sót (mục tiêu: 0), xoá CSS không dùng. Chấm lại điểm theo thang của 04 (mục tiêu ≥ 88/100).

---

## Mốc và cách đo

| Chỉ số | Hiện tại (Cổng 1) | Sau GĐ1 | Sau GĐ4 |
|---|---|---|---|
| Cỡ chữ khác nhau đang hiển thị | 26 | ≤ 12 | 7 |
| Chiều cao nút khác nhau | 17 | ≤ 6 | 3 (+44 px cảm ứng) |
| Mã màu viết thẳng | 499 | ≤ 300 | 0 |
| `window.confirm` | 34 | 0 | 0 |
| Viền ô nhập so với nền | 1,02–1,53:1 | ≥ 3:1 | ≥ 3:1 |
| Kích thước JS lần tải đầu (gzip) | 715 KB | ≤ 450 KB | ≤ 400 KB |
| Điểm UI/UX (04) | 56 | ≥ 72 | ≥ 88 |
