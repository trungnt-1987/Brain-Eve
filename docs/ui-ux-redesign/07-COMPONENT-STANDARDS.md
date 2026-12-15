# 07. Chuẩn thành phần giao diện (phương án A)

| Mục | Nội dung |
|---|---|
| Phiên bản tài liệu | 1.0, ngày 15/12/2026 |
| Áp dụng | Mọi màn trong `web/src`. Thành phần dùng chung đặt trong `web/src/ui/` (React) và `web/src/styles.css` (CSS). |
| Token | Lấy từ 06 và 08. Thành phần không được dùng mã màu, cỡ chữ hay khoảng cách viết thẳng. |
| Tham chiếu | Demo `demo/index.html`, trang "Cài đặt và thành phần" |

Mỗi thành phần gồm: mục đích, biến thể, kích thước, trạng thái, yêu cầu tiếp cận (a11y) và lỗi Cổng 1 được xử lý. "Hiện có" là thành phần đã có trong mã v0.1.7. "Mới" là thành phần cần tạo. "N/A" là chức năng không có trong Eve.

---

## 1. Nút (Button) — hiện có, chuẩn hoá (UI-004)

| Thuộc tính | Chuẩn |
|---|---|
| Biến thể | `primary` (nền `--btn`, chữ `--on-btn`), `secondary` (nền `--surface`, viền `--line-strong`), `ghost` (không nền, chữ `--brand-strong`), `danger` (nền `--danger`, chữ `--on-danger`) |
| Cỡ | `sm` 32 px · `md` 36 px (mặc định) · `lg` 44 px. Đệm ngang 12 / 16 / 20 px. Trên màn ≤ 820 px: tối thiểu 44 px. |
| Biểu tượng | 16 px, cách chữ 8 px. Nút chỉ có biểu tượng là "icon button" (mục 2). |
| Trạng thái | Rê chuột: `--btn-hover` hoặc `--surface-2`. Focus: viền 2 px `--brand`, không quầng mờ. Vô hiệu: nền `--surface-3`, chữ `--muted`. Đang tải: vòng xoay 16 px và chữ "Đang …", giữ nguyên độ rộng. |
| Quy tắc | Mỗi vùng có tối đa 1 nút `primary`. Thứ tự từ trái sang phải: Huỷ, hành động phụ, hành động chính. Không khoá nút Gửi/Lưu trước khi người dùng bấm (UI-022). |
| A11y | Dùng `<button type="button">`, chỉ dùng `submit` trong form. Chữ trên nút là tên truy cập. Nếu có `aria-label` thì phải chứa chữ hiển thị (UI-024). |

## 2. Nút biểu tượng (Icon button) — hiện có, chuẩn hoá

| Thuộc tính | Chuẩn |
|---|---|
| Cỡ | 32 / 36 px. Trên màn cảm ứng 44 px. Biểu tượng 16 hoặc 20 px. |
| Trạng thái | Không nền. Rê chuột: nền `--surface-2`. Focus: viền 2 px `--brand`. |
| A11y | Bắt buộc có `aria-label` và `title`, có thể thêm chú thích khi rê chuột. |

## 3. Nhóm 4 nút thanh đầu trang — hiện có, đã làm lại 15/12

| Thuộc tính | Chuẩn |
|---|---|
| Thứ tự | Phê duyệt · Chuông · Sáng/Tối · Khoá màn hình |
| Hình | Vuông 36 × 36 px trên mọi thiết bị, kể cả màn cảm ứng (chủ sở hữu chốt 15/12 10:45); vùng chạm vẫn 44 px nhờ lề vô hình, bo `--r-md`, viền 1 px `--line`, nền `--surface-2`, cách nhau 10 px (chủ sở hữu chốt 15/12 09:35) |
| Sáng/Tối, Khoá màn hình | Chỉ biểu tượng 20 px màu `--muted`, không viền, không nền (chủ sở hữu chốt 15/12 09:38). Rê chuột: biểu tượng đổi sang `--brand`. Focus bàn phím: viền 2 px `--brand`. Vùng bấm vẫn 36 px (44 px cảm ứng). |
| Có việc chờ (Phê duyệt, Chuông) | Nền `--notice-soft`, viền `--notice-line`, biểu tượng `--notice`. Có số đếm. |
| Số đếm | Viên bo tròn ở góc trên bên phải (lệch ra 7 px), cao 20 px, nền `--notice`, chữ `--on-notice` 12 px đậm 700, viền ngoài 2 px `--surface`. Từ 100 trở lên hiện "99+". Nảy 280 ms khi số tăng. |
| Bấm vào | Mở bảng nhanh ngay dưới nút. Esc hoặc bấm ra ngoài thì đóng, focus trả về nút. |
| ≤ 480 px | Ẩn Khoá màn hình, chuyển vào menu tài khoản (A3). |
| A11y | `aria-label` có kèm số, ví dụ "Thông báo, 34 chưa đọc". Số trên badge đặt `aria-hidden`. `aria-haspopup` và `aria-expanded`. |


## 4. Ô nhập, vùng văn bản (Input, Textarea) — hiện có, chuẩn hoá (UI-001, UI-009)

| Thuộc tính | Chuẩn |
|---|---|
| Cỡ | `sm` 32 · `md` 36 · `lg` 44 px, cùng chiều cao với nút cùng cỡ. Vùng văn bản cao tối thiểu 96 px, kéo được theo chiều dọc. |
| Viền | 1 px `--line-strong` (≥ 3:1). Rê chuột: `--muted`. |
| Focus | Viền `--brand` + `box-shadow: inset 0 0 0 1px var(--brand)`. Không quầng mờ, không `outline` tách rời. |
| Nhãn | Luôn hiện ở trên ô, 13 px đậm 500. Bắt buộc thì có dấu `*` (ẩn với trình đọc màn hình, dùng `aria-required`). Không dùng chữ gợi ý (placeholder) thay cho nhãn. |
| Gợi ý, lỗi | Dòng gợi ý 12 px `--muted` dưới ô. Lỗi thay cho gợi ý, màu `--danger`, có biểu tượng. Ô lỗi có viền `--danger` và `aria-invalid`, nối với dòng lỗi bằng `aria-describedby`. |
| Mật khẩu, mã bí mật | Có nút hiện/ẩn. Không bao giờ hiện lại giá trị đã lưu. |

## 5. Danh sách thả xuống (Select) — hiện có, làm lại (quyết định 15/12 09:00)

| Thuộc tính | Chuẩn |
|---|---|
| Ô | Như ô nhập: cao 36 px, viền `--line-strong`. Mũi tên chevron 16 px, xoay 180° khi mở. Có thể có biểu tượng của mục đang chọn ở đầu. |
| Menu | Thẻ `--surface`, viền `--line`, bo `--r-xl` (12 px), bóng `--shadow-menu`, cách ô 6 px. Đệm 6 px. Rộng tối thiểu bằng ô hoặc 220 px. Cao tối đa 300 px, có thanh cuộn. Tự mở lên trên khi gần đáy màn. |
| Mục | Cao 40 px (44 px trên cảm ứng), bo `--r-md`, biểu tượng 16 px. Đang chọn: chữ `--brand-strong` đậm 600, biểu tượng `--brand`. Đang trỏ (chuột hoặc phím): nền `--surface-2`. |
| Phần thêm | Đường kẻ ngăn 1 px `--line`. Dòng thao tác "+ Tạo mới" ở cuối, biểu tượng `--brand`. |
| Bàn phím | ↑ ↓ di chuyển, Home/End, Enter hoặc Space chọn, Esc đóng và trả focus về ô, Tab đóng, gõ chữ để nhảy tới mục. |
| Cách làm | Chrome/Edge ≥ 135: dùng `appearance: base-select` trên `<select>` thật (đã chạy trên VM). Trình duyệt khác: giữ menu gốc. Ô cần biểu tượng hoặc dòng "+ Tạo mới": dùng thành phần `Dropdown` (mới) theo mẫu `role="listbox"` như demo. |

## 6. Ô đánh dấu, nút chọn, công tắc (Checkbox, Radio, Switch) — hiện có, chuẩn hoá (UI-023)

| Thuộc tính | Chuẩn |
|---|---|
| Kích thước | Ô 18 px, vùng bấm cả dòng (nhãn bấm được), cao tối thiểu 32 px (44 px trên cảm ứng). Công tắc 40 × 24 px. |
| Màu | Bật: `--btn`. Tắt: viền `--line-strong`. |
| Focus | `outline: 2px solid var(--brand)`, `outline-offset: 0`. |
| A11y | Công tắc dùng `<input type="checkbox" role="switch">`. Nhóm có `<fieldset>` và `<legend>`. |

## 7. Thanh chọn nhiều đoạn (Segmented control) — hiện có, chuẩn hoá (UI-014)

Một kiểu duy nhất: khung `--surface-2`, bo `--r-md`, đệm 3 px. Đoạn cao `--ctl-md` − 6 px. Đang chọn: nền `--surface`, chữ `--brand-strong` đậm 600, có viền mảnh. `role="group"` và `aria-pressed`. Dùng cho Sáng/Tối/Hệ thống và mật độ bảng.

## 8. Chip và Badge — hiện có, tách rõ (UI-013)

| | Chip (bấm được) | Badge (chỉ hiển thị) |
|---|---|---|
| Dùng cho | Bộ lọc nhanh, nhãn có thể bỏ | Trạng thái, nhãn, số lượng |
| Hình | Cao 32 px, viền 1 px `--line-strong`, bo 999, có số đếm phụ | Cao 22 px, không viền, nền nhạt theo trạng thái, bo `--r-sm`, chấm màu 6 px ở đầu |
| Đang chọn | Nền `--brand-soft`, viền và chữ `--brand-strong` | N/A |
| A11y | `<button aria-pressed>` | `<span>`; không dùng màu làm nghĩa duy nhất |

## 9. Thẻ (Card) và thẻ số liệu (KPI) — hiện có, chuẩn hoá

- Thẻ: nền `--surface`, viền 1 px `--line`, bo `--r-lg`, đệm 24 px (16 px trên điện thoại), không bóng. Đầu thẻ: biểu tượng 20 px, tiêu đề 16 px đậm 600, nút "Xem tất cả" kiểu `ghost` ở bên phải.
- Thẻ KPI kiểu Bento (lấy từ B, chỉ cho Tổng quan): bo `--r-xl`, nhãn 13 px có biểu tượng, số 20 px đậm 600, dòng phụ 12 px. Lưới 4 cột, 2 cột ở ≤ 1.199 px.

## 10. Bảng dữ liệu (Data table) — mới, dùng chung (UI-021)

| Thuộc tính | Chuẩn |
|---|---|
| Khung | Nền `--surface`, viền `--line`, bo `--r-lg`, cuộn ngang trong khung khi hẹp |
| Tiêu đề cột | Dính khi cuộn, nền `--surface-2`, chữ 12–13 px `--muted` đậm 600, viền dưới `--line-strong`. Cột sắp xếp được là `<button>`, có `aria-sort`. |
| Dòng | Mật độ Gọn 36 · Vừa 48 (mặc định) · Thoáng 60 px. Lựa chọn được lưu theo từng bảng (A4) trong cài đặt hiển thị của người dùng. Rê chuột: `--surface-2`. Dòng đang chọn: `--brand-soft`. |
| Cột | Ô đánh dấu 44 px · tên (đậm 500, cắt "…", có `title`) · số (căn phải, `tabular-nums`) · thao tác (căn phải, biểu tượng 16 px). Trên điện thoại ẩn bớt cột phụ. |
| Công cụ | Ô tìm (lọc sau 150 ms), danh sách thả xuống lọc, chip lọc nhanh, thanh chọn mật độ |
| Chọn nhiều | Thanh thao tác hàng loạt hiện khi chọn ≥ 1 dòng (`aria-live="polite"`). Ô "chọn tất cả" có trạng thái nửa chọn. |
| Phân trang | "Hiển thị 1–8 / 14", nút Trước/Sau. Từ 300 dòng trở lên: phân trang hoặc cuộn ảo. |
| Trạng thái | Đang tải: khung xương (skeleton) 3 dòng. Trống: biểu tượng, tiêu đề, gợi ý và nút "Xoá bộ lọc". Lỗi: thông báo lỗi kèm nút "Thử lại". |

## 11. Tab — hiện có, chuẩn hoá

Cao 40 px, gạch chân 2 px `--brand` cho tab đang mở, chữ `--brand-strong` đậm 600. Cuộn ngang khi không đủ chỗ. `role="tablist"`/`tab`/`tabpanel`, phím ← → chuyển tab.

## 12. Hộp thoại xác nhận (Confirm dialog) — mới, thay `window.confirm` (UI-006)

| Thuộc tính | Chuẩn |
|---|---|
| Dùng cho | Mọi thao tác xoá, ngắt kết nối, khôi phục, đặt lại. Thay toàn bộ 34 lệnh `window.confirm`. |
| Hình | Rộng tối đa 440 px, bo `--r-xl`, bóng `--shadow-pop`, nền mờ `--scrim`. Biểu tượng tròn 40 px (nguy hiểm: `--danger-soft` + `--danger`). Tiêu đề 18 px dạng câu hỏi, mô tả hậu quả (có khôi phục được không), 2 nút: Huỷ (`secondary`) và hành động (`danger` hoặc `primary`). |
| Hành vi | Focus vào nút Huỷ khi mở. Bẫy focus trong hộp. Esc hoặc bấm nền mờ thì huỷ. Focus trả về nút đã mở hộp. Mở 200 ms, đóng 120 ms. |
| A11y | `role="alertdialog"`, `aria-modal`, `aria-labelledby`, `aria-describedby` |
| API | `const ok = await confirm({ title, body, confirmLabel, tone: 'danger' })`, một hàm dùng chung trong `web/src/ui/` |

## 13. Thông báo nổi (Toast) và thông báo trong trang (Alert) — hiện có, gộp (UI-028)

- Toast: góc dưới bên phải (trên thanh dưới khi ở điện thoại), rộng tối đa 360 px, viền trái 3 px màu trạng thái, có nút đóng. Tự ẩn sau 4,5 giây, lỗi sau 8 giây. `role="status"`, lỗi dùng `role="alert"`. Chỉ một hệ toast cho cả ứng dụng (bỏ `tk-toast` riêng của Nhiệm vụ).
- Alert: nền nhạt theo trạng thái, biểu tượng 16 px, tiêu đề đậm và mô tả. Dùng cho thông báo cố định trong trang.

## 14. Vòng xoay tải (Spinner) và khung xương (Skeleton) — hiện có, gộp (UI-027)

Một vòng xoay duy nhất: 16 hoặc 20 px, nét 2 px `currentColor`, 0,8 giây một vòng. Khung xương dùng nền `--surface-2` có nhấp nháy nhẹ (tắt khi giảm chuyển động).

## 15. Thanh bên, thanh đầu trang, thanh dưới — hiện có, làm lại (UI-007, UI-008, UI-015, UI-017)

- Thanh bên: theo 06 mục 8 và 9. Mục cao 36 px, bo `--r-md`, biểu tượng 20 px. Đang chọn: nền `--brand-soft`, chữ `--brand-strong`, vạch dọc 3 px. Nhóm có tiêu đề 12 px, thu gọn được, nhớ trạng thái.
- Thanh đầu trang: cao 56 px. Thứ tự: nút menu (≤ 820 px), chọn Bộ não, tìm nhanh, 4 nút. Khoá màn hình và Sáng/Tối chỉ còn ở đây, bỏ bản trùng ở chân thanh bên (UI-017).
- Thanh dưới (≤ 820 px): 5 mục, cao 64 px, chữ 11 px. Ngoại lệ duy nhất được dùng chữ dưới 12 px, vì đi kèm biểu tượng. Đề xuất nâng lên 12 px nếu vừa.

## 16. Trạng thái trống (Empty state) — hiện có (`ui/EmptyState.tsx`), chuẩn hoá

Biểu tượng 32 px màu `--brand`, tiêu đề 16 px, một câu gợi ý, tối đa 1 nút chính. Không dùng ảnh minh hoạ lớn trong bảng.

## 17. Thành phần không có trong Eve (N/A)

Carousel, lịch dạng tháng, trình soạn thảo kéo-thả, biểu đồ nâng cao ngoài phần Thống kê hiện có: N/A trong đợt này.
