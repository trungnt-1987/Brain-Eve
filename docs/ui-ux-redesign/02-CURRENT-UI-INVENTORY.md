# 02 – Danh sách Page, Layout, Component hiện tại (Cổng 1)

Nguồn: mã nguồn `web/src` tại v0.1.7 (`f4f0078`) và bản chạy local ngày 15/12/2026.
Quy mô: **174 file `.tsx`** (không tính test), **41 file `.css`** với **8.455 dòng**.

## 1. Page và Route

Đường dẫn thật có tiền tố Brain (`/b/<id>/overview`); bảng dưới ghi phần sau tiền tố. Cột "Ảnh" là tên file trong `screenshots/`.

| # | Màn hình (tên trên Sidebar) | Route | Component chính | Nhóm menu | Ảnh |
|---|---|---|---|---|---|
| 1 | Đăng nhập | `/` (chưa đăng nhập) | `pages/LoginPage.tsx` | – | `dang-nhap_*` |
| 2 | Quên mật khẩu | (từ Đăng nhập) | `pages/ForgotPassword.tsx` | – | chưa chụp |
| 3 | Thiết lập lần đầu | (cài mới) | `auth/setup/*` | – | chưa chụp (cần bản cài mới chưa có chủ) |
| 4 | Hộp Chào mừng | (sau đăng nhập lần đầu) | `features/welcome/AccountNudges.tsx` | – | `chao-mung_*` |
| 5 | Tổng quan | `/overview` | `pages/OverviewPage.tsx`, `overview/*` | Trên | `tong-quan_*` |
| 6 | Trò chuyện cùng Eve | `/chat` | `pages/ChatPage.tsx`, `chat/*` | Trên | `tro-chuyen_*` |
| 7 | Second Brain | `/brain` | `pages/BrainPage.tsx`, `notes/*` | Trên | `second-brain_*` |
| 8 | Tệp tin | `/files` | `features/files/FilesPage.tsx` | Trên | `tep-tin_*` |
| 9 | Dự án | `/projects`, `/projects/:id` | `features/projects/*` | Công việc & Học tập | `du-an_*` |
| 10 | Nhiệm vụ | `/tasks` (cũ `/reminders`) | `features/tasks/*` | Công việc & Học tập | `nhiem-vu_*` |
| 11 | Team | `/teams` | `features/teams/TeamsPage.tsx` | Công việc & Học tập | `team_*` |
| 12 | Việc định kỳ | `/recurring` | `features/recurring/RecurringPage.tsx` | Công việc & Học tập | `viec-dinh-ky_*` |
| 13 | Tự học | `/learning` | `features/learning/*`, `features/improvement/*`, `features/resonance/*` | Công việc & Học tập | `tu-hoc_*` |
| 14 | Cộng sự | `/partners` | `features/partners/*` | Công việc & Học tập | `cong-su_*` |
| 15 | Chatbot | `/chatbots` | `features/chatbots/*` | Công việc & Học tập | `chatbot_*` |
| 16 | Kỹ năng | `/skills` | `features/skills/*` | Công việc & Học tập | `ky-nang_*` |
| 17 | Kết nối MCP | `/connections` | `features/mcp/*`, `features/connect/*` | Kết nối | `ket-noi-mcp_*` |
| 18 | Kênh nhắn tin | `/channels` | `features/channels/*` | Kết nối | `kenh-nhan-tin_*` |
| 19 | Webhook | `/webhooks` | `features/tasks/WebhooksPage.tsx` | Kết nối | `webhook_*` |
| 20 | Thông báo | `/notifications` (cũ `/inbox`) | `features/notify/*` | Chuông | `thong-bao_*` |
| 21 | Phê duyệt | `/approvals` | `features/approvals/*` | Biểu tượng khiên | `phe-duyet_*` |
| 22 | Cài đặt › Models AI | `/settings/models` | `features/models/*` | Cài đặt | `cd-models_*` |
| 23 | Cài đặt › Hiển thị | `/settings/display` | `features/settings/DisplaySection.tsx` | Cài đặt | `cd-hien-thi_*` |
| 24 | Cài đặt › Thông báo | `/settings/notify` | `features/notify/NotifySettings.tsx` | Cài đặt | `cd-thong-bao_*` |
| 25 | Cài đặt › Giọng nói | `/settings/voice` | `features/voice/*` | Cài đặt | `cd-giong-noi_*` |
| 26 | Cài đặt › Tạo ảnh | `/settings/images` | `features/images/*` | Cài đặt | `cd-hinh-anh_*` |
| 27 | Cài đặt › Phím tắt | `/settings/shortcuts` | `features/settings/shortcuts.tsx` | Cài đặt | `cd-phim-tat_*` |
| 28 | Cài đặt › Bộ não | `/settings/brains` | `brains/*` | Cài đặt › Hệ thống | `cd-brains_*` |
| 29 | Cài đặt › Mức dùng | `/settings/usage` | `features/usage/*` | Cài đặt › Hệ thống | `cd-su-dung_*` |
| 30 | Cài đặt › Sao lưu | `/settings/backup` | `features/backup/*` | Cài đặt › Hệ thống | `cd-sao-luu_*` |
| 31 | Cài đặt › Công cụ | `/settings/tools` | `features/tools/*` | Cài đặt › Hệ thống | `cd-cong-cu_*` |
| 32 | Cài đặt › Truy cập từ xa | `/settings/remote` | `features/remote/*` | Cài đặt › Hệ thống (chủ) | `cd-truy-cap-xa_*` |
| 33 | Cài đặt › Cập nhật | `/settings/update` | `features/update/*` | Cài đặt › Hệ thống (chủ) | `cd-cap-nhat_*` |
| 34 | Cài đặt › Tài khoản và bảo mật | `/settings/account` | `features/settings/AccountSection.tsx` và các phần | Cài đặt | `cd-tai-khoan_*` |

Địa chỉ cũ được chuyển hướng (`nav.ts`, `MOVED`): `/brains`, `/tools`, `/models`, `/engine`, `/backup`, `/update`, `/account` → `/settings/*`; `/connections/channels` → `/channels`; `/connections/webhooks` → `/webhooks`.

## 2. Layout

| Layout | File | Mô tả |
|---|---|---|
| App Shell | `shell/AppShell.tsx`, `shell/shell.css` (641 dòng) | Sidebar trái 272 px (rail 64 px khi thu gọn) + thanh trên + vùng `.content` (padding 20 px) |
| Sidebar | `shell/nav.ts`, `AppShell.tsx` | 4 mục trên + 2 nhóm thu/mở + chân (Cài đặt hệ thống, tài khoản, Khoá, VI, Sáng/Tối, phiên bản, Đăng xuất) |
| Thanh trên | `BrainPicker.tsx`, `HeaderSlot.tsx` | Chọn Brain, Phê duyệt, Chuông, Sáng/Tối, Khoá |
| Thanh dưới (≤ 720 px) | `shell/BottomBar.tsx` | Thêm, Dự án, Nhiệm vụ, Làm việc, Tổng quan |
| Menu tài khoản | `shell/AccountMenu.tsx` | Cài đặt chung, Sáng/Tối, Ẩn nội dung, Ngôn ngữ, tài khoản, Đăng xuất |
| Page header | `.page-head` (`shell.css:429`) | Icon + `h1` + mô tả; giới hạn 1280 px, căn trái |
| Settings layout | `features/settings/SettingsPage.tsx` | Menu phụ trái (13 mục, 2 nhóm) + nội dung phải |
| 3 cột hội thoại | `chat/*` (dùng cho Trò chuyện, Cộng sự, Dự án) | Danh sách / hội thoại / ngữ cảnh; kéo đổi cỡ, thu gọn |
| Auth layout | `auth/auth.css` | Logo + lời chào + thẻ 400 px giữa màn |
| Dashboard grid | `overview/overview.css` | Lưới 24 cột, thẻ kéo thả "Tuỳ chỉnh bố cục" |

## 3. Component dùng chung (thật sự dùng lại)

| Component | File | Dùng ở |
|---|---|---|
| `EmptyState` | `ui/EmptyState.tsx` + `.empty-state` | Nhiều màn (danh sách trống) |
| `PageIntro` | `ui/PageIntro.tsx` + `.page-intro` | Giới thiệu 1 dòng + "Tìm hiểu thêm" |
| `Mascot` | `ui/Mascot.tsx` | Biểu tượng trợ lý |
| `.tabs` | `styles.css:139` | Dự án, Công cụ, Kênh, Models, Nhiệm vụ, Tự học, Chatbot |
| `.switch` | `styles.css:412` | Công cụ, Tài khoản, Tự học, Kênh, Kỹ năng |
| `ListSelect` | `features/settings/parts.tsx` | Định dạng ngày |
| `useDialogKeys` | (hook) | 18 file hộp thoại |
| `LanguageSwitch`, `TotpPrompt`, `StepUpField`, `RecoveryCodes`, `DeviceCode` | `components/*` | Đăng nhập, Tài khoản, kết nối thiết bị |
| `UserAvatar`, `Logo`, `BrainPicker` | `shell/*` | Khung ứng dụng |

**Không có** component chuẩn cho Button, Input, Select, Dialog, ConfirmDialog, Card, Badge/Chip, Table, Toast, Spinner, Tooltip: mỗi module tự viết.

## 4. Component theo module (số file TSX / số dòng CSS)

| Module | TSX | CSS | Ghi chú |
|---|---|---|---|
| `features/chatbots` | 8 | **1.841** | Lớn nhất; nhiều màu và biến riêng (`--ib-*`) |
| `chat` | 14 | 829 | Khung chat dùng chung |
| `shell` | 8 | 641 | |
| `notes` (Second Brain) | 9 | 463 | 39 mã màu viết thẳng (màu danh mục đồ thị) |
| `ui/tokens.css` | – | 440 | Token + 6 bảng màu |
| `styles.css` (toàn cục) | – | 422 | Form, nút, tabs, empty state, reduced motion, sàn vùng chạm |
| `features/tasks` | 15 | 360 | Bảng, danh sách, lịch, ngăn chi tiết, Webhook |
| `features/settings` | 10 | 350 | |
| `overview` | 0 (ở `pages/`) | 301 | |
| `features/projects` | 7 | 259 | |
| `features/notify` | 6 | 255 | Chuông, toast, trang Thông báo |
| `features/learning` | 9 | 233 | |
| `features/partners` | 6 | 197 | |
| `features/update` | 2 | 180 | |
| `features/teams` | 2 | 176 | |
| `features/models` | 11 | 173 | |
| `features/channels` | 5 | 159 | |
| Các module còn lại | 1–4 mỗi module | 0–127 | backup, mcp, brains, resonance, approvals, skills, tools, files, improvement, connect, usage, voice, welcome, remote, recurring, audit, github, google, images, meta |

Tiền tố class theo module (số selector): `.cx-` 451, `.ib-` 233, `.tk-` 189, `.pt-` 178, `.md-` 170, `.sb-` 162, `.lrn-` 156, `.tm-` 139, `.nt-` 137, `.upd-` 122, `.proj-` 122, `.ov-` 112 … → mỗi module là một "hệ thiết kế" nhỏ riêng.

## 5. Kiểm kê UI Component theo loại

| Loại | Có | Số kiểu đang tồn tại | Ghi chú |
|---|---|---|---|
| Button | Có | 33 selector CSS, ~40 class trong TSX | Xem 01 › 4.4 |
| Text Input | Có | 1 chuẩn (34 px) + 5 ngoại lệ | |
| Textarea | Có | ≥ 4 kiểu | |
| Select native | Có | 1 chuẩn + cỡ chữ khác nhau | |
| Select tuỳ biến | Có | 1 (`ListSelect`) | |
| Checkbox / Radio | Có | Native, 18 px | |
| Switch | Có | 1 (`.switch`) | |
| Segmented control | Có | 4 kiểu | |
| Tabs | Có | 1 chuẩn `.tabs` + tab dạng nút trên mobile (Nhiệm vụ) | |
| Chip / Badge / Tag | Có | ≥ 6 | |
| Card | Có | Mỗi module một kiểu | |
| Modal / Dialog | Có | 30 file | |
| Confirm Dialog | Có | `window.confirm()` 34 chỗ / 19 file | |
| Drawer | Có | 3 | |
| Dropdown / Popover / Menu | Có | ≥ 4 | |
| Toast | Có | 2 | |
| Alert / Callout | Có | Vàng (Hộp cát chưa chạy, Tệp khoá khôi phục), xám (trạng thái kênh) | |
| Table | Có | 13 file | |
| Calendar | Có | 1 (Lịch tháng) | |
| Chart | Có | Mức dùng, Thống kê Chatbot | Chưa đủ dữ liệu |
| Graph 2D/3D | Có | Second Brain | |
| Timeline | Có | Cập nhật, Tổng quan | |
| Avatar | Có | Người dùng, trợ lý, khách Chatbot | |
| Accordion | Có | `details/summary` | |
| Spinner | Có | 4 bản | |
| Empty State | Có | 1 chuẩn + vài chỗ tự viết | |
| Skeleton | N/A | – | |
| Stepper | N/A | – | |
| Tooltip | N/A (chỉ `title`) | – | |
| Multi-select | N/A | – | |
| Rich Text Editor | N/A | – | |

## 6. Design Tokens hiện có (`ui/tokens.css`)

| Nhóm | Token | Ghi chú |
|---|---|---|
| Nền | `--bg`, `--bg2`, `--surface`, `--surface-2`, `--scrim` | |
| Chữ | `--ink`, `--muted` | |
| Viền | `--line` | Quá nhạt (1,3:1) |
| Thương hiệu | `--brand`, `--brand-ink`, `--brand-soft`, `--brand-strong`, `--teal`, `--teal-soft` | |
| Nút | `--btn`, `--btn-ink`, `--btn-hover`, `--btn-h`, `--btn-px`, `--btn-pad` | |
| Trạng thái | `--ok`, `--ok-soft`, `--warn`, `--warn-soft`, `--err`, `--err-soft`, `--notice`, `--notice-ink`, `--notice-glow` | Thiếu `--danger`, `--info` |
| Hình khối | `--r` 8, `--r-sm` 6, `--shadow`, `--shadow-pop` | Thiếu `--r-md`, `--r-lg` dù được dùng |
| Chữ | `--f-body`, `--f-mono` | Thiếu thang cỡ chữ, line-height |
| Bố cục | `--side` 272, `--side-rail` 64 | Thiếu spacing, z-index, breakpoint, motion |
| Tên cũ (alias) | `--fg`, `--card`, `--border`, `--accent`, `--accent-fg`, `--error` | Hai bộ tên cùng tồn tại |

Biến **được dùng nhưng không khai báo** (chỉ chạy nhờ giá trị dự phòng hoặc gán trong TSX): `--danger` (4 giá trị dự phòng khác nhau), `--warn-ink`, `--mono`, `--font-mono`, `--r-md` (10 hoặc 12 px tuỳ chỗ), `--r-lg`, `--pc`, `--cat-*`, `--ib-h`, `--ib-list-w`, `--bottom-bar`, `--bottom-bar-lift`.

## 7. Thống kê CSS

| Hạng mục | Số lượng |
|---|---|
| Giá trị `font-size` khác nhau | 51 |
| Cỡ chữ hiển thị thực tế (đo) | 26 |
| Giá trị `font-weight` | 5 (400, 500, 600, 700, 800) |
| Giá trị `line-height` | 12 |
| Giá trị `border-radius` | 25 |
| Giá trị `z-index` | 22 (1 → 200) |
| Mã màu viết thẳng ngoài token | 499 |
| `rgb()/rgba()` viết thẳng | 33 |
| `!important` | 27 (ngoài luật sàn vùng chạm) |
| Breakpoint `max-width` khác nhau | 10 giá trị `max-width` (480 → 1100 px) + 2 `min-width` |
| `@keyframes` | 8 |
| `transition` | 13 kiểu |
| `style={{...}}` trong TSX | 22 |

## 8. Thư viện giao diện

| Thư viện | Phiên bản | Vai trò |
|---|---|---|
| `react`, `react-dom` | 19.3 | UI |
| `react-router` | 8.5 | Điều hướng |
| `lucide-react` | 1.87 | Icon |
| `@fontsource/be-vietnam-pro` | 5.3 | Font |
| `i18next`, `react-i18next` | 27 / 18 | Ngôn ngữ |
| `react-markdown`, `remark-gfm`, `rehype-highlight`, `highlight.js` | | Hiển thị Markdown, tô màu mã |
| `d3-force` | 3.0.1 | Đồ thị Second Brain |
| CSS framework / Component library | **Không có** | |
