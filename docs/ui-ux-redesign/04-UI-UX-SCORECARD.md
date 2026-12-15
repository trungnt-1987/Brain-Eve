# 04 – Bảng chấm điểm hiện trạng UI/UX (Cổng 1)

Phiên bản: Eve v0.1.7 (`f4f0078`). Ngày: 15/12/2026. Thang 100 theo Mục IX của yêu cầu.
Điểm chỉ chấm trên nội dung đã kiểm chứng; phần chưa đủ dữ liệu được ghi rõ và không cộng/trừ.

## 1. Tổng điểm

| Nhóm tiêu chí | Tối đa | Điểm hiện tại | Mục tiêu sau cải tiến |
|---|---|---|---|
| Màu sắc và độ tương phản | 10 | **6** | 9 |
| Typography | 10 | **4** | 9 |
| Tính đồng nhất của Component | 15 | **6** | 13 |
| Layout và Spacing | 10 | **6** | 9 |
| Form và Button | 10 | **5** | 9 |
| Data Table và hiển thị dữ liệu | 10 | **5** (chỉ chấm trên bảng Công cụ, Nhiệm vụ, Second Brain) | 8 |
| Menu và Navigation | 10 | **7** | 9 |
| Responsive Design | 10 | **7** | 9 |
| Animation và Interaction | 5 | **3** | 4 |
| Accessibility | 5 | **4** | 5 |
| Hiệu năng giao diện | 5 | **3** | 4 |
| **Tổng** | **100** | **56** | **88** |

**Xếp loại hiện trạng:** Trung bình. Nền tảng kỹ thuật (token, a11y, reduced motion, sàn vùng chạm) tốt; điểm bị kéo xuống bởi thiếu hệ thống chung cho chữ, nút, chip, khoảng cách.

## 2. Chi tiết từng nhóm

### 2.1 Màu sắc và độ tương phản – 6/10

| Hạng mục | Nội dung |
|---|---|
| Điểm cộng | Token màu ngữ nghĩa, Sáng/Tối, 6 bảng màu; **3.208/3.208 đoạn chữ đạt AA**; màu trạng thái OK/Warn/Err đạt ≥ 5,4:1 |
| Vấn đề | Viền điều khiển 1,02–1,53:1 (UI-001); `--danger` chưa khai báo, 2,75:1 ở Tối (UI-005); 499 mã màu viết thẳng (UI-010); nền riêng Chatbot (UI-020) |
| Bằng chứng / vị trí | `ui/tokens.css:13`, `styles.css:71`, 7 file `--danger`; ảnh `kenh-nhan-tin_*`, `chatbot_*` |
| Nguyên nhân | Viền chọn theo thẩm mỹ "nhẹ" của Brand Kit, chưa tách viền trang trí và viền điều khiển; module mới tự thêm màu |
| Giải pháp | Thêm `--line-strong`, `--danger*`, `--info*`; chuyển mã màu viết thẳng vào token |
| Mục tiêu | Mọi cặp chữ ≥ 4,5:1, mọi viền điều khiển ≥ 3:1 ở 12 tổ hợp bảng màu; ≤ 20 mã màu ngoài token |

### 2.2 Typography – 4/10

| Hạng mục | Nội dung |
|---|---|
| Điểm cộng | Một font (Be Vietnam Pro) hỗ trợ tiếng Việt đầy đủ, có subset `vietnamese`; mỗi màn đúng 1 `h1` |
| Vấn đề | 51 `font-size` khai báo, 26 cỡ hiển thị (UI-002); chữ 10,4 và 11,5 px (UI-003); 12 line-height; 5 độ đậm; heading-order sai 2 màn (UI-025) |
| Bằng chứng / vị trí | Thống kê 41 file CSS; đo `getComputedStyle` 30 màn |
| Nguyên nhân | Không có thang cỡ chữ trong token; mỗi lần sửa chỉnh bằng `rem` lẻ (0,82 / 0,84 / 0,86 / 0,88 rem) |
| Giải pháp | Token `--fs-xs..2xl`, `--lh-*`, `--fw-regular/medium/semibold` |
| Mục tiêu | ≤ 8 cỡ chữ, 3 độ đậm, 3 line-height, không chữ < 12 px |

### 2.3 Tính đồng nhất của Component – 6/15

| Hạng mục | Nội dung |
|---|---|
| Điểm cộng | Đã có `.tabs`, `.empty-state`, `.page-intro`, `.switch`, `--btn-h` dùng chung; icon Lucide nhất quán |
| Vấn đề | 33 selector nút / ~40 class (UI-004); ≥ 6 kiểu chip/badge (UI-013); 4 kiểu segmented (UI-014); 34 `window.confirm` (UI-006); 4 spinner, 2 toast (UI-027, 028); 25 bo góc (UI-012) |
| Bằng chứng / vị trí | `02-CURRENT-UI-INVENTORY.md` mục 3–5 |
| Nguyên nhân | Không có thư viện component nội bộ; mỗi đợt tính năng (Đợt 1–5, v0.1.x) thêm CSS riêng với tiền tố riêng |
| Giải pháp | Bộ component chuẩn nội bộ bằng React + CSS thuần (không thêm thư viện): Button, Input, Select, Segmented, Chip, Badge, Card, Dialog, ConfirmDialog, Toast, Spinner, DataTable, PageHeader |
| Mục tiêu | Mỗi loại 1 component; class cũ ánh xạ hoặc xoá |

### 2.4 Layout và Spacing – 6/10

| Hạng mục | Nội dung |
|---|---|
| Điểm cộng | Khung Sidebar + thanh trên ổn định; 3 cột chat kéo đổi cỡ; lưới Tổng quan tuỳ chỉnh được |
| Vấn đề | Không spacing scale (trộn px/rem); vùng nội dung căn trái 1280 px (UI-018); tiêu đề trang/mục không đồng nhất (UI-019); thẻ Dự án cắt tên (UI-031); thẻ Tổng quan cao không đều |
| Bằng chứng / vị trí | `shell.css:429,434,440`; ảnh `tong-quan_2560x1440`, `du-an_1440x900`, `chatbot_1440x900` |
| Nguyên nhân | Thiếu token spacing và component PageHeader/SectionHeader |
| Giải pháp | Spacing 4/8/12/16/24/32/48/64 px; PageHeader, SectionHeader; container căn giữa |
| Mục tiêu | 100% khoảng cách từ token; mọi màn cùng cấu trúc tiêu đề |

### 2.5 Form và Button – 5/10

| Hạng mục | Nội dung |
|---|---|
| Điểm cộng | Input/Select đã thống nhất 34 px ở đa số chỗ; label hiển thị (không dùng placeholder thay label); sàn 44 px trên cảm ứng |
| Vấn đề | 17 chiều cao nút; nút cạnh nhau khác cỡ (UI-004); viền ô nhạt (UI-001); focus mỏng (UI-009); nút vô hiệu trước khi nhập (UI-022); 4 kiểu segmented |
| Bằng chứng / vị trí | Đo 302+ nút; `LoginPage.tsx:143`; ảnh `cd-sao-luu_*`, `kenh-nhan-tin_*` |
| Nguyên nhân | `--btn-h` mới có từ v0.1.5, nhiều màn còn đặt `padding`/`height` riêng |
| Giải pháp | Button 3 size × 5 variant; Input 3 size dùng chung chiều cao với Button; vòng focus 2 px |
| Mục tiêu | ≤ 3 chiều cao nút; mọi form theo một mẫu label–ô–lỗi |

### 2.6 Data Table và hiển thị dữ liệu – 5/10

| Hạng mục | Nội dung |
|---|---|
| Điểm cộng | Có tìm kiếm + lọc (Công cụ); Nhiệm vụ có Bảng/Danh sách/Lịch; Empty State chung |
| Vấn đề | Không mật độ, không sort, không sticky header ở bảng Công cụ; hàng cao 64–110 px vì mô tả dài (UI-021); mô tả tiếng Anh (UI-033) |
| Bằng chứng / vị trí | `cd-cong-cu_1440x900.png`; `features/tools/*` |
| Chưa chấm (N/A) | Thống kê Chatbot, Mức dùng, Sao lưu, Hoạt động tự học: **chưa đủ dữ liệu** (UI-034) |
| Giải pháp | `DataTable` chung: sticky header, cắt 2 dòng + "Xem thêm", mật độ Compact 36 / Comfortable 44 / Spacious 52 px, sort cột chính |
| Mục tiêu | Bảng 36 dòng xem được ≥ 10 dòng/màn 900 px |

### 2.7 Menu và Navigation – 7/10

| Hạng mục | Nội dung |
|---|---|
| Điểm cộng | Nhóm thu/mở, rail khi thu gọn, chấm đỏ cập nhật, menu tài khoản, thanh dưới điện thoại, chuyển hướng địa chỉ cũ, mọi mục Cài đặt ≤ 2 lần bấm |
| Vấn đề | Tên nhóm bị cắt (UI-007); nhóm 8 mục trộn nhiều loại (UI-015); tên mục khác nhau giữa desktop và điện thoại (UI-016); Khoá, Sáng/Tối lặp 2 nơi (UI-017) |
| Bằng chứng / vị trí | `shell/nav.ts`, `shell.css:70`, `vi.json:707` |
| Giải pháp | Tách nhóm "Công việc" và "Trợ lý AI"; tên ngắn thống nhất; một vị trí cho mỗi hành động |
| Mục tiêu | Mỗi nhóm ≤ 5 mục, tên hiện đủ VI/EN |

### 2.8 Responsive Design – 7/10

| Hạng mục | Nội dung |
|---|---|
| Điểm cộng | **Không tràn ngang ở cả 8 kích thước**; điện thoại có thanh dưới, Nhiệm vụ chuyển thành danh sách gọn; sàn 44 px cho nút, ô, tab |
| Vấn đề | Máy tính bảng 768–1024 px Sidebar luôn mở, chiếm 27–35% (UI-008); màn ≥ 1920 bỏ trống (UI-018); checkbox/switch < 44 px trên cảm ứng (UI-023); 12 điểm breakpoint khác nhau (10 max-width, 2 min-width) |
| Bằng chứng / vị trí | Ảnh `*_768x1024`, `*_1024x768`, `*_2560x1440`; đo vùng chạm 390×844 |
| Giải pháp | Breakpoint token (sm 640 / md 768 / lg 1024 / xl 1280 / 2xl 1536); rail tự động ở tablet |
| Mục tiêu | Vùng nội dung ≥ 80% ở tablet; mọi điều khiển cảm ứng ≥ 44 px |

### 2.9 Animation và Interaction – 3/5

| Hạng mục | Nội dung |
|---|---|
| Điểm cộng | `prefers-reduced-motion` toàn cục; phần lớn dùng `transform`/`opacity`, 100–200 ms |
| Vấn đề | Dialog, dropdown, toast hiện tức thì; 1 chỗ `transition: width`; không token thời lượng/easing; hover không đồng nhất (UI-029) |
| Giải pháp | Token motion; fade + scale cho lớp nổi; hover/active chung trong component |
| Mục tiêu | Mọi lớp nổi có chuyển cảnh 150–250 ms, tắt khi reduced motion |

### 2.10 Accessibility – 4/5

| Hạng mục | Nội dung |
|---|---|
| Điểm cộng | axe: 1 loại lỗi trên 60 lượt quét; Lighthouse 98–100; skip link; `scroll-padding` chống che focus (2.4.11); dialog có quản lý phím |
| Vấn đề | 2.5.3 ở thẻ Dự án (UI-024); 1.4.11 viền ô (UI-001); focus mỏng (UI-009); heading-order (UI-025) |
| Chưa kiểm | Screen reader thực tế (NVDA/VoiceOver), Safari/Firefox |
| Mục tiêu | axe 0 lỗi; Lighthouse 100 ở 5 màn ưu tiên |

### 2.11 Hiệu năng giao diện – 3/5

| Hạng mục | Nội dung |
|---|---|
| Điểm cộng | Lighthouse 95–96; TBT 0 ms; CLS ≤ 0,035; hoạt ảnh nhẹ |
| Vấn đề | 1 file JS 2,45 MB (715 KB gzip), ~430 KB không dùng; CSS 309 KB; font tải cả `.woff` và `.woff2`; logo PNG (UI-026) |
| Lưu ý | Đo trên cùng máy với server: FCP/LCP thực tế qua mạng sẽ chậm hơn |
| Giải pháp | Tách code theo route bằng `React.lazy` (sẵn có trong React, không thêm thư viện) |
| Mục tiêu | JS trang đầu < 400 KB gzip; LCP < 2,5 s trên VPS qua 4G |
