# 06. Hệ thiết kế Eve Brain, phương án A "Rõ ràng" (Cổng 3)

| Mục | Nội dung |
|---|---|
| Phiên bản tài liệu | 1.0, ngày 15/12/2026 |
| Phương án | A "Rõ ràng" (Flat / Swiss). Lấy thêm từ B: thẻ số liệu kiểu Bento ở màn Tổng quan. Lấy thêm từ C: mật độ Gọn cho bảng. Chủ sở hữu chọn ngày 15/12/2026 lúc 09:15. |
| Bản nền | Eve v0.1.7 (`f4f0078`), `web/src/ui/tokens.css` |
| Tài liệu đi kèm | 07 (chuẩn thành phần), 08 (token dạng JSON), 09 (lộ trình), 10 (danh sách kiểm thử), 11 (rủi ro và quay lại) |
| Demo tham chiếu | `demo/index.html`, chọn phương án A |

Các quyết định của chủ sở hữu được áp dụng trong tài liệu này:

| Ngày, giờ | Quyết định |
|---|---|
| 15/12 05:45 | Mặc định chế độ "Hệ thống". Giữ 6 bảng màu, được chỉnh nhẹ nhưng giữ tông chính. Mô tả công cụ giữ tiếng Anh. Nội dung rộng tối đa 1.280 px. Giữ màu Brand Kit V1.3. |
| 15/12 05:51 | 4 nút trên thanh đầu trang bằng nhau. Nút Chuông và Phê duyệt theo kiểu mẫu: tông cam, có số đếm. |
| 15/12 08:59 | Khi focus không có quầng mờ. Chỉ đường viền của chính ô đổi màu và đậm lên. |
| 15/12 09:00 | Danh sách thả xuống theo kiểu thẻ bo góc, mục có biểu tượng, mục đang chọn chữ đậm. |
| 15/12 09:15 | A2: gom menu thành 4 phần. A3: trên điện thoại, nút Khoá màn hình chuyển vào menu tài khoản. A4: mật độ bảng mặc định là "Vừa", Eve nhớ lựa chọn theo từng bảng. |
| 23/12 08:30 | Điện thoại (≤ 720 px) có bố cục riêng, xem mục 8.1. Máy tính và máy tính bảng giữ nguyên. |

---

## 1. Nguyên tắc

| # | Nguyên tắc | Vì sao |
|---|---|---|
| 1 | **Rõ trước, đẹp sau.** Phân tầng bằng đường kẻ mảnh và khoảng trắng, không dùng bóng cho thẻ. | Eve là công cụ làm việc hằng ngày, người dùng cần quét thông tin nhanh. |
| 2 | **Một giá trị cho một việc.** Mọi màu, cỡ chữ, khoảng cách, bo góc, chiều cao và thời lượng chuyển động đều lấy từ token. Không viết mã màu thẳng trong CSS của từng màn. | Sửa 499 mã màu viết thẳng (UI-010) và 51 cỡ chữ (UI-002). Đổi một token là đổi cả ứng dụng. |
| 3 | **Cùng cỡ thì cao bằng nhau.** Ô nhập, ô chọn và nút cùng cỡ có cùng chiều cao. | Sửa 17 chiều cao nút (UI-004). |
| 4 | **Không quầng mờ.** Focus và trạng thái mở chỉ đổi màu viền và làm viền đậm lên. | Quyết định của chủ sở hữu, 15/12 08:59. |
| 5 | **Đạt chuẩn WCAG 2.2 AA ở mọi tổ hợp.** 6 bảng màu × Sáng/Tối. | Đo được ở Cổng 2: 6.840/6.840 phần tử chữ đạt. |
| 6 | **Cảm ứng ≥ 44 px.** Mọi vùng bấm trên màn ≤ 820 px cao tối thiểu 44 px. Riêng 4 nút đầu trang hiển thị 36 px, vùng chạm 44 px nhờ lề vô hình. | WCAG 2.5.8; sửa UI-023. |
| 7 | **Không bỏ chức năng.** Chỉ đổi cách trình bày. API, dữ liệu, quyền và logic nghiệp vụ giữ nguyên. | Ràng buộc của nhiệm vụ. |

---

## 2. Màu

### 2.1 Cấu trúc 3 lớp

| Lớp | Ví dụ | Ai dùng |
|---|---|---|
| Nguyên thủy (primitive) | Mã HEX trong `tokens.css`, chỉ khai báo ở đây | Không màn nào dùng trực tiếp |
| Ngữ nghĩa (semantic) | `--bg`, `--surface`, `--ink`, `--muted`, `--line`, `--line-strong`, `--brand`, `--btn`, `--ok`, `--warn`, `--danger`, `--info`, `--notice` | CSS của mọi màn |
| Thành phần (component) | `--input-border`, `--focus-ring`, `--row-h` | CSS dùng chung trong `styles.css` |

Giữ tên token hiện có để giảm thay đổi: `--err` vẫn còn, `--danger` là bí danh của nó. Các tên cũ (`--fg`, `--card`, `--border`, `--accent`, `--error`) tiếp tục trỏ về tên mới đến hết giai đoạn 4 trong 09.

### 2.2 Nền trung tính (bảng màu Eve, áp dụng cho cả 6 bảng màu)

| Token | Sáng | Tối | Dùng cho |
|---|---|---|---|
| `--bg` | #f6f8fb | #0a1120 | Nền ứng dụng |
| `--surface` | #ffffff | #0f182a | Thẻ, bảng, hộp thoại, thanh bên |
| `--surface-2` | #f1f4f8 | #16213a | Tiêu đề cột bảng, nền nút phụ, mục đang trỏ |
| `--surface-3` | #e8edf4 | #1d2a46 | Rê chuột trên nền `--surface-2`, ô bị vô hiệu |
| `--ink` | #14233a | #e8eef8 | Chữ chính |
| `--muted` | #4d5d73 | #a3b1c6 | Chữ phụ, biểu tượng |
| `--line` | #e2e8f0 | #223049 | Đường kẻ ngăn, viền thẻ |
| `--line-strong` | #7d8aa0 | #6b7c98 | Viền ô nhập, ô chọn, ô đánh dấu, công tắc (≥ 3:1) |
| `--scrim` | rgb(15 23 42 / 45%) | rgb(0 0 0 / 60%) | Nền mờ sau hộp thoại |

### 2.3 Màu thương hiệu theo 6 bảng màu

| Bảng màu | Sáng `--brand` / `--btn` | Tối `--brand` / `--btn` (chữ trên nút) | Ghi chú |
|---|---|---|---|
| Eve Xanh (mặc định) | #2567cb / #1c5fc5 | #79afff / #c3dcff (#071324) | Brand Kit V1.3, không đổi |
| Rừng | #1f7a52 / #1b6e49 | #6fd3a2 / #b9ecd2 (#04140c) | Giữ tông |
| Hổ phách | #a64a17 / #a8481a | #ffab76 / #ffd2b3 (#2a1206) | Giữ tông. Xem 2.5 về số đếm cam. |
| Tím đêm | #6941c6 / #5f3bb8 | #b9a2ff / #d9ccff (#160d33) | Giữ tông |
| Biển sâu | #046570 / #024950 | #4cc6cf / #afdde5 (#00181b) | Chỉnh nhẹ để chữ trên nút đạt AA |
| Hoàng hôn | #ac3b61 / #a3365b | #f28db0 / #edc7b7 (#2a0a17) | Giữ tông |

Mỗi bảng màu còn có `--brand-strong` (chữ của mục đang chọn), `--brand-soft` (nền của mục đang chọn), `--btn-hover`. Giá trị đầy đủ nằm trong 08.

### 2.4 Màu trạng thái (giống nhau ở mọi bảng màu)

| Token | Sáng (chữ / nền nhạt) | Tối (chữ / nền nhạt) | Tương phản thấp nhất |
|---|---|---|---|
| `--ok` | #17784a / #e3f3ea | #4cc38a / #12301f | 4,78:1 |
| `--warn` | #8a5300 / #fcf0d9 | #e8a948 / #362810 | 5,61:1 |
| `--danger` (= `--err`) | #c2362c / #fbe7e5 | #ff8a7d / #3a1a17 | 4,58:1 |
| `--info` | #1d5fae / #e3eefb | #7db5ff / #14284a | 5,42:1 |
| `--notice` | #c2410c / #fff1e8 (viền #f3b48c) | #ff8a4c / #3a1d0c (viền #9a4a22) | 4,69:1 |

`--danger` đã được khai báo đầy đủ, nên bỏ hết 4 màu dự phòng viết thẳng hiện nay (UI-005).

### 2.5 Quy tắc dùng màu

- Màu không phải là cách duy nhất để báo trạng thái: badge luôn có chữ, có thể thêm chấm màu.
- Màu cam `--notice` chỉ dùng cho Chuông, Phê duyệt và số đếm chưa đọc, không dùng cho mục đích khác.
- Ở bảng màu Hổ phách, số đếm cam gần với màu chính. Đề xuất: giữ màu cam nhưng tăng viền ngoài 2 px màu `--surface` để số đếm tách khỏi nền. Chủ sở hữu xem trên VM rồi chốt.
- Nền ứng dụng ở chế độ Tối giữ dải chuyển của Brand Kit (#020817 sang #0f172a) cho `--bg`. Các mặt phẳng phía trên dùng màu đặc.

---

## 3. Chữ

Font: **Be Vietnam Pro** (đã nhúng bộ chữ tiếng Việt), dự phòng `system-ui`. Mọi cỡ chữ viết bằng `rem` để tuỳ chọn cỡ chữ Nhỏ/Lớn hiện có (`data-font-size`) vẫn hoạt động.

| Token | Cỡ | rem | Độ đậm | Dùng cho |
|---|---|---|---|---|
| `--fs-xs` | 12 px | 0.75 | 500 | Chú thích, nhãn badge, số đếm. Cỡ nhỏ nhất. |
| `--fs-sm` | 13 px | 0.8125 | 400 / 500 | Chữ phụ, nhãn ô nhập, tiêu đề cột bảng |
| `--fs-md` | 14 px | 0.875 | 400 | Chữ thân, ô nhập, nút, dòng bảng |
| `--fs-lg` | 16 px | 1 | 600 | Tiêu đề thẻ |
| `--fs-xl` | 18 px | 1.125 | 600 | Tiêu đề hộp thoại, tiêu đề màn trên điện thoại |
| `--fs-2xl` | 20 px | 1.25 | 600 | Tiêu đề màn, số liệu KPI |
| `--fs-3xl` | 24 px | 1.5 | 600 | Lời chào màn Tổng quan |

Chiều cao dòng: 1,25 (tiêu đề), 1,5 (thân), 1,65 (đoạn văn dài trong Trò chuyện và Second Brain). Độ đậm chỉ dùng 400, 500, 600. Riêng số đếm dùng 700. Mỗi màn có đúng một `h1`, không nhảy cấp tiêu đề (UI-025).

---

## 4. Khoảng cách, kích thước, bo góc

| Nhóm | Giá trị |
|---|---|
| Khoảng cách (lưới 4/8) | `--sp-1` 4 · `--sp-2` 8 · `--sp-3` 12 · `--sp-4` 16 · `--sp-5` 24 · `--sp-6` 32 · `--sp-7` 48 · `--sp-8` 64 px |
| Chiều cao điều khiển | `--ctl-sm` 32 · `--ctl-md` 36 (mặc định) · `--ctl-lg` 44 px. Trên màn ≤ 820 px: mọi cỡ tối thiểu 44 px. |
| Nút thanh đầu trang | 36 × 36 px trên mọi thiết bị, kể cả màn cảm ứng (chủ sở hữu chốt 15/12 10:45); vùng chạm vẫn 44 px nhờ lề vô hình, cách nhau 10 px |
| Biểu tượng | 16 px (trong nút nhỏ, badge, dòng menu), 20 px (mặc định), 24 px (trạng thái trống, tiêu đề lớn). Nét 2 px, bộ Lucide. |
| Bo góc | `--r-sm` 6 (badge, chip nhỏ) · `--r-md` 8 (nút, ô nhập, dòng menu) · `--r-lg` 10 (thẻ, bảng) · `--r-xl` 12 (menu thả xuống, hộp thoại, thẻ KPI kiểu Bento) · `--r-full` 999 (viên số đếm) |
| Dòng bảng | Gọn 36 · Vừa 48 (mặc định) · Thoáng 60 px |
| Thanh bên | 256 px trên máy tính; dải biểu tượng 72 px ở 821–1.199 px; ngăn kéo 280 px ở ≤ 820 px |
| Thanh đầu trang | Cao 56 px |
| Nội dung | Rộng tối đa 1.280 px, căn giữa, lề 24 px (16 px trên điện thoại) |

---

## 5. Bóng đổ và lớp

| Token | Giá trị | Dùng cho |
|---|---|---|
| `--shadow-card` | none | Thẻ, bảng (phân tầng bằng viền `--line`) |
| `--shadow-menu` | 0 10px 28px rgb(15 23 42 / 12%), 0 2px 6px rgb(15 23 42 / 6%) | Menu thả xuống, bảng thông báo nhanh |
| `--shadow-pop` | 0 12px 32px rgb(15 23 42 / 14%) | Hộp thoại |
| Chế độ Tối | Bóng đậm hơn: rgb(0 0 0 / 50%) | |

Thang z-index (sửa UI-030): `--z-sticky` 10 · `--z-drawer` 40 · `--z-dropdown` 50 · `--z-modal` 60 · `--z-toast` 70.

---

## 6. Trạng thái tương tác

| Trạng thái | Cách thể hiện |
|---|---|
| Rê chuột | Nút phụ và ô: nền chuyển sang `--surface-2` hoặc `--surface-3`. Ô nhập: viền chuyển sang `--muted`. |
| Focus (bàn phím) và đang mở | Viền đổi sang `--brand` và đậm lên 2 px (viền 1 px + `box-shadow: inset 0 0 0 1px`). Nút tô nền, ô đánh dấu, công tắc: `outline: 2px solid var(--brand)` với `outline-offset: 0`. **Không dùng quầng mờ.** |
| Đang chọn (menu, thanh bên) | Chữ `--brand-strong`, độ đậm 600, nền `--brand-soft`. Thanh bên có thêm vạch dọc 3 px màu `--brand` ở mép trái. |
| Vô hiệu | Nền `--surface-3`, chữ `--muted`, con trỏ "not-allowed". Không dùng độ mờ dưới 0,5. |
| Đang tải | Nút giữ nguyên độ rộng, hiện vòng xoay và chữ "Đang lưu…". Không khoá nút trước khi người dùng bấm (UI-022). |
| Lỗi | Viền `--danger`, dòng lỗi có biểu tượng ngay dưới ô, kèm hộp tóm tắt lỗi ở đầu biểu mẫu. Đặt `aria-invalid="true"`. |

---

## 7. Chuyển động

| Token | Thời lượng | Dùng cho |
|---|---|---|
| `--dur-fast` | 120 ms | Rê chuột, đổi màu, mở menu thả xuống |
| `--dur-base` | 200 ms | Hộp thoại, toast, xoay mũi tên |
| `--dur-slow` | 280 ms | Ngăn kéo thanh bên, số đếm nảy |

Đường cong: `--ease-out` cubic-bezier(.2,.8,.2,1) khi xuất hiện, `--ease-in` cubic-bezier(.4,0,1,1) khi biến mất. Chỉ động `opacity` và `transform`, không động `width`/`height` (UI-029). Tắt hết chuyển động khi người dùng bật "giảm chuyển động". Riêng hiệu ứng vòng lan của Chuông và Phê duyệt cũng phải tắt.

---

## 8. Bố cục và responsive

| Độ rộng khung | Thanh bên | Điều hướng | Điều khiển |
|---|---|---|---|
| ≥ 1.200 px | Mở 256 px, nhóm thu gọn được | Thanh đầu trang: chọn Bộ não, tìm nhanh (Ctrl F), 4 nút | 36 px |
| 821–1.199 px | Dải biểu tượng 72 px, có chú thích khi rê chuột | Như trên, ẩn phím tắt | 36 px |
| ≤ 820 px | Ngăn kéo 280 px, mở bằng nút menu hoặc "Thêm" | Thanh dưới 5 mục: Tổng quan, Trò chuyện, Nhiệm vụ, Kênh, Thêm | 44 px |
| ≤ 480 px | Như trên | Ẩn nút Khoá màn hình, chuyển vào menu tài khoản (A3) | 44 px |

Breakpoint: chỉ dùng 3 mốc 480 / 820 / 1.200 px (hiện có 12 mốc). Màn Tổng quan: 4 thẻ KPI kiểu Bento (bo 12 px, số liệu 20 px) trên lưới 12 cột. Từ 1.199 px trở xuống còn 2 cột.

### 8.1. Bố cục điện thoại (v0.1.29, sửa v0.1.31, khung ≤ 720 px)

Mã ở `web/src/shell/phone/` (thanh trên, menu "Thêm"), `web/src/ui/phoneKit.tsx` (hàng, tab, chip, ô, công tắc) và `web/src/ui/Sheet.tsx` (bảng trượt từ dưới lên). Mỗi màn hình tự rẽ nhánh bằng `usePhone()`.

| Thành phần | Quy cách |
|---|---|
| Thanh trên | Cao 48 px: tên màn hình, tên Bộ não; tối đa 5 biểu tượng 44 × 44 px (tìm, dấu cộng, Phê duyệt, chuông, "⋯"), hẹp nhất 36 px ở khung 320 px. Màn hình con có mũi tên quay lại |
| Thanh dưới | 70 px: viền 1, nút 57, đệm đáy 12 (cộng vùng an toàn của máy). Nội dung nút sát mép trên 4 px, biểu tượng 22 px, chữ 12 px; ẩn trong cuộc chat với khách |
| Menu "Thêm" | Ô cao 74 px, biểu tượng 28 px, chữ 13 px, cách 6 px. Hàng tài khoản 70 px, nút 46 × 52 px, biểu tượng 26 px, đệm phải 16 px, ảnh đại diện 36 px |
| Tab | Đủ chỗ thì một hàng. Thiếu chỗ thì chia trang (`ui/tabPages.ts`): mỗi trang chỉ có tab hiện đủ chữ, không tab nào ở cả hai trang, 44 px bên phải dành cho ba mũi tên sáng lần lượt (đứng yên khi máy đặt giảm chuyển động). Tab đang chọn luôn nằm trong trang đang thấy |
| Trợ lý | Mở ra danh sách đầy đủ; chạm một dòng mới vào chat |
| Nút, chip, ô nhập | Vẽ 32, 28 và 36 px; vùng bấm của nút và chip vẫn cao 44 px nhờ `::after`. Ô nhập dùng chữ 16 px để iPhone không tự phóng to |
| Hàng | 44 px (một dòng), 52 px (hai dòng), 58 px (có ảnh đại diện), chạy sát hai mép |
| Thao tác | Một thao tác chính trên thanh trên, phần còn lại trong "⋯". Mục xoá đứng cuối, màu đỏ, có vạch ngăn |
| Phần giải thích | Không nằm trên trang; mở bằng "⋯ > Giải thích trang này" |
| Bộ lọc | Một hàng chip vuốt ngang |
| Cỡ chữ | Mọi cỡ chữ và chiều cao dòng ghi bằng rem để theo Cài đặt > Hiển thị > Cỡ chữ; ô nhập ghi `max(16px, 1rem)` |
| Thông báo của trang | Bọc trong `<Said>`: khi đang mở bảng trượt thì câu báo hiện ở đầu bảng, không bị che phía sau. Xoá câu cũ trước khi gửi lần nữa |
| Chữ đang nhập | Bảng trượt có biểu mẫu tự hỏi lại trước khi đóng bằng cách chạm ra ngoài, chạm hoặc kéo tay nắm xuống, phím Esc hoặc nút Back. Phần không phải chữ (chọn ảnh, chọn mục) khai báo thêm: biểu mẫu nằm TRONG bảng trượt dùng `useUnsaved()`, biểu mẫu tự vẽ ra bảng trượt truyền `unsaved` cho `Sheet`; hộp riêng và biểu mẫu chiếm cả màn hình (Việc mới cho Eve, Bot mới) dùng `useLeave()` cùng `useLayer()`. Chữ do trang giữ (không nằm trong biểu mẫu của bảng) phải xoá trong `onClose` hoặc `onLeave` |
| Nút Back của trình duyệt | Đang mở bảng trượt, hộp riêng hoặc câu hỏi xác nhận thì Back đóng lớp trên cùng, trang bên dưới giữ nguyên (`ui/layers.ts`). Màn hình mở đầu tiên của lượt truy cập không có trang Eve nào phía sau: lúc mở lớp đầu tiên `layers.ts` thêm một bước lịch sử giống hệt để Back vẫn chỉ đóng lớp. Hộp riêng gọi `useLayer()`; hộp dùng `useDialogKeys()` đã có sẵn |
| Xoay máy | Chữ đang nhập, mục đang mở trong biểu mẫu mà hai bố cục cùng vẽ thì giữ bằng `useKept(khoá, giá trị đầu)`, không dùng `useState`. Mỗi đối tượng một khoá (kèm id). Hộp thoại có mục chỉ bản dọc mới vẽ thì gọi `useForget(tiền tố khoá)` để quên khi đóng. Mục chỉ một bố cục vẽ được giữ dù máy để ngang bao lâu; đổi trang hoặc trở lại bố cục đó mà mục không còn thì quên. Nhờ vậy tờ bản dọc cũng biết chữ gõ lúc máy để ngang và hỏi trước khi bỏ. Bảng chỉ coi chữ là đã lưu khi máy chủ nhận yêu cầu gửi đi (`web/src/sending.ts`), nên bị từ chối thì vẫn hỏi. Lỗi lưu giữ bằng `useKeptNote` để câu trả lời đến sau khi xoay vẫn hiện. `PhoneFold` có thể trùng tiêu đề thì đặt `name` riêng |

---

## 9. Cấu trúc menu (A2)

| Phần | Mục |
|---|---|
| Nhóm trên cùng (không tiêu đề) | Tổng quan · Trò chuyện · Second Brain · Tệp tin |
| Công việc | Dự án · Nhiệm vụ · Cuộc họp (v0.1.30) · Việc định kỳ |
| Trợ lý AI | Trợ lý · Team · Chatbot · Kỹ năng · Tự học |
| Kết nối | Kết nối MCP · Kênh nhắn tin · Webhook |
| Chân thanh bên | Cài đặt · Tài khoản (menu: Hồ sơ, Khoá màn hình trên điện thoại, Đăng xuất) |

Các mục khác hiện có trong `shell/nav.ts` (ví dụ Phê duyệt, Mức dùng, Sao lưu, Cập nhật) giữ nguyên chỗ trong Cài đặt hoặc ở 4 nút đầu trang. Không bỏ mục nào. Danh sách đối chiếu từng mục cũ sang chỗ mới làm ở giai đoạn 2 trong 09, và chủ sở hữu duyệt trước khi sửa mã.

---

## 10. Nội dung chữ

- Văn phong trung tính, dùng cho nhiều người dùng. Không xưng "anh". Ví dụ "Vui lòng thử lại sau", "Bấm Lưu để áp dụng".
- Dùng "Model" và "Models", không dùng "Engine".
- Tên hiển thị là "Eve". Chữ trên logo là "Eve Brain".
- Thông báo lỗi nói rõ việc gì hỏng và người dùng làm gì tiếp theo.
- Mô tả công cụ do máy chủ trả về giữ tiếng Anh.
