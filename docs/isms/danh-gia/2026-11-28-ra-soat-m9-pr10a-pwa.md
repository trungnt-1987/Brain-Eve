# Rà soát bảo mật độc lập M9 PR10a: cài Eve lên máy, khung trang khi mất kết nối, báo bản mới (28/11/2026)

- Phạm vi: M9 PR10a (câu hỏi vòng 12 P1–P3), commit `4ffdbd8` so với `5cf04c6`:
  - `web/public/sw.js` (giữ khung trang, trả trang khi mất kết nối; phần thông báo đẩy giữ nguyên);
  - `web/src/pwa/` (`connection.ts` trạng thái kết nối, `version.ts` báo bản mới, `install.ts`
    nút cài và thẻ iPhone, `register.ts`, `PwaBands.tsx`);
  - `web/public/manifest.webmanifest`, biểu tượng, `web/index.html`, plugin `buildStamp` trong
    `web/vite.config.ts` (mã bản build, `/version.json`);
  - `web/src/api.ts`, `web/src/App.tsx` (báo kết quả mỗi lần gọi máy chủ, màn chờ máy chủ);
  - `deploy/docker/nginx.conf` (`/manifest.webmanifest`, `/version.json`).
- Căn cứ: ISO/IEC 27001:2022 A.5.15 (kiểm soát truy cập), A.8.9 (quản lý cấu hình), A.8.28 (lập
  trình an toàn), A.8.32 (quản lý thay đổi).
- Cách làm: một tác tử riêng, chỉ đọc, làm trên bản sao của `4ffdbd8`. Tác tử dựng một máy chủ Node
  bắt chước các luật của `nginx.conf` (giải mã `%XX`, gộp dấu `/`, xử lý `.` và `..`, `try_files`,
  `add_header`), chạy Chromium thật với service worker, chạy uvicorn và FastAPI thật để xem đường
  dẫn mã hoá được định tuyến ra sao, và viết thêm bài thử vitest cho phần hỏi lại máy chủ. Không
  chạy nginx thật. Các hướng rà:
  - service worker giữ nhầm dữ liệu cá nhân, trang API, trang lỗi hoặc trang chặn;
  - lách luật "không đụng `/api`" bằng đường dẫn mã hoá;
  - giữ địa chỉ có mã bí mật trong bộ đệm;
  - Cloudflare Tunnel (phương án B), cổng đăng nhập Wi-Fi, kẻ tấn công trong mạng LAN;
  - cập nhật và gỡ service worker;
  - vòng hỏi lại máy chủ, `/version.json`, `localStorage` của thẻ iPhone.

Bối cảnh: với cách triển khai mặc định (phương án A, mạng LAN qua `http`), trang không ở ngữ cảnh an
toàn nên service worker và nút cài không chạy. Các điểm dưới đây áp dụng khi mở qua HTTPS
(Cloudflare Tunnel, LAN có HTTPS) hoặc localhost.

## Kết quả

Không có phát hiện mức cao. Không có dữ liệu cá nhân nào bị giữ trong bộ đệm ở bản đang chạy. Có
1 mức trung bình, 7 mức thấp, 2 ghi chú. Đã sửa cả 10 điểm trong PR này.

| Mã | Mức | Nhận xét | Xử lý |
|---|---|---|---|
| M1 | Trung bình | Vòng hỏi lại `/api/health` dừng sau lần lỗi HTTP đầu tiên. nginx còn chạy mà eve-server đang khởi động (502/504) thì `set(false)` không đổi gì, còn `timer` vẫn giữ mã của lần hẹn đã chạy, nên không hẹn lần sau: 0 lần hỏi trong 120 giây. Màn chờ ghi "Eve tự thử lại" nhưng đứng yên tới khi bấm Thử lại, đổi tab hoặc có sự kiện `online`. Ngoài ra `set(response.ok)` coi 429, 404 là mất kết nối | Đã sửa: xoá `timer` khi lần hẹn chạy; còn mất kết nối thì luôn hẹn lần sau; `checkNow` dùng cùng luật `isGatewayDown` với các lần gọi khác. Thêm ca kiểm thử: máy chủ trả 502 năm lần liền thì vẫn hỏi đủ 5 lần, sau đó trả 429 thì dải tắt và ngừng hỏi |
| L1 | Thấp | Luật `NEVER` so trên đường dẫn thô. `/api%2Fdocs` và `/%61pi/...` lọt qua, nhưng nginx giải mã và uvicorn định tuyến chúng tới `/api` (đã thử bằng uvicorn thật). Một trang HTML 200 của API (hôm nay là `/api/docs` khi không ở môi trường production, trang báo thành công của MCP OAuth) sẽ thành khung trang và mọi tệp bị dọn | Đã sửa: đường dẫn được giải mã, xử lý `.`, `..`, gộp `/`, đổi chữ thường như máy chủ đọc rồi mới so với `/api`, `/ws`, `/webhooks`, `/healthz`; không giải mã được thì không đụng tới. Thêm nữa, trang vừa mở không bao giờ được giữ (xem L2) |
| L2 | Thấp | `isFrame` nhận mọi trang HTML 200 cùng nguồn. Trang chặn của proxy hay trang bảo trì trả 200 thành khung trang, không còn tệp nào, các lần mở sau khi mất mạng hiện trang đó. `framePaths` nhận `/assets/%2e%2e/api/x`, trình duyệt hiểu thành `/api/x`, `addAll` giữ luôn câu trả lời API lấy kèm cookie, và bước dọn không xoá nó | Đã sửa: khung trang chỉ lấy từ lệnh `fetch('/index.html')` của chính service worker (khi kích hoạt và mỗi lần máy chủ trả lời một trang), không bao giờ từ trang vừa mở. Chỉ giữ khi có `<meta name="eve-build">` và ít nhất một tệp. Chỉ nhận tệp `^/assets/[\w-][\w.-]*$`. Bước dọn xoá mọi khoá không phải khung trang hay tệp của nó. Tệp `/assets/` chỉ được giữ khi trả 200, cùng nguồn, không chuyển hướng, không phải HTML |
| L3 | Thấp | Trang được giữ còn mang `Response.url` gốc. Tác tử tìm thấy `/reset-password?token=SECRET...` trong Cache Storage; ở Eve sẽ là địa chỉ kiểu `/brain?note=<đường dẫn ghi chú>`. Còn lại cả sau khi đăng xuất | Đã sửa: khung trang được lưu bằng `new Response(html, {status, headers})`, không mang địa chỉ; cộng với L2 thì chỉ còn `/index.html`. E2E mở một địa chỉ có chuỗi thử rồi kiểm không khoá hay trang nào chứa chuỗi đó |
| L4 | Thấp | Khung trang chỉ dùng khi `fetch` lỗi hoặc quá thời gian. Qua Cloudflare Tunnel, máy chủ tắt thì Cloudflare trả 530/52x: trình duyệt hiện trang lỗi của Cloudflare thay vì khung trang, và dải "Mất kết nối" bỏ qua 52x/530 | Đã sửa: mọi lỗi 5xx không phải JSON (kể cả 520–530) là "máy chủ phía sau không chạy", ở cả service worker (trả khung trang) và `connection.ts` (dải báo). Lỗi của chính Eve luôn là JSON. Thêm dòng B6 vào bảng giữ/bỏ PR10a |
| L5 | Thấp | Quá 5 giây thì trang về muộn bị bỏ (đã thử: khung vẫn là bản cũ). Mạng chậm thì bản cũ cứ thắng, dải "bản mới" có thể lặp, giao diện cũ nói chuyện với API mới | Đã sửa: mỗi lần máy chủ trả lời trang, kể cả về muộn, service worker làm mới khung trong `waitUntil`. Kịch bản của tác tử chạy lại: sau khi trang về muộn, khung đã là bản mới |
| L6 | Thấp | Cách gỡ service worker chưa có trong sổ tay vận hành. Bản `unregister()` được mô tả trong chú thích chạy đúng, nhưng `register.ts` đăng ký lại ở mỗi lần mở, và `unregister()` xoá luôn đăng ký thông báo đẩy của mọi máy | Đã sửa: sổ tay vận hành mục 5.5 có bản `sw.js` chuyển thẳng (giữ thông báo đẩy, xoá bộ đệm `eve-`, không xử lý `fetch`), cách kiểm tra và bước bật lại. Chú thích trong `sw.js` trỏ tới mục đó |
| L7 | Thấp | Mọi bài E2E, trừ một, chạy không có service worker, trong khi người dùng HTTPS thật có. Bài duy nhất chỉ kiểm tên khoá, nên L1–L3 vẫn qua | Đã sửa (một phần, có chủ ý): bài E2E có service worker giờ mở một địa chỉ mang chuỗi thử rồi kiểm khung trang đúng bằng `index.html` máy chủ đang trả, khoá chỉ là `/index.html` và tệp `/assets/` phẳng, không khoá hay địa chỉ nào chứa chuỗi thử. Không thêm một lượt chạy toàn bộ E2E có service worker vì gấp đôi thời gian CI; kịch bản của tác tử được chạy lại bằng tay (bên dưới) |
| N1 | Ghi chú | Khối `types {}` trong location hợp lệ và chỉ áp cho tệp đó. `add_header` trong location bỏ các header chung (CSP, X-Frame-Options, Referrer-Policy, Permissions-Policy, X-Robots-Tag), vô hại với JSON. Có từ trước: `location /` thiếu Permissions-Policy, nên khung trang cũng thiếu | Đã sửa: thêm `X-Robots-Tag` cho `/manifest.webmanifest` và `/version.json`; thêm `Permissions-Policy` cho `location /` (giao diện không dùng camera, micro, vị trí, thanh toán) |
| N2 | Ghi chú | Khi mất mạng, mở `/robots.txt`, `/licenses/*.txt`, `/manifest.webmanifest` nhận về `index.html` | Đã sửa: điều hướng tới đường dẫn có đuôi tệp đi thẳng tới máy chủ, không qua khung trang |

Đã kiểm tra, không thấy vấn đề:

- **Đường không đụng tới:** `/api`, `/ws`, `/webhooks`, `/healthz` đi thẳng. Lệnh gọi API từ trang không bao giờ qua service worker; nó chỉ xử lý điều hướng và `/assets/`. `/API/...`, `/api;x`, `/b/<id>/api` là `index.html` (vốn là khung trang). `//api/...` tới Starlette và nhận 404, không giữ gì.
- **Bộ đệm:** `Set-Cookie` không bao giờ vào Cache Storage. Chuyển hướng là opaque redirect, không giữ. 404 và 530 không giữ. Khác nguồn và opaque bị loại. Tệp giấy phép là `text/plain`, không giữ.
- **Khung trang giữ CSP và X-Frame-Options:** một đoạn script chèn vào bị chặn khi mất mạng.
- **Cổng đăng nhập Wi-Fi, kẻ tấn công trong LAN qua HTTPS:** `fetch` lỗi nên khung đã giữ hiện ra. Qua `http` thì không có service worker.
- **Cập nhật:** `/sw.js` là `no-cache`, đăng ký ở mỗi lần mở, có `skipWaiting` và `clients.claim`. Bản thay thế có hiệu lực ở lần điều hướng kế. Trang không bao giờ tự tải lại.
- **`/version.json`:** kiểm bằng regex hex, chỉ đem so, không hiện ra trang. Mã bản build cũng chỉ là thứ tên tệp đã lộ.
- **Tải:** mỗi tab chỉ hỏi `/api/health` khi mất kết nối; `/version.json` là tệp tĩnh.
- **Phiên:** `/api/health` không cần phiên, nên việc hỏi lại không kéo dài phiên hay ảnh hưởng khoá. 401 vẫn về trang đăng nhập, đăng xuất ở tab khác vẫn có hiệu lực. Phiên đang khoá tải lại vào màn khoá, các dải không hiện dữ liệu.
- **Nút cài và thẻ iPhone:** `localStorage` chỉ giữ một mốc thời gian hoặc `never`. Kiểm tra user agent chỉ quyết định có hiện thẻ hay không. Sự kiện mời cài dùng một lần.

## Thay đổi theo yêu cầu của Trung cùng ngày

- Dải báo đổi chữ thành "Eve có bản cập nhật mới."
- Bảng giữ/bỏ PR10a, ghi chú C1, rồi câu U3 vòng 13 (một giờ chung 3h sáng): trang hỏi `/version.json` lúc 3h sáng mỗi ngày theo giờ của máy, tab ẩn lúc đó thì hỏi bù khi mở lại nếu đã quá 24 giờ; bỏ kiểu hỏi mỗi 10 phút và mỗi lần quay lại tab. Hỏi lúc mở trang và lúc kết nối lại máy chủ được giữ tạm và đưa vào bảng thành dòng C4 để Trung chọn.

## Kiểm thử

- Kịch bản của tác tử (máy chủ bắt chước nginx, Chromium thật) chạy lại trên bản đã sửa:
  - đường `/%61pi/docs`, `/api%2Fdocs`, `/api%2Fprivate.html` đi thẳng tới máy chủ, không qua service worker, không giữ gì;
  - mở `/reset-password?token=...` với `index.html` mới: chỉ giữ `/index.html` (không mang địa chỉ) và tệp `/assets/`;
  - trang chặn kiểu proxy trả 200 không thành khung trang; mất mạng sau đó vẫn mở khung Eve với dải "Mất kết nối";
  - Cloudflare 530: trả khung Eve với dải báo;
  - máy chủ chậm 7 giây: khung cũ hiện sau 5 giây, trang về muộn làm mới khung;
  - mất mạng, mở `/robots.txt` và tệp giấy phép: lỗi của trình duyệt, không phải khung Eve.
- `vitest`: 366 đạt (40 tệp), gồm ca M1 (502 năm lần liền vẫn hỏi đủ, 429 là có trả lời), ca hỏi lúc mở và lúc 3h sáng, ca tab ẩn hỏi bù, ca Cloudflare 530.
- Playwright E2E: 33/33 (cả PR10b), gồm bài service worker có kiểm nội dung bộ đệm (L7). Chạy trước khi đổi giờ hỏi từ 0h sang 3h; thay đổi đó chỉ ở `version.ts` và có ca vitest riêng.
- `eslint`, `tsc`: sạch.
- `nginx.conf`: chưa chạy `nginx -t` (máy làm việc không có nginx). Kiểm khi cập nhật máy test, theo sổ tay vận hành mục 5.5.
