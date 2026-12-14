# 0009. Kênh nhắn tin (Telegram, Zalo, Messenger) và Cloudflare Tunnel

- Trạng thái: Chấp nhận (chờ chủ dự án duyệt PR)
- Ngày: 2026-11-18
- Đầu việc: EVE-046..052 (M7)
- Kiểm soát ISO/IEC 27001:2022: A.5.15, A.5.17, A.8.5, A.8.12, A.8.20, A.8.22, A.8.24, A.8.26

> Số ADR: 0006 = M4, 0007 = M5, 0008 = M6, 0010 = M3. Rủi ro của M7 dùng R70–R76.

## Bối cảnh

Eve phải nói chuyện với chủ qua Telegram, Zalo Bot, Zalo OA, Messenger và (sau câu N5) Zalo cá
nhân. Các nền tảng gọi Eve qua webhook HTTPS từ internet, nên Eve cần một địa chỉ công khai mà
không mở port trên FortiGate/MikroTik. Mỗi nền tảng xác thực webhook theo cách riêng.

## Quyết định

1. **Một lớp kênh chung** (`eve.channels.service`) cho mọi nền tảng; mỗi nền tảng là một
   adapter nhỏ chỉ làm 3 việc: kiểm chữ ký, đọc tin, gửi tin (`eve.channels.base`).
2. **Hai lớp xác thực cho mọi webhook**: mã ngẫu nhiên trong đường dẫn
   `/webhooks/ch/<kênh>/<mã>` và chữ ký/khoá bí mật của nền tảng:

   | Kênh | Cách nền tảng chứng minh |
   |---|---|
   | Telegram | Header `X-Telegram-Bot-Api-Secret-Token` (Eve tạo khi đăng ký webhook) |
   | Zalo Bot | Header `X-Bot-Api-Secret-Token` (Eve tạo khi đăng ký webhook) |
   | Zalo OA | `X-ZEvent-Signature = mac=sha256(app_id + body + timestamp + OA secret key)`, kiểm `app_id` và thời gian |
   | Messenger | `X-Hub-Signature-256 = HMAC-SHA256(app secret, body)`; GET xác minh bằng `verify_token` |

   Sai bất kỳ điểm nào đều trả cùng một lỗi 401 để không dò được kênh nào đang bật.
   Webhook kênh dùng cùng tiền tố `/webhooks/` với webhook M5, được miễn kiểm Origin (máy chủ
   không gửi Origin) và có giới hạn kích thước + tần suất riêng.
3. **Chỉ chủ** (A.5.15): mỗi kênh gắn đúng một tài khoản nền tảng bằng *mã ghép* 8 ký tự,
   hiệu lực 10 phút, tối đa 5 lần thử, chỉ lưu SHA-256. Mã chỉ lấy được khi đã đăng nhập
   (mật khẩu + TOTP) hoặc có quyền shell trên máy chủ. Người lạ không nhận được trả lời.
4. **Công cụ bị giới hạn**: lượt chat từ kênh dùng `EVE_CHANNEL_TOOL_MODE` (mặc định
   `readonly`, tối đa `safe`). Không có `full` vì ứng dụng chat không có hộp xác nhận.
5. **Không gửi trùng, không phát lại**: nhớ mã tin 24 giờ; Zalo OA còn kiểm thời gian ký.
6. **Token chỉ trong kho bí mật Fernet** (`channel.<kênh>.<khoá>`), nhập bằng `eve secret set`.
   Lỗi HTTP không chứa URL (Telegram/Zalo Bot đặt token trong URL); logger `httpx` bị hạ xuống
   WARNING để URL có token không vào log. Messenger gửi token bằng header, không trong URL.
7. **Cloudflare Tunnel** (EVE-052): container `cloudflared` (profile `tunnel`) kết nối ra
   Cloudflare, không mở port vào. nginx chỉ tin `CF-Connecting-IP` từ mạng Docker cố định của
   `cloudflared`. Khuyến nghị bật Cloudflare Access cho mọi đường dẫn trừ `/webhooks/*`.
8. **Zalo cá nhân** (EVE-051, N5 đã chốt): sidecar Node.js riêng (`sidecars/zalo-personal`,
   `zca-js` 2.3.0, MIT) trong container `zalo-personal` (profile riêng tới v0.0.3; từ v0.1.0 luôn chạy, nằm chờ tới khi chủ bật), chỉ ở mạng nội bộ. Eve ⇄
   sidecar ký HMAC hai chiều theo lược đồ `eve` của M5, có nonce chống trùng chữ ký. Mặc định
   tắt (2 cờ `EVE_ZALO_PERSONAL_ENABLED` + `EVE_ZALO_PERSONAL_ACCEPT_RISK`; từ v0.1.0 chỉ còn ô
   "Tôi hiểu rủi ro" mỗi lần bật, chủ quyết định 10/12/2026; từ v0.1.1 bỏ ô này khi bật kênh, giao diện tự gửi
   xác nhận, chủ quyết định 12/12/2026). Sidecar chỉ đọc
   tin chữ 1:1, chỉ gửi cho người đã nhắn trong 24 giờ, giãn cách và giới hạn tin/giờ, lưu đăng
   nhập mã hoá AES-256-GCM. Mã QR đăng nhập hiện trên giao diện web. Chọn HTTP ký HMAC thay vì
   MCP stdio (kế hoạch ban đầu) để sidecar chạy container riêng, nhất quán với webhook các kênh.

## Hệ quả

- Thêm bảng `channel_states` (migration `0006_channels`, nối sau `0005_learning` của M6).
- Thêm lệnh `eve channel list|enable|disable|pair|unpair|webhook|url|rotate-path` và API
  `/api/channels`.
- Định dạng payload của Zalo Bot viết theo tài liệu công khai, **[Chưa xác minh]** với bot thật;
  phải thử khi có token (EVE-069).
- Messenger chỉ trả lời trong cửa sổ 24 giờ sau tin của chủ (chính sách Meta).
- Eve trả lời qua API nền tảng sau khi đã trả 200 cho webhook, nên lỗi gửi chỉ ghi log/audit,
  không làm nền tảng gửi lại.
