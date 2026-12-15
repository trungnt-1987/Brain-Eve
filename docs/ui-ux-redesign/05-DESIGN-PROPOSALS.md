# 05. Đề xuất thiết kế: 3 phương án (Cổng 2)

| Mục | Nội dung |
|---|---|
| Phiên bản tài liệu | 1.0, ngày 15/12/2026 |
| Phạm vi | Giao diện web Eve Brain (thư mục `web/`), bản nền v0.1.7 |
| Trạng thái | Chờ chủ sở hữu chọn phương án. Chưa có thay đổi mã nguồn nào theo tài liệu này, trừ mục 7 (4 nút thanh đầu trang) đã được chủ sở hữu cho phép làm trên máy thử. |
| Demo | `demo/index.html`: một tệp duy nhất, mở trực tiếp bằng trình duyệt, không cần mạng, toàn bộ dữ liệu là giả lập |
| Ảnh chụp | `screenshots/cong2/`: 68 ảnh (3 phương án × Sáng/Tối × 4 màn × 4 cỡ màn hình, kèm ảnh cận 4 nút thanh đầu trang) |

Các quyết định ở Cổng 1 vẫn áp dụng: 5 màn ưu tiên là khung ứng dụng, Trò chuyện, Tổng quan, Nhiệm vụ và Cài đặt. Chế độ mặc định là "Hệ thống". Giữ đủ 6 bảng màu, được tinh chỉnh nhưng giữ tông chính. Mô tả công cụ giữ tiếng Anh. Nội dung rộng tối đa 1.280 px. Cả 3 phương án giữ màu Brand Kit V1.3.

---

## 1. Căn cứ chọn hướng thiết kế (tra cứu bằng skill UI/UX Pro Max)

| Truy vấn | Kết quả chính | Áp dụng cho Eve |
|---|---|---|
| Loại sản phẩm: "productivity tool AI assistant dashboard" (`--design-system`) | Productivity Tool: phong cách chính Flat Design có chuyển động nhỏ; phong cách phụ Minimalism/Swiss | Làm nền cho phương án A |
| Phong cách (`--domain style`) | Bento Box Grid, Flat Design, Data-Dense Dashboard, Fluent 2 | Bento dùng cho B, Data-Dense dùng cho C |
| Stack React (`--stack react`) | Tách mã theo màn bằng `lazy()` | Đưa vào lộ trình (06/09), xử lý tệp JS 2,45 MB nằm gọn trong một khối |
| UX (`--domain ux`) | Không khoá nút Gửi khi chưa nhập; bẫy focus trong hộp thoại; dùng thang cỡ chữ cố định; dùng token cho thời lượng chuyển động | Demo đã làm đủ 4 điểm này ở cả 3 phương án |

Nhận định: Eve là công cụ làm việc hằng ngày, có nhiều bảng, biểu mẫu và màn cài đặt. Vì vậy phong cách phẳng, rõ ràng, dễ quét mắt hợp hơn phong cách trang trí như kính mờ hay hiệu ứng 3D. Cả 3 phương án dưới đây đều thuộc nhóm phẳng và chỉ khác nhau về độ "mềm" và mật độ.

---

## 2. Phần chung cho cả 3 phương án

Các phần dưới đây giống nhau ở cả 3 phương án. Đây cũng là phần sửa phần lớn lỗi P1 của Cổng 1.

| Hạng mục | Giá trị | Lỗi Cổng 1 được xử lý |
|---|---|---|
| Thang cỡ chữ | 7 cỡ: 12 / 13 / 14 / 16 / 18 / 20 / 24 px. Không còn chữ nhỏ hơn 12 px. | UI-002, UI-003 |
| Độ đậm chữ | 400 / 500 / 600 (700 chỉ dùng cho số đếm) | UI-002 |
| Khoảng cách, bo góc, lớp | Lưới 4/8: 4, 8, 12, 16, 24, 32, 48, 64 px. Bo góc 3 mức. Thang z-index 5 mức. Mọi màu lấy từ token, không viết mã màu thẳng. | UI-010, UI-011, UI-012, UI-030 |
| Chiều cao điều khiển | 3 cỡ: nhỏ, vừa, lớn. Ô nhập và nút cùng cỡ thì cao bằng nhau. Trên màn cảm ứng tối thiểu 44 px. | UI-004 |
| Viền ô nhập | Token riêng `--line-strong`, đạt ≥ 3:1 trên mọi tổ hợp (đo được 3,32 đến 4,42:1) | UI-001 |
| Màu trạng thái | Khai báo đủ `--ok`, `--warn`, `--danger`, `--info`, `--notice`, mỗi màu có bản nền nhạt. Màu đỏ ở nền tối đạt 7,5:1. | UI-005 |
| Hộp xác nhận, toast, spinner | Một hộp thoại chung thay cho 34 lệnh `window.confirm`: có bẫy focus, phím Esc, trả focus về nút đã bấm. Một kiểu toast, một kiểu spinner. | UI-006, UI-027, UI-028 |
| Bảng dữ liệu | Một kiểu bảng chung: 3 mật độ, sắp xếp, lọc, chọn nhiều, phân trang, trạng thái trống | UI-021 |
| Nút Gửi | Không khoá trước khi nhập; kiểm tra khi bấm | UI-022 |
| Nút trùng | Khoá và Sáng/Tối chỉ còn ở thanh đầu trang | UI-017 |
| Nhãn nhóm menu | Không cắt chữ, có thể thu gọn hoặc mở rộng từng nhóm | UI-007 |
| Máy tính bảng | Từ 821 đến 1.199 px: thanh bên thu thành dải biểu tượng 72 px. Từ 820 px trở xuống: thanh bên thành ngăn kéo, kèm thanh điều hướng 5 mục ở đáy. | UI-008 |
| Trạng thái focus (chủ sở hữu chốt 15/12, 08:59) | Không có quầng mờ hay vòng tách rời bên ngoài. Ô nhập, ô chọn, ô tìm kiếm, nút có viền, chip và công tắc: viền đổi sang màu chủ đạo và đậm lên 2 px (viền 1 px cộng bóng trong 1 px). Nút tô nền và ô đánh dấu: viền 2 px màu chủ đạo sát mép, không chừa khoảng hở. | UI-009 |
| Chuyển động | 3 mức: 120 / 200 / 280 ms. Tắt hết khi hệ điều hành bật giảm chuyển động. | UI-029 |
| Chip và Badge | Tách rõ hai loại: chip bấm được (có viền, `aria-pressed`), badge chỉ để hiển thị (nền nhạt, có chấm màu) | UI-013 |
| 6 bảng màu | Giữ tông chính. Riêng "Biển sâu" chỉnh nhẹ: màu chính ở chế độ Sáng #046570, ở chế độ Tối #4cc6cf, để chữ trên nút đạt chuẩn AA. | Câu hỏi 3 ở Cổng 1 |
| Danh sách thả xuống (chủ sở hữu chốt 15/12, 09:00) | Không dùng menu gốc của trình duyệt (nền xanh đặc, góc vuông). Dùng menu tự vẽ: khung trắng bo 12 px, bóng mềm, cách nút 6 px. Mỗi mục cao 40 px (44 px trên màn cảm ứng), có biểu tượng. Mục đang chọn: chữ đậm màu chủ đạo trên nền xám nhạt. Rê chuột hoặc dùng phím mũi tên thì mục được tô nền xám nhạt. Có đường kẻ ngăn, dòng thao tác "+ Tạo mới" ở cuối. Đủ phím: ↑ ↓ Home End Enter Esc và gõ chữ để nhảy tới mục. | UI-013, UI-014 |
| Cấu trúc menu | Đề xuất gom thành 4 phần: nhóm trên cùng (Tổng quan, Trò chuyện, Second Brain, Tệp tin), Công việc, Trợ lý AI, Kết nối. "Cài đặt và thành phần" và tài khoản nằm ở chân thanh bên. Không bỏ chức năng nào. | Điều hướng |

### Màu trạng thái (dùng chung)

| Token | Chế độ Sáng | Chế độ Tối | Dùng cho |
|---|---|---|---|
| `--ok` / `--ok-soft` | #17784a / #e3f3ea | #4cc38a / #12301f | Hoạt động, thành công |
| `--warn` / `--warn-soft` | #8a5300 / #fcf0d9 | #e8a948 / #362810 | Cảnh báo |
| `--danger` / `--danger-soft` | #c2362c / #fbe7e5 | #ff8a7d / #3a1a17 | Lỗi, xoá |
| `--info` / `--info-soft` | #1d5fae / #e3eefb | #7db5ff / #14284a | Thông tin |
| `--notice` / `--notice-soft` | #c2410c / #fff1e8 | #ff8a4c / #3a1d0c | Chuông, Phê duyệt, số đếm |

---

## 3. Phương án A: "Rõ ràng" (Flat / Swiss), khuyến nghị

**Ý tưởng:** phẳng, gọn, nhiều khoảng trắng, phân tầng bằng đường kẻ mảnh thay vì đổ bóng. Mục menu đang chọn có thanh dọc màu ở mép trái. Đây là hướng gần với giao diện hiện tại nhất.

| Thuộc tính | Giá trị |
|---|---|
| Màu, chế độ Sáng | nền #f6f8fb · bề mặt #ffffff · chữ #14233a · chữ phụ #4d5d73 · đường kẻ #e2e8f0 · viền ô nhập #7d8aa0 |
| Màu, chế độ Tối | nền #0a1120 · bề mặt #0f182a · chữ #e8eef8 · chữ phụ #a3b1c6 · đường kẻ #223049 · viền ô nhập #6b7c98 |
| Màu thương hiệu (bảng Eve) | Sáng: #2567cb, nút #1c5fc5. Tối: #79afff, nút #c3dcff, chữ trên nút #071324. |
| Bo góc | 6 / 8 / 10 px |
| Chiều cao điều khiển | 32 / 36 / 44 px. Dòng bảng 44 px (mật độ "Vừa"). |
| Cỡ chữ thân | 14 px |
| Bóng đổ | Thẻ không có bóng. Chỉ hộp thoại và bảng thông báo nhanh có bóng. |
| Bố cục | Thanh bên 248 px, nền trắng có viền phải. Thanh đầu trang cao 56 px. Lưới 12 cột. |
| Bảng | Tiêu đề cột dính khi cuộn, có sắp xếp (`aria-sort`), 3 mật độ 36/48/60 px, thanh thao tác hàng loạt, phân trang, trạng thái trống |
| Biểu mẫu | Nhãn luôn hiện. Lỗi hiện ngay dưới ô kèm hộp tóm tắt lỗi ở đầu. Không khoá nút Lưu trước khi bấm. Khi đang lưu thì nút hiện "Đang lưu…". |
| Chuyển động | Hộp thoại mờ dần vào và hơi phóng to, 200 ms. Toast trượt lên. Số đếm nảy nhẹ khi thay đổi. |

**Tương phản đo được** (thấp nhất trên 6 bảng màu, nguồn: demo, hàm `__contrast()`):

| Cặp màu | Sáng | Tối | Yêu cầu |
|---|---|---|---|
| Chữ chính / bề mặt | 15,77 | 15,21 | 4,5 |
| Chữ phụ / bề mặt | 6,71 | 8,16 | 4,5 |
| Chữ trên nút chính | 5,82 | 11,66 | 4,5 |
| Viền ô nhập / bề mặt | 3,49 | 4,19 | 3 |
| Chữ lỗi / bề mặt | 5,44 | 7,75 | 4,5 |
| Biểu tượng Chuông có tin / nền nút | 4,69 | 6,61 | 3 |
| Số trên badge đếm | 5,18 | 7,74 | 4,5 |

**Ưu điểm:** ít thay đổi thói quen người dùng, dễ bảo trì nhất (ít bóng, ít biến thể), hợp với nhiều loại màn hình, đọc tốt ở cả hai chế độ.
**Nhược điểm:** trông "kỹ thuật", ít cảm giác thân thiện hơn B. Màn Tổng quan kém nổi bật hơn B.
**Phù hợp:** người dùng làm việc lâu trên Eve, cần quét nhanh thông tin. Đây là đối tượng chính của Eve.
**Độ phức tạp:** thấp đến trung bình. **Khả năng bảo trì:** cao.

---

## 4. Phương án B: "Mềm mại" (Soft SaaS / Bento)

**Ý tưởng:** góc bo lớn, bóng đổ mềm, nền xanh nhạt. Thanh bên trong suốt hoà vào nền, mục đang chọn là một viên bo tròn. Màn Tổng quan xếp thẻ theo kiểu Bento.

| Thuộc tính | Giá trị |
|---|---|
| Màu, chế độ Sáng | nền #eef3fb · bề mặt #ffffff · chữ #172941 · chữ phụ #4f6178 · đường kẻ #dde6f2 · viền ô nhập #7f8ea6 |
| Màu, chế độ Tối | nền #070d1a · bề mặt #111b2e · chữ #edf3ff · chữ phụ #a9b6ca · đường kẻ #26334c · viền ô nhập #71829e |
| Bo góc | 8 / 12 / 16 px. Badge bo tròn hẳn. |
| Chiều cao điều khiển | 32 / 40 / 48 px. Dòng bảng 52 px. |
| Bóng đổ | Thẻ: 2 lớp bóng mềm. Hộp thoại: bóng 48 px. |
| Thanh đầu trang | Trong suốt, không có viền dưới |

**Tương phản thấp nhất:** chữ chính 14,69 (Sáng) và 15,46 (Tối). Chữ phụ trên nền 5,69 và 9,46. Viền ô nhập 3,32 và 4,42. Các cặp khác giống A.

**Ưu điểm:** thân thiện, hiện đại, màn Tổng quan đẹp nhất trong 3 phương án.
**Nhược điểm:** mỗi màn hiển thị được ít dữ liệu hơn (dòng bảng 52 px). Bóng đổ và nền màu làm việc bảo trì token và giao diện Tối phức tạp hơn. Viền ô nhập ở chế độ Sáng có biên an toàn thấp nhất (3,32:1).
**Phù hợp:** người dùng mới, dùng Eve chủ yếu để trò chuyện và xem tổng quan.
**Độ phức tạp:** trung bình. **Khả năng bảo trì:** trung bình.

---

## 5. Phương án C: "Tác nghiệp" (Enterprise / Data-dense)

**Ý tưởng:** mật độ cao, thanh bên màu xanh đậm cố định ở cả hai chế độ, bảng có sọc ngựa vằn, chữ thân 13 px. Kiểu giao diện của công cụ quản trị doanh nghiệp.

| Thuộc tính | Giá trị |
|---|---|
| Màu, chế độ Sáng | nền #f2f4f7 · bề mặt #ffffff · chữ #111c2d · chữ phụ #4a586c · đường kẻ #dde3ea · viền ô nhập #78859a. Thanh bên #0b1526. |
| Màu, chế độ Tối | nền #060b16 · bề mặt #0c1424 · chữ #e6ecf5 · chữ phụ #9fadc2 · viền ô nhập #66789a. Thanh bên #050a14. |
| Bo góc | 4 / 6 / 8 px |
| Chiều cao điều khiển | 28 / 32 / 40 px. Dòng bảng 36 px. Trên màn cảm ứng vẫn nâng lên 44 px. |
| Cỡ chữ thân | 13 px. Tiêu đề trang 18 px. |

**Tương phản thấp nhất:** chữ chính 17,10 (Sáng) và 15,49 (Tối). Chữ phụ 7,23 và 8,09. Viền ô nhập 3,74 và 4,13.

**Ưu điểm:** xem được nhiều dữ liệu nhất, hợp với Nhiệm vụ, nhật ký và các bảng thống kê.
**Nhược điểm:** chữ 13 px và nút 32 px khó dùng hơn trên máy tính bảng và với người lớn tuổi. Trông nặng nề ở màn Trò chuyện. Khác giao diện hiện tại nhiều nhất.
**Phù hợp:** quản trị viên xử lý nhiều việc, nhiều bảng.
**Độ phức tạp:** trung bình. **Khả năng bảo trì:** trung bình đến cao.

---

## 6. So sánh và khuyến nghị

Thang điểm 1 (kém) đến 5 (tốt). Trọng số dựa trên mục tiêu "ổn định, dễ bảo trì, chuẩn doanh nghiệp".

| Tiêu chí | Trọng số | A Rõ ràng | B Mềm mại | C Tác nghiệp |
|---|---|---|---|---|
| Dễ đọc, tương phản (đo được) | 20% | 5 | 4 | 5 |
| Hợp với màn Trò chuyện và Tổng quan | 15% | 4 | 5 | 3 |
| Hợp với bảng, Nhiệm vụ, Cài đặt | 15% | 4 | 3 | 5 |
| Dùng tốt trên máy tính bảng và điện thoại | 15% | 5 | 4 | 3 |
| Dễ bảo trì (ít token, ít biến thể) | 15% | 5 | 3 | 4 |
| Ít thay đổi thói quen người dùng | 10% | 5 | 4 | 2 |
| Thẩm mỹ, cảm giác hiện đại | 10% | 4 | 5 | 3 |
| **Điểm có trọng số** | 100% | **4,65** | **3,95** | **3,75** |

**Khuyến nghị: Phương án A "Rõ ràng".**
Vì sao: A có điểm cao nhất ở các tiêu chí nặng nhất (đọc tốt, dùng tốt trên nhiều cỡ màn hình, dễ bảo trì). A cũng gần giao diện hiện tại nhất nên rủi ro khi triển khai thấp nhất. Có thể lấy thêm từ B hai điểm: thẻ KPI kiểu Bento ở màn Tổng quan, và bo góc 12 px cho thẻ. Từ C có thể lấy mật độ "Gọn" cho bảng, vì cả 3 phương án đều đã có nút đổi mật độ.

Đây là nhận định của em. Quyết định cuối cùng là của chủ sở hữu, sau khi xem demo.

---

## 7. Mục chủ sở hữu yêu cầu thêm: 4 nút trên thanh đầu trang (15/12, 05:51)

Yêu cầu: làm nút Chuông và số đếm theo kiểu mã nguồn mẫu, áp dụng cho cả Chuông và Phê duyệt. 4 nút Phê duyệt, Chuông, Sáng/Tối và Khoá màn hình phải bằng nhau và xếp cân đối.

| Thuộc tính | Giá trị |
|---|---|
| Kích thước | 4 nút vuông 36 × 36 px trên mọi thiết bị, kể cả màn cảm ứng (chủ sở hữu chốt 15/12 10:45); vùng chạm vẫn 44 px nhờ lề vô hình. |
| Khoảng cách | 10 px đều nhau |
| Trạng thái thường | Nền `--surface-2`, viền 1 px `--line`, bo `--r-md`, biểu tượng 20 px màu chữ phụ |
| Sáng/Tối, Khoá màn hình | Chỉ biểu tượng, không viền, không nền (chủ sở hữu chốt 15/12 09:38) |
| Có tin hoặc có việc chờ | Nền cam nhạt `--notice-soft`, viền cam `--notice-line`, biểu tượng cam `--notice` |
| Số đếm | Viên bo tròn ở góc trên bên phải (lệch ra ngoài 7 px), cao 20 px, nền `--notice`, chữ trắng đậm 12 px, có vòng 2 px màu bề mặt. Từ 100 trở lên hiện "99+". Nảy nhẹ 280 ms khi số tăng. |
| Khi không còn tin | Mất số đếm, nút về trạng thái thường |
| Bấm vào | Mở bảng thông báo nhanh ngay dưới nút. Esc hoặc bấm ra ngoài thì đóng, focus trả về nút. |
| Hỗ trợ trình đọc màn hình | Nhãn nút có kèm số, ví dụ "Thông báo, 34 chưa đọc". Số trên badge để `aria-hidden` để không bị đọc hai lần. |
| Điện thoại (≤ 480 px) | Ẩn nút Khoá màn hình vì thanh đầu trang không đủ chỗ. Khoá màn hình chuyển vào menu tài khoản. |

Trạng thái: chủ sở hữu đã cho phép áp dụng ngay vào mã nguồn trên máy thử (15/12, 05:59). Việc này làm trên nhánh riêng trên máy tính của chủ sở hữu, chưa commit và chưa đẩy lên GitHub. Hình thức cuối cùng sẽ được chỉnh theo phương án được chọn.

---

## 8. Ngoài phạm vi thiết kế lại giao diện

Hiển thị ảnh đại diện của từng thành viên trong nhóm Zalo (hiện chỉ có chữ cái đầu) là việc của máy chủ và sidecar Zalo, không thuộc phần thiết kế lại giao diện. Việc này được đưa vào kế hoạch mã của v0.1.8 và bảng câu hỏi chung.

---

## 9. Kiểm tra demo đã chạy

| Hạng mục | Kết quả |
|---|---|
| Tương phản các cặp token (3 phương án × 2 chế độ × 6 bảng màu = 36 tổ hợp, 15 cặp mỗi tổ hợp) | 36/36 tổ hợp đạt |
| Tương phản toàn bộ chữ đang hiện (3 phương án × 2 chế độ × 3 bảng màu × 4 màn) | 6.786/6.786 phần tử chữ đạt AA |
| Lỗi trên console | 0 |
| Tràn ngang ở cỡ 1440, 1024, 768 và 390 px | Không có. Bảng và thanh tab cuộn ngang bên trong khung của chúng. |
| 4 nút thanh đầu trang | Đều 36 × 36 px, cách nhau 10 px |

Cách mở demo: mở tệp `demo/index.html` bằng Chrome hoặc Edge. Thanh điều khiển màu đen ở trên cùng dùng để đổi phương án, chế độ, bảng màu và cỡ màn hình. Thanh này chỉ có trong demo, không thuộc thiết kế. Có thể mở thẳng một tổ hợp bằng đuôi địa chỉ, ví dụ `#b-dark-ocean`.
