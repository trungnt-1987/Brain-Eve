# Kênh Zalo cá nhân (EVE-051, M12a)

> **Cảnh báo:** API Zalo hiện Eve đang sử dụng hiện tại là không
> chính thức: Tuyệt đối không sử dụng với mục đích Spam hoặc vi phạm chính sách, điều khoản zalo
> không cho phép.
>
> **Rủi ro (R02):** thư viện **không chính thức** `zca-js`; Zalo có thể khoá tài khoản dùng nó.
> **Chỉ dùng tài khoản Zalo phụ.** Các biện pháp kiểm soát bên dưới đã được chủ sở hữu duyệt (câu N5).

## Nhiều tài khoản và công cụ Zalo (M12a, 03/12/2026)

Làm theo mục "Zalo Agent MCP" của ma_nguon-mau, theo phương án "Cả hai":

- **Nhiều tài khoản** (không giới hạn số lượng, quyết định Z2 ngày 03/12): mỗi tài khoản có **tên
  gợi nhớ** do người dùng đặt (đổi được), tên Zalo và dữ liệu đăng nhập mã hoá riêng
  (`/data/accounts/<id>/credentials.enc`).
- **Lịch sử tin 30 ngày, mã hoá** (quyết định Z7 ngày 03/12, giống javis-zalo): mỗi tài khoản một
  thư mục `/data/accounts/<id>/history/`, mỗi ngày một tệp, mỗi tin mã hoá AES-256-GCM riêng.
  Tin cũ hơn 30 ngày tự xoá mỗi giờ. Phiên hết hạn hay đăng xuất thì lịch sử vẫn giữ; xoá tài
  khoản, hoặc đăng nhập lại bằng một tài khoản Zalo khác, là xoá lịch sử. Mỗi ngày tối đa 16 MB
  một tài khoản (quá thì tin trong ngày chỉ giữ trong bộ nhớ). Đổi số ngày bằng
  `ZALO_HISTORY_DAYS` trong `zalo-personal.env` (0 = chỉ giữ trong bộ nhớ 2 giờ). Mỗi lúc chỉ
  một tài khoản mới đang chờ quét mã QR.
- **Đăng nhập trong hộp thoại** nền mờ: cảnh báo, ô "Tên gợi nhớ (tuỳ chọn)", nút "Tôi hiểu rủi
  ro, hiện mã QR", rồi mã QR, "Đã quét", "Đã kết nối". Đóng hộp thoại là huỷ lần đăng nhập
  chưa xong; tài khoản chưa từng đăng nhập không được giữ lại.
- **Công cụ của Eve** (màn hình Công cụ, tắt được từng cái): `zalo_accounts`, `zalo_threads`,
  `zalo_messages` (chỉ đọc) và `zalo_send` (toàn quyền: mỗi tin cần xác nhận trong khung
  chat web, không có "cho phép trong N phút"; kênh nhắn tin không bao giờ gửi được vì chỉ có
  quyền chỉ đọc). Gọi tài khoản bằng tên mà hai tài khoản trùng tên thì Eve phải dùng mã tài khoản.
- **Chat với Eve qua Zalo** vẫn giữ: một tài khoản mang nhãn **"Chat với Eve"** (mặc định tài
  khoản đầu tiên, đổi bằng nút "Dùng để chat với Eve"). Mục **Tài khoản chủ** (`/pair`) vẫn cần
  để Eve biết trả lời ai.
- **Không hiện Sidecar secret và Webhook** trên giao diện: lệnh cài sidecar tự đặt cả hai.

Khác ma_nguon-mau có chủ đích: dữ liệu đăng nhập mã hoá (mẫu lưu JSON thường), không mở cổng
QR ra mạng (mẫu mở 0.0.0.0:18927), giữ cả tên gợi nhớ lẫn tên Zalo (mẫu ghi đè), đóng hộp thoại
thì huỷ đăng nhập, báo đúng "Đã quét" và "Mã QR đã hết hạn", chặn thêm trùng một tài khoản Zalo
ngay khi quét (không báo "đã kết nối" rồi mới gỡ).

## Zalo cá nhân đầy đủ (v0.0.3 Đợt 3, phần 3D)

Làm theo javis-zalo 1.12.0 của ma_nguon-mau (viết lại, không chép mã):

- **Mọi loại tin được giữ** trong lịch sử 30 ngày: chữ, ảnh, tệp, tin thoại, video, sticker,
  liên kết, vị trí, tin chủ tự gõ trên điện thoại hoặc Eve gửi (đánh dấu `from_self`), tin trả
  lời (kèm tin được trích), người được nhắc tên trong nhóm, cảm xúc (thả tim, like…), tin bị thu
  hồi, người vào nhóm, rời nhóm, bị xoá khỏi nhóm, người xin vào nhóm. Như mẫu, sticker và tin
  chỉ có biểu tượng cảm xúc ngắn không tính là tin mới (vẫn có trong lịch sử).
- **Nối lại sau khi mất kết nối:** sau mỗi lần kết nối, Zalo gửi lại tin gần đây; sidecar lấy
  những tin trong lúc mất kết nối (từ 5 phút trước lúc rớt) và đánh dấu `recovered`. **Nhật ký
  đồng bộ** (`accounts/<id>/sync.json`, chỉ ghi thời điểm) cho biết từ lúc nào có dữ liệu và
  các khoảng mất kết nối chưa bù được; mọi kết quả đọc có mục `sync`: `complete: false` nghĩa
  là có thể thiếu tin trong khoảng đó, không được kết luận khách "chưa trả lời".
- **Báo Eve có tin mới** (`type: feed`): chỉ là tín hiệu (tài khoản, loại tin, con trỏ), không
  có nội dung; tối đa một lần báo mỗi 5 giây cho mọi tài khoản (không chiếm giới hạn tốc độ của
  tin chat); Eve từ chối (kênh đang tắt) thì sidecar ngừng báo 10 phút, Eve bận thì 1 phút. Dùng cho Hộp thư Chatbot (3A, 3B).
- **15 công cụ của Eve** (màn hình Công cụ, tắt được từng cái):

| Công cụ | Mức | Việc |
|---|---|---|
| `zalo_accounts` | Chỉ đọc | Danh sách tài khoản, tên gợi nhớ, trạng thái |
| `zalo_threads` | Chỉ đọc | Bạn bè, nhóm (tên, số thành viên), chat gần đây; tìm theo tên không dấu |
| `zalo_messages` | Chỉ đọc | Tin mới mọi loại, có con trỏ; không truyền `since` thì đọc sau mốc `zalo_mark_read` |
| `zalo_history` | Chỉ đọc | Lịch sử một cuộc trò chuyện, lọc theo người gửi và khoảng ngày, lật trang về trước |
| `zalo_search` | Chỉ đọc | Tìm khắp mọi cuộc trò chuyện theo người gửi, ngày, chữ, loại tin |
| `zalo_group_joins` | Chỉ đọc | Ai vào nhóm, lúc nào, ai thêm |
| `zalo_labels` | Chỉ đọc | Nhãn chủ gắn cho các chat trong app Zalo (lưu đệm 1 phút) |
| `zalo_join_requests` | Chỉ đọc | Người đang xin vào nhóm (tài khoản phải là quản trị nhóm) |
| `zalo_mark_read` | An toàn | Đánh dấu đã đọc tới một con trỏ |
| `zalo_typing` | An toàn | Hiện "đang soạn tin…" vài giây |
| `zalo_media` | An toàn | Tải ảnh, tin thoại, video, tệp của một tin vào `zalo-media/` của bộ não (ngoài git, không phải ghi chú, tự xoá sau 30 ngày và khi xoá tài khoản); đọc luôn chữ của PDF, Word, Excel, tệp chữ |
| `zalo_send` | Toàn quyền | Gửi tin chữ; tuỳ chọn trả lời trích một tin chữ và định dạng (đậm, nghiêng, màu, cỡ, danh sách) |
| `zalo_send_file` | Toàn quyền | Gửi một tệp của bộ não (như trên trang Tệp tin, tối đa 25 MB) kèm lời nhắn |
| `zalo_react` | Toàn quyền | Thả hoặc gỡ cảm xúc trên một tin |
| `zalo_review_join_requests` | Toàn quyền | Duyệt hoặc từ chối người xin vào nhóm |

Công cụ Toàn quyền: chủ xác nhận từng lần trong khung chat web; kênh nhắn tin không gọi được.
Sidecar tự chặn thêm, kể cả khi Eve bị chiếm: gửi tin, gửi tệp, thả cảm xúc và hiện "đang
soạn" chỉ tới bạn bè hoặc người/nhóm đã nhắn trong 24 giờ; gửi tin, tệp, cảm xúc, duyệt nhóm
cộng chung tối đa 20 lần mỗi giờ mỗi tài khoản; "đang soạn" tối đa 60 lần mỗi giờ.

Khác mẫu có chủ đích (an toàn hơn, cùng chức năng): mẫu tự tải mọi ảnh/tệp về máy khi nhận và
mở bằng trình xem của máy; Eve chỉ tải khi công cụ `zalo_media` được gọi, vào thư mục của bộ
não, và chỉ tải từ máy chủ nội dung của Zalo (`zdn.vn`, `zadn.vn`) qua `https` (không vào mạng nội bộ, tối đa
25 MB);
Model không thấy địa chỉ tải. Mẫu gửi tệp từ một thư mục "outbox"; Eve gửi tệp của bộ não sau
khi chủ xác nhận. Mẫu có `zalo_list_threads` và `zalo_search_threads` riêng; Eve gộp vào
`zalo_threads` và thêm `zalo_accounts` (nhiều tài khoản, M12a), nên vẫn là 15 công cụ.

## Cách hoạt động

```
Điện thoại chủ tài khoản (Zalo chính) ──nhắn──> Tài khoản Zalo phụ
                                          │ (zca-js, trong container zalo-personal)
                                          ▼
                         sidecar ──ký HMAC──> eve-server ──> trả lời ──ký HMAC──> sidecar ──> Zalo
```

- Sidecar Node.js chạy riêng một container, chỉ nằm trong mạng Docker nội bộ, không mở port.
- Eve và sidecar ký mọi yêu cầu bằng HMAC (cùng kiểu webhook M5), hết hạn sau 5 phút, không
  chấp nhận gửi lại.
- Eve không giữ cookie Zalo. Sidecar lưu dữ liệu đăng nhập đã mã hoá AES-256-GCM.

## Biện pháp kiểm soát (N5)

| Biện pháp | Cách làm | Vì sao |
|---|---|---|
| Mặc định tắt | Cần `EVE_ZALO_PERSONAL_ENABLED=true` và chạy profile `zalo-personal`; mỗi lần bật kênh phải đánh dấu "Tôi hiểu rủi ro" (giao diện) hoặc thêm `--accept-risk` (CLI). `EVE_ZALO_PERSONAL_ACCEPT_RISK=true` thì coi như đã chấp nhận (vòng 6, D3, 26/11/2026) | Không ai bật nhầm, mỗi lần bật đều được nhắc và ghi nhật ký |
| Tài khoản phụ | Đăng nhập bằng QR từ tài khoản phụ | Bị khoá cũng không mất tài khoản chính |
| Chỉ chủ | Ghép bằng `/pair <mã>` như các kênh khác | Người lạ nhắn không được trả lời |
| Kênh chat chỉ nhận tin 1:1 | Kênh chat với Eve chỉ nhận tin 1:1 của người khác (tin của chính tài khoản, cảm xúc, nhóm không vào kênh). Công cụ đọc mọi loại tin (từ v0.0.3 3D). Lịch sử cho công cụ lưu mã hoá 30 ngày rồi tự xoá; media tải về tự xoá sau 30 ngày | Giảm hoạt động bất thường; dữ liệu của người khác có hạn xoá rõ ràng |
| Không nhắn chủ động qua kênh | Kênh chat chỉ trả lời người đã nhắn tới trong 24 giờ. Công cụ gửi (`zalo_send`, `zalo_send_file`, `zalo_react`, `zalo_review_join_requests`): mỗi lần cần xác nhận trong Eve; ngoài ra sidecar tự chặn, kể cả khi Eve bị chiếm: chỉ tới bạn bè của tài khoản hoặc người/nhóm đã nhắn tới trong 24 giờ, tối đa 20 hành động công cụ mỗi giờ mỗi tài khoản | Không nhắn người lạ, không gửi hàng loạt |
| Giới hạn tần suất | Tối thiểu 3 giây giữa 2 tin (+ ngẫu nhiên tới 1,5 giây), tối đa 60 tin/giờ | Giống người thật, tránh bị đánh dấu spam |
| Đăng nhập mã hoá | Mỗi tài khoản một `credentials.enc`, khoá dẫn xuất từ bí mật sidecar; xoá khi xoá tài khoản | Lộ volume không đủ để đăng nhập |
| Cảnh báo khi bật | CLI và giao diện web hiện cảnh báo | Nhắc rủi ro mỗi lần thao tác |

## Cách nhanh: một lệnh (M12, 02/12/2026)

Trong thư mục `deploy`, chạy:

```bash
bash zalo-personal-setup.sh            # Brain mặc định; Brain khác: --brain <ID>
```

Lệnh làm thay bước 1 đến 4 bên dưới: sao lưu `.env` rồi bật cờ, tạo bí mật dùng chung và lưu
vào Eve (qua đường ống, không hiện trên dòng lệnh), ghi `zalo-personal.env` (chmod 600), tạo thư
mục dữ liệu, build và chạy container. Chạy lại không đổi bí mật đã có. Sau đó làm bước 4b, 5 và 6.

**Bước 4b. Bật kênh trên giao diện:** Kết nối > Kênh nhắn tin > Zalo cá nhân > bật, đánh dấu
"Tôi hiểu rủi ro". (Chỉ cần cho việc chat với Eve qua Zalo; công cụ Zalo dùng được cả khi kênh tắt.)

**Hoàn tác:** đặt `EVE_ZALO_PERSONAL_ENABLED=false` trong `.env`, rồi
`docker compose --profile zalo-personal stop zalo-personal && docker compose up -d eve-server`.

## Các bước bật bằng tay (trên VM, thư mục `deploy`)

**Bước 1. Tạo bí mật dùng chung**

```bash
openssl rand -hex 32
```

Chép chuỗi kết quả. Lưu vào Eve bằng lệnh (gõ ẩn; giao diện không hiện ô này từ M12a):

```bash
docker compose exec eve-server eve secret set channel.zalo_personal.sidecar_secret
```

**Bước 2. Bật cờ trong `.env`** (sao lưu trước: `cp .env .env.bak-$(date +%F)`)

```
EVE_ZALO_PERSONAL_ENABLED=true
```

Rồi `docker compose up -d eve-server` và kiểm tra `docker compose exec eve-server eve channel list`:
dòng `zalo_personal` phải là `off` (không còn `off (config)`).

**Bước 3. Cấu hình sidecar**

```bash
docker compose exec eve-server eve channel url zalo_personal   # chép đường dẫn /webhooks/ch/zalo_personal/...
cp zalo-personal.env.example zalo-personal.env
nano zalo-personal.env        # EVE_SIDECAR_SECRET = chuỗi bước 1; EVE_WEBHOOK_PATH = đường dẫn vừa chép
chmod 600 zalo-personal.env
mkdir -p volumes/zalo-personal && sudo chown 1000:1000 volumes/zalo-personal && sudo chmod 700 volumes/zalo-personal
```

**Bước 4. Khởi động**

```bash
docker compose --profile zalo-personal up -d --build zalo-personal
docker compose exec eve-server eve channel enable zalo_personal --accept-risk
docker compose logs --tail=20 zalo-personal
```

Mong đợi: log có `"msg":"listening"`; lệnh enable in dòng `WARNING: unofficial Zalo API...`.

**Bước 5. Thêm tài khoản bằng mã QR (giao diện web)**

Mở Eve > **Kênh nhắn tin** > thẻ **Zalo cá nhân** > **Thêm tài
khoản**. Trong hộp thoại: đọc cảnh báo, đặt tên gợi nhớ nếu muốn, bấm **Tôi hiểu rủi ro, hiện mã
QR**. Trên điện thoại: mở Zalo **tài khoản phụ** > biểu tượng QR góc trên > quét mã > xác nhận.
Hộp thoại báo "Đã kết nối" rồi tự đóng.

**Bước 6. Ghép tài khoản chủ**

Bấm **Lấy mã ghép**, rồi từ Zalo **tài khoản chính** nhắn `/pair <mã>` tới tài khoản có nhãn
**Chat với Eve**. Eve trả lời "Đã ghép tài khoản này với Eve".

## Vận hành

| Việc | Cách làm |
|---|---|
| Tạm dừng | `eve channel disable zalo_personal` hoặc `docker compose --profile zalo-personal stop zalo-personal` |
| Đổi tên gợi nhớ | Nút **Đổi tên** trên dòng tài khoản |
| Đổi tài khoản chat với Eve | Nút **Dùng để chat với Eve** trên tài khoản đã đăng nhập |
| Đăng nhập lại (phiên hết hạn) | Nút **Đăng nhập** trên dòng tài khoản |
| Xoá tài khoản, xoá đăng nhập | Nút **Xoá** trên dòng tài khoản (hỏi lại trước khi xoá). `eve channel logout zalo_personal` xoá đăng nhập của tài khoản chat |
| Đổi bí mật | Làm lại bước 1 và 3, rồi `docker compose --profile zalo-personal up -d zalo-personal`. Dữ liệu đăng nhập cũ không giải mã được nữa: đăng nhập QR lại |
| Tắt hẳn | Đặt 2 cờ về `false`, dừng container, xoá `volumes/zalo-personal` |

## Giới hạn đã biết

- [Chưa xác minh] Chưa chạy với tài khoản Zalo thật. Cần thử theo các bước trên (EVE-070).
- Zalo có thể đổi giao thức bất cứ lúc nào; khi đó cập nhật `zca-js` (Dependabot đề xuất).
- Cookie Zalo có thể hết hạn; dòng tài khoản báo "Phiên đăng nhập đã hết hạn", bấm Đăng nhập.
- `zalo_messages` chỉ có tin đến **sau** khi tài khoản đăng nhập (sidecar không tải lịch sử cũ).
- Bản cài trước M12a (một tài khoản) được chuyển tự động thành một tài khoản "Chat với Eve".
