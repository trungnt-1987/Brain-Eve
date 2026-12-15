# 03 – Danh sách vấn đề UI/UX và mức độ ưu tiên (Cổng 1)

Phiên bản: Eve v0.1.7 (`f4f0078`). Ngày: 15/12/2026. Ảnh bằng chứng nằm trong `screenshots/`.

## 1. Tổng hợp

| Priority | Định nghĩa | Số vấn đề |
|---|---|---|
| P0 – Critical | Cản trở sử dụng hoặc tiếp cận chức năng | **0** |
| P1 – High | Ảnh hưởng lớn tới khả năng đọc, thao tác, trải nghiệm | **9** |
| P2 – Medium | Thiếu đồng nhất, bố cục chưa tối ưu | **17** |
| P3 – Low | Thẩm mỹ, độ hoàn thiện | **8** |
| **Tổng** | | **34** |

| Trạng thái | Số vấn đề |
|---|---|
| Đã kiểm chứng | 31 (trong đó UI-005, UI-021 kiểm chứng một phần, ghi rõ trong dòng) |
| Nghi ngờ | 2 (UI-023 với mức AA, UI-028) |
| Chưa đủ dữ liệu | 1 (UI-034) |

Không có P0: mọi chức năng đã thử đều dùng được bằng chuột, bàn phím và cảm ứng; không màn nào bị tràn ngang hay mất nút.

Độ phức tạp: **S** dưới 1 ngày, **M** 1–3 ngày, **L** trên 3 ngày (ước lượng cho một người, gồm kiểm thử).

## 2. Bảng vấn đề

### P1 – High

| ID | Page / Component | File : dòng | Mô tả | Bằng chứng | Ảnh hưởng | Trạng thái | Phương án xử lý | Phạm vi | Độ phức tạp | Tiêu chí nghiệm thu |
|---|---|---|---|---|---|---|---|---|---|---|
| UI-001 | Mọi Input, Select, Textarea | `ui/tokens.css:13` (`--line`), `styles.css:71-80` | Viền ô nhập quá nhạt, không phân biệt được ô với nền | Đo 81 ô: 1,02–1,53:1 (chuẩn 1.4.11 ≥ 3:1); `kenh-nhan-tin_1440x900.png` ô "Mã bot" gần như vô hình | Người dùng không nhận ra chỗ cần nhập, nhất là trên màn hình độ sáng cao | Đã kiểm chứng | Thêm token `--line-strong` (≥ 3:1 trên `--surface` và `--bg`) chỉ cho viền điều khiển; giữ `--line` cho đường phân cách trang trí | Toàn bộ form, 6 bảng màu × Sáng/Tối | S | Mọi viền Input/Select/Textarea/Checkbox ≥ 3:1 ở 12 tổ hợp bảng màu |
| UI-002 | Typography toàn ứng dụng | 41 file CSS | Không có thang cỡ chữ: 51 giá trị khai báo, 26 cỡ hiển thị gần nhau (13,6 / 14,08 / 14,4 / 14,72 px) | Đo trên 30 màn | Không phân biệt được cấp bậc thông tin; trông "lộn xộn" | Đã kiểm chứng | Thang 6–7 cỡ (12 / 13 / 14 / 16 / 18 / 20 / 24) dưới dạng token `--fs-*`, thay dần theo module | Toàn bộ | L | ≤ 8 cỡ chữ hiển thị trên mọi màn; không còn `font-size` viết thẳng ngoài token |
| UI-003 | Chữ nhỏ | `features/*`, `chatbots.css`, `notes.css` | Có chữ 10,4 px và 11,52 px (35 lần), nhãn chip 11–12 px | Đo `fonts` trên 30 màn | Khó đọc chữ có dấu tiếng Việt, đặc biệt trên điện thoại | Đã kiểm chứng | Cỡ tối thiểu 12 px cho nhãn phụ, 14 px cho nội dung đọc | Chip, badge, meta | S | Không còn chữ < 12 px |
| UI-004 | Button toàn ứng dụng | `styles.css:113`, 33 selector nút | 17 chiều cao nút (24 → 60 px), 4–8 chiều cao trên cùng một màn, ~40 class nút | Đo 302+120+72… nút; `cd-sao-luu_1440x900.png` "Sao lưu ngay" 40 px cạnh "Kiểm tra khôi phục" 36 px; `kenh-nhan-tin_1440x900.png` hai nút cạnh nhau khác cỡ chữ | Bố cục "lộn xộn, không đều" như anh đã nêu | Đã kiểm chứng | Một component Button với 3 size (S 28/32, M 36/40, L 44/48) và 5 variant (primary, secondary, ghost, danger, icon); ánh xạ class cũ sang mới | Toàn bộ | L | ≤ 3 chiều cao nút trên desktop; nút cạnh nhau cùng size |
| UI-005 | Màu nguy hiểm | `skills.css:65`, `teams.css:148`, `voice.css:8`, `remote.css:11`, `partners.css:50,97`, `improvement.css:20,24`, `learning.css:226` | `--danger` không khai báo; 4 mã đỏ dự phòng khác nhau; không có giá trị Tối | Tính: `#b42318` trên `#0d1626` = **2,75:1**; `#c0392b` = 3,33:1 | Chữ lỗi/xác nhận xoá khó đọc ở chế độ Tối | Đã kiểm chứng (mã + tính toán); trạng thái lỗi chưa hiện trên dữ liệu thử | Khai báo `--danger`/`--danger-soft`/`--on-danger` trong token, cùng giá trị với `--err` | 7 module | S | Chữ "nguy hiểm" ≥ 4,5:1 ở 12 tổ hợp |
| UI-006 | Hộp xác nhận | 19 file (vd. `PartnersPage.tsx`, `ChatbotsPage.tsx`, `FilesPage.tsx`, `BrainPage.tsx`) | 34 lần `window.confirm()` song song 30 hộp thoại tự thiết kế | grep | Hộp trình duyệt không theo theme, nút "OK/Cancel" theo ngôn ngữ trình duyệt, không nói rõ hậu quả; trên PWA điện thoại trông như lỗi | Đã kiểm chứng | Component `ConfirmDialog` dùng chung (tiêu đề, hậu quả, nút Huỷ + nút Danger), thay toàn bộ 34 chỗ | 19 file | M | 0 lần `window.confirm`; Escape/Enter/focus đúng chuẩn dialog |
| UI-007 | Sidebar nhóm "Công việc & Học tập" | `shell/shell.css:70`, `i18n/vi.json` | Tên nhóm bị cắt "CÔNG VIỆC & HỌC T…" ở mọi độ rộng desktop | `tong-quan_1440x900.png`, `tong-quan_2560x1440.png` | Người dùng không đọc được tên nhóm; mục Tự học nằm trong nhóm nhưng tên nhóm bị cắt đúng chữ "Học tập" | Đã kiểm chứng | Bỏ chữ IN HOA, giảm letter-spacing hoặc tách nhóm (xem UI-015) | Sidebar | S | Tên nhóm hiện đủ ở 272 px, cả VI và EN |
| UI-008 | Tablet 768–1024 px | `shell/shell.css:466` (ngăn kéo chỉ bật ≤ 720 px) | Sidebar 272 px luôn mở trên máy tính bảng: chiếm 35% ở 768 px, 27% ở 1024 px; 4 cột Kanban còn ~150 px | `tong-quan_768x1024.png`, `nhiem-vu_1024x768.png` | Nội dung chật, thẻ việc 5–7 dòng, phải cuộn menu | Đã kiểm chứng | Tự chuyển rail 64 px ở 721–1199 px; Kanban cuộn ngang trong vùng riêng hoặc 2 cột | Shell, Nhiệm vụ | M | Ở 768 và 1024 px vùng nội dung ≥ 80% bề ngang |
| UI-009 | Focus của Input và Button | `styles.css:88-108` | Focus chỉ đổi màu viền 1 px (nút: inset 1 px), không có vòng focus | Kiểm tra bằng bàn phím; mã nguồn | Người dùng bàn phím khó thấy đang ở ô nào; đạt 2.4.7 nhưng yếu | Đã kiểm chứng | Vòng focus 2 px `--focus-ring` (offset 2 px) cho mọi điều khiển; giữ đổi viền | Toàn bộ | S | Focus thấy rõ ở mọi điều khiển, độ tương phản vòng ≥ 3:1 |

### P2 – Medium

| ID | Page / Component | File : dòng | Mô tả | Bằng chứng | Ảnh hưởng | Trạng thái | Phương án xử lý | Phạm vi | Độ phức tạp | Tiêu chí nghiệm thu |
|---|---|---|---|---|---|---|---|---|---|---|
| UI-010 | Mã màu viết thẳng | `notes.css` (39), `projects.css` (29), `settings.css` (18), `chatbots.css` (15), … | 499 mã màu ngoài token | grep | Đổi bảng màu không đổi hết; Tối dễ sai | Đã kiểm chứng | Đưa vào token ngữ nghĩa; màu danh mục đồ thị thành `--cat-1..8` | 20 file | M | ≤ 20 mã màu ngoài `tokens.css` (chỉ màu logo/kênh bên thứ ba) |
| UI-011 | Biến CSS chưa khai báo | Xem 02 › 6 | `--r-md` (10 hoặc 12 px), `--r-lg`, `--mono`, `--font-mono`, `--warn-ink`… | grep | Cùng tên mà hai nơi ra hai giá trị | Đã kiểm chứng | Khai báo đủ trong `tokens.css`, xoá giá trị dự phòng | 10 file | S | 0 biến dùng mà không khai báo |
| UI-012 | Bo góc | 25 giá trị | 4, 6, 8, 9, 10, 12, 14, 16 px, 999 px | thống kê CSS | Thẻ, nút, ô trông khác "họ" | Đã kiểm chứng | Thang `--r-xs 4 / sm 6 / md 8 / lg 12 / xl 16 / full` | Toàn bộ | S | ≤ 6 giá trị |
| UI-013 | Chip, Badge, Tag | `styles.css:313`, `tasks.css`, `partners.css`, `chatbots.css` | ≥ 6 kiểu chip/badge, cỡ chữ 11–13 px, viền và nền khác nhau | `nhiem-vu_1440x900.png`, `chatbot_1440x900.png`, `tong-quan_1440x900.png` | Không đoán được chip nào bấm được, chip nào chỉ là nhãn | Đã kiểm chứng | 2 component: `Chip` (bấm được, lọc) và `Badge` (trạng thái, không bấm) | Toàn bộ | M | 2 kiểu, phân biệt rõ |
| UI-014 | Segmented control | `DisplaySection.tsx`, `tasks`, `AccountSection` | 4 kiểu, cao 34–38 px, viền và nền chọn khác nhau | `cd-hien-thi_1440x900.png`, `cd-tai-khoan_1440x900.png`, `nhiem-vu_1440x900.png` | Thiếu nhất quán | Đã kiểm chứng | Component `Segmented` dùng chung | 5 màn | S | 1 kiểu |
| UI-015 | Cấu trúc menu | `shell/nav.ts` | Nhóm "Công việc & Học tập" có 8 mục, trộn công việc (Dự án, Nhiệm vụ, Việc định kỳ), trợ lý (Team, Cộng sự, Chatbot, Kỹ năng) và học (Tự học) | `tong-quan_1440x900.png` | Khó đoán mục nằm đâu | Đã kiểm chứng | Đề xuất ở Cổng 2: tách "Công việc" và "Trợ lý AI" | Sidebar | S | Mỗi nhóm ≤ 5 mục, tên nhóm hiện đủ |
| UI-016 | Tên mục không khớp | `i18n/vi.json:707` | Cùng màn Trò chuyện: Sidebar "Trò chuyện cùng Eve", thanh dưới "Làm việc" | `tro-chuyen_390x844.png` | Người dùng điện thoại không biết hai tên là một | Đã kiểm chứng | Dùng một tên ngắn "Trò chuyện" ở cả hai nơi | i18n | S | Tên trùng khớp |
| UI-017 | Nút trùng lặp | `AppShell.tsx` | Khoá và Sáng/Tối có ở thanh trên và chân Sidebar | `tong-quan_1440x900.png` | Tốn chỗ, gây phân vân | Đã kiểm chứng | Giữ một vị trí (đề xuất ở Cổng 2) | Shell | S | Mỗi hành động có một vị trí chính |
| UI-018 | Màn lớn ≥ 1920 px | `shell.css:429,440` | `.page` tối đa 1280 px căn trái, bỏ trống 370–1000 px bên phải | `tong-quan_1920x1080.png`, `tong-quan_2560x1440.png` | Lệch bố cục, phí diện tích | Đã kiểm chứng | Căn giữa vùng nội dung hoặc cho giãn tới 1600 px tuỳ màn (câu hỏi Cổng 1) | Shell | S | Lề trái phải cân nhau ở 1920 và 2560 px |
| UI-019 | Tiêu đề trang không đồng nhất | `shell.css:434` | Chatbot đặt mô tả cùng dòng tiêu đề; các màn khác xuống dòng; tiêu đề mục Cài đặt lúc có khung thẻ lúc không | `chatbot_1440x900.png`, `cd-hien-thi_1440x900.png`, `cd-cong-cu_1440x900.png` | Mất nhịp thị giác | Đã kiểm chứng | Một `PageHeader` và một `SectionHeader` | Toàn bộ | S | Mọi màn cùng cấu trúc tiêu đề |
| UI-020 | Nền riêng của Chatbot | `chatbots.css:1493` | Danh sách hội thoại nền xám đậm `color-mix(--ink 11%)`, khác mọi bề mặt | `chatbot_1440x900.png` | Trông như ứng dụng khác | Đã kiểm chứng | Dùng `--surface-2` | Chatbot | S | Nền theo token chung |
| UI-021 | Bảng dữ liệu | `features/tools/*`, `usage`, `backup`, `notify` | Không có mật độ, không sort, không sticky header (Công cụ), mô tả dài làm hàng 64–110 px | `cd-cong-cu_1440x900.png` | Bảng 36 dòng phải cuộn rất dài | Đã kiểm chứng (Công cụ); các bảng khác Nghi ngờ | Component `DataTable` có sticky header, cắt mô tả 2 dòng + "Xem thêm", mật độ Compact/Comfortable | 13 bảng | M | Bảng Công cụ hiển thị ≥ 10 dòng trong 900 px |
| UI-022 | Nút vô hiệu trước khi nhập | `LoginPage.tsx:143`, ô Hỏi nhanh, ô soạn tin | Nút "Đăng nhập", "Hỏi", "Gửi" mờ 50% cho tới khi nhập đủ | `dang-nhap_1440x900.png` | Người dùng không biết thiếu gì; nút mờ khó đọc | Đã kiểm chứng | Theo skill: để nút bật, kiểm tra khi bấm và báo lỗi tại trường; chỉ vô hiệu khi đang gửi | 3 form | S | Bấm khi thiếu dữ liệu hiện lỗi cạnh trường |
| UI-023 | Checkbox, Radio, Switch trên cảm ứng | `styles.css:57-66, 412` | 18×18 và 38×22 px không được nâng theo luật `pointer: coarse` | Đo 390×844: Hiển thị 19, Giọng nói 13, Công cụ 7, Kỹ năng 6, Tài khoản 6 phần tử | Dễ bấm trượt trên điện thoại | Nghi ngờ với 2.5.8 (nhãn bao quanh có thể đủ vùng); Đã kiểm chứng với mức 44 px khuyến nghị | Nâng vùng bấm 44 px bằng nhãn hoặc `::before` trong suốt | 6 màn | S | Mọi điều khiển có vùng bấm ≥ 44×44 trên cảm ứng |
| UI-024 | Accessible name thẻ Dự án | `features/projects/ProjectsPage.tsx:147` | `aria-label` không chứa chữ hiển thị (WCAG 2.5.3) | axe: 6 phần tử (Sáng + Tối) | Người dùng điều khiển bằng giọng nói không gọi được thẻ | Đã kiểm chứng | Bỏ `aria-label`, để chữ hiển thị làm tên | Dự án | S | axe 0 lỗi |
| UI-025 | Thứ tự heading | `ChatPage.tsx`, `features/tasks/*` | Nhảy cấp heading | Lighthouse `heading-order` ở Trò chuyện, Nhiệm vụ | Trình đọc màn hình khó điều hướng | Đã kiểm chứng | Sửa cấp heading theo `SectionHeader` | 2 màn | S | Lighthouse không báo `heading-order` |
| UI-026 | Bundle JS | `vite.config.ts` | 1 file JS 2,45 MB (715 KB gzip); ~430 KB không dùng ở trang đầu | `vite build`, Lighthouse | Mở lần đầu chậm trên mạng di động/VPS xa | Đã kiểm chứng | `React.lazy` theo route (không thêm thư viện) | Router | M | JS trang đầu < 400 KB gzip |

### P3 – Low

| ID | Page / Component | File : dòng | Mô tả | Bằng chứng | Ảnh hưởng | Trạng thái | Phương án xử lý | Phạm vi | Độ phức tạp | Tiêu chí nghiệm thu |
|---|---|---|---|---|---|---|---|---|---|---|
| UI-027 | Spinner | `update.css`, `setup.css`, `channels.css`, `voice.css` | 4 spinner khác nhau | grep `@keyframes` | Thiếu nhất quán | Đã kiểm chứng | Một `Spinner` | 4 module | S | 1 spinner |
| UI-028 | Toast | `notify/NoticeToasts.tsx`, `tasks` (`tk-toast`) | 2 cách hiển thị toast | grep | Vị trí và kiểu khác nhau | Nghi ngờ (chưa kích hoạt đủ loại toast) | Một vùng toast chung | 2 module | S | 1 kiểu toast |
| UI-029 | Chuyển động | `chat.css:514` và các dialog | Có `transition: width`; dialog, dropdown, toast hiện tức thì; thời lượng 0,1–0,6 s không có token | grep, quan sát | Cảm giác "giật", thiếu tự nhiên | Đã kiểm chứng | Token `--dur-fast 120ms / base 200ms / slow 280ms`, easing chuẩn; fade + scale 0,98 cho dialog | Toàn bộ | S | Không còn transition thuộc tính layout; dùng token |
| UI-030 | Z-index | 22 giá trị (1 → 200) | Không có thang | grep | Dễ chồng lớp sai khi thêm component | Đã kiểm chứng | Thang `--z-dropdown/sticky/drawer/modal/toast` | Toàn bộ | S | ≤ 6 giá trị |
| UI-031 | Thẻ Dự án | `projects.css` | Thẻ rộng cố định, tên bị cắt khi bên phải còn trống | `du-an_1440x900.png` | Mất thông tin tên | Đã kiểm chứng | Lưới `auto-fill minmax(280px,1fr)` | Dự án | S | Tên ≤ 40 ký tự hiện đủ ở 1440 px |
| UI-032 | Nội dung trống mâu thuẫn | `features/partners/*` | Danh sách có "Eve Core" nhưng dòng dưới ghi "Chưa có trợ lý nào" | `cong-su_1440x900.png` | Gây khó hiểu | Đã kiểm chứng | Đổi thành "Chưa có trợ lý riêng nào" hoặc ẩn khi đã có Eve Core | Cộng sự | S | Không mâu thuẫn |
| UI-033 | Mô tả công cụ tiếng Anh | Dữ liệu từ server, hiển thị ở `features/tools/*` | Giao diện tiếng Việt nhưng mô tả 36 công cụ bằng tiếng Anh | `cd-cong-cu_1440x900.png` | Không đồng nhất ngôn ngữ | Đã kiểm chứng | Chờ anh quyết định phạm vi (câu hỏi Cổng 1) | Công cụ | M | Theo quyết định |
| UI-034 | Màn có dữ liệu thật (Thống kê, Mức dùng, Hoạt động) | `chatbots/StatsTab.tsx`, `usage/*`, `learning/ActivityTab.tsx` | Chưa đánh giá được biểu đồ và bảng khi có dữ liệu | – | – | Chưa đủ dữ liệu | Bổ sung ảnh từ VPS (chỉ xem) | 3 màn | – | Có ảnh và đánh giá |

### Bổ sung sau Cổng 3: kiểm tra với dữ liệu thật trên VM (v0.1.7, 15/12/2026)

Nguồn: 86 ảnh chụp ở cỡ 1440 px và 390 px, đã làm mờ số điện thoại, email và tên tài khoản. Ảnh lưu trên máy chủ sở hữu, không đưa vào thư mục này. Chỉ xem, không thao tác ghi dữ liệu. Trên VM chưa có hội thoại Chatbot, Zalo hay Telegram, nên chưa đánh giá được các màn đó với dữ liệu thật. Trạng thái lỗi của biểu mẫu chưa chụp được, vì cần bấm Lưu.

| ID | Priority | Page / Component | Mô tả | Bằng chứng | Phương án | Giai đoạn (09) |
|---|---|---|---|---|---|---|
| UI-035 | P2 | Chatbot › Thống kê, Tự học › Hoạt động | Tải chậm (khoảng 8 giây và 12 giây), trong lúc chờ chỉ hiện vùng trống hoặc chữ "Đang tải…" | Quan sát trên VM | Dùng khung xương (07 mục 14). Tìm nguyên nhân chậm ở phía API (đo thời gian phản hồi), không đổi logic. | GĐ3 |
| UI-036 | P2 | Mức dùng, Tự học | Định dạng số không thống nhất: "1.318" và "3,868". Nhãn đơn vị lẫn tiếng Anh "Token". | Ảnh `settings--muc-dung`, `learning--hoat-dong` | Một hàm định dạng số theo ngôn ngữ giao diện (`Intl.NumberFormat`). Thống nhất nhãn đơn vị. | GĐ2 |
| UI-037 | P3 | Tự học › Hoạt động | Hiện "lần học gần nhất" và "488 lần, 3.868 token" nhưng "0 điều đã nhớ", dễ hiểu nhầm là lỗi | Ảnh `learning--hoat-dong` | Thêm dòng giải thích trung tính (ví dụ "Chưa có điều nào đủ điều kiện để ghi nhớ"), tách chỉ số "đã xử lý" và "đã ghi nhớ" | GĐ3 |
| UI-038 | P2 | Tự học (điện thoại 390 px) | Hàng tab bị cắt chữ ("Hoạt động" còn "Ho"). Nhãn "Tự ghi" xuống dòng. | Ảnh `learning--*-mobile` | Tab cuộn ngang (07 mục 11). Nhãn ngắn, không xuống dòng. | GĐ3 |

### Bổ sung: kiểm tra với dữ liệu thật trên VPS (v0.1.7, 15/12/2026, chỉ xem)

Nguồn: ảnh chụp ở cỡ 1440 px và 390 px trên bản cài thật (bộ não Chatbot và bộ não chính), đã làm mờ tên người, số điện thoại và ảnh đại diện. Ảnh lưu trên máy chủ sở hữu, không đưa vào thư mục này. Bản VPS tải nhanh (khoảng 2 giây), nên độ trễ ở UI-035 nhiều khả năng do cấu hình VM, không phải do giao diện.

| ID | Priority | Page / Component | Mô tả | Bằng chứng | Phương án | Giai đoạn (09) |
|---|---|---|---|---|---|---|
| UI-039 | P1 | Chatbot › Hội thoại (điện thoại 390 px) | Mở một hội thoại thì trang tràn ngang, rộng 524 px thay vì 390 px. Nguyên nhân là khối chọn chế độ `.ib-modes` rộng cố định 418 px. | Ảnh `chatbots--hoi-thoai-mobile` | Cho `.ib-modes` co giãn (`min-width:0`, xuống dòng hoặc cuộn ngang). Kiểm tra lại không còn cuộn ngang ở 390 px. | GĐ2 |
| UI-040 | P2 | Chatbot › Hội thoại (điện thoại) | Ô tìm kiếm bị cắt chữ. Tên bộ não ở đầu trang bị cắt. Nhóm bộ lọc chiếm khoảng 1/3 màn hình. | Ảnh `chatbots--*-mobile` | Bộ lọc gom vào một nút "Bộ lọc" mở bảng trượt. Ô tìm kiếm chiếm hết chiều ngang. Tên bộ não rút gọn có dấu "…" và chú thích khi chạm. | GĐ2 |
| UI-041 | P2 | Chatbot › Hội thoại (điện thoại) | Nút "Danh sách" và nút mở bảng thông tin chồng lên tiêu đề hội thoại | Ảnh `chatbots--chat-mobile` | Đầu hội thoại dùng lưới 3 cột (nút, tiêu đề co giãn, nút). Tiêu đề rút gọn bằng "…". | GĐ2 |
| UI-042 | P3 | Kênh nhắn tin › Zalo cá nhân | Tài khoản chủ vẫn hiện "Chưa ghép" dù kênh đang chạy, dễ hiểu là lỗi | Ảnh `channels--zalo-ca-nhan` | Thêm dòng giải thích trung tính và nút dẫn tới bước ghép. Không đổi logic. | GĐ3 |

| ID | Priority | Page / Component | Mô tả | Bằng chứng | Phương án | Giai đoạn (09) |
|---|---|---|---|---|---|---|
| UI-043 | P1 | Chatbot › Hội thoại (máy tính) | Hàng nút chế độ (A.I. / Tôi duyệt / Tôi trả lời) đè lên tiêu đề và ảnh nhóm. Công tắc "Cho bot trả lời ở cuộc chat này" tràn sang bảng Ghi chú. Cùng nguyên nhân với UI-039. | Ảnh `anh-vps-nhom` | Sửa chung với UI-039: đầu khung chat dùng lưới, hàng nút chế độ xuống dòng riêng khi hẹp | GĐ2 |
| UI-044 | P1 | Biểu mẫu: Nhiệm vụ, Webhook | Nhiệm vụ: bấm Thêm khi ô trống không có phản hồi gì. Webhook: chỉ hiện bong bóng tiếng Anh của trình duyệt. Cả hai không có viền lỗi, không có chữ báo lỗi tiếng Việt, không có `aria-invalid`. | Ảnh `anh-form-loi` (VM) | Kiểm tra lỗi trong trang theo 07 mục 4: viền lỗi, chữ báo lỗi dưới ô, `aria-invalid`, đưa con trỏ tới ô lỗi đầu tiên. Tắt bong bóng của trình duyệt (`noValidate`). | GĐ2 |
| UI-045 | P2 | Biểu mẫu: Kỹ năng, Việc định kỳ | Nút Lưu bị khoá khi ô trống nhưng không có dấu * bắt buộc, cũng không có chữ giải thích vì sao bị khoá | Ảnh `anh-form-loi` (VM) | Đánh dấu ô bắt buộc. Để nút Lưu luôn bấm được, khi bấm thì báo lỗi ngay tại ô. | GĐ2 |
| UI-046 | P2 | Việc định kỳ | Nhịp đặt 1 phút (nhãn ghi "ít nhất 5") mà nút Lưu vẫn bật, không có cảnh báo. Chưa thử bấm Lưu, nên chưa biết máy chủ từ chối hay tự làm tròn. | Ảnh `anh-form-loi` (VM) | Ô số có `min=5`, báo lỗi ngay tại ô. Kiểm tra máy chủ xử lý ra sao trước khi sửa. | GĐ2 |
| UI-047 | P1 | Cộng sự › Tạo trợ lý | Lỗi "Nhập tên" nằm dưới vùng nhìn thấy của bảng cuộn. Ô lỗi không được đưa con trỏ tới, không có viền lỗi. | Ảnh `anh-form-loi` (VM) | Cuộn tới ô lỗi đầu tiên và đưa con trỏ vào đó (07 mục 4) | GĐ2 |
| UI-048 | P1 | Models › Thêm nhà cung cấp; Cài đặt › Sao lưu › GitHub | Nhập URL sai định dạng mà nút vẫn bật, cho bấm Lưu. Chỉ có bong bóng tiếng Anh "Please enter a URL." Chưa kiểm máy chủ có từ chối không. | Ảnh `anh-form-loi` (VM) | Kiểm tra URL ngay tại ô, báo lỗi tiếng Việt. Kiểm tra máy chủ xử lý ra sao trước khi sửa. | GĐ3 |
| UI-049 | P2 | Kết nối MCP › Tự thêm; Chatbot › Bot, Kênh | Nút Lưu, "Tạo bot" và "Thêm" bị khoá mà không giải thích lý do. URL sai chỉ có bong bóng tiếng Anh. | Ảnh `anh-form-loi` (VM) | Giống UI-045 | GĐ3 |
| UI-050 | P2 | Cài đặt › Tạo ảnh | Nhập 99999 chỉ có bong bóng tiếng Anh "Value must be less than or equal to 500." | Ảnh `anh-form-loi` (VM) | Báo lỗi tiếng Việt ngay tại ô, có ghi khoảng cho phép | GĐ4 |
| UI-051 | P3 | Tự học › Điều đã nhớ | Nội dung ghi nhớ lẫn tiếng Việt và tiếng Anh ("The owner nói…") | Ảnh `anh-vps-chatbot` | Đây là nội dung do mô hình sinh ra, không phải lỗi giao diện. Chuyển sang mục Tự học để xem xét. | Ngoài phạm vi |

**Nhận xét chung về biểu mẫu (VM):** không biểu mẫu nào có `aria-invalid` hay `aria-describedby`. Lỗi chủ yếu được báo bằng cách khoá nút mà không nói lý do, hoặc bằng bong bóng tiếng Anh của trình duyệt. Một số biểu mẫu vẫn cho bấm Lưu khi dữ liệu sai định dạng. Cần một mẫu biểu mẫu dùng chung (07 mục 4) và áp dụng từ GĐ2 trở đi. Trong G1, mục 1.2 phải có sẵn kiểu lỗi cho ô nhập để dùng ngay.

Ảnh đại diện thành viên trong nhóm Zalo trên VPS (v0.1.7) vẫn chỉ là chữ cái đầu. Kết quả này đúng như dự kiến, vì bản sửa (09 mục 1.7) mới có trên VM. Sẽ kiểm lại trên VPS sau khi phát hành v0.1.8. Ảnh đại diện nhóm thiếu `alt`, sửa cùng UI-020. Team có câu hướng dẫn tốt khi danh sách trống, nên dùng làm mẫu cho các trạng thái trống khác.

UI-038 (tab Tự học bị cắt trên điện thoại) và UI-036 (định dạng số, ví dụ "11.385" ở Mức dùng và "3,868" ở Tự học) cũng gặp lại trên VPS. Danh sách hội thoại Zalo hiện đủ ảnh đại diện và tên của nhóm và khách. Ảnh đại diện từng thành viên trong nhóm chưa kiểm được vì phải che ảnh, nên sẽ kiểm khi thử mục 1.7 (09).

UI-034 được chuyển sang "Đã kiểm chứng một phần": Mức dùng, Tự học, Sao lưu đã xem với dữ liệu thật. Thống kê Chatbot và hội thoại Zalo/Telegram cần thêm dữ liệu, sẽ kiểm ở GĐ3 (10 mục G3.1).

## 3. Ghi chú về các vấn đề anh đã nêu (Mục II)

| Vấn đề anh nêu | Kết quả kiểm chứng | ID liên quan |
|---|---|---|
| Giao diện chưa đẹp, thiếu đồng nhất | Đúng: mỗi module tự định nghĩa kiểu, 33 selector nút, ≥ 6 kiểu chip | UI-004, 010–014, 019 |
| Màu sắc, tương phản chưa đảm bảo | **Chữ đạt AA ở 100% phần tử đo**; vấn đề thật nằm ở viền ô nhập (1,3:1) và màu "nguy hiểm" ở chế độ Tối | UI-001, 005 |
| Vùng nhập kích thước không đều | Một phần: đa số đã 34 px từ v0.1.6; còn 40/44/45/52 px ở ô Hỏi nhanh, Thêm việc, tìm Cộng sự, tìm Second Brain; viền nhạt làm cảm giác "không đều" mạnh hơn | UI-001, 004 |
| Nút không chuẩn, bố trí lộn xộn | Đúng: 17 chiều cao, nút cạnh nhau khác cỡ | UI-004 |
| Hiệu ứng chưa đẹp | Đúng một phần: thiếu chuyển cảnh mở/đóng; có reduced motion tốt | UI-029 |
| Bảng, Menu chưa tối ưu | Đúng: bảng không mật độ/sort/sticky; tên nhóm menu bị cắt, nhóm 8 mục | UI-007, 015, 021 |
| Font, khoảng cách chưa chuẩn | Đúng: 26 cỡ chữ, 12 line-height, không có spacing scale | UI-002, 003 |
| Responsive chưa tối ưu | Đúng ở máy tính bảng và màn lớn; điện thoại khá tốt | UI-008, 018, 023 |
