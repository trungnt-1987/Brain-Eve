# Hướng dẫn bật kênh nhắn tin (EVE-046..051)

Eve **chỉ trả lời chủ tài khoản** qua Telegram, Zalo Bot, Zalo OA, Messenger và WhatsApp. Mỗi kênh gắn với đúng một
tài khoản chủ bằng mã ghép. Người khác nhắn bot sẽ không nhận được trả lời.

**Cách nhanh nhất (từ M11, EVE-105):** màn hình **Kết nối > Kênh nhắn tin** có một thẻ cho
mỗi kênh với hướng dẫn từng bước, ô đặt token (chỉ ghi, cần mã TOTP, chỉ hiện 4 ký tự cuối), nút
Kiểm tra token (Telegram, Zalo Bot, WhatsApp), Đăng ký webhook, Lấy mã ghép và bật/tắt. Các lệnh CLI bên
dưới vẫn dùng được, ví dụ khi chưa vào được giao diện.

Lệnh dưới đây chạy trên VM, trong thư mục `deploy`. Viết tắt:

```bash
alias eve='docker compose exec eve-server eve'
```

## 0. Điều kiện chung

**Chưa có tên miền và Cloudflare Tunnel?** Telegram và Zalo Bot vẫn dùng được: khi chưa đặt
`EVE_PUBLIC_URL`, Eve tự hỏi nền tảng xem có tin mới không (long polling `getUpdates`, chỉ gọi ra
ngoài, không mở cổng vào), nên không cần đăng ký webhook; bước `eve channel webhook` bên dưới bỏ
qua. Eve gỡ webhook cũ của bot khi bắt đầu, và bỏ các tin gửi tới lúc kênh đang tắt. Tin gửi cho
bot Telegram trong lúc eve-server khởi động lại thì được giữ (từ v0.1.34). Tắt hẳn chế độ này bằng `EVE_CHANNEL_POLLING=false`. Zalo OA và Messenger chỉ gửi tin qua webhook nên vẫn cần
địa chỉ HTTPS công khai.

| Hạng mục | Kiểm tra | Kết quả mong đợi |
|---|---|---|
| Eve có HTTPS công khai | Làm theo [cloudflare-tunnel.md](../deploy/cloudflare-tunnel.md) | `https://<domain>/api/health` trả `ok` |
| `EVE_PUBLIC_URL` đã đặt | `eve channel url telegram` | In ra `https://<domain>/webhooks/ch/telegram/...` |
| Đã có tài khoản chủ | Đăng nhập web được | |
| Xem trạng thái các kênh | `eve channel list` | Mỗi kênh một dòng, kèm các secret còn thiếu |

Mọi bước dưới đây làm trên web: **Kết nối > Kênh nhắn tin**, mở thẻ của kênh. Token dán vào ô trên
thẻ (chỉ ghi, Eve lưu mã hoá Fernet), **không bao giờ** gửi qua chat hay ghi vào `.env`. Lệnh
`eve secret set ...` / `eve channel ...` trong ngoặc chỉ là cách dự phòng khi không vào được web.

## 1. Telegram (EVE-047, việc của chủ sở hữu: EVE-068)

1. Trên Telegram, chat với **@BotFather** > `/newbot` > đặt tên > nhận token.
   Nên thêm: `/setjoingroups` > **Disable** (bot không vào nhóm được).
2. Thẻ **Telegram**: dán token vào ô **Mã bot (token)**, bấm **Lưu và bật kênh**. Có `EVE_PUBLIC_URL`
   thì Eve tự đăng ký webhook (kèm secret ngẫu nhiên); chưa có thì Eve tự hỏi tin mới (polling).
   (Dự phòng: `eve secret set channel.telegram.bot_token`, `eve channel enable telegram`,
   `eve channel webhook telegram`.)
3. Bấm **Lấy mã ghép** (dự phòng: `eve channel pair telegram`) → nhận mã, ví dụ
   `/pair K7M2QX9A`. Trong 10 phút, gửi đúng dòng đó cho bot. Bot trả lời "Đã ghép tài khoản này với Eve".
   Gửi sai mã thì bot **im lặng** (để người lạ không biết đang mở ghép); mỗi tài khoản được sai
   tối đa 5 lần, người lạ thử sai không làm hỏng mã đang dùng. Không thấy trả lời: kiểm tra lại mã
   hoặc tạo mã mới.
4. Thử: nhắn "Xin chào". `/new` bắt đầu hội thoại mới, `/help` xem hướng dẫn.

## 2. Zalo Bot (EVE-048, việc của chủ sở hữu: EVE-069)

1. Tạo bot trên Zalo Bot Platform (ứng dụng Zalo > tìm **Zalo Bot Manager**, hoặc trang
   Zalo Bot Platform), nhận **Bot Token**.
2. Thẻ **Zalo Bot**: dán token, bấm **Lưu và bật kênh** (dự phòng: `eve secret set
   channel.zalo_bot.bot_token`, `eve channel enable zalo_bot`, `eve channel webhook zalo_bot`).
3. Bấm **Lấy mã ghép** và gửi `/pair <mã>` cho bot.

[Chưa xác minh] Định dạng payload Zalo Bot viết theo tài liệu công khai, chưa thử với bot thật.
Nếu bot không trả lời sau bước 3, gửi em kết quả `eve channel list` (cột received/rejected)
và log `docker compose logs --tail=50 eve-server` (không chứa token).

## 3. Zalo OA (EVE-049, việc của chủ sở hữu: EVE-066)

Cần: Zalo OA đã xác thực + ứng dụng trên **Zalo for Developers** liên kết với OA, và Eve có
địa chỉ công khai HTTPS (Cloudflare Tunnel).

Từ v0.1.0 kết nối bằng nút đăng nhập, không còn chép token từ API Explorer:

1. Màn **Kênh nhắn tin > Zalo OA > Kết nối nhanh**: chép **Địa chỉ quay lại**
   (`<EVE_PUBLIC_URL>/api/channels/oauth-callback/zalo_oa`), dán vào ứng dụng Zalo > **Đăng nhập**
   > **Official Account Callback URL**.
2. Ứng dụng Zalo > **Webhook**: dán **Địa chỉ webhook** (mục Webhook (nâng cao) trên màn kênh),
   bật sự kiện **user_send_text**, chép **OA Secret Key**.
3. Nhập **App ID**, **App secret key** và **OA secret key**, bấm **Kết nối với Zalo**, nhập mật
   khẩu hoặc mã PIN, cho phép trên trang Zalo. Trang tự quay về Eve: bấm **Lưu kết nối**. Eve lưu
   access token, refresh token và bật kênh.
4. **Lấy mã ghép**, nhắn `/pair <mã>` vào OA.

Eve tự làm mới access token khi hết hạn và lưu ngay refresh token mới (refresh token của Zalo
chỉ dùng được một lần). Nếu báo "connect the OA again", bấm lại **Kết nối với Zalo** (App ID và
secret đã lưu nên không cần nhập lại).

Nhập tay vẫn được (mục **Nhập tay (nâng cao)** hoặc `eve secret set channel.zalo_oa.<tên>` cho
`app_id`, `app_secret`, `oa_secret_key`, `access_token`, `refresh_token`).

## 4. Messenger (EVE-050, việc của chủ sở hữu: EVE-067)

Cần: Facebook Page + Meta App (loại Business) có sản phẩm **Messenger** và **Facebook Login**,
và Eve có địa chỉ công khai HTTPS.

Từ v0.1.0 kết nối bằng nút đăng nhập; Eve tự tạo verify token và tự đăng ký webhook:

1. Màn **Kênh nhắn tin > Messenger > Kết nối nhanh**: chép **Địa chỉ quay lại**
   (`<EVE_PUBLIC_URL>/api/channels/oauth-callback/messenger`), dán vào Meta App > **Facebook
   Login > Settings > Valid OAuth Redirect URIs**.
2. Meta App > **App settings > Basic**: chép **App ID** và **App secret** vào Kết nối nhanh, bấm
   **Đăng nhập Facebook**, nhập mật khẩu hoặc mã PIN, cho phép Page cần dùng.
3. Trang tự quay về Eve: chọn Page, bấm **Kết nối Page**. Eve lấy Page token dài hạn, tạo verify
   token, bật kênh, đăng ký webhook (`messages`, `messaging_postbacks`) và gắn ứng dụng vào Page.
   Nếu Meta từ chối, kênh được tắt lại và lý do hiện trên màn hình.
4. **Lấy mã ghép**, gửi `/pair <mã>` cho Page.

Quyền xin khi đăng nhập: `pages_show_list`, `pages_messaging`, `pages_manage_metadata`,
`business_management` (Page thuộc Business portfolio). Khi App còn ở chế độ Development, chỉ tài
khoản có vai trò trong App đăng nhập và nhắn được: đủ cho Eve vì Eve chỉ phục vụ chủ tài khoản.

Nhập tay vẫn được (mục **Nhập tay (nâng cao)**: verify token, App Secret, Page token; rồi tự
đăng ký webhook ở Messenger API Settings > Configure webhooks).

An toàn của nút đăng nhập: chỉ bắt đầu từ phiên đã đăng nhập sau khi nhập mật khẩu hoặc mã PIN;
`state` ngẫu nhiên, dùng một lần, sống 10 phút; Zalo dùng PKCE (S256). Trang quay lại không có
cookie phiên Eve nên chỉ đổi mã lấy token và giữ trong bộ nhớ; bước lưu cần đúng phiên đã bắt
đầu. Token chỉ ghi vào kho bí mật mã hoá, không bao giờ trả về trình duyệt hay ghi log.

## 4b. WhatsApp (M12 D2-19, API chính thức WhatsApp Business Cloud của Meta)

Cần: Meta App (loại Business) có sản phẩm **WhatsApp** và một số điện thoại WhatsApp Business
(số thử nghiệm Meta cấp cũng được). Eve dùng API chính thức, không dùng thư viện WhatsApp Web
chưa chính thức.

1. Tạo verify token ngẫu nhiên: `openssl rand -hex 24` →
   `eve secret set channel.whatsapp.verify_token`
2. WhatsApp > **API Setup**: chép **Phone number ID** (dãy số dài, không phải số điện thoại) →
   `eve secret set channel.whatsapp.phone_number_id`
3. Business Settings > **System users**: tạo token vĩnh viễn có quyền `whatsapp_business_messaging`
   (token tạm ở API Setup chỉ sống 24 giờ) → `eve secret set channel.whatsapp.access_token`
4. **App settings > Basic** > **App Secret** → `eve secret set channel.whatsapp.app_secret`
5. `eve channel enable whatsapp`, bấm **Kiểm tra token** trên màn hình (hiện tên và số WhatsApp).
6. WhatsApp > **Configuration** > Webhook: Callback URL = `eve channel url whatsapp`, Verify token =
   chuỗi ở bước 1 > **Verify and save**. Đăng ký trường **messages**.
7. `eve channel pair whatsapp`, nhắn `/pair <mã>` tới số WhatsApp đó.

Giới hạn: chỉ đọc tin chữ trong chat riêng (không nhóm); WhatsApp chỉ cho doanh nghiệp nhắn tự do
trong 24 giờ sau tin cuối của chủ tài khoản, nên câu trả lời quá 24 giờ sẽ bị từ chối. Tin tối đa 4096 ký tự.

## 5. Zalo cá nhân (EVE-051, việc của chủ sở hữu: EVE-070)

Dùng API chưa chính thức, tắt cho tới khi chủ bật. Từ v0.1.0 không cần cài gì (giống bản mẫu):
bật kênh, rồi đăng nhập bằng mã QR (hiện ngay sau khi bật) trên giao diện web với tài khoản
Zalo phụ. Chi tiết: [zalo-ca-nhan.md](zalo-ca-nhan.md).

## Vận hành và an toàn

| Việc | Lệnh |
|---|---|
| Tạm tắt một kênh | `eve channel disable telegram` |
| Gỡ tài khoản đã ghép (mất điện thoại, nghi bị chiếm) | `eve channel unpair telegram` |
| Đổi đường dẫn webhook (nghi lộ URL) | `eve channel rotate-path telegram` rồi đăng ký lại webhook |
| Đổi token bot | `eve secret set channel.telegram.bot_token` rồi `eve channel webhook telegram` |
| Xem nhật ký | Audit log: `channel.pair`, `channel.receive` (failure), `channel.send` |

- Tin từ kênh dùng công cụ ở chế độ `EVE_CHANNEL_TOOL_MODE` (mặc định `readonly`: chỉ đọc).
  Không có chế độ `full` vì chat app không có hộp xác nhận.
- Mặc định tối đa 20 tin/phút cho mỗi kênh (`EVE_CHANNEL_OWNER_RATE_PER_MINUTE`).
- Trả lời quá 180 giây thì dừng (`EVE_CHANNEL_REPLY_TIMEOUT_SECONDS`).
- Mọi kênh dùng chung một hội thoại riêng của kênh đó; xem lại trong giao diện web.

## API cho giao diện web

`GET /api/channels`, `PUT /api/channels/{id}/enabled` (`{enabled, accept_risk}`),
`POST /api/channels/{id}/pairing`, `DELETE /api/channels/{id}/owner`,
`POST /api/channels/{id}/rotate-path`, `POST /api/channels/{id}/webhook`,
`POST /api/channels/{id}/check`. Nút đăng nhập (Zalo OA, Messenger): `POST
/api/channels/{id}/oauth/start` (`{app_id, app_secret, oa_secret_key, code}`), `GET
/api/channels/{id}/oauth`, `POST /api/channels/{id}/oauth/finish` (`{page_id}`), `DELETE
/api/channels/{id}/oauth`; trang quay lại công khai `GET /api/channels/oauth-callback/{id}`. Token: `GET /api/secrets`, `PUT /api/secrets/{name}`
(`{value, code}`), `DELETE /api/secrets/{name}` (`{code}`). Cần đăng nhập và header
`X-CSRF-Token`.
