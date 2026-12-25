# Bảng kiểm Eve trên điện thoại (Android, Chrome)

Áp dụng từ M9 PR10c (vòng hỏi 12, mục P6 và P7). Làm trên điện thoại thật sau mỗi lần phát hành có
thay đổi giao diện, sau khi máy chủ đã lên bản mới. Kết quả ghi vào mục 5 và lưu cùng hồ sơ phát
hành (`docs/release/`), làm bằng chứng kiểm thử chấp nhận theo ISO/IEC 27001:2022 A.8.29.

Chỉ thử trên máy chủ thử nghiệm, hoặc một Brain riêng chỉ có dữ liệu thử (A.8.31, A.8.33): các mục
M3, M4, M5 và A6 tạo rồi xoá dữ liệu.

Phần máy tự kiểm (axe, vùng chạm, bàn phím trên điện thoại) nằm ở
[bảng kiểm trợ năng](bang-kiem-tro-nang.md); bảng này chỉ gồm những gì cần ngón tay và máy thật.

## 1. Ảnh mẫu

Bộ kiểm thử E2E chụp mọi màn hình bằng tiếng Việt, nền sáng và nền tối, trên máy tính và điện
thoại giả lập (`tests/e2e/specs/screens.ts`), chỉ với dữ liệu thử:

- Chạy E2E trên máy: ảnh nằm ở `tests/e2e/screenshots/<thiết bị>-<nền>/`.
- Trên GitHub: Actions > CI > Run workflow (chạy tay), tải artifact `screenshots` (giữ 7 ngày).
  Lần chạy tự động của CI không giữ ảnh để tiết kiệm dung lượng Actions.

## 2. Mở Eve trên điện thoại khi chưa có HTTPS

Chrome chỉ cho cài ứng dụng và nhận thông báo đẩy trên HTTPS hoặc `localhost`. Khi máy chủ chưa có
tên miền HTTPS (EVE-071), có ba cách:

| Cách | Thử được | Rủi ro | Phải thay đổi |
|---|---|---|---|
| 1. Cáp USB và chuyển cổng của Chrome (khuyến nghị) | Mọi mục, kể cả nhóm A | Thấp khi máy chủ thử chạy ngay trên máy tính quản trị: không mở cổng ra mạng LAN; gỡ lỗi USB phải tắt sau khi thử | Bật tạm "Gỡ lỗi USB" trên điện thoại |
| 2. Wi-Fi qua chuyển cổng của máy ảo (NAT) | Bố cục và các màn hình; không có nhóm A | Trung bình: mật khẩu, mã 2 lớp và cookie phiên đi dạng chữ thường qua Wi-Fi, ai nghe lén cùng mạng có thể chiếm phiên; mở cổng cho mạng LAN | Port forwarding của máy ảo, rule tường lửa, thêm địa chỉ vào `EVE_ALLOWED_HOSTS` và `EVE_ALLOWED_ORIGINS`, khởi động lại Eve |
| 3. HTTPS qua Cloudflare Tunnel (EVE-071) | Mọi mục, đúng như dùng thật | Thấp | Tên miền và tunnel |

### Cách 1, từng bước

0. Trên máy chủ, `deploy/.env` có `EVE_ENV=test` (bản `prod` chỉ nhận địa chỉ HTTPS), `localhost`
   trong `EVE_ALLOWED_HOSTS` và `http://localhost:8080` trong `EVE_ALLOWED_ORIGINS` (mặc định của
   `deploy/.env.example`). Kiểm chỉ đọc:
   `grep -E "^EVE_(ENV|ALLOWED_HOSTS|ALLOWED_ORIGINS)=" /opt/brain-eve/deploy/.env`.
1. Điện thoại: bật Tùy chọn nhà phát triển (thường là Cài đặt > Thông tin điện thoại > chạm "Số hiệu
   bản tạo" 7 lần; tên mục khác nhau theo hãng).
2. Điện thoại: Tùy chọn nhà phát triển > bật "Gỡ lỗi USB" (USB debugging).
3. Cắm cáp vào máy tính quản trị, chọn Cho phép khi điện thoại hỏi. Không chọn "Luôn cho phép".
4. Máy tính: Chrome mở `chrome://inspect/#devices`, đánh dấu "Discover USB devices".
5. "Port forwarding…": Port `8080`, IP address and port `<IP của máy chủ Eve>:8080`, đánh dấu
   "Enable port forwarding". Giữ tab này mở suốt lúc thử.
6. Điện thoại: Chrome mở `http://localhost:8080`.

> **Cảnh báo.** Khi bật gỡ lỗi USB, máy tính đã được cho phép điều khiển được điện thoại qua cáp.
> Chỉ cho phép máy tính quản trị, không cắm vào máy lạ hay trạm sạc công cộng, và tắt ngay sau khi
> thử (mục D3). Trong lúc chuyển cổng, ứng dụng khác trên điện thoại cũng gọi được tới
> `localhost:8080`; Eve vẫn đòi đăng nhập.

Quay lại như cũ, theo thứ tự:

1. Khi điện thoại còn đăng nhập: Cài đặt > Thông báo > "Tắt thông báo trên trình duyệt này" (A8),
   để máy chủ xoá đăng ký thông báo của điện thoại (đăng ký không gắn với phiên, kết thúc phiên
   không xoá nó).
2. Kết thúc phiên của điện thoại ở Cài đặt > Tài khoản (T6).
3. Gỡ ứng dụng Eve; Chrome > Cài đặt > Cài đặt trang web > Tất cả trang web > `localhost:8080` > Xoá
   và đặt lại (D2).
4. Bỏ "Enable port forwarding"; trên điện thoại "Thu hồi quyền gỡ lỗi USB" và tắt "Gỡ lỗi USB" (D3).

Cấu hình máy chủ không đổi. Trên máy chủ chỉ còn nhật ký phiên, nhật ký bảo mật (giữ làm hồ sơ) và
khoá VAPID của thông báo đẩy (tạo ở lần bật đầu tiên, dùng lại về sau).

### Cách 2, nếu buộc phải dùng

Chỉ trên Wi-Fi tin cậy (ở nhà), rule tường lửa chỉ cho IP của điện thoại và hồ sơ mạng Private.
Thử xong: xoá port forwarding và rule tường lửa, bỏ địa chỉ đã thêm khỏi `EVE_ALLOWED_HOSTS` và
`EVE_ALLOWED_ORIGINS`, khởi động lại Eve, kết thúc phiên của điện thoại và xoá dữ liệu trang trong
Chrome như bước 3 ở trên.

## 3. Các mục kiểm

Mỗi mục ghi Đạt, Lỗi (kèm điều thấy được) hoặc Bỏ qua (kèm lý do).

### K. Kết nối và đăng nhập

Làm ngay sau bước 6 của mục 2.

| # | Cách thử | Kết quả đúng |
|---|---|---|
| K1 | **Mở trang đăng nhập.** Chrome trên điện thoại mở địa chỉ ở bước 6 của mục 2. | Trang “Đăng nhập” vừa màn hình, chữ đọc được mà không phải phóng to, không phải kéo ngang. |
| K2 | **Đăng nhập.** Nhập tên đăng nhập, mật khẩu, rồi chạm ô “Mã xác thực 2 lớp (6 số)”. | Ô mã 2 lớp mở bàn phím số. Đăng nhập xong vào thẳng Tổng quan. |

### B. Khung chung: thanh trên, thanh dưới, menu

Những phần có trên mọi màn hình. Đây là phần chính của PR10b.

| # | Cách thử | Kết quả đúng |
|---|---|---|
| B1 | **Thanh dưới 5 nút.** Từ trái sang phải: Thêm, Dự án, Nhiệm vụ, Trò chuyện, Tổng quan. Chạm lần lượt Dự án, Nhiệm vụ, Trò chuyện, Tổng quan. | Mỗi nút mở đúng màn hình, nút của màn đang mở được tô màu. Thanh dưới không che nội dung cuối trang. |
| B2 | **Thanh trên.** (1) Nhìn thanh trên ở vài màn hình. (2) Chạm tên Bộ não dưới tên màn hình. (3) Chạm “⋯” > “Giải thích trang này”. | Có tên màn hình, tên Bộ não và nhiều nhất 4 biểu tượng, cái nào cũng chạm trúng. Chạm tên Bộ não mở danh sách Bộ não. Phần giải thích mở trong bảng trượt từ dưới lên. |
| B3 | **Menu “Thêm”.** (1) Chạm Thêm rồi chạm một mục. (2) Mở lại, đóng bằng thanh nhỏ ở mép trên; mở lại, đóng bằng cách chạm vùng tối phía trên. | Menu trượt từ dưới lên, thấy đủ các mục. Chọn một mục thì menu đóng và mở đúng màn. Cả hai cách đóng đều được. |
| B4 | **Chuông và nút Phê duyệt.** (1) Chạm chuông ở thanh trên, xem rồi đóng. (2) Chạm nút hình khiên cạnh chuông, xem rồi đóng. | Hai bảng mở và đóng được. Số trên chuông bằng số tin chưa đọc, số trên khiên bằng số việc chờ duyệt. |
| B5 | **Vùng chạm.** Dùng ngón cái bấm nhanh các nút nhỏ: công tắc ở Cài đặt > Thông báo, “Xem tất cả” ở Tổng quan, các nút trên thanh trên. | Trúng ngay lần đầu, không bấm nhầm nút bên cạnh. |
| B6 | **Bàn phím ảo.** Mở Trò chuyện, chạm ô nhập tin, gõ một câu có dấu. | Ô nhập nằm ngay trên bàn phím, không bị bàn phím hay thanh dưới che. Gõ tiếng Việt có dấu bình thường. |
| B7 | **Xoay ngang.** Bật xoay màn hình của Android, xoay ngang ở Tổng quan và Nhiệm vụ, rồi xoay lại. | Bố cục không vỡ, không phải kéo ngang cả trang. |
| B8 | **Nền sáng và nền tối.** Chạm Thêm, chạm nút mặt trăng (hoặc mặt trời) ở hàng cuối, rồi chạm lại. | Cả giao diện đổi màu, chữ vẫn rõ, giống ảnh mẫu nền tối. |
| B9 | **Nút Quay lại của Android.** Mở Nhiệm vụ, rồi Second Brain, rồi bấm Quay lại (hoặc vuốt từ mép màn hình). | Về lại Nhiệm vụ, không thoát khỏi Eve. |

### M. Từng màn hình

Mỗi màn chỉ cần đọc qua và làm một thao tác. Chỉ thử trên máy test, với dữ liệu thử; dữ liệu tạo ra để thử thì xoá ngay ở cuối mục. Ảnh chụp lỗi phải cắt hoặc che thông tin thật và không đưa vào kho mã.

| # | Cách thử | Kết quả đúng |
|---|---|---|
| M1 | **Tổng quan.** Cuộn hết trang. Gõ thử vào ô “Hỏi nhanh Eve”, không gửi. | Các thẻ xếp một cột, chữ không chồng nhau, không tràn ra ngoài thẻ. |
| M2 | **Trò chuyện.** (1) Mở lịch sử bằng biểu tượng đồng hồ ở thanh trên, rồi đóng lại. (2) Chạm dòng Model dưới tiêu đề. (3) Chạm ô nhập tin (chưa cần gửi). | Lịch sử và bảng chọn Model mở, đóng được; ô nhập nằm trọn trên thanh dưới. Máy chủ chưa kết nối Model nào thì chỉ kiểm bố cục. |
| M3 | **Dự án.** (1) Chạm “Dự án mới”, đặt tên “Thử điện thoại”, mở dự án. (2) Xoá dự án vào Thùng rác, rồi xoá hẳn trong Thùng rác. | Mọi nút chạm được, hộp xác nhận xoá hiện đủ trên màn hình. |
| M4 | **Nhiệm vụ.** (1) Thêm việc “Thử điện thoại”. (2) Mở Tất cả, Hôm nay và Lịch. (3) Chạm việc vừa thêm để mở chi tiết, quay lại, rồi xoá việc bằng “⋯” của dòng đó. | Các danh sách hiện đúng; chi tiết phủ cả màn hình, mũi tên quay lại đúng danh sách. |
| M5 | **Second Brain.** (1) Chạm “Ghi chú mới”, gõ vài dòng, chờ chữ “Đã lưu”. (2) Chuyển sang Đồ thị: kéo bằng một ngón, phóng to bằng hai ngón. (3) Xoá ghi chú vừa tạo. | Ghi chú tự lưu. Đồ thị kéo và phóng được, trang không cuộn theo khi kéo đồ thị. |
| M6 | **Cài đặt > Hệ thống > Công cụ.** Vuốt ngang hàng chip Mức quyền, chạm một công cụ. | Mỗi công cụ một dòng có công tắc; chạm dòng mở bảng chọn Mức quyền; cả trang không bị kéo ngang. |
| M7 | **Kết nối (thẻ MCP, Kênh nhắn tin, Webhook) và Cài đặt > Hệ thống > Bộ não.** Mở từng màn qua Thêm và đọc qua. Không đổi cấu hình gì. | Không có chữ hay nút chồng lên nhau, không có gì tràn ra ngoài màn hình. |
| M8 | **Cài đặt.** (1) Mở Thêm > Cài đặt. (2) Chạm một mục, rồi chạm “‹ Cài đặt” để quay lại. | Danh sách các mục hiện trước; chạm mục nào mở mục đó; nút quay lại về danh sách. |
| M9 | **Cài đặt > Hiển thị: cỡ chữ.** Chọn cỡ chữ lớn nhất, xem Tổng quan và Nhiệm vụ, rồi đặt lại cỡ cũ. | Chữ to hơn, bố cục không vỡ, thanh dưới vẫn đọc được. |
| M10 | **Cài đặt > Tài khoản: thiết bị đang đăng nhập.** Mở mục Tài khoản, xem danh sách thiết bị. | Có dòng của điện thoại này (Android, Chrome), đánh dấu “Thiết bị này”. |

### A. Ứng dụng trên máy (PWA) và thông báo đẩy

Phần của PR10a. Chrome chỉ cho cài ứng dụng và nhận thông báo đẩy trên HTTPS hoặc localhost, nên nhóm này cần cách 1 ở mục 2. Dùng cách 2 (Wi-Fi) thì đánh Bỏ qua cả nhóm.

| # | Cách thử | Kết quả đúng |
|---|---|---|
| A1 | **Cài Eve lên điện thoại.** (1) Mở Thêm, chạm “Cài Eve lên máy”. (2) Nếu không có nút đó: menu ⋮ của Chrome > “Cài đặt ứng dụng” hoặc “Thêm vào màn hình chính”. *Cần cách 1 (cáp USB) hoặc HTTPS.* | Màn hình chính có biểu tượng Eve, tên “Eve”. |
| A2 | **Mở từ biểu tượng.** Đóng Chrome, chạm biểu tượng Eve trên màn hình chính. *Cần cách 1 (cáp USB) hoặc HTTPS.* | Eve mở toàn màn hình, không có thanh địa chỉ; vẫn còn đăng nhập. |
| A3 | **Mất kết nối khi đang dùng.** (1) Đang mở Eve (bản đã cài), trên máy tính bỏ đánh dấu “Enable port forwarding” ở chrome://inspect. (2) Chờ khoảng 10 giây, rồi đánh dấu lại. *Cần cách 1 (cáp USB) hoặc HTTPS.* | Hiện dải “Mất kết nối với máy chủ Eve. Đang thử lại…” và nút “Thử lại ngay”. Bật lại thì dải tự biến mất, không phải đăng nhập lại. |
| A4 | **Mở Eve khi máy chủ không trả lời.** (1) Đóng hẳn Eve (vuốt bỏ khỏi danh sách ứng dụng gần đây). (2) Tắt chuyển cổng như A3, rồi mở Eve từ biểu tượng. (3) Bật lại chuyển cổng. *Cần cách 1 (cáp USB) hoặc HTTPS.* | Thay vì trang đăng nhập, Eve hiện màn chờ “Chưa kết nối được máy chủ Eve. Eve tự thử lại khi có mạng.” Bật lại thì Eve tự vào. |
| A5 | **Bật thông báo đẩy, gửi thử.** (1) Cài đặt > Thông báo, mục “Thiết bị này”: chạm “Bật thông báo trình duyệt”, cho phép khi Android hỏi. (2) Chạm “Gửi thử”, rồi thoát ra màn hình chính. *Cần cách 1 (cáp USB) hoặc HTTPS.* | Thông báo của Eve hiện trên điện thoại trong vòng một phút. |
| A6 | **Nhắc hẹn tới điện thoại.** (1) Nhiệm vụ > thẻ “Eve làm” > “Việc mới cho Eve”: tạo lời nhắc “Một lần”, 2 phút nữa. (2) Đóng Eve, chờ tới giờ, rồi chạm vào thông báo. Thử xong thì xoá lời nhắc. *Cần cách 1 (cáp USB) hoặc HTTPS.* | Đúng giờ có thông báo trên điện thoại; chạm vào thì mở Eve. |
| A7 | **Báo bản mới.** Khi máy chủ lên bản sau, mở Eve trên điện thoại (bản đã cài). *Thử ở lần cập nhật máy chủ kế tiếp.* | Hiện dải “Eve có bản cập nhật mới.” với “Tải lại” và “Để sau”. Eve không tự tải lại. |
| A8 | **Tắt thông báo đẩy sau khi thử (làm trước T6).** Cài đặt > Thông báo, mục “Thiết bị này”: chạm “Tắt thông báo trên trình duyệt này”. *Cần cách 1 (cáp USB) hoặc HTTPS.* | Eve báo đã tắt; máy chủ xoá đăng ký của điện thoại này, nên điện thoại không nhận thông báo nữa, kể cả khi không cắm cáp. |

### T. Trợ năng và an toàn

Cài đặt của Android có tên mục khác nhau theo hãng máy; không tìm thấy thì anh gửi em hãng và model.

| # | Cách thử | Kết quả đúng |
|---|---|---|
| T1 | **Giảm chuyển động.** (1) Android: Cài đặt > Hỗ trợ tiếp cận > bật “Xoá hiệu ứng động” (Remove animations). (2) Mở Eve, mở và đóng menu Thêm. Thử xong thì tắt lại nếu anh không dùng. | Menu hiện và tắt ngay, không trượt. |
| T2 | **Cỡ chữ của Chrome.** (1) Chrome > Cài đặt > Hỗ trợ tiếp cận > Tỷ lệ văn bản: 150%. (2) Xem Tổng quan và Cài đặt, rồi đặt lại 100%. | Chữ to hơn, không có chữ bị cắt hay chồng nhau. |
| T3 | **TalkBack.** (1) Bật TalkBack, vuốt sang phải qua thanh dưới. (2) Tắt TalkBack theo cách đã bật (ví dụ giữ cả hai phím âm lượng 3 giây nếu đã đặt phím tắt). *Tuỳ chọn.* | Đọc đúng tên từng nút; chuông ở thanh trên đọc cả số chưa đọc; “Thêm” đọc là “Thêm, mở toàn bộ menu”. |
| T5 | **Khoá.** Chạm Thêm, chạm nút Khoá ở hàng cuối, mở lại bằng PIN (hoặc mật khẩu và mã 2 lớp nếu chưa đặt PIN). | Hiện màn “Eve đang khoá”, thanh dưới cũng bị che. Mở khoá xong dùng tiếp bình thường. |
| T6 | **Kết thúc phiên điện thoại từ máy tính.** (1) Trên máy tính: Eve > Cài đặt > Tài khoản, kết thúc phiên của điện thoại. (2) Trên điện thoại, chạm một mục bất kỳ. | Điện thoại về trang đăng nhập. |

### D. Dọn dẹp sau khi thử (bắt buộc)

Đưa điện thoại và máy tính về như trước khi thử. Trên máy chủ chỉ còn nhật ký phiên và nhật ký bảo mật của lần thử (giữ làm hồ sơ) và khoá VAPID của thông báo đẩy (tạo một lần, dùng lại về sau).

| # | Cách thử | Kết quả đúng |
|---|---|---|
| D1 | **Gỡ Eve khỏi điện thoại.** Giữ biểu tượng Eve > Gỡ cài đặt. Với cách 1, bản này chỉ mở được khi có cáp nên không cần giữ. *Cần cách 1 (cáp USB) hoặc HTTPS.* | Biểu tượng không còn trên màn hình chính. |
| D2 | **Xoá dữ liệu Eve trong Chrome của điện thoại.** Chrome > Cài đặt > Cài đặt trang web > Tất cả trang web > localhost:8080 > Xoá và đặt lại. | Không còn dữ liệu, bộ nhớ đệm, service worker hay quyền thông báo của Eve cho địa chỉ localhost:8080, để ứng dụng khác dùng cổng đó sau này không đọc được. |
| D3 | **Tắt chuyển cổng và gỡ lỗi USB.** (1) Máy tính: bỏ đánh dấu “Enable port forwarding”, đóng tab chrome://inspect. (2) Điện thoại: Tùy chọn nhà phát triển > “Thu hồi quyền gỡ lỗi USB”, rồi tắt “Gỡ lỗi USB”. Có thể tắt luôn Tùy chọn nhà phát triển. | Rút cáp ra cắm lại thì điện thoại không còn hỏi “Cho phép gỡ lỗi USB?”, vì gỡ lỗi USB đã tắt. |

## 4. Khi có mục Lỗi

Ghi màn hình, thao tác và điều thấy được. Ảnh chụp lỗi phải cắt hoặc che thông tin thật và không
đưa vào kho mã. Lỗi chặn việc dùng (không đăng nhập
được, mất dữ liệu, lộ nội dung khi Khoá) thì không phát hành cho tới khi sửa xong.

## 5. Ghi kết quả

| Ngày | Phiên bản Eve | Người kiểm | Điện thoại, Android, Chrome | Cách kết nối | Mục Lỗi | Xử lý |
|---|---|---|---|---|---|---|
| | | | | | | |
