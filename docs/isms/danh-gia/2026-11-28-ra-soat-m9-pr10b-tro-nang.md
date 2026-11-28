# Rà soát bảo mật độc lập M9 PR10b: thanh dưới trên điện thoại và trợ năng (28/11/2026)

- Phạm vi: M9 PR10b (câu hỏi vòng 12 P4–P5), commit `882e1cf` (thanh dưới), `2ec20b3` (axe, vùng
  chạm 44 px, giảm chuyển động, bảng kiểm) và `5b93a68` (lối tắt Cài đặt ẩn trên điện thoại), so với
  `50b6780` (PR10a đã rà soát):
  - `web/src/shell/BottomBar.tsx`, `AppShell.tsx` (menu ngăn kéo, màn Ẩn nội dung), CSS các màn;
  - `tests/e2e/package.json`, `package-lock.json` (`axe-core`, `@axe-core/playwright` 4.14.0,
    MPL-2.0, chỉ dùng khi kiểm thử), các bài E2E mới;
  - `THIRD_PARTY_NOTICES.md`, `docs/release/bang-kiem-tro-nang.md`.
- Căn cứ: ISO/IEC 27001:2022 A.5.15 (kiểm soát truy cập), A.5.21 (chuỗi cung ứng CNTT), A.8.28
  (lập trình an toàn), A.8.29 (kiểm thử bảo mật trong phát triển).
- Cách làm: một tác tử riêng, chỉ đọc. Tác tử chạy một máy chủ Eve dùng một lần (dữ liệu trong thư
  mục tạm, tài khoản và mã 2 lớp riêng) và bản web đã build, rồi điều khiển Chromium thật giả lập
  Pixel 7. Các hướng rà:
  - khoá và màn Ẩn nội dung: thanh dưới, số chưa đọc, nút "Thêm" có lộ dữ liệu hay bấm được phía sau
    không;
  - con trỏ bàn phím và trình đọc màn hình trong menu ngăn kéo;
  - lớp chồng: thanh dưới có nằm trên hộp thoại xác nhận, mã 2 lớp, khoá không;
  - các mức sàn `!important` của vùng chạm có làm hiện hoặc bấm được ô ẩn nào không;
  - gói npm mới: ghim phiên bản, mã băm, lệnh cài đặt, có lọt vào bản build hay image không;
  - CI: thời gian chạy, dữ liệu trong báo cáo khi lỗi.

## Kết quả

Không có phát hiện mức cao hay trung bình. Có 2 mức thấp, 4 ghi chú. Đã sửa cả 6 điểm trong PR này.

| Mã | Mức | Nhận xét | Xử lý |
|---|---|---|---|
| L1 | Thấp | Con trỏ bàn phím có thể nằm trọn dưới thanh dưới (WCAG 2.2, 2.4.11): trình duyệt không biết thanh cố định nên dừng cuộn ở mép màn hình. Đo được ở Kênh nhắn tin ("Lưu và bật kênh"), Kết nối MCP, Tổng quan, Tài khoản và bảo mật (các ô lọc nhật ký). Người dùng bàn phím Bluetooth có thể bấm `Enter` vào nút không nhìn thấy. Chạm tay vào dải đó luôn trúng thanh, nên không có nguy cơ bấm nhầm bằng tay | Đã sửa: `--bottom-bar` đặt trên `:root`; `html` có `scroll-padding-bottom` bằng chiều cao thanh cộng 8 px và `scroll-padding-top` 64 px cho thanh trên cùng. E2E mới: `Tab` 40 lần trên ba màn dài, nút đang chọn luôn nằm trên thanh |
| L2 | Thấp | Menu mở từ "Thêm" không phải hộp thoại: sau 18 lần `Tab`, con trỏ ra thanh trên và màn phía sau lớp phủ. Menu đóng (nằm ngoài màn hình) vẫn nhận con trỏ: lần `Tab` 2 tới 20 rơi vào 19 mục vô hình. Có từ thời nút ☰, PR10b làm "Thêm" thành lối duy nhất | Đã sửa: trên màn hình hẹp hơn 720 px, menu mở thì màn hình, thanh trên và thanh dưới phía sau bị `inert`; menu đóng thì chính nó bị `inert`. Lớp phủ vẫn bấm được để đóng. Hiệu ứng này chạy trước bước đưa con trỏ vào menu. Thêm kiểm thử đơn vị và E2E; thêm vào bảng kiểm làm tay (K6, K13) |
| N1 | Ghi chú | Màn Ẩn nội dung chặn đúng thanh dưới (không bấm, không lấy con trỏ, không lộ số chưa đọc), nhưng danh sách phần bị chặn viết tay; liên kết "Bỏ qua, tới nội dung chính" nằm ngoài danh sách | Đã sửa: chặn mọi phần con của `.app` trừ màn che. Kiểm thử đơn vị kiểm cả liên kết bỏ qua; E2E kiểm thanh dưới không lấy được con trỏ và không còn tên "unread" khi Ẩn nội dung |
| N2 | Ghi chú | `tests/e2e` chưa có trong Dependabot, nên Playwright và axe không bao giờ có PR cập nhật, dù CI cài chúng mỗi lần chạy | Đã sửa: thêm mục npm cho `/tests/e2e` vào `.github/dependabot.yml`, chờ 7 ngày như các mục khác. Bản 4.14.1 của axe mới ra 24/11, chưa qua 7 ngày nên giữ 4.14.0 |
| N3 | Ghi chú | Ô chọn dự án trong Trò chuyện là một `select` vô hình phủ lên nhãn; mức sàn 44 px kéo nó dài hơn nhãn 8 px, chạm ngay dưới nhãn sẽ mở bộ lọc | Đã sửa: mức 44 px đặt cho khung `.cx-pick`, `select` phủ đúng phần nhìn thấy |
| N4 | Ghi chú | Trong thư mục làm việc có tệp tạm chưa theo dõi (cấu hình Playwright và bài chụp ảnh dùng riêng, liên kết `web/node_modules`); `git add -A` sẽ đưa vào | Đã xử lý: chỉ thêm tệp theo tên; tệp tạm đã xoá trước khi đẩy |

Ngoài PR10b, có từ trước: một số phím tắt của màn (ví dụ `Alt` + `N` ở Trò chuyện) vẫn chạy khi
đang Ẩn nội dung, nhưng không hiện dữ liệu nào. Ghi nhận để xử lý cùng lần sửa phím tắt sau.

## Phần đã kiểm và đạt

- Khoá: `App.tsx` gỡ cả khung ứng dụng, nên khi khoá không còn thanh dưới hay số chưa đọc.
- Màn Ẩn nội dung: `Tab` chỉ đi qua liên kết bỏ qua và nút "Hiện nội dung"; thông báo nổi, thẻ
  iPhone, hộp phím tắt đều bị gỡ; không có `setAppBadge`, tiêu đề cửa sổ không có số.
- Lớp chồng: mọi hộp thoại (ghi chú mới, dự án mới, phím tắt, hộp chuông, ngăn chi tiết thẻ, menu)
  che hết 5 nút của thanh dưới.
- Mức sàn `!important`: so chồng lấn của mọi nút trên 18 màn, menu, hộp chuông, hộp thoại khi có và
  không có luật vùng chạm, không có chồng lấn mới. Ô tên đăng nhập ẩn của biểu mẫu mật khẩu vẫn
  `display: none`; ô chọn tệp và công tắc dạng ô đánh dấu không bị kéo to; `.visually-hidden` vẫn
  cắt; màn che không đổi.
- Chuỗi cung ứng: hai gói ghim đúng phiên bản; tệp khoá chỉ thêm hai mục, địa chỉ
  `registry.npmjs.org`, mã băm sha512 khớp `npm view`; không có lệnh cài đặt; không có trong
  `web/package.json`, bản build hay image (`.dockerignore` loại `tests`). Giấy phép MPL-2.0 ghi
  đúng.
- CI: mỗi bài axe khoảng 47 giây, bài vùng chạm khoảng 20 giây; tổng E2E dự kiến 6–8 phút, dưới
  giới hạn 20 phút. Báo cáo khi lỗi chỉ chứa bộ chọn CSS, tên nút tối đa 40 ký tự và ảnh của dữ
  liệu dùng một lần.
- PR10a: `sw.js`, `connection.ts`, `version.ts`, `nginx.conf` không đổi; không làm yếu bản sửa nào
  của PR10a.

## Kiểm thử sau khi sửa

PR10 (PR10a và PR10b) được ghép lại lên `eve-dev` mới nhất (`b0b0c8e`, đã có PR #62 Tổng quan); các
commit trên đổi mã thành `4ecaa47`, `3b4ac30`, `7d0263a`, `601df6e`, `fe3b819` và commit sửa theo
rà soát này. Có một chỗ trùng ở `web/src/overview/overview.css` (luật `.ov-bot.off`), đã giữ cả phần
mới của PR #62 lẫn phần sửa tương phản. Kết quả: vitest 379/379, tsc và eslint sạch, Playwright E2E
37/37 (gồm axe trên 19 màn ở hai nền và hai thiết bị, đo vùng chạm và bàn phím trên điện thoại, chạy
trên giao diện Tổng quan mới).

