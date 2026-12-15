# 01 – Báo cáo kiểm tra UI/UX tổng thể EveBrain (Cổng 1)

| Mục | Nội dung |
|---|---|
| Phiên bản kiểm tra | Eve v0.1.7, nhánh `eve`, commit `f4f0078` |
| Ngày kiểm tra | 15/12/2026 |
| Môi trường | Bản chạy **local** dựng riêng cho kiểm tra (không phải Production, không phải VPS) |
| Dữ liệu | Tài khoản thử `auditor`, dữ liệu giả lập (7 việc, 3 dự án, 5 ghi chú, 1 hội thoại), Model giả lập của bộ E2E (`fake_ollama.py`) |
| Phạm vi | Toàn bộ giao diện web (`web/`), 30 màn hình + trang đăng nhập + hộp chào mừng |
| Không thay đổi | Mã nguồn ứng dụng, `package.json`, lockfile, Backend, API, Database |
| Kỹ năng sử dụng | UI/UX Pro Max (domain `ux`, `product`; quy chuẩn `quick-reference.md`, `pro-rules.md`) |

Ký hiệu trạng thái dùng trong mọi tài liệu:

| Ký hiệu | Ý nghĩa |
|---|---|
| **Đã kiểm chứng** | Đo bằng công cụ hoặc đọc được trong mã nguồn và thấy trên ảnh chụp |
| **Nghi ngờ** | Thấy dấu hiệu trong mã nguồn hoặc một trạng thái, chưa tái hiện đủ |
| **Chưa đủ dữ liệu** | Không truy cập được trạng thái đó trong bản local (ví dụ cần kênh thật, cần lỗi thật) |

---

## 1. Tóm tắt điều hành

| Chỉ số | Kết quả |
|---|---|
| Điểm hiện trạng | **56/100** (chi tiết ở `04-UI-UX-SCORECARD.md`) |
| Số vấn đề | 34 vấn đề: P0 = 0, P1 = 9, P2 = 17, P3 = 8 (chi tiết ở `03-UI-UX-ISSUES.md`) |
| Độ tương phản chữ | 3.208 đoạn chữ đo trên 30 màn hình × 2 chế độ: **0 đoạn dưới chuẩn AA** |
| Độ tương phản viền ô nhập | **1,02 – 1,53 : 1**, dưới chuẩn 3:1 của WCAG 1.4.11 ở cả Sáng và Tối |
| Cỡ chữ | **51 giá trị** `font-size` khai báo trong CSS, **26 cỡ** thực sự hiển thị, có cỡ 10,4 px và 11,5 px |
| Chiều cao nút | **17 chiều cao khác nhau** (24 → 60 px); mỗi màn hình có 4–8 chiều cao nút |
| Mã màu viết thẳng | **499** mã HEX/`rgb()` ngoài `tokens.css` |
| axe-core (WCAG 2.2 AA) | 1 loại lỗi (`label-content-name-mismatch`, 6 phần tử, màn Dự án) |
| Lighthouse (desktop, bản build) | Performance 95–96, Accessibility 98–100, Best Practices 96–100 |
| Bundle | 1 file JS **2,45 MB** (715 KB gzip), CSS **309 KB**; Lighthouse báo ~430 KB JS không dùng ở trang đầu |
| Tràn ngang | Không có ở cả 8 kích thước màn hình đã thử |

**Nhận định chung:** nền tảng kỹ thuật tốt hơn cảm nhận bằng mắt. Đã có Design Tokens màu ngữ nghĩa, 6 bảng màu, Sáng/Tối, `prefers-reduced-motion`, sàn vùng chạm 44 px trên màn cảm ứng, chữ đạt AA. Vấn đề chính nằm ở **tính đồng nhất**: mỗi màn hình tự định nghĩa cỡ chữ, chiều cao nút, bo góc, màu riêng (41 file CSS, 8.455 dòng, 33 kiểu class nút). Đây là nguyên nhân trực tiếp của các vấn đề anh đã nêu ở Mục II.

**Vấn đề nghiêm trọng nhất (P1):**
1. Viền ô nhập, Select, Textarea gần như không thấy (1,3:1) → khó nhận ra đâu là ô cần nhập.
2. Thang cỡ chữ không tồn tại: 26 cỡ hiển thị, nhiều cỡ lẻ (13,6 / 14,08 / 14,72 px), có chữ 10,4 px.
3. Nút không đồng bộ: 17 chiều cao, nút cạnh nhau khác cỡ chữ và chiều cao (Kênh nhắn tin, Sao lưu, Cộng sự).
4. Màu "nguy hiểm" ở 7 module dùng 4 mã đỏ dự phòng khác nhau, không có biến thể Tối → chữ lỗi chỉ đạt **2,75:1** trên nền tối.
5. 34 chỗ dùng hộp `window.confirm()` của trình duyệt, khác hẳn 30 hộp thoại tự thiết kế.

---

## 2. Phương pháp và công cụ

| Bước | Cách làm | Công cụ |
|---|---|---|
| Đọc mã nguồn | `web/src` (174 file `.tsx`, 41 file `.css`), `tokens.css`, `styles.css`, `nav.ts`, `AppShell.tsx` | grep, đọc tay |
| Thống kê CSS | Đếm `font-size`, `font-weight`, `border-radius`, `z-index`, `transition`, `@media`, mã màu, biến CSS chưa khai báo | Script đếm (không ghi vào dự án) |
| Chạy ứng dụng | Server `eve serve` (venv riêng) + `vite` dev, dữ liệu trong thư mục tạm ngoài dự án | Python 3.13, Node 22 |
| Chụp ảnh | 30 màn hình × Sáng/Tối ở 1440×900; 8 màn hình chính ở 1920×1080, 2560×1440, 1366×768, 1024×768, 768×1024, 390×844, 360×800 | Playwright + Chromium có sẵn |
| Accessibility | axe-core 4 (thẻ `wcag2a/aa`, `wcag21a/aa`, `wcag22aa`) trên 60 lượt trang | axe-core cài ngoài dự án |
| Độ tương phản | Tính từ màu thực tính toán (`getComputedStyle`), trộn alpha và opacity, so với nền thực | Script trong trình duyệt |
| Vùng chạm | Đo kích thước mọi nút, ô, tab trên 390×844 cảm ứng | Playwright |
| Hiệu năng | `vite build` ra thư mục tạm `/tmp`, `vite preview`, Lighthouse 12 desktop cho Đăng nhập, Tổng quan, Trò chuyện, Nhiệm vụ | Lighthouse (npx, ngoài dự án) |
| Tra cứu chuẩn | Domain `ux`, `product` và Checklist của skill | UI/UX Pro Max |

**Thao tác ghi đã làm trên bản local (dữ liệu thử, không phải dữ liệu thật):** tạo khoá chủ và tài khoản `auditor` bằng CLI; tạo dữ liệu giả qua API; bấm "Bỏ qua" ở hộp Chào mừng (để hộp không che các màn hình); gửi 2 tin nhắn cho Model giả. Không bấm Lưu/Xoá/Gửi/Import/Export trên các màn hình trong lúc chụp và đo.

**Lưu ý độ tin cậy số liệu hiệu năng:** máy chủ chạy cùng máy với trình duyệt, nên LCP/FCP tốt hơn thực tế qua Internet. Kích thước bundle và JS không dùng thì không phụ thuộc mạng.

---

## 3. Tổng thể dự án (V.1)

### 3.1 Loại hình, mục đích, người dùng

| Nội dung | Kết luận | Trạng thái |
|---|---|---|
| Loại hình | Ứng dụng web tự cài (self-hosted) dạng **AI assistant + Second Brain + quản lý công việc**, có PWA | Đã xác nhận (README, `pyproject.toml`, `manifest.webmanifest`) |
| Mục đích | Trò chuyện với AI, ghi nhớ tri thức (ghi chú, đồ thị), dự án, nhiệm vụ, nhóm trợ lý (Team, Cộng sự), Chatbot trả lời khách qua Zalo/Telegram, tự học | Đã xác nhận (route và màn hình) |
| Người dùng | Một chủ sở hữu cho mỗi bản cài (không đa người thuê), cài trên máy chủ riêng; dùng Tiếng Việt mặc định, có English | Đã xác nhận (tài liệu dự án, `i18n`) |
| Trình độ người dùng | Người dùng văn phòng và IT nhỏ, không nhất thiết là lập trình viên | **Giả định** |
| Thiết bị chính | Máy tính để bàn/laptop cho quản trị; điện thoại qua PWA cho xem nhanh và trò chuyện | **Giả định** (có thanh dưới cho điện thoại và sàn 44 px nên điện thoại là thiết bị được hỗ trợ chính thức) |
| Product Type theo skill | "Productivity Tool": khuyến nghị Flat Design + Micro-interactions, phụ là Minimalism/Swiss, "Clear hierarchy + functional colors" | Kết quả tra cứu `--domain product` |

### 3.2 Frontend Stack

| Thành phần | Thực tế | Ghi chú |
|---|---|---|
| Framework | React 19.3, TypeScript 5.9 | SPA |
| Build | Vite 8 (Rolldown) | Không chia nhỏ code (1 chunk) |
| Routing | `react-router` 8 | Route có tiền tố Brain `/b/<id>/...` |
| CSS | **CSS thuần**, 41 file theo module, biến CSS trong `ui/tokens.css` | Không Tailwind, không CSS Modules, không Sass |
| Component Library | **Không có**; mọi component tự viết | Chỉ có 3 component dùng chung thật sự: `EmptyState`, `PageIntro`, `Mascot` |
| Icon | `lucide-react` | Nhất quán, SVG |
| Font | Be Vietnam Pro (`@fontsource`), 4 độ đậm 400/500/600/700, có subset `vietnamese` | Tải 3 subset × 4 độ đậm × 2 định dạng |
| i18n | `i18next` (vi mặc định, en) | |
| Markdown | `react-markdown`, `remark-gfm`, `rehype-highlight` | |
| Đồ thị | `d3-force` (2D) và đồ thị 3D tự vẽ | Màn Second Brain |
| Kiểm thử | Vitest + Testing Library; E2E Playwright có bộ đo a11y và mobile | `tests/e2e/specs/11-a11y`, `mobile-a11y` |

### 3.3 Cách chạy (đã dùng, không cần quyền đặc biệt)

| Thành phần | Lệnh | Cổng |
|---|---|---|
| Server | `eve keys init`, `eve db upgrade`, `eve owner create`, `eve serve` (biến `EVE_DATA_DIR` trỏ thư mục tạm) | 127.0.0.1:8000 |
| Model giả | `python tests/e2e/stack/fake_ollama.py` | 127.0.0.1:11434 |
| Web dev | `npx vite` trong `web/` | 127.0.0.1:5173 |
| Web build | `npx vite build --outDir /tmp/eve-dist` + `vite preview` | 127.0.0.1:4173 |

### 3.4 Design System hiện có

Dự án **đã có** nền tảng token, cần đánh giá chứ không ghi đè:

| Có | Thiếu |
|---|---|
| `ui/tokens.css`: màu ngữ nghĩa (`--bg`, `--surface`, `--ink`, `--muted`, `--line`, `--brand`, `--btn`, `--ok/--warn/--err`, `--notice`), Sáng/Tối, 6 bảng màu (Eve Xanh, Rừng, Hổ phách, Tím đêm, Biển sâu, Hoàng hôn) | Thang cỡ chữ (typography scale) |
| `--btn-h: 34px`, `--btn-px`, `--btn-pad` (chuẩn hoá nút từ v0.1.5) | Thang khoảng cách (spacing scale) |
| `--r: 8px`, `--r-sm: 6px`, `--shadow`, `--shadow-pop` | Thang z-index (đang có 22 giá trị) |
| `.tabs`, `.empty-state`, `.page-intro`, `.switch` dùng chung | Token cho thời lượng chuyển động |
| Luật chung: `:focus-visible`, `prefers-reduced-motion`, sàn 44 px khi `pointer: coarse` | Component chuẩn cho Button, Input, Select, Dialog, Chip, Badge, Table |

Thương hiệu: logo ECore và wordmark "Eve Brain" trong `web/src/assets/brand/`, bảng màu theo Brand Kit V1.3 (đã duyệt 22/11/2026). **Giữ nguyên, không đề xuất đổi.**

---

## 4. Kết quả theo hạng mục

### 4.1 Màu sắc và độ tương phản (V.2)

**Đo từ token (Sáng / Tối):**

| Cặp màu | Sáng | Tối | Chuẩn | Kết quả |
|---|---|---|---|---|
| `--ink` trên `--surface` (chữ chính) | 14,69 | 16,26 | 4,5 | Đạt |
| `--muted` trên `--surface` (chữ phụ) | 6,06 | 8,45 | 4,5 | Đạt |
| `--muted` trên `--bg2` | 5,47 | 8,33 | 4,5 | Đạt |
| `--brand` trên `--surface` (liên kết) | 5,41 | 8,09 | 4,5 | Đạt |
| Chữ trên nút chính (`--btn-ink`/`--btn`) | 6,01 | 13,30 | 4,5 | Đạt |
| `--ok`, `--warn`, `--err` trên `--surface` | 5,49 / 6,00 / 5,44 | 8,17 / 8,79 / 7,92 | 4,5 | Đạt |
| Chữ trắng trên chấm thông báo `--notice` | 5,18 | – | 4,5 | Đạt |
| **`--line` trên `--surface` (viền ô, đường phân cách)** | **1,31** | **1,39** | 3,0 (1.4.11) | **Không đạt** |
| **`--line` trên `--bg`** | **1,26** | **1,53** | 3,0 | **Không đạt** |

**Đo trên giao diện thực:** 3.208 đoạn chữ hiển thị ở 30 màn hình × 2 chế độ, **0 đoạn dưới AA** (axe-core để 403 phần tử ở trạng thái "incomplete" vì nền gradient; script riêng của em đã đo lại các phần tử đó bằng màu nền thực). Viền 81 ô nhập đo được: 1,02 – 1,53 : 1.

**Phát hiện thêm:**
- `--danger` **không được khai báo** trong `tokens.css` nhưng được dùng ở 7 module với 4 mã dự phòng khác nhau (`#b3261e`, `#b42318`, `#c0392b`, `#c62828`); không có giá trị Tối nên chữ lỗi trên nền tối chỉ đạt 2,75 – 3,33 : 1 (tính toán, trạng thái lỗi chưa hiện trong dữ liệu thử).
- 499 mã màu viết thẳng ngoài token, nhiều nhất ở `notes.css` (39), `projects.css` (29), `settings.css` (18), `chatbots.css` (15).
- Màn Chatbot dùng nền danh sách riêng `color-mix(--ink 11%, --bg)` (xám đậm hơn mọi bề mặt khác) → trông như một ứng dụng khác.
- Nút chính bị vô hiệu dùng `opacity: 0.5` (Đăng nhập, Hỏi, Gửi): nhạt, khó đọc chữ (WCAG miễn trừ cho trạng thái disabled, nhưng skill khuyến nghị không vô hiệu nút Gửi trước khi người dùng thử).

### 4.2 Typography (V.3)

| Tiêu chí | Hiện trạng | Đánh giá |
|---|---|---|
| Font | Be Vietnam Pro, đủ dấu tiếng Việt, có subset `vietnamese` | Tốt, giữ nguyên |
| Cỡ chữ khai báo | 51 giá trị khác nhau, trộn `rem` (0,65 → 2 rem), `px` (10 → 16 px) và `em` | Không có thang |
| Cỡ chữ hiển thị (đo) | 26 cỡ: 16; 14,72; 13,6; 12,8; 14,08; 12,48; 14,4; 13,12; 12; 20,8; 11,52; … ; 10,4 px | Quá nhiều cỡ gần nhau → mắt không phân biệt được cấp bậc |
| Chữ nhỏ hơn 12 px | 11,52 px (35 lần), 11,84 px, 10,4 px | Khó đọc, nhất là chữ có dấu |
| Độ đậm | 400, 500, 600, 700, 800 (600 dùng 136 lần) | Cần chuẩn hoá còn 3 mức |
| Line height | 12 giá trị (1; 1,2; 1,25; 1,3; 1,35; 1,4; 1,45; 1,5; 1,6; 1,7; 16 px; 18 px) | Không thống nhất |
| Tiêu đề trang | `h1` 1,3 rem (20,8 px), mỗi màn có đúng 1 `h1` | Đạt về ngữ nghĩa |
| Tiêu đề mục | Mỗi module tự đặt: `.cb-head h2`, `.set-...`, chữ IN HOA ở 17 chỗ | Không đồng nhất (ví dụ: tiêu đề mục Cài đặt "Hiển thị" có khung thẻ, "Công cụ" không có) |
| Thứ tự heading | Lighthouse báo `heading-order` sai ở Trò chuyện, Nhiệm vụ | Không đạt best practice |
| Văn bản lẫn ngôn ngữ | Mô tả công cụ ở Cài đặt › Công cụ bằng tiếng Anh trong giao diện tiếng Việt | Nội dung lấy từ server, ghi nhận để quyết định |

### 4.3 Form và vùng nhập liệu (V.4)

| Loại | Có trong dự án | Ghi chú |
|---|---|---|
| Text / Password / Number / Search Input | Có | Chuẩn `min-height: var(--btn-h)` (34 px) từ v0.1.6 |
| Textarea | Có | Ô soạn tin (Trò chuyện, Cộng sự), Hồ sơ người dùng, Học tập |
| Select native | Có (72 select hiển thị) | 34 px; cỡ chữ trong select khác ô input bên cạnh (Chatbot) |
| Select tuỳ biến (ListSelect) | Có (Định dạng ngày) | 2 dòng, cao 50 px, khác hẳn select khác |
| Checkbox / Radio | Có | 18×18 px |
| Switch | Có (`.switch`) | 38×22 px |
| Segmented control | Có (Chế độ màu, Cỡ chữ, Ngôn ngữ, Tự động khoá, Bảng/Danh sách/Lịch) | 4 kiểu, chiều cao 34–38 px |
| Date/Time Picker | Native `datetime-local` | Không tự thiết kế |
| File Upload | Nút "Nhập (.zip)", tải tài liệu dự án | Không có vùng kéo thả chung |
| Multi-select | N/A | Không thấy |
| Rich Text Editor | N/A (soạn Markdown dạng văn bản) | |

**Đo chiều cao thực (30 màn hình):** `select` 34 px (72), `input` 34 px (16), 40 px, 44 px, 45 px, 36 px; `textarea` 62 / 142 px. Phần lớn đã thống nhất 34 px; các ngoại lệ nằm ở ô "Thêm việc" (40), ô Hỏi nhanh ở Tổng quan (40), ô tìm Cộng sự (44), ô tìm Second Brain (52 do khung bao).

**Trạng thái:** Focus của ô nhập chỉ đổi màu viền 1 px sang `--brand-strong`, không có vòng focus (thiết kế có chủ đích từ v0.1.6). Đủ cho 2.4.7 nhưng mỏng, khó thấy khi nhìn nhanh. Validation: lỗi hiển thị bằng đoạn `.error` dưới form; chưa có mẫu lỗi đặt ngay dưới từng trường (Nghi ngờ, chưa thử nhập sai ở mọi form để tránh thao tác ghi). Trang Đăng nhập vô hiệu nút "Đăng nhập" cho tới khi nhập đủ (`LoginPage.tsx:143`), trái với khuyến nghị "Submit Button Not Pre-Disabled" của skill.

### 4.4 Button và Action (V.5)

| Biến thể | Class đang dùng (số lần trong TSX) |
|---|---|
| Primary | `btn-primary` (32), `cx-primary` (17), `primary` (10), `ov-primary`, `cx-work-primary`, nút mặc định không class |
| Secondary / Soft | `btn-soft` (132), `secondary` (47), `cx-ghost` (44), `btn` (36), `sk-btn`, `tk-btn`, `pwa-btn`, `bp-foot-btn` |
| Icon | `icon-btn` (12), `icon` (10), `cx-icon` (10), `tk-icon`, `md-icon`, `sb-icon` |
| Link dạng nút | `btn-link` (12), `link`, `ov-linkbtn`, `fl-link`, `set-link`, `pt-linkbtn`, `nt-link`, `lrn-link` |
| Danger | `btn-danger` (5), `tm-danger`, `set-danger`, `lrn-danger`, `danger`, `md-danger-text`, `pt-danger` |
| Chip / lọc | `tk-chip` (20), `tk-chip-quiet`, `pt-chip` |

Tổng cộng **33 selector nút** trong CSS. Chiều cao đo được: 34 px (302 nút), 36 (120), 32 (72), 40 (32), 44 (30), 24, 29, 42, 45, 38, 25, 50, 27, 28, 57, 60, 88. Bo góc: 6 px (450), 8 px (61), 999 px (58), 4, 10, 12 px.

Ví dụ thấy rõ trên ảnh:
- Kênh nhắn tin: "Gửi tin thử" (chữ nhỏ) đứng cạnh "Lưu và bật kênh" (chữ to hơn, cao hơn).
- Sao lưu: "Sao lưu ngay" 40 px cạnh "Kiểm tra khôi phục" 36 px.
- Cộng sự: "Tạo trợ lý" và "Nhập (.zip)" 40 px, các nút khác của màn 32–34 px.
- Tổng quan: nút "Mở" xám đặc, "Hiển thị" và "Tuỳ chỉnh bố cục" viền, "Hỏi" xanh nhạt khi vô hiệu, liên kết "Xem tất cả" gạch chân: 4 kiểu hành động trong 1 khung nhìn.

Xác nhận hành động nguy hiểm: 34 lần gọi `window.confirm()` (19 file) song song 30 hộp thoại tự thiết kế. Hộp của trình duyệt không theo theme, không theo ngôn ngữ nút, không mô tả hậu quả.

### 4.5 Bảng dữ liệu (V.6)

Bảng `<table>` có ở 13 file: Danh sách ghi chú (Second Brain), Dataview, Cài đặt Thông báo, Bộ lọc thông báo, Lịch tháng (Nhiệm vụ), Ngăn chi tiết việc, Thống kê Chatbot, Mức dùng, Công cụ, Sao lưu, Học tập L2, Hoạt động tự học, bảng trong Markdown.

| Tiêu chí | Hiện trạng (Cài đặt › Công cụ, có 36 dòng) | Trạng thái |
|---|---|---|
| Header | Chữ IN HOA nhỏ, đậm | Đã kiểm chứng |
| Chiều cao hàng | 64–110 px do mô tả dài nhiều dòng | Đã kiểm chứng |
| Sticky Header | Không dính khi cuộn ở bảng Công cụ | Nghi ngờ (9 chỗ `position: sticky` trong CSS, chưa kiểm hết từng bảng) |
| Search / Filter | Có ô tìm + 2 select lọc | Đã kiểm chứng |
| Sort, Pagination, Column visibility/resize | Không có | Đã kiểm chứng ở Công cụ; các bảng khác chưa đủ dữ liệu |
| Mật độ (Compact/Comfortable) | Không có | Đã kiểm chứng |
| Empty/Loading/Error | `EmptyState` dùng chung cho rỗng; loading/error mỗi màn tự làm | Nghi ngờ |
| Dữ liệu dài | Mô tả bị xuống nhiều dòng, không cắt, không có "xem thêm" | Đã kiểm chứng |
| Bảng lớn | Không ảo hoá (virtualization) | Chưa đủ dữ liệu để đo hiệu năng |

Mức dùng, Thống kê Chatbot, Sao lưu, Hoạt động: **Chưa đủ dữ liệu** (bản local mới, không có lượt dùng thật).

### 4.6 Menu và Navigation (V.7)

| Thành phần | Hiện trạng |
|---|---|
| Sidebar | 272 px; 4 mục trên (Tổng quan, Trò chuyện cùng Eve, Second Brain, Tệp tin) + nhóm "Công việc & Học tập" (8 mục) + nhóm "Kết nối" (3 mục); thu gọn thành rail 64 px |
| Chân Sidebar | "Cài đặt hệ thống" (mở menu tài khoản), avatar + tên, Khoá, Ngôn ngữ, Sáng/Tối, phiên bản, Đăng xuất |
| Thanh trên | Bộ chọn Brain, biểu tượng Phê duyệt, chuông, Sáng/Tối, Khoá |
| Cài đặt | Menu phụ thứ hai 13 mục (2 nhóm), cột 240 px |
| Tabs | Kiểu gạch chân dùng chung `.tabs` |
| Mobile | Thanh dưới 5 mục: Thêm, Dự án, Nhiệm vụ, Làm việc, Tổng quan; Sidebar thành ngăn kéo |

Vấn đề: tên nhóm "CÔNG VIỆC & HỌC T…" **bị cắt** ở mọi kích thước desktop đã chụp (1366 → 2560); "Tự học" nằm trong nhóm Công việc trong khi tên nhóm nói "Học tập"; tên mục trên điện thoại là "Làm việc" còn trên máy tính là "Trò chuyện cùng Eve" cho cùng một màn; Khoá và Sáng/Tối xuất hiện 2 lần (thanh trên và chân Sidebar); không có breadcrumb trong Cài đặt (tiêu đề luôn là "Cài đặt", mục con nằm trong thẻ). Số bước tới một mục Cài đặt: 2 lần bấm từ mọi nơi (đạt).

### 4.7 Layout và Spacing (V.8)

- Khung: Sidebar 272 px + thanh trên 64 px + vùng nội dung `padding: 20px`, `.page` và `.page-head` giới hạn **1280 px và căn trái** → ở 1920 px trống ~370 px bên phải, ở 2560 px trống ~1000 px (ảnh `tong-quan_2560x1440.png`).
- Tiêu đề trang: 29/30 màn dùng icon + `h1` + mô tả 2 dòng; màn Chatbot đặt mô tả cùng dòng với tiêu đề (`shell.css:434` có luật riêng).
- Khoảng cách: không có thang; trộn `px` và `rem` (0,25 / 0,5 / 0,75 rem, 2/4/6/8/10/12/14/16/18/20 px).
- Thẻ: bo góc 6, 8, 10, 12, 14, 16 px; thẻ Tổng quan cao không đều; thẻ Dự án rộng cố định, tên dự án bị cắt "Hạ tầng mạng văn ph…" dù bên phải còn trống.
- Kênh nhắn tin: khung cấu hình rộng ~860 px, phần còn lại trống.
- 3 cột (Trò chuyện, Cộng sự) chiếm trọn chiều ngang và kéo đổi cỡ được: tốt.

### 4.8 Các UI Component khác (V.9)

| Component | Có? | Nhận xét |
|---|---|---|
| Card | Có | Mỗi module một kiểu viền/bo/bóng |
| Modal/Dialog | Có (30 file) | Hành vi phím đã chuẩn hoá bằng `useDialogKeys` ở 18 file; 12 file còn lại tự xử lý (Nghi ngờ) |
| Confirmation Dialog | Có, nhưng phần lớn là `window.confirm()` (34) | Xem 4.4 |
| Drawer | Có (ngăn chi tiết việc, tài liệu Cộng sự, Sidebar mobile) | |
| Popover / Dropdown Menu | Có (menu tài khoản, menu "…" của hội thoại, chuông) | |
| Toast | Có (`NoticeToasts`, toast riêng ở Nhiệm vụ `tk-toast`) | 2 cách làm |
| Badge / Tag / Chip | Có | ≥ 6 kiểu (`.badge`, `.learn-card .badge`, `tk-chip`, `pt-chip`, nhãn "Mọi thiết bị", nhãn "MAIN") |
| Avatar | Có | |
| Accordion (`details/summary`) | Có ("Tìm hiểu thêm", "Hướng dẫn thiết lập") | Tam giác mặc định của trình duyệt |
| Progress / Spinner | Có (`upd-spin`, `setup-spin`, `za-spin`, `spin`) | 4 bản spinner |
| Empty State | Có, dùng chung `EmptyState` | Tốt; nhưng Cộng sự ghi "Chưa có trợ lý nào" ngay dưới thẻ Eve Core |
| Chart | Có (Mức dùng, Thống kê) | Chưa đủ dữ liệu |
| Calendar | Có (Lịch tháng Nhiệm vụ) | |
| Timeline | Có (lịch sử cập nhật, dòng thời gian Tổng quan) | |
| Dashboard Widget | Có (Tổng quan, kéo thả bố cục) | |
| Skeleton | N/A | Không có |
| Stepper | N/A | Không có (các bước Telegram là danh sách) |
| Tooltip | Chỉ `title` của trình duyệt | |

### 4.9 Animation và Micro-interaction (V.10)

| Tiêu chí | Hiện trạng | Đánh giá |
|---|---|---|
| Thời lượng | 0,1 / 0,12 / 0,15 / 0,18 / 0,2 / 0,3 / 0,6 s | Nằm trong 100–300 ms, trừ 0,6 s (`outline-color`) |
| Thuộc tính | Chủ yếu `transform`, `opacity`, `background` | Tốt; có 1 chỗ `transition: width` (`chat.css:514`) |
| Easing | Mặc định `ease` | Chưa có token |
| Reduced motion | Luật toàn cục `styles.css:375` + 16 luật riêng | Tốt |
| Mở/đóng Modal, Dropdown, Toast | Phần lớn xuất hiện tức thì | Thiếu phản hồi chuyển cảnh nhẹ |
| Sidebar mobile | `transform` 0,2 s | Tốt |
| Hover | Đổi nền 0,12–0,15 s ở vài nơi, nhiều nút không có hover | Không đồng nhất |
| Loading | 8 `@keyframes`, 4 spinner khác nhau | Cần một spinner chung |

### 4.10 Responsive (V.11)

| Kích thước | Tràn ngang | Nhận xét |
|---|---|---|
| 2560×1440 | Không | Nội dung căn trái tối đa 1280 px, bỏ trống ~40% màn |
| 1920×1080 | Không | Trống ~370 px bên phải |
| 1440×900 | Không | Bố cục chuẩn |
| 1366×768 | Không | Sidebar + 3 cột Trò chuyện vẫn vừa |
| 1024×768 (cảm ứng) | Không | Sidebar 272 px vẫn mở cố định (ngăn kéo chỉ bật dưới 720 px), chiếm 27% bề ngang; 4 cột Kanban còn ~150 px nên thẻ việc xuống 5–7 dòng; phần dưới menu (Chatbot, Kỹ năng, Kết nối) phải cuộn mới thấy |
| 768×1024 | Không | Sidebar 272 px vẫn mở, chiếm **35%** bề ngang máy tính bảng dọc; nội dung còn ~480 px, gợi ý trong ô Hỏi nhanh bị cắt; không có thanh dưới (chỉ bật dưới 720 px) |
| 390×844 | Không | Thanh dưới; Nhiệm vụ chuyển thành danh sách gọn rất tốt |
| 360×800 | Không | |

Điểm breakpoint: 10 giá trị `max-width` khác nhau (480, 560, 640, 720, 759, 760, 860, 900, 960, 1100 px) và 2 `min-width` (721, 1101 px). Vùng chạm trên 390 px cảm ứng: nút, ô, tab đều ≥ 44 px nhờ luật `pointer: coarse`; **checkbox/radio 18×18 và switch 38×22** chưa được nâng (Hiển thị 19, Giọng nói 13, Công cụ 7, Kỹ năng 6, Tài khoản 6). Theo 2.5.8 AA phần lớn vẫn đạt nhờ nhãn bấm được bao quanh (Nghi ngờ, cần kiểm từng chỗ); theo khuyến nghị 44 px trên cảm ứng thì chưa đạt.

### 4.11 Accessibility và Usability (V.12)

| Tiêu chí | Kết quả | Căn cứ |
|---|---|---|
| Contrast chữ | Đạt | 3.208/3.208 phần tử |
| Contrast thành phần (1.4.11) | **Không đạt** cho viền ô nhập | 1,02–1,53 : 1 |
| Keyboard, Skip link | Có `.skip-link`, `:focus-visible` toàn cục | `styles.css:69` |
| Focus Indicator | Có; ô nhập chỉ đổi viền 1 px; 18 chỗ `outline: none` (đa số có thay thế bằng `:focus-within` của khung) | Nghi ngờ cho `chatbots.css:373, 1389, 1614` |
| Focus Not Obscured (2.4.11) | `scroll-padding-top: 64px` và `scroll-padding-bottom` theo thanh dưới | Đạt về thiết kế |
| Accessible Name | 6 thẻ Dự án có `aria-label` không chứa chữ hiển thị (2.5.3) | axe, `ProjectsPage.tsx:147` |
| Heading order | Sai ở Trò chuyện, Nhiệm vụ | Lighthouse |
| Screen reader thực tế | Chưa thử với NVDA/VoiceOver | Chưa đủ dữ liệu |
| Ngăn ngừa lỗi | Hộp xác nhận cho thao tác xoá (nhưng là hộp trình duyệt) | |

### 4.12 Hiệu năng giao diện (V.13)

| Chỉ số | Đăng nhập | Tổng quan | Trò chuyện | Nhiệm vụ |
|---|---|---|---|---|
| Performance | 96 | 95 | 95 | 95 |
| FCP | 1,0 s | 1,0 s | 1,0 s | 1,0 s |
| LCP | 1,2 s | 1,3 s | 1,4 s | 1,4 s |
| TBT | 0 ms | 0 ms | 0 ms | 0 ms |
| CLS | 0,012 | 0,035 | 0,012 | 0,014 |
| JS không dùng | 452 KiB | 430 KiB | 423 KiB | 431 KiB |
| CSS không dùng | 53 KiB | 51 KiB | 50 KiB | 51 KiB |

Nguyên nhân chính: toàn bộ 30 màn hình đóng vào **1 file JS 2,45 MB** (không `React.lazy`), CSS gộp 309 KB. Font: tải subset latin + latin-ext + vietnamese cho 4 độ đậm, cả `.woff` và `.woff2`. Ảnh logo PNG (Lighthouse gợi ý WebP/AVIF, tiết kiệm ~30 KB). Hoạt ảnh nhẹ, không thấy giật.

---

## 5. Màn hình/luồng ưu tiên đề xuất (cần anh xác nhận ở Cổng 1)

| # | Màn hình / luồng | Lý do chọn |
|---|---|---|
| 1 | **Khung ứng dụng** (Sidebar, thanh trên, thanh dưới mobile, Cài đặt hệ thống) | Xuất hiện trên mọi màn; sửa một lần có lợi cho tất cả |
| 2 | **Trò chuyện cùng Eve** (kèm Cộng sự vì dùng chung khung chat) | Chức năng lõi, dùng nhiều nhất cả trên máy tính và điện thoại |
| 3 | **Tổng quan** | Trang đầu tiên sau đăng nhập, quyết định ấn tượng chuyên nghiệp |
| 4 | **Nhiệm vụ** (Bảng / Danh sách / Lịch) | Nhiều form, nút, chip, bảng nhất; là chỗ thấy rõ nhất các vấn đề kích thước |
| 5 | **Cài đặt** (đặc biệt Models AI, Hiển thị, Công cụ) | Nơi người dùng mới cấu hình lần đầu; có bảng dữ liệu dài nhất |

Phương án thay thế: thay mục 5 bằng **Chatbot** (CSS lớn nhất dự án, 1.841 dòng, giao diện khác biệt nhất) nếu anh dùng Chatbot nhiều hơn Cài đặt.

---

## 6. Nội dung chưa thể kiểm tra

| Nội dung | Lý do | Cần bổ sung |
|---|---|---|
| Màn hình có dữ liệu thật: Thống kê Chatbot, Mức dùng, Hoạt động tự học, Lịch sử sao lưu, hội thoại Zalo/Telegram | Bản local mới, không có kênh thật | Ảnh chụp từ VPS (chỉ xem) hoặc cho phép em tạo thêm dữ liệu giả |
| Trạng thái lỗi của từng form, thông báo lỗi kết nối | Phải thao tác ghi sai | Cho phép thử nhập sai trên bản local |
| Màn hình tài khoản không phải chủ (role khác owner) | Mỗi bản cài chỉ có một chủ | Không cần nếu thiết kế một chủ |
| Screen reader thực tế (NVDA, VoiceOver) | Môi trường không có | Kiểm ở Cổng 3 / Phase 9 |
| Safari, Firefox, Edge | Chỉ có Chromium | Kiểm ở Phase 9 |
| Hiệu năng qua Internet, máy yếu | Đo trên cùng máy | Đo trên VPS ở Phase 9 |
| 5 bảng màu phụ (Rừng, Hổ phách…) | Chỉ chụp Eve Xanh | Có thể chụp bổ sung nếu anh cần |

---

## 7. Câu hỏi cần anh quyết định (Cổng 1)

1. **Màn hình ưu tiên:** anh đồng ý 5 màn ở Mục 5, hay thay Cài đặt bằng Chatbot?
2. **Chế độ mặc định:** hiện là "Hệ thống" (theo máy). Em khuyến nghị **giữ "Hệ thống"**, vì người dùng làm lâu buổi tối tự có giao diện Tối, ban ngày có Sáng. Anh đồng ý?
3. **6 bảng màu:** giữ cả 6 trong phương án mới (mỗi bảng phải chỉnh lại viền và màu nguy hiểm), hay chỉ giữ Eve Xanh và làm lại các bảng khác sau?
4. **Mô tả công cụ tiếng Anh** (Cài đặt › Công cụ): coi là phạm vi UI (dịch ở lớp giao diện) hay để nguyên vì đến từ server?
5. **Độ rộng nội dung trên màn lớn:** căn giữa vùng 1280 px, hay cho phép giãn tới 1600 px ở màn ≥ 1920 px?
6. Ở Cổng 2, anh muốn em **dựa trên bảng màu đã duyệt** (Brand Kit V1.3) cho cả 3 phương án và chỉ khác bố cục, kiểu component, mật độ? (em khuyến nghị **Có**, vì không đổi nhận diện thương hiệu đã duyệt).
