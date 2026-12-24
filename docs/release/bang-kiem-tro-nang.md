# Bảng kiểm trợ năng: bàn phím, giảm chuyển động, vùng chạm

Áp dụng từ M9 PR10b (vòng hỏi 12, mục P5). Chạy trước mỗi lần phát hành và sau mỗi thay đổi
lớn về giao diện. Kết quả ghi vào mục 5 và lưu cùng hồ sơ phát hành (`docs/release/`), để
có bằng chứng kiểm thử theo ISO/IEC 27001:2022 A.8.29 (kiểm thử trong phát triển).

## 1. Phần máy tự kiểm (CI, không cần làm tay)

| Kiểm tra | Ở đâu | Đạt khi |
|---|---|---|
| axe-core, WCAG 2.0/2.1 mức A và AA, 21 màn hình, nền sáng và nền tối; thêm danh sách tài khoản và hộp đăng nhập Zalo cá nhân (`14-zalo.spec.ts`) | `tests/e2e/specs/11-a11y.spec.ts` (máy tính), `mobile-a11y.spec.ts` (điện thoại) | Không có lỗi nào |
| Vùng chạm trên điện thoại, mọi màn hình, menu và bảng chuông: cao 44 px, rộng từ 40 px; ô nhập cao 36 px (thiết kế v0.1.29, tính cả vùng trong suốt quanh nút) | `mobile-a11y.spec.ts` | Không có nút, liên kết hay ô nhập nào nhỏ hơn |
| Thanh dưới trên điện thoại: mỗi mục cao ít nhất 44 px, "Thêm" đưa con trỏ vào menu, Esc trả con trỏ về | `mobile.spec.ts` | Đạt |
| Không cuộn ngang trên điện thoại | `mobile.spec.ts` | Đạt |
| Bàn phím trên điện thoại: con trỏ không nằm dưới thanh dưới; menu "Thêm" giữ con trỏ; menu đóng không nhận con trỏ; khi Ẩn nội dung thì thanh dưới không với tới được | `mobile-a11y.spec.ts` | Đạt |

Phần tự kiểm không thay được phần làm tay bên dưới: axe chỉ thấy lỗi trong mã, không biết thứ
tự Tab có hợp lý hay không.

## 2. Bàn phím (làm tay, trên máy tính, không dùng chuột)

Mở Eve bằng Chrome hoặc Edge, bấm vào thanh địa chỉ rồi chỉ dùng bàn phím.

| # | Thao tác | Kết quả đúng |
|---|---|---|
| K1 | Bấm `Tab` lần đầu trên mọi màn hình | Hiện liên kết "Bỏ qua, tới nội dung chính"; `Enter` đưa con trỏ vào nội dung chính |
| K2 | Bấm `Tab` qua hết một màn hình | Viền con trỏ luôn nhìn thấy; thứ tự đi từ trên xuống, trái sang phải; không kẹt ở đâu |
| K3 | `Shift` + `Tab` | Đi ngược lại đúng thứ tự của K2 |
| K4 | Mở và đi qua menu bên trái | Tới được mọi mục; `Enter` mở đúng màn hình |
| K5 | Bấm `?` khi không gõ chữ | Mở hộp "Phím tắt"; `Esc` đóng; con trỏ về chỗ cũ |
| K6 | Mở mọi hộp thoại (xác nhận xoá, duyệt tự học, chọn Brain, chuông thông báo, đổi mật khẩu, kết nối Zalo cá nhân) và menu "Thêm" trên điện thoại | Con trỏ vào trong hộp; `Tab` không tới được phần phía sau (qua mục cuối thì ra thanh địa chỉ của trình duyệt rồi quay lại); `Esc` đóng; con trỏ về nút đã mở hộp |
| K7 | Cài đặt: đi qua các mục con | Mỗi mục có địa chỉ riêng; nút gạt bật/tắt được bằng `Space` |
| K8 | Trò chuyện: gõ và gửi | `Enter` gửi, `Shift` + `Enter` xuống dòng, `Alt` + `N` mở cuộc mới |
| K9 | Second Brain: tìm và chọn ghi chú | `/` vào ô tìm; `↑` `↓` chọn; `Enter` mở |
| K10 | Nhiệm vụ: chuyển thẻ | `Alt` + `←` `→` chuyển cột, `Alt` + `↑` `↓` đổi thứ tự |
| K11 | Biểu mẫu báo lỗi (mở khoá sai PIN, ô bắt buộc để trống) | Lỗi hiện rõ ngay dưới ô; trình đọc màn hình đọc lỗi mà không cần di con trỏ |
| K12 | Phóng to trình duyệt 200% (`Ctrl` + `+`) | Không mất chữ, không chồng chữ, không cần cuộn ngang trên màn hình rộng 1280 px |
| K13 | Màn hình hẹp (dưới 720 px) với bàn phím: `Tab` qua một màn dài (Kênh nhắn tin, Tài khoản và bảo mật) | Nút đang chọn luôn hiện đủ, không nằm dưới thanh trên cùng hay thanh dưới; menu đóng không nhận con trỏ |

Danh sách phím đầy đủ nằm ở Cài đặt > Phím tắt; khi thêm phím mới thì thêm vào danh sách đó
và thêm một dòng vào bảng này.

## 3. Giảm chuyển động (làm tay)

Bật chế độ giảm chuyển động của máy, rồi mở lại Eve:

| Thiết bị | Cách bật |
|---|---|
| Windows 11 | Settings > Accessibility > Visual effects > Animation effects: Off |
| Android | Settings > Accessibility > Remove animations: On (tên mục có thể khác theo hãng máy) |
| Chrome DevTools (máy tính) | `F12` > `Ctrl` + `Shift` + `P` > "Emulate CSS prefers-reduced-motion: reduce" |

| # | Kiểm tra | Kết quả đúng |
|---|---|---|
| M1 | Mở và đóng menu, hộp chuông, hộp thoại | Hiện và tắt ngay, không trượt |
| M2 | Second Brain, dạng đồ thị và dạng cầu | Đồ thị đứng yên, không tự xoay |
| M3 | Trò chuyện khi Eve đang trả lời | Ba chấm đứng yên, vẫn thấy được |
| M4 | Nhiệm vụ khi Eve đang làm | Biểu tượng không nhấp nháy |

Quy tắc chung nằm ở cuối `web/src/styles.css`: khi máy bật giảm chuyển động, mọi hiệu ứng
chuyển động trên mọi màn hình, kể cả màn hình thêm sau này, kết thúc ngay.

## 4. Điện thoại (làm tay)

Thiết bị kiểm thử: Android, Chrome (vòng hỏi 12, P6). Bốn mục dưới đây là phần trợ năng; bảng
kiểm đầy đủ trên điện thoại (38 mục theo từng màn, cách mở Eve khi chưa có HTTPS, ảnh mẫu) nằm ở
[bang-kiem-dien-thoai.md](bang-kiem-dien-thoai.md).

| # | Kiểm tra | Kết quả đúng |
|---|---|---|
| D1 | Chạm từng mục trên thanh dưới | Chạm trúng ngay lần đầu, không trúng mục bên cạnh |
| D2 | Chạm "Thêm" | Mở toàn bộ menu; nút "Đóng menu" chạm được |
| D3 | Mở bàn phím ảo trong Trò chuyện | Ô gõ không bị thanh dưới che |
| D4 | Bật TalkBack, vuốt qua thanh dưới | Đọc đúng tên từng mục, mục "Thêm" đọc là "Thêm, mở toàn bộ menu" |

## 5. Ghi kết quả

| Ngày | Phiên bản | Người kiểm | Thiết bị, trình duyệt | Mục không đạt | Xử lý |
|---|---|---|---|---|---|
| | | | | | |

Mục không đạt phải có phiếu sửa trước khi phát hành, hoặc được chủ dự án chấp nhận rủi ro và
ghi lý do vào cột "Xử lý".
