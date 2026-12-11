# Hướng dẫn: Nhắc hẹn, Kanban, Hộp thư, thông báo đẩy và webhook (M5)

Áp dụng cho Eve từ mốc M5 (EVE-037..040). Quyết định thiết kế: [ADR 0007](../adr/0007-viec-nen-nhac-hen-kanban-inbox-webhook.md).

## 1. Giao diện

Sau khi đăng nhập, thanh tab gồm **Trò chuyện**, **Nhắc hẹn**, **Kanban**, **Hộp thư** (có số
mục chưa đọc).

| Tab | Dùng để |
|---|---|
| Nhắc hẹn | Tạo nhắc một lần, lặp theo cron hoặc mỗi N phút; tạm dừng, chạy ngay, xoá; quản lý webhook |
| Kanban | Thêm thẻ, kéo thả giữa 4 cột hoặc bấm ← → (dùng được trên điện thoại) |
| Hộp thư | Xem kết quả nhắc hẹn, tác vụ AI, webhook; đánh dấu đã đọc, lưu trữ; bật thông báo trình duyệt |

## 2. Nhắc hẹn và tác vụ định kỳ

- Múi giờ mặc định `Asia/Ho_Chi_Minh` (`EVE_TIMEZONE`). Ô "Thời điểm" hiểu theo giờ Việt Nam.
- Cron 5 trường: `phút giờ ngày tháng thứ`, **Chủ nhật = 0 (hoặc 7)**.

| Biểu thức | Ý nghĩa |
|---|---|
| `0 8 * * 1-5` | 8:00 thứ Hai đến thứ Sáu |
| `30 17 * * 5` | 17:30 thứ Sáu |
| `0 9 1 * *` | 9:00 ngày 1 hằng tháng |
| `*/30 8-17 * * 1-5` | Mỗi 30 phút trong giờ hành chính |

- Hành động **Hỏi AI**: Eve gửi nội dung tới Model mặc định (hoặc nhà cung cấp chọn qua API) và đưa
  câu trả lời vào Hộp thư. Chế độ này không có công cụ, chỉ trả lời văn bản. Mỗi lần chạy tốn
  token theo Model.
- Máy chủ tắt khi đến giờ: nhắc một lần được bù nếu Eve chạy lại trong 24 giờ; job lặp được bù
  một lần nếu trễ dưới 1 giờ.

## 3. Thông báo: chuông, điện thoại, kênh nhắn tin

Từ M9 PR8a, mỗi loại tin (Nhắc hẹn, Kết quả việc, Việc lỗi, Webhook, Hệ thống, Tự học, và từ PR8b
thêm Tóm tắt Tự học) có 3 công
tắc trong **Cài đặt > Thông báo**: **Chuông** (đếm trên chuông của web), **Điện thoại** (thông báo
trình duyệt, Web Push) và **Kênh nhắn tin** (Telegram, Zalo, Messenger đã ghép đôi của Bộ não có
tin). Mặc định:

| Loại tin | Chuông | Điện thoại | Kênh nhắn tin |
|---|---|---|---|
| Nhắc hẹn | Bật | Bật | Bật |
| Kết quả việc | Bật | Tắt | Tắt |
| Việc lỗi | Bật | Bật | Bật |
| Webhook | Bật | Bật | Tắt |
| Hệ thống | Bật | Bật | Tắt |
| Tự học | Bật | Bật | Tắt |
| Tóm tắt Tự học (mỗi ngày từ 20:00, "Eve đã nhớ N điều hôm nay") | Bật | Tắt | Tắt |

Tắt chuông thì tin vẫn được lưu (xem ở "Tất cả" của trang Thông báo) nhưng không đếm và được
tính là đã đọc. Điện thoại và kênh nhắn tin chỉ nhận tiêu đề tin; chỉ khi máy chủ đặt
`EVE_PUSH_SHOW_BODY=true` thì mới kèm nội dung (điện thoại 200 ký tự, kênh 500 ký tự cho Kết quả
việc và Việc lỗi), vì nội dung hiện trên màn hình khoá và nằm trên máy chủ của ứng dụng nhắn tin.
Tin từ webhook chỉ gửi câu báo chung ra điện thoại và kênh, không gửi nội dung. Lựa chọn lưu trên máy
chủ cho tài khoản, dùng chung cho mọi Bộ não và mọi thiết bị.

Thời gian giữ tin (cùng trang): tin đã đọc tự xoá sau 90 ngày, tin đã lưu trữ sau 30 ngày (đổi
được, hoặc "Không tự xoá"); tin chưa đọc không bao giờ tự xoá, kể cả khi đã lưu trữ. Mỗi lần dọn
có xoá tin, nhật ký kiểm toán ghi `inbox.prune` với số tin đã xoá.

Bật thông báo trình duyệt cho từng thiết bị:

1. Mở **Cài đặt > Thông báo**, mục **Thiết bị này**, bấm **Bật thông báo trình duyệt**, chọn
   **Allow** khi trình duyệt hỏi.
2. Bấm **Gửi thử** để kiểm tra.

Điều kiện: trang phải chạy qua **HTTPS** hoặc `http://localhost`. Trên VM thử nghiệm truy cập
bằng `http://<IP>:8080` trình duyệt sẽ báo không hỗ trợ; khi có Cloudflare Tunnel (EVE-052) thì
dùng được. Safari (iPhone/Mac) không cần đặt gì thêm (từ v0.4.0 Eve dùng `EVE_PUBLIC_URL` làm liên
hệ VAPID; `EVE_PUSH_SUBJECT` chỉ để ghi đè); trên iPhone phải
"Thêm vào Màn hình chính" trước.

Mặc định thông báo chỉ hiện tiêu đề. Đặt `EVE_PUSH_SHOW_BODY=true` nếu muốn thấy cả nội dung
(lưu ý: hiện trên màn hình khoá).

## 4. Webhook nhận vào

### 4.1 Tạo webhook

Tab **Nhắc hẹn** → mục **Webhook nhận vào** → nhập tên, chọn kiểu ký và nơi đưa vào → **Tạo
webhook**. Eve hiện **khoá bí mật một lần duy nhất** và đường dẫn `/webhooks/in/<id>`. Lưu khoá
vào trình quản lý mật khẩu. Mất khoá thì bấm **Đổi khoá**.

URL đầy đủ = địa chỉ Eve + đường dẫn, ví dụ `https://eve.example.com/webhooks/in/<id>`. Tên miền
phải có trong `EVE_ALLOWED_HOSTS`.

### 4.2 Kiểu ký `eve` (khuyến nghị)

Header bắt buộc:

| Header | Giá trị |
|---|---|
| `X-Eve-Timestamp` | Giờ Unix (giây) lúc gửi |
| `X-Eve-Signature` | `v1=` + HMAC-SHA256 hex của chuỗi `<timestamp>.<body>` |

Lệch giờ quá 5 phút bị từ chối, mỗi chữ ký chỉ nhận một lần. Nếu body là JSON có trường
`title`, `subject`, `summary`, `text` hoặc `message` thì Eve lấy làm tiêu đề.

Bash (Linux, Synology Task Scheduler):

```bash
SECRET='<khoá bí mật>'
URL='https://eve.example.com/webhooks/in/<id>'
BODY='{"title":"Backup NAS xong","status":"ok"}'
TS=$(date +%s)
SIG=$(printf '%s.%s' "$TS" "$BODY" | openssl dgst -sha256 -hmac "$SECRET" -hex | sed 's/^.* //')
curl -sS -X POST "$URL" -H 'Content-Type: application/json' \
  -H "X-Eve-Timestamp: $TS" -H "X-Eve-Signature: v1=$SIG" --data "$BODY"
```

PowerShell (Windows Server, Task Scheduler):

```powershell
$Secret = '<khoá bí mật>'
$Url    = 'https://eve.example.com/webhooks/in/<id>'
$Body   = '{"title":"GPO backup xong","server":"DC01"}'
$Ts     = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
$Hmac   = [System.Security.Cryptography.HMACSHA256]::new([Text.Encoding]::UTF8.GetBytes($Secret))
$Sig    = -join ($Hmac.ComputeHash([Text.Encoding]::UTF8.GetBytes("$Ts.$Body")) | ForEach-Object { $_.ToString('x2') })
Invoke-RestMethod -Method Post -Uri $Url -ContentType 'application/json' -Body $Body `
  -Headers @{ 'X-Eve-Timestamp' = "$Ts"; 'X-Eve-Signature' = "v1=$Sig" }
```

Kết quả đúng: HTTP 202 `{"status":"accepted"}`.

### 4.3 Kiểu ký `github`

Dùng cho GitHub (Settings → Webhooks): Payload URL = URL webhook, Content type
`application/json`, Secret = khoá bí mật. Eve kiểm `X-Hub-Signature-256` và chống gửi lại bằng
`X-GitHub-Delivery`.

### 4.4 Mã lỗi

| Mã | Nguyên nhân | Cách xử lý |
|---|---|---|
| 401 | Sai khoá, sai id, webhook đang tắt, đồng hồ máy gửi lệch quá 5 phút | Kiểm khoá; đồng bộ NTP máy gửi |
| 409 | Gửi lại đúng chữ ký đã nhận | Mỗi lần gửi phải tạo timestamp/chữ ký mới |
| 413 | Body quá 64 KB | Gửi tóm tắt thay vì toàn bộ log |
| 429 | Quá 60 lần/phút | Giảm tần suất |
| 400 `invalid_host` | Tên miền chưa có trong `EVE_ALLOWED_HOSTS` | Thêm vào `.env`, khởi động lại |

### 4.5 An toàn

- Nội dung webhook là **dữ liệu bên ngoài**: Hộp thư ghi rõ "chưa kiểm chứng", Eve không tự
  đưa cho AI làm theo.
- Mọi lần nhận (thành công hay thất bại) được ghi vào audit log kèm IP.
- Không đưa khoá bí mật vào script lưu trong Git; dùng biến môi trường hoặc Credential Manager.

## 5. Biến môi trường

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `EVE_TIMEZONE` | `Asia/Ho_Chi_Minh` | Múi giờ mặc định của nhắc hẹn |
| `EVE_JOBS_SCHEDULER_ENABLED` | `true` | Chạy bộ lập lịch ở tiến trình này (chỉ một tiến trình) |
| `EVE_JOBS_PROMPT_MAX_TOKENS` | `2048` | Giới hạn độ dài trả lời của tác vụ AI |
| `EVE_PUSH_SUBJECT` | (trống = `EVE_PUBLIC_URL`) | Liên hệ VAPID cho Safari, không cần đặt từ v0.4.0 |
| `EVE_PUSH_ALLOWED_HOSTS` | FCM, Mozilla, Apple, Windows | Máy chủ đẩy được phép gọi |
| `EVE_PUSH_SHOW_BODY` | `false` | Hiện nội dung trong thông báo |
| `EVE_WEBHOOK_MAX_BODY_BYTES` | `65536` | Kích thước tối đa mỗi lần gửi |
| `EVE_WEBHOOK_TOLERANCE_SECONDS` | `300` | Lệch giờ cho phép |
| `EVE_WEBHOOK_RATE_PER_MINUTE` | `60` | Số lần gửi tối đa mỗi phút cho mỗi IP và webhook |

## 6. Sao lưu và khôi phục

Nhắc hẹn, thẻ Kanban, Hộp thư và cấu hình webhook nằm trong CSDL nên đi theo bản sao lưu CSDL.
Khoá webhook và khoá VAPID nằm trong kho bí mật, cần khoá chủ (`keys/master.key`) để giải mã.
Rollback phiên bản: `eve db downgrade 0002_chat` xoá các bảng của M5 (mất dữ liệu M5, hãy sao
lưu trước).
