# Kênh Zalo cá nhân (EVE-051, M12a)

> **Cảnh báo (lời anh Trung, 03/12/2026):** API Zalo hiện Eve đang sử dụng hiện tại là không
> chính thức: Tuyệt đối không sử dụng với mục đích Spam hoặc vi phạm chính sách, điều khoản zalo
> không cho phép.
>
> **Rủi ro (R02):** thư viện **không chính thức** `zca-js`; Zalo có thể khoá tài khoản dùng nó.
> **Chỉ dùng tài khoản Zalo phụ.** Anh đã đồng ý các biện pháp kiểm soát ở câu N5 [Đã xác nhận].

## Nhiều tài khoản và công cụ Zalo (M12a, 03/12/2026)

Làm theo mục "Zalo Agent MCP" của ma_nguon-mau, anh chọn phương án "Cả hai":

- **Nhiều tài khoản** (không giới hạn số lượng, anh chọn Z2 ngày 03/12): mỗi tài khoản có **tên
  gợi nhớ** anh đặt (đổi được), tên Zalo và dữ liệu đăng nhập mã hoá riêng
  (`/data/accounts/<id>/credentials.enc`).
- **Lịch sử tin 30 ngày, mã hoá** (anh chọn Z7 ngày 03/12, giống javis-zalo): mỗi tài khoản một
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
  `zalo_messages` (chỉ đọc) và `zalo_send` (toàn quyền: **anh xác nhận từng tin** trong khung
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

## Cách hoạt động

```
Điện thoại anh (Zalo chính) ──nhắn──> Tài khoản Zalo phụ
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
| Chỉ đọc tin chữ | Kênh chat chỉ nhận tin chữ 1:1; công cụ đọc thêm tin chữ trong nhóm. Bỏ qua ảnh, sticker, tin của chính mình. Lịch sử cho công cụ lưu mã hoá 30 ngày rồi tự xoá | Giảm hoạt động bất thường; dữ liệu của người khác có hạn xoá rõ ràng |
| Không nhắn chủ động qua kênh | Kênh chat chỉ trả lời người đã nhắn tới trong 24 giờ. Công cụ `zalo_send`: anh xác nhận từng tin trong Eve; ngoài ra sidecar tự chặn, kể cả khi Eve bị chiếm: chỉ gửi tới bạn bè của tài khoản hoặc người/nhóm đã nhắn tới trong 24 giờ, tối đa 20 tin công cụ mỗi giờ mỗi tài khoản | Không nhắn người lạ, không gửi hàng loạt |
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

Mở Eve > **Kênh nhắn tin** > thẻ **Zalo cá nhân** > khung **Tài khoản Zalo** > **Thêm tài
khoản**. Trong hộp thoại: đọc cảnh báo, đặt tên gợi nhớ nếu muốn, bấm **Tôi hiểu rủi ro, hiện mã
QR**. Trên điện thoại: mở Zalo **tài khoản phụ** > biểu tượng QR góc trên > quét mã > xác nhận.
Hộp thoại báo "Đã kết nối" rồi tự đóng.

**Bước 6. Ghép tài khoản chính của anh**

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

- [Chưa xác minh] Chưa chạy với tài khoản Zalo thật. Cần anh thử theo các bước trên (EVE-070).
- Zalo có thể đổi giao thức bất cứ lúc nào; khi đó cập nhật `zca-js` (Dependabot đề xuất).
- Cookie Zalo có thể hết hạn; dòng tài khoản báo "Phiên đăng nhập đã hết hạn", anh bấm Đăng nhập.
- `zalo_messages` chỉ có tin đến **sau** khi tài khoản đăng nhập (sidecar không tải lịch sử cũ).
- Bản cài trước M12a (một tài khoản) được chuyển tự động thành một tài khoản "Chat với Eve".
