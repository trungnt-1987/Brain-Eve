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
qua. Eve gỡ webhook cũ của bot khi bắt đầu, và bỏ các tin gửi tới lúc kênh đang tắt. Tắt hẳn chế
độ này bằng `EVE_CHANNEL_POLLING=false`. Zalo OA và Messenger chỉ gửi tin qua webhook nên vẫn cần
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

Cần: Zalo OA đã xác thực + ứng dụng trên **Zalo for Developers** liên kết với OA.

1. developers.zalo.me > ứng dụng > **Webhook**: URL = kết quả `eve channel url zalo_oa`.
   Bật sự kiện **user_send_text** (và các user_send_* nếu muốn Eve báo "chỉ đọc chữ").
   Chép **OA Secret Key** của webhook.
2. Lấy **App ID**, **App Secret** (Thông tin ứng dụng) và cấp quyền OA để có
   **Access Token** + **Refresh Token** (công cụ API Explorer của Zalo, loại OA Access Token).
3. Nhập 5 secret:
   ```bash
   eve secret set channel.zalo_oa.app_id
   eve secret set channel.zalo_oa.app_secret
   eve secret set channel.zalo_oa.oa_secret_key
   eve secret set channel.zalo_oa.access_token
   eve secret set channel.zalo_oa.refresh_token
   ```
4. `eve channel enable zalo_oa`, `eve channel pair zalo_oa`, rồi nhắn `/pair <mã>` vào OA.

Eve tự làm mới access token khi hết hạn và lưu ngay refresh token mới (refresh token của Zalo
chỉ dùng được một lần). Nếu báo "authorize the OA again", làm lại bước 2 và 3.

## 4. Messenger (EVE-050, việc của chủ sở hữu: EVE-067)

Cần: Facebook Page + Meta App (loại Business) có sản phẩm **Messenger**.

1. Tạo một chuỗi ngẫu nhiên làm verify token: `openssl rand -hex 24`.
   `eve secret set channel.messenger.verify_token` (dán chuỗi đó).
2. Meta App > **App settings > Basic** > **App Secret** →
   `eve secret set channel.messenger.app_secret`
3. Messenger > **Messenger API Settings** > **Generate access token** cho Page →
   `eve secret set channel.messenger.page_token`
4. `eve channel enable messenger`
5. Messenger API Settings > **Configure webhooks**: Callback URL = `eve channel url messenger`,
   Verify token = chuỗi ở bước 1 > **Verify and save**. Đăng ký trường **messages**.
6. `eve channel pair messenger`, gửi `/pair <mã>` cho Page.

Khi App còn ở chế độ Development, chỉ tài khoản có vai trò trong App nhắn được: đủ cho Eve vì
Eve chỉ phục vụ chủ tài khoản. [Nhận định] Có thể không cần App Review nếu chỉ chủ tài khoản dùng; xác nhận khi làm
EVE-067.

## 4b. WhatsApp (M12 D2-19, API chính thức WhatsApp Business Cloud của Meta)

Cần: Meta App (loại Business) có sản phẩm **WhatsApp** và một số điện thoại WhatsApp Business
(số thử nghiệm Meta cấp cũng được). Eve dùng API chính thức, không dùng thư viện WhatsApp Web
không chính thức.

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

Dùng API không chính thức, tắt cho tới khi chủ bật. Từ v0.0.4 không cần cài gì (giống bản mẫu):
bật kênh, đánh dấu "Tôi hiểu rủi ro", rồi đăng nhập bằng mã QR trên giao diện web với tài khoản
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
`POST /api/channels/{id}/check`. Token: `GET /api/secrets`, `PUT /api/secrets/{name}`
(`{value, code}`), `DELETE /api/secrets/{name}` (`{code}`). Cần đăng nhập và header
`X-CSRF-Token`.
