# ADR 0007: Việc nền: nhắc hẹn, Kanban, Hộp thư, thông báo đẩy và webhook

- Trạng thái: Chấp nhận (18/11/2026)
- Căn cứ: EVE-037..EVE-040 (mốc M5)
- Ghi chú đánh số: 0006 để dành cho nhánh MCP Hub (M3). Nếu khi gộp bị trùng số thì đổi số
  tệp này, nội dung giữ nguyên.

## Bối cảnh

Eve cần nhắc việc đúng giờ Việt Nam, chạy tác vụ định kỳ (ví dụ "8 giờ sáng thứ Hai tóm tắt
việc tuần"), có bảng Kanban cho công việc của chủ, một Hộp thư gom mọi kết quả, báo cho chủ
ngay cả khi tab đã đóng, và nhận sự kiện từ hệ thống khác (Grafana, Synology, GitHub…) mà không
bị giả mạo (rủi ro R12).

## Quyết định

1. **APScheduler 3.11 (MIT), job store trong bộ nhớ, CSDL là nguồn sự thật.** Bảng
   `scheduled_jobs` lưu lịch; lúc khởi động Eve nạp lại các job đang bật vào APScheduler. Không
   dùng SQLAlchemyJobStore để tránh hai bản trạng thái lệch nhau và tránh pickle trong CSDL.
   `coalesce=True`, `max_instances=1`; trễ cho phép 24 giờ với nhắc một lần, 1 giờ với job lặp
   (máy chủ tắt ngắn vẫn nhắc bù một lần, tắt lâu thì bỏ qua thay vì dồn hàng loạt).
2. **Múi giờ mặc định `Asia/Ho_Chi_Minh`** (`EVE_TIMEZONE`), lưu thời điểm theo UTC. Cài thêm
   gói `tzdata` để image slim không thiếu dữ liệu múi giờ.
3. **Cron chuẩn 5 trường, Chủ nhật = 0 hoặc 7.** APScheduler đánh số thứ Hai = 0, nên Eve đổi
   trường thứ sang tên ngày (`mon`, `tue`…) trước khi đưa vào. Thiếu bước này `0 8 * * 1` sẽ
   chạy nhầm vào thứ Ba.
4. **Hai hành động:** `remind` (đưa nội dung vào Hộp thư) và `prompt` (hỏi engine AI, đưa câu
   trả lời vào Hộp thư). Prompt định kỳ **không có công cụ**, nên không thể tự hành động. Khoảng
   lặp tối thiểu 5 phút để tránh tốn tiền API khi đặt nhầm.
5. **Kanban 4 cột cố định** (Chờ xử lý, Cần làm, Đang làm, Xong), mỗi thẻ có `version`; sửa
   bằng version cũ trả 409 để hai tab không ghi đè nhau.
6. **Hộp thư** là nơi duy nhất nhận kết quả. Mục đến từ bên ngoài có cờ `untrusted` và giao
   diện ghi rõ "dữ liệu bên ngoài, chưa kiểm chứng", để các tính năng sau (đưa mục cho AI xử lý)
   coi nó là dữ liệu, không phải lệnh (chống prompt injection, R31).
7. **Cập nhật trực tiếp bằng Server-Sent Events** (`/api/inbox/stream`), không thêm vào
   `/ws/chat` để không đụng mã chat. Luồng tự đóng sau 5 phút; trình duyệt chỉ nối lại khi tab
   đang hiện, nên một tab bị quên không giữ phiên sống mãi.
8. **Thông báo đẩy Web Push (RFC 8030/8291/8292) tự viết trên thư viện `cryptography`**, không
   thêm gói `pywebpush` (giấy phép MPL-2.0, kéo theo nhiều phụ thuộc). Nội dung mã hoá đầu cuối
   nên dịch vụ đẩy của hãng trình duyệt chỉ thấy bản mã. Khoá VAPID P-256 sinh lần đầu và cất
   trong kho bí mật Fernet. Eve chỉ gọi tới máy chủ đẩy trong danh sách cho phép
   (`EVE_PUSH_ALLOWED_HOSTS`) để chống SSRF. Mặc định thông báo chỉ hiện tiêu đề; mục không tin
   cậy chỉ hiện "Eve: có thông báo mới".
9. **Webhook vào ký HMAC-SHA256**, mỗi webhook một khoá 256 bit trong kho bí mật, đường dẫn là
   id ngẫu nhiên 128 bit. Kiểu `eve`: ký `timestamp + "." + body`, lệch quá 5 phút bị từ chối,
   mỗi chữ ký chỉ dùng một lần. Kiểu `github`: tương thích `X-Hub-Signature-256`, chống gửi lại
   bằng `X-GitHub-Delivery`. Id sai, webhook tắt và chữ ký sai đều nhận cùng một lỗi 401; so
   sánh thời gian hằng; giới hạn 64 KB/lần và 60 lần/phút; ghi audit mọi lần nhận. Đường dẫn
   `/webhooks/in/` được miễn kiểm Origin (máy chủ khác không có Origin) nhưng vẫn qua kiểm Host.

## Hệ quả

- Chỉ một tiến trình Eve được chạy bộ lập lịch (`EVE_JOBS_SCHEDULER_ENABLED`). v0 chạy một
  worker nên đúng mặc định; khi chạy nhiều worker phải tắt ở các worker còn lại.
- Thông báo đẩy cần HTTPS (hoặc `localhost`). VM thử nghiệm qua `http://<IP>` sẽ không bật được
  thông báo đẩy, nhưng Hộp thư trực tiếp vẫn chạy. Thông báo đẩy dùng được khi có Cloudflare
  Tunnel (EVE-052).
- Safari yêu cầu `EVE_PUSH_SUBJECT` (ví dụ `mailto:<email của anh>`).
- Bộ nhớ chống gửi lại nằm trong RAM: khởi động lại Eve trong 5 phút thì một chữ ký cũ có thể
  được nhận lại một lần. Chấp nhận ở v0 (R30 còn lại thấp).
- Migration `0004_jobs` nối sau `0002_chat`; số `0003` dành cho M3. Nhánh gộp sau đổi
  `down_revision` thành head của nhánh kia.
