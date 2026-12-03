# Kênh Zalo cá nhân (EVE-051)

> **Cảnh báo rủi ro (R02):** kênh này dùng thư viện **không chính thức** `zca-js`. Zalo có thể
> khoá tài khoản dùng nó. **Chỉ dùng tài khoản Zalo phụ**, không dùng tài khoản chính.
> Anh đã đồng ý các biện pháp kiểm soát ở câu N5 [Đã xác nhận].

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
| Chỉ đọc tin chữ 1:1 | Bỏ qua nhóm, ảnh, sticker, tin của chính mình | Giảm hoạt động bất thường |
| Không nhắn chủ động | Sidecar chỉ gửi cho người đã nhắn tới trong 24 giờ | Không thể dùng để gửi hàng loạt, kể cả khi Eve bị chiếm |
| Giới hạn tần suất | Tối thiểu 3 giây giữa 2 tin (+ ngẫu nhiên tới 1,5 giây), tối đa 60 tin/giờ | Giống người thật, tránh bị đánh dấu spam |
| Đăng nhập mã hoá | `credentials.enc`, khoá dẫn xuất từ bí mật sidecar; xoá khi đăng xuất | Lộ volume không đủ để đăng nhập |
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
"Tôi hiểu rủi ro".

**Hoàn tác:** đặt `EVE_ZALO_PERSONAL_ENABLED=false` trong `.env`, rồi
`docker compose --profile zalo-personal stop zalo-personal && docker compose up -d eve-server`.

## Các bước bật bằng tay (trên VM, thư mục `deploy`)

**Bước 1. Tạo bí mật dùng chung**

```bash
openssl rand -hex 32
```

Chép chuỗi kết quả. Lưu vào Eve: màn hình **Kênh nhắn tin** > thẻ Zalo cá nhân > dòng
**Sidecar secret** > **Đặt** (cần mã TOTP), hoặc bằng lệnh (gõ ẩn):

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

**Bước 5. Đăng nhập bằng QR (giao diện web)**

Kênh phải đang **Bật** (bước 4): mã QR được sidecar gửi về qua webhook của kênh, kênh tắt thì
Eve từ chối và nút đăng nhập bị ẩn. Mở Eve > nút **Kênh** > thẻ **Zalo cá nhân** > **Đăng nhập bằng mã QR**. Trong khoảng một phút
mã QR hiện ra. Trên điện thoại, mở Zalo **tài khoản phụ** > Quét mã > xác nhận. Trạng thái chuyển
thành "đã đăng nhập".

**Bước 6. Ghép tài khoản chính của anh**

Bấm **Lấy mã ghép** trên cùng thẻ, rồi từ Zalo **tài khoản chính** nhắn `/pair <mã>` cho tài khoản
phụ. Eve trả lời "Đã ghép tài khoản này với Eve".

## Vận hành

| Việc | Cách làm |
|---|---|
| Tạm dừng | `eve channel disable zalo_personal` hoặc `docker compose --profile zalo-personal stop zalo-personal` |
| Đăng xuất, xoá đăng nhập | Nút **Đăng xuất Zalo** hoặc `eve channel logout zalo_personal` |
| Đổi bí mật | Làm lại bước 1 và 3, rồi `docker compose --profile zalo-personal up -d zalo-personal`. Dữ liệu đăng nhập cũ không giải mã được nữa: đăng nhập QR lại |
| Tắt hẳn | Đặt 2 cờ về `false`, dừng container, xoá `volumes/zalo-personal` |

## Giới hạn đã biết

- [Chưa xác minh] Chưa chạy với tài khoản Zalo thật. Cần anh thử theo các bước trên (EVE-070).
- Zalo có thể đổi giao thức bất cứ lúc nào; khi đó cập nhật `zca-js` (Dependabot đề xuất).
- Cookie Zalo có thể hết hạn; sidecar báo "chưa đăng nhập" và anh quét QR lại.
