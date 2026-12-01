# Rà soát bảo mật độc lập M11: màn hình Kênh nhắn tin (26/11/2026)

- Phạm vi: EVE-105, so với `b5fbe89` (PR #42, EVE-104):
  - `eve.core.secrets_registry` (mới): danh sách bí mật được đặt từ giao diện;
  - `eve.secrets_api` (mới): `GET /api/secrets`, `PUT`/`DELETE /api/secrets/{name}`;
  - `eve.auth.confirm` (chuyển `confirm_with_totp` từ `eve.mcp.routes`);
  - `eve.channels`: đăng ký bí mật kênh, `check()` (getMe), `accept_risk`, các trường mới của
    thẻ kênh, mã TOTP khi lấy mã ghép;
  - giao diện `web/src/features/channels/ChannelsPage.tsx`, `ZaloSession.tsx`,
    `web/src/features/credentials/api.ts`.
- Căn cứ: ISO/IEC 27001:2022 A.5.15, A.8.2, A.8.5, A.8.24, A.8.25, A.8.28.
- Cách làm: một tác tử riêng, chỉ đọc. Kẻ tấn công giả định có phiên đăng nhập và CSRF token
  nhưng không có TOTP. Các đường tấn công được rà:
  - đọc hoặc ghi bí mật ngoài danh sách (mã hoá %, `..`, chữ hoa, ký tự thừa);
  - lộ giá trị trong phản hồi, lỗi, audit, log;
  - chèn header hoặc đường dẫn qua token;
  - SSRF qua nút Kiểm tra token;
  - bật Zalo cá nhân không qua bước chấp nhận rủi ro;
  - bot cũ còn gửi tin vào sau khi đổi token;
  - XSS.

## Kết quả

Không có phát hiện mức cao hoặc trung bình. Bảy quy tắc đều giữ được:

1. giá trị chỉ ghi, chỉ hiện 4 ký tự cuối khi dài từ 16 ký tự;
2. đặt hoặc xoá cần TOTP mới (thiếu mã không tính khoá; sai mã có tính, chống dùng lại);
3. chỉ ghi được tên đã đăng ký;
4. đổi bot token thì bỏ webhook secret cũ;
5. từ chối ký tự điều khiển, tối đa 4096 ký tự;
6. Kiểm tra token không lộ token, không có SSRF (máy đích cố định, không theo chuyển hướng);
7. Zalo cá nhân cần `accept_risk`.

Các nhận xét dưới ngưỡng đã xử lý trong cùng thay đổi:

| Mã | Nhận xét | Xử lý |
|---|---|---|
| L1 | Token có dấu cách, `/`, ký tự ngoài ASCII vẫn được nhận: có thể đi tới đường dẫn khác trên cùng máy chủ nền tảng, hoặc gây lỗi 500 khi nằm trong header | Chỉ nhận ký tự ASCII in được, không dấu cách (`[\x21-\x7e]+`); `request_json` bắt thêm `UnicodeError` |
| L2 | Audit ghi `accept_risk: true` cả khi rủi ro được chấp nhận trong cấu hình | Ghi `accept_risk: "tick"` hoặc `"config"` |
| N1, N2 | Người cầm phiên có thể lấy mã ghép (không cần TOTP), ghép tài khoản của họ làm chủ kênh và tiếp tục nói chuyện với Eve sau khi phiên hết; với Zalo cá nhân có thể bật kênh và đăng nhập tài khoản của họ | Lấy mã ghép trên giao diện cần TOTP mới. Bật Zalo cá nhân vẫn chỉ cần "Tôi hiểu rủi ro" theo quyết định vòng 6 (D3); không ghép được thì không nói chuyện được với Eve |
| N3 | Đổi token đúng lúc đang đăng ký webhook có thể lưu webhook secret cho bot cũ | Đọc lại token sau `setWebhook`; đã đổi thì không lưu, báo đăng ký lại |
| N6 | Nút Kiểm tra token không giới hạn | Tối đa 6 lần mỗi phút cho mỗi kênh |

Giữ nguyên, ghi nhận rủi ro:

- N4: việc có hiện 4 ký tự cuối hay không cho biết giá trị dài hơn hay ngắn hơn 16 ký tự.
- N5: nhập sai mã nhiều lần có thể khoá tạm tài khoản. Đây là cơ chế chung của mọi màn hình xác
  nhận TOTP.
- N7: danh sách bí mật được nạp khi import `eve.channels.service`; nếu thiếu thì danh sách
  rỗng, tức là an toàn.

## Kiểm thử

- `pytest`: `tests/test_secrets_api.py` có 29 ca, gồm:
  - danh sách chỉ có tên đã đăng ký, không có giá trị;
  - thiếu mã, sai mã, dùng lại mã;
  - giá trị xấu bị từ chối trước khi tiêu mã;
  - tên ngoài danh sách cho kết quả 404;
  - đổi hoặc xoá bot token thì bỏ webhook secret;
  - cần phiên và CSRF;
  - Kiểm tra token, giới hạn tần suất, đổi token giữa chừng;
  - Zalo cá nhân cần "Tôi hiểu rủi ro";
  - lấy mã ghép cần mã.
- `vitest`: `ChannelsPage.test.tsx`, 6 ca.
- Playwright `05-panels`: thẻ Telegram, form token dừng ở bước mã TOTP.

## Bổ sung: bố cục dạng tab (26/11)

Anh Trung yêu cầu bố cục dạng tab như ma_nguon-mau (mỗi kênh một tab, bước 1 Kết nối, bước 2 Ai
được dùng, Gửi test, Lưu). Phần mới:

| Thay đổi | Kiểm soát |
|---|---|
| `PUT /api/secrets` `{values, code}` (1 đến 8 mục) | Mọi tên phải có trong registry, mọi giá trị qua `_clean` trước khi ghi; một mã TOTP mới (thiếu mã không đếm, mã sai đếm khoá, chống dùng lại); chung giới hạn tần suất với PUT đơn; ghi và xoá `clears` trong một giao dịch (`SecretStore.replace_many`); audit chỉ ghi tên |
| `POST /api/channels/{id}/test` | Chỉ gửi nội dung cố định tới tài khoản đã ghép (`owner_ref`), chỉ khi kênh bật; 6 lần/phút mỗi kênh; audit `channel.test` cả thành công và thất bại kèm người bấm |
| "Ai được dùng" | Giữ ghép tài khoản chủ bằng mã /pair (cần TOTP), không dùng danh sách Chat ID gõ tay như mẫu: chỉ một tài khoản đã xác minh được trả lời |
| Giao diện | Ô token luôn trống, kiểu password; sau khi lưu xoá giá trị khỏi bộ nhớ trang; localStorage chỉ giữ id tab |

Rà soát độc lập: không có phát hiện mức Cao/Trung bình. F1 (Thấp: lỗi lưu trữ giữa chừng có
thể ghi dở) đã sửa bằng một giao dịch; F2 (thiếu audit khi gửi thử thất bại) đã sửa; F3 (thiếu
test CSRF, mã sai, dùng lại mã, quá 8 mục) đã bổ sung.

## Bổ sung 26/11 (chiều): ẩn bớt thông tin, bỏ TOTP khi lấy mã ghép

| Thay đổi | Đánh giá |
|---|---|
| Lấy mã ghép không cần TOTP (anh Trung chọn trên thẻ quyết định, thay cho N2 ở trên) | Rủi ro còn lại được chấp nhận: người cầm phiên đăng nhập có thể ghép tài khoản của họ làm chủ kênh. Giảm thiểu: phiên + CSRF, mã một lần hết hạn sau 10 phút (sai mã bị giới hạn số lần), nhật ký `channel.pair_start` và `channel.pair`; dòng trạng thái và thẻ kênh luôn hiện tài khoản đã ghép để anh thấy ngay nếu bị đổi |
| Webhook (nâng cao) thu gọn cho Zalo OA, Messenger, Zalo cá nhân; Telegram/Zalo Bot không còn mục webhook, tự đăng ký khi lưu token mới hoặc bật kênh (đổi đường dẫn qua `eve channel rotate-path`) | Không đổi API hay quyền: vẫn là `POST /api/channels/{id}/webhook` (phiên + CSRF) gọi sau khi lưu hoặc bật thành công; lỗi đăng ký không làm mất token đã lưu, giao diện báo và giữ nút Đăng ký webhook |
| Số tin nhận/từ chối chuyển vào chú thích khi rê chuột | Chỉ là hiển thị |

Kiểm thử: pytest kênh và secrets 73/73, vitest 101/101, tsc/eslint sạch, Playwright 21/21.

## Bổ sung 26/11 (chiều): chế độ polling cho Telegram và Zalo Bot

Anh Trung chọn trên thẻ quyết định: VM thử nghiệm chưa có Cloudflare Tunnel, nên khi không đặt
`EVE_PUBLIC_URL` (và `EVE_CHANNEL_POLLING` mặc định bật), Eve tự gọi `getUpdates` của nền tảng
(chỉ gọi ra ngoài, không mở cổng vào). Rà soát bảo mật độc lập: không có lỗi cao/trung bình; 3
mục thấp đã sửa cùng đợt.

| Mục | Phát hiện | Xử lý |
|---|---|---|
| L1 | Ở chế độ polling, đường webhook cũ vẫn nhận tin nếu ai đó còn giữ đường dẫn và webhook secret cũ | `receive()` trả 401 cho kênh đang polling |
| L2 | Zalo không có tuỳ chọn bỏ tin chờ: tin gửi lúc kênh tắt có thể được xử lý khi bật lại | Bỏ qua tin có `date` trước lúc bắt đầu polling (Telegram dùng `drop_pending_updates`) |
| L3 | Nếu nền tảng trả về ngay thay vì giữ kết nối, vòng lặp gọi liên tục, có thể bị khoá token | Lần poll rỗng và nhanh thì nghỉ 1 giây |
| Ghi chú | Lỗi tạm thời làm gọi lại `deleteWebhook` và mất tin gửi trong lúc gián đoạn | Chỉ gỡ webhook lại sau 3 lần lỗi liên tiếp |
| Ghi chú | Khi tắt máy chủ, các tin đang trả lời chưa được huỷ | `cancel_pending()` trong lifespan |

Đã kiểm tra và ổn: tin đến sau khi tắt kênh bị bỏ (kiểm tra lại trạng thái sau mỗi lần chờ);
chống trùng dùng chung `SeenCache`; token không xuất hiện trong log, lỗi hay nhật ký (chỉ ghi mã
lỗi); hàng đợi vẫn giới hạn `MAX_PENDING`; chỉ nhận tin riêng, bỏ tin nhóm và tin từ bot; tin lấy
qua polling đi qua cùng bước kiểm tra chủ kênh và mã ghép như webhook. Kiểm thử: 10 bài mới trong
`tests/test_channel_polling.py`; kiểm thử thật với bot Zalo vẫn là việc EVE-069 của anh.

## Bổ sung 26/11 (tối): kiểm thử lại độc lập toàn luồng M11

Anh Trung yêu cầu kiểm thử lại độc lập trên eve-dev 757cc71. Kết quả: pytest 951 đạt (2 lỗi chỉ
do thư mục `.venv` cục bộ, không có trên CI), vitest 103/103, Playwright 21/21, ruff, mypy, bandit,
tsc, eslint sạch; khoá i18n vi/en đủ. Người rà soát độc lập không thấy lỗi cao; các mục dưới đã sửa.

| Mục | Phát hiện | Xử lý |
|---|---|---|
| R1 (trung bình) | Sau 3 lần poll lỗi liên tiếp (khoảng 15–45 giây mất mạng), lần khởi động lại gọi `deleteWebhook drop_pending_updates=true` (Zalo: đặt lại mốc thời gian), nên tin anh gửi trong lúc mất mạng bị bỏ | `start_polling(fresh=False)` khi cùng token quay lại sau sự cố: Telegram giữ tin chờ và offset, Zalo giữ mốc cũ. Chỉ lần bật kênh hoặc đổi token mới bỏ tin cũ |
| R2 (trung bình, giao diện) | Ở chế độ polling, lưu token Telegram/Zalo Bot luôn báo "chưa đăng ký được webhook" dù không cần webhook | Không báo khi kênh đang polling; thêm bài kiểm thử |
| R3 (thấp, giao diện) | Lưu token xong nhưng bật kênh lỗi thì khung TOTP vẫn mở; xác nhận lại gửi danh sách rỗng, máy chủ trả 422 | Đóng khung TOTP ngay khi token đã lưu |
| R4 (thấp) | Một update Telegram có `chat`/`from` sai kiểu làm lỗi cả lượt poll, tin hợp lệ cùng lượt bị mất | Bỏ qua riêng update sai kiểu |
| R5 (chưa chắc) | Zalo có thể gửi `date` theo giây thay vì mili giây, khi đó mọi tin bị coi là cũ | Giá trị nhỏ hơn 10^11 được đổi từ giây sang mili giây; cần xác nhận khi anh thử bot thật (EVE-069) |

Ghi nhận (không đổi): bật/tắt kênh và lấy mã ghép không cần TOTP theo quyết định của anh Trung.
