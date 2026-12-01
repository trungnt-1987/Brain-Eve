# ADR 0012: Nhiều Brain tách biệt (lưu trữ, khoá, định tuyến)

- Trạng thái: Chấp nhận (26/11/2026), áp dụng ở PR 2b-1 (EVE-092); xem "Ghi chú triển khai 2b-1"
  ở cuối cho các điểm làm khác bản đề xuất
- Căn cứ: vòng 4 (25/11/2026, câu về Brain) và vòng 7 (26/11/2026, B1 đến B7) của chủ dự án;
  ISO/IEC 27001:2022 A.5.12 (phân loại thông tin), A.8.3 (hạn chế truy cập thông tin),
  A.8.13 (sao lưu), A.8.24 (mật mã), A.8.32 (quản lý thay đổi)

## Bối cảnh

Đến v0.0.x Eve One có một kho dữ liệu duy nhất: `data/eve.db` (mọi bảng), thư mục ghi chú
`data/brain/` và khoá chính `keys/master.key`. `AppState.build` tạo mỗi dịch vụ một lần với cùng
một `Database`.

Chủ dự án muốn nhiều "Brain" tách biệt hoàn toàn. Mỗi Brain có thư mục ghi chú, cơ sở dữ liệu và
khoá mã hoá riêng, và không Brain nào được thấy dữ liệu của Brain khác. Đăng nhập, PIN, động cơ AI
và cài đặt giao diện dùng chung. Mỗi bot kênh gắn cố định với một Brain. URL mang mã Brain để mỗi
tab mở một Brain khác nhau.

## Quyết định

### 1. Phân chia dữ liệu

| Thuộc lõi (`core.db`, dùng chung) | Thuộc từng Brain (`brain.db` riêng) |
|---|---|
| `users` (tài khoản, TOTP, PIN, bố cục và tuỳ chọn giao diện) | `conversations`, `chat_messages` |
| `auth_sessions` (phiên, khoá phiên) | `learned_memories`, `improvement_proposals`, `learning_evidence`, `learning_runs` |
| `audit_events`, thêm cột `brain_id` (B3) | `inbox_items`, `kanban_cards`, `scheduled_jobs`, `webhook_endpoints` |
| `push_subscriptions` (đăng ký theo thiết bị) | `projects`, `project_documents`, `project_chunks` |
| `secrets` loại lõi: khoá động cơ AI, khoá VAPID, khoá Brave | `channel_states`, `secrets` loại Brain: token bot, secret webhook, token MCP |
| `brains` (bảng mới: danh mục Brain) | `mcp_servers`, `plugin_states`, `tool_settings`, `tool_results` |

Mã plugin đã cài (`data/plugins/`) và danh sách thư mục cho công cụ tệp (`EVE_TOOLS_FILE_ROOTS`)
là cấu hình máy chủ, dùng chung. Mỗi Brain tự bật/tắt và duyệt plugin trong `plugin_states` của
mình.

Bảng `brains`: `id`, `label`, `position`, `is_default`, `paused`, `legacy_webhooks`, `created_at`,
`trashed_at` (2b-2 mới dùng). Mã Brain là 8 ký tự `[a-z0-9]` ngẫu nhiên (`secrets.choice`),
không đổi khi đổi tên. Thư mục Brain đặt theo mã, nên tên hiển thị không bao giờ đi vào đường dẫn
tệp.

### 2. Bố cục thư mục

```
data/
  core.db
  plugins/                      mã plugin (dùng chung)
  brains/<id>/
    brain.db
    vault/                      ghi chú (git), cũng chứa thư mục dự án
    engine-workspace/           thư mục làm việc của động cơ Claude Code cho Brain này
    logs/                       log stderr của máy chủ MCP
keys/
  master.key                    khoá lõi: TOTP và secret lõi
  brains/<id>.key               khoá riêng từng Brain (Fernet, cùng định dạng master.key)
backups/
```

Khoá nằm ngoài `data/`, nên một bản sao lưu dữ liệu không chứa khoá (giữ nguyên nguyên tắc ADR
0006). `SecretGuard` vẫn chặn công cụ đọc `data/` và `keys/`, nên công cụ tệp của Brain A không đọc
được thư mục của Brain B.

### 3. Dịch vụ theo Brain

`AppState` tách thành hai phần:

- `CoreState` (một bản): `settings`, `core_db`, `master_vault`, `audit`, `core_secrets`, `auth`,
  các bộ giới hạn tốc độ, `push`, `brains` (quản lý danh mục, tạo, đổi tên, sắp xếp, đặt mặc định).
- `BrainState` (mỗi Brain một bản): `id`, `db`, `vault` (khoá Brain), `secrets`, `brain` (kho ghi
  chú), `brain_context`, `chat`, `tooling`, `context_runtime`, `learning`, `improvements`, `jobs`,
  `channels`, `projects`. `audit` của Brain là `AuditLog` của lõi gắn sẵn `brain_id`. `EngineRegistry`
  tạo cho từng Brain, đọc khoá động cơ từ `core_secrets` và dùng `engine-workspace` của Brain đó.

`BrainState` cũng cho đọc `settings`, `auth`, `audit` và các bộ giới hạn của lõi, để mã route hiện
có (`state.chat`, `state.db`, `state.settings`) không phải đổi. Trong route thuộc Brain, `state.db`
luôn là `brain.db` của Brain đang mở; cần lõi thì dùng `state.core.db`.

`BrainManager` giữ các `BrainState` đang mở (tối đa `EVE_MAX_BRAINS`, mặc định 10, B7), bật và tắt
việc nền của từng Brain: lịch APScheduler, vòng tự học, dọn thùng rác dự án, lấy tin kênh, kết nối
MCP. Brain có `paused = true` (B6, nút "Tạm dừng Brain") vẫn mở được trên giao diện nhưng không chạy
việc nền, và webhook gửi tới Brain đó nhận 503 để bên gửi thử lại sau.

### 4. Định tuyến

| Loại | Đường dẫn mới | Ghi chú |
|---|---|---|
| API thuộc Brain | `/api/b/{id}/chat/...`, `/api/b/{id}/brain/...`, `/api/b/{id}/inbox/...` và các nhóm khác | Giao diện web luôn gửi kèm mã Brain |
| WebSocket trò chuyện | `/ws/b/{id}/chat` | |
| Dòng sự kiện Inbox | `/api/b/{id}/inbox/stream` | |
| Webhook vào | `/webhooks/b/{id}/in/{endpoint}` | |
| Webhook kênh | `/webhooks/b/{id}/ch/{channel}/{token}` | |
| API lõi | `/api/auth/*`, `/api/brains/*`, `/api/engines/*`, `/api/push/*`, `/api/health` | Không mang mã Brain |

Một ASGI middleware nhỏ (`BrainPathMiddleware`, nằm trong lớp bảo vệ Host/Origin/CSRF hiện có) kiểm
tra mã theo regex `^[a-z0-9]{8}$`, đổi `/api/b/{id}/x` thành `/api/x` và ghi mã vào `scope["state"]`.
Nhờ vậy route và 997 kiểm thử hiện có giữ nguyên đường dẫn. Dependency `get_state` trả `BrainState`
của mã đó. Mã sai định dạng, không tồn tại hoặc nằm trong thùng rác đều trả cùng một lỗi 404
`brain_not_found`. Đường dẫn API lõi đi kèm `/b/{id}` bị từ chối.

Đường dẫn không có mã Brain vẫn chạy và trỏ tới Brain mặc định, để CLI, `curl` trong tài liệu vận
hành và kiểm thử cũ không gãy. Webhook không có mã chỉ trỏ tới Brain có `legacy_webhooks = true` (Brain
tạo ra khi chuyển đổi), không đi theo Brain mặc định. Lý do: bên ngoài đã lưu URL cũ, và nếu
anh đổi Brain mặc định thì URL đó vẫn phải về đúng Brain cũ. Màn hình luôn hiện URL mới có mã.

Giao diện web: `request()` trong `web/src/api.ts` tự thêm `/b/{id}` cho các nhóm đường dẫn thuộc
Brain, nên các chỗ gọi API không phải sửa. URL trang là `/b/{id}/chat`, `/b/{id}/brain`, ...; `/chat`
chuyển tới Brain mặc định. Bộ chọn "Chọn bộ não" nằm ở thanh trên.

### 5. Secret và khoá

- `SecretSpec` có thêm trường `scope` (`core` hoặc `brain`). `/api/secrets` ghi secret `core` vào
  `core.db` (khoá chính) và secret `brain` vào `brain.db` của Brain đang mở (khoá Brain).
- Mỗi khoá Brain tạo bằng `init_master_key` với quyền 600, thư mục `keys/brains/` quyền 700.
- Cùng một bot không được gắn vào hai Brain. Khi lưu secret định danh của kênh (Telegram và Zalo
  Bot: `bot_token`; Zalo OA: `app_id`; Messenger: `app_secret`) hoặc khi bật kênh, `ChannelService`
  so giá trị đó với các Brain khác đang bật cùng kênh (so bằng `hmac.compare_digest`) và từ chối nếu
  trùng. Lý do: hai Brain cùng lấy tin một bot sẽ tranh nhau tin nhắn.
- Zalo cá nhân chạy qua một sidecar, nên chỉ một Brain được bật kênh này (bật ở Brain thứ hai bị từ
  chối, kèm tên Brain đang dùng).
- `eve keys rotate` có thêm `--brain <id>` và `--all`. Lệnh này mã hoá lại mọi cột đã mã hoá:
  `secrets`, TOTP, `mcp_servers.config`, `tool_results.ciphertext`. Hiện tại lệnh chưa mã hoá lại
  hai cột MCP, nên sau khi xoay khoá thì cấu hình MCP bên ngoài không giải mã được nữa. 2b-1 sửa
  lỗi này bằng một danh sách cột mã hoá dùng chung cho cả xoay khoá và chuyển đổi.

### 6. Migration

- Hai cây Alembic. Cây Brain giữ thư mục `eve/migrations/` hiện có. Cây lõi là thư mục mới
  `eve/migrations_core/`.
- Cây Brain thêm `0012_split_core`: xoá `users`, `auth_sessions`, `audit_events` và
  `push_subscriptions` khỏi `brain.db`, đồng thời bỏ khoá ngoại `conversations.user_id` và
  `projects.user_id` tới `users`. Hai cột này vẫn giữ giá trị.
- Cây lõi bắt đầu bằng `c0001_core`: tạo các bảng lõi, thêm `audit_events.brain_id` và tạo bảng
  `brains`.
- Brain mới chạy cây Brain tới head. M10 và M11 thêm bảng thuộc Brain từ `0013`, bảng lõi từ
  `c0002`.
- `eve db upgrade` nâng `core.db` và mọi `brain.db`; `eve db current` in phiên bản của từng tệp.

### 7. Chuyển dữ liệu cũ sang "Brain chính"

Máy chủ tự tách một lần, lần đầu bản mới khởi động trên dữ liệu cũ (còn `eve.db`). `eve db
upgrade` (container chạy trước `eve serve`) và `eve serve` gọi việc tách trước khi mở dữ liệu; các
lệnh khác chỉ từ chối và nhắc khởi động Eve. Ban đầu ADR này chọn lệnh riêng `eve brains split`
(có `--dry-run`); ngày 27/11 anh chọn bỏ lệnh đó để máy chủ tự tách (vẫn sao lưu trước) và bỏ các
lớp kiểm tra sau khi chép (bảng tính năng tự thêm 2b-1, mục S1 và S2).

1. Điều kiện trước: không tiến trình nào khác đang mở `eve.db`, không có lần tách khác đang chạy,
   `eve.db` ở phiên bản tới `0011_chat_list`, có khoá chính, `data/brains/` còn trống, và còn trống
   ít nhất 1 GB (`EVE_BRAIN_MIN_FREE_MB`) cộng ba lần dung lượng `eve.db` và
   dung lượng thư mục ghi chú (bản sao lưu, bản chép `brain.db` và `core.db` tạm). Thiếu điều kiện
   nào thì dừng, chưa ghi gì.
2. Tạo bản sao lưu đầy đủ trước (bắt buộc, dừng nếu sao lưu hoặc kiểm tra bản sao lưu lỗi).
3. Làm mọi việc trong `data/.split-tmp/`:
   - chép `eve.db` thành `brains/<id>/brain.db` bằng API sao lưu của SQLite;
   - tạo `core.db`, rồi chép sang đó `users`, `auth_sessions`, `audit_events` (`brain_id` để trống,
     nghĩa là "trước khi tách"), `push_subscriptions` và secret lõi (giữ nguyên bản mã hoá vì cùng
     khoá chính);
   - chạy `0012_split_core` trên `brain.db` và xoá secret lõi khỏi đó;
   - tạo `keys/brains/<id>.key`, rồi giải mã bằng khoá chính và mã hoá lại bằng khoá Brain các
     secret Brain, cấu hình MCP và kết quả công cụ;
   - ghi Brain "Brain chính" (`is_default`, `legacy_webhooks`) vào `core.db`.
4. Đổi tên vào vị trí cuối:
   - `data/brain/` thành `data/brains/<id>/vault/` (cùng ổ đĩa nên là thao tác đổi tên);
   - `eve.db` thành `eve.db.truoc-tach`. Tệp này không tự xoá; anh tự xoá sau khi đã dùng ổn.
5. Chạy lại được. Điểm chốt là lúc `core.db` tạm được đổi tên vào chỗ (`os.replace`, một thao tác).
   Lỗi trước điểm đó: dọn `.split-tmp/`, khoá Brain mới và bản sao lưu của lần đó (để máy chủ khởi
   động lại liên tục không làm đầy thư mục sao lưu); `eve.db` và thư mục ghi chú chưa bị đụng tới;
   máy chủ thoát mã 78 và lần khởi động sau làm lại từ đầu. Lỗi sau điểm đó: lần khởi động sau chỉ
   làm nốt bước 4. Không còn `eve.db` thì không có gì để tách.

Nếu `EVE_BRAIN_DIR` trỏ ra ngoài `data/`, máy chủ không di chuyển thư mục ghi chú mà ghi đường dẫn
đó cho "Brain chính".

Rollback: dừng Eve, xoá `core.db`, `brains/` và `keys/brains/`, đổi `eve.db.truoc-tach` về
`eve.db`, chuyển `vault/` về `data/brain/`, rồi chạy bản cũ (bản mới sẽ tách lại). Nếu không chắc
thì khôi phục từ bản sao lưu ở bước 2. Ảnh chụp VM trước khi cập nhật vẫn là đường lui chắc nhất.

### 7b. Sao lưu

Định dạng lưu trữ nâng lên `FORMAT_VERSION = 2`, gồm `core/core.db`, `brains/<id>/brain.db`,
`brains/<id>/vault/` và `manifest.json` liệt kê từng Brain. `restore_test` đọc được cả bản 1 và 2.
Một lần `eve backup create` sao lưu lõi và mọi Brain. Lịch và đích sao lưu riêng cho từng Brain
nằm trong M11 (EVE-106).

## Hệ quả

- Tích cực: dữ liệu và khoá tách hẳn theo Brain. Xoá, xuất hay mở Brain (2b-2) chỉ đụng một thư
  mục và một khoá. Các route hiện có gần như không đổi.
- Chi phí: tối đa 10 bộ lịch và 10 vòng tự học; mỗi Brain bật máy chủ MCP của riêng nó. Brain tạm
  dừng không tốn tài nguyên nền.
- Quy tắc cho mã mới (M10, M11 và các PR sau):
  1. Bảng mới mặc định thuộc Brain (cây `eve/migrations/`). Chỉ dữ liệu tài khoản, thiết bị hoặc
     cấu hình máy chủ mới vào lõi.
  2. Route mới mặc định thuộc Brain. Thêm nhóm API lõi phải ghi vào danh sách lõi của
     `BrainPathMiddleware`.
  3. Không giữ `Database`, `SecretStore` hay `BrainStore` ở biến cấp module; luôn lấy từ `state`.
  4. Việc nền mới đăng ký qua `BrainState.start()` và `BrainState.stop()`, để chạy theo từng Brain
     và dừng khi tạm dừng Brain.
  5. Cột mới có mã hoá phải thêm vào danh sách cột mã hoá, để xoay khoá và chuyển đổi xử lý được.
- Ngoài phạm vi 2b-1 (thuộc 2b-2): xoá Brain (thùng rác 30 ngày + TOTP), xuất và nhập zip, mở thư
  mục có sẵn trên máy chủ.

## Ghi chú triển khai 2b-1 (26/11/2026)

- Kiểm tra trùng bot nằm ở `ChannelService` (mỗi Brain gọi sang các Brain khác qua `peers`) thay vì
  `BrainManager`, vì chỉ kênh biết secret nào định danh bot của nó.
- Bản sao lưu bắt buộc của bước 2 dùng định dạng 1 (bố cục cũ); sau khi tách, `eve backup create`
  dùng định dạng 2.
- 27/11, theo lựa chọn S1 và S2 của anh: bỏ lệnh `eve brains split` và `--dry-run`, và các so khớp
  sau khi chép (số dòng từng bảng, mở thử mọi token, `integrity_check`, khoá ngoại, chỉ mục FTS5).
  Giữ lại: điều kiện trước, sao lưu và kiểm tra bản sao lưu, làm trong `.split-tmp/` rồi mới đổi
  tên, giữ `eve.db.truoc-tach`. Rà soát bảo mật cùng ngày đề nghị giữ hai chốt không tốn gì khi
  chạy bình thường: từ chối khi `eve.db` còn đang mở (bản cũ còn chạy thì mọi thứ nó ghi sau lúc
  chép sẽ mất) và khoá tệp `data/.split.lock` (hai lần tách cùng lúc có thể xoá khoá Brain của
  nhau). Lỗi CSDL bất ngờ được ghi vào báo cáo, máy chủ vẫn thoát mã 78.
- Sau khi mã hoá lại, `brain.db` được `VACUUM` để bảng và dòng đã chuyển sang lõi (tài khoản,
  phiên, nhật ký, secret lõi) không còn trong trang trống của tệp, vì 2b-2 có thể xuất riêng thư
  mục Brain (rà soát bảo mật 26/11, L1). Có kiểm thử dò chuỗi trong tệp.
- Brain tạm dừng trả 503 kèm `Retry-After: 300` cho webhook vào và webhook kênh, nhưng chỉ sau khi
  đường dẫn, token hoặc chữ ký đã đúng (sai vẫn là 401, nên 503 không lộ gì với người lạ) và trước
  khi ghi nhận tin, nên lần gửi lại sau khi chạy lại vẫn được nhận. Sidecar Zalo cá nhân không gửi
  lại, nên tin Zalo cá nhân đến lúc tạm dừng bị bỏ (có ghi log).
- `EVE_MCP_OAUTH_REDIRECT_URL` là một địa chỉ chung cho mọi Brain: trang nhận mã tìm Brain đang chờ
  đúng `state` (ngẫu nhiên, dùng một lần) rồi giao mã cho Brain đó.
- `EVE_BRAIN_IMPORT_MAX_MB` và giới hạn 32 MB mỗi phần (B5) dành cho nhập zip ở 2b-2.

## Ghi chú triển khai 2b-2 (27/11/2026)

Theo câu trả lời vòng 8 (X1-X5, Z1-Z4, M1-M3, 27/11):

- **Xoá vào Thùng rác.** `POST /api/brains/{id}/trash` cần mã TOTP và từ chối Brain mặc định
  (`brain_is_default`, kiểm tra trước khi dùng mã). Brain bị đóng, dòng trong `brains` giữ
  `trashed_at`; `GET /api/brains/{id}/ties` liệt kê những gì sẽ dừng. Khôi phục
  (`POST /api/brains/trash/{id}/restore`) không cần TOTP, trả Brain về trạng thái tạm dừng, cuối
  danh sách, đổi tên thành "tên (2)" nếu trùng, từ chối khi đã đủ `EVE_MAX_BRAINS`. Thùng rác không
  tính vào giới hạn. `purge_loop` của `BrainManager` xoá Brain quá 30 ngày mỗi 6 giờ; xoá vĩnh viễn
  ngay cần TOTP. Xoá vĩnh viễn gỡ `brains/<id>/` và `keys/brains/<id>.key`, không đụng tới thư mục
  ghi chú mở tại chỗ (M3).
- **Xuất.** "Chỉ tri thức" là `.zip` có `eve-brain.json`, `vault/` (chỉ các loại tệp trong
  `bundle.ALLOWED`, không tệp ẩn, không thư mục dự án đã xoá), `projects.json`, `learned.json`.
  "Toàn bộ" thêm `brain.db` (bản chép, đã xoá bảng `secrets`, `tool_results`, `mcp_servers`, dữ
  liệu ghép kênh, rồi `VACUUM`) và `mcp_servers.json` (không có giá trị env/header), luôn được bọc
  thành `.eve-brain` bằng mật khẩu (`brains/sealed.py`: scrypt n=2^17, AES-256-GCM theo khối 1 MiB,
  nonce gồm số thứ tự và cờ khối cuối, phần đầu tệp là dữ liệu liên kết). Xuất "Toàn bộ" cần TOTP.
  Mỗi lúc một lần xuất; tệp giữ 30 phút.
- **Nhập.** Tải theo phần 32 MB (`PUT /api/brains/imports/{id}?offset=`; lệch vị trí trả 409 kèm số
  byte đã nhận để tải tiếp), tối đa hai lần tải dở cùng lúc. Sai mật khẩu tệp "Toàn bộ" thì tệp đã tải được giữ để thử lại (tối đa 5 lần, `PASSWORD_TRIES`), sau đó bị xoá. Mọi tên trong zip được kiểm tra trước
  khi ghi (zip-slip, liên kết, thiết bị, zip có mật khẩu, nén quá 200 lần, quá 200 000 mục, quá 4 lần
  `EVE_BRAIN_IMPORT_MAX_MB` sau khi giải nén). Zip không có `eve-brain.json` được đọc như thư mục
  Markdown (bỏ thư mục gốc chung, cần ít nhất một `.md`). Brain mới dựng trong
  `brains/.import-<id>/` rồi mới đổi tên vào chỗ, có khoá riêng mới. CSDL nhập vào được nâng
  migration, tắt plugin, công việc định kỳ (xoá `next_run_at`), webhook vào, kênh (mã đường dẫn
  mới), xoá cấu hình công cụ, đưa 3 thông số Tự học về mặc định (giữ công tắc Tạm dừng, M9 PR8b);
  máy chủ MCP nhập ở trạng thái tắt, mức chỉ đọc. Mục nhập từ Hộp thư cũ
  đánh dấu không tin cậy. Sau khi nhập, Hộp thư của Brain mới có thông báo liệt kê các mục đã tắt kèm
  liên kết bật lại (ghi chú của anh ở Z4).
- **Rà soát bảo mật độc lập (27/11).** Tệp nhập là dữ liệu bên ngoài (ISO 27001 A.8.7):
  - H1: trigger trong `brain.db` chạy theo lệnh của Eve và bật lại những gì vừa tắt, tới mức chạy
    lệnh qua máy chủ MCP stdio. Nay `brains/dbcheck.py` mở CSDL chỉ đọc với
    `trusted_schema=OFF`, chạy `integrity_check` và so cấu trúc (bảng theo cột, trigger/view/bảng
    ảo theo SQL, chỉ mục) với CSDL dựng mới bằng migration ở đúng revision của tệp, trước và sau
    khi nâng migration. Máy chủ MCP stdio không được xuất hay nhập; URL MCP xuất ra bỏ query,
    fragment, user:pass; Brain nhập "Toàn bộ" ở trạng thái tạm dừng.
  - H2: giá trị sau này thành đường dẫn tệp (`projects.folder`, `project_documents.stored_name`,
    `note_path`, `learned_memories.path`, `improvement_proposals.target_path`) phải đúng dạng API
    ghi; `delete_document` và thư mục tệp dự án tự kiểm tra lần nữa.
  - M1: thư mục mở tại chỗ dùng kho git tách riêng (`brains/<id>/vault.git`, `--git-dir` và
    `--work-tree`), git chạy với `core.fsmonitor=false` và không đọc cấu hình global. Sao lưu và
    kiểm tra khôi phục có `vault.git`. Tệp đánh dấu `brains/<id>/opened-folder` giữ quy tắc này cả
    khi `vault.git` bị mất (Eve tạo lịch sử mới, không quay về `.git` của thư mục). Mở Brain kiểm
    tra đường dẫn thư mục chưa bị thay bằng liên kết; Brain không đạt thì vào Thùng rác (Brain
    khác nhận vai mặc định nếu cần), khôi phục lỗi thì giữ nguyên ngày vào Thùng rác.
  - Lượt rà soát mã thứ hai (27/11): so cấu trúc CSDL cả DEFAULT, khoá ngoại, CHECK, COLLATE,
    STRICT, WITHOUT ROWID và chỉ mục (cột, UNIQUE, WHERE); zip có tên dạng `./a.md` hay `a//b.md`
    đọc đúng.
  - M2: phần đầu tệp `.eve-brain` không được đòi chi phí scrypt cao hơn mức Eve ghi; mỗi lúc một
    lần dẫn khoá.
  - Thấp: một khoá chung cho xoá vĩnh viễn, khôi phục và mở thư mục; dọn tệp tạm không xoá thư mục
    làm việc của việc đang chạy; kiểm tra mật khẩu trước khi dùng mã TOTP; kiểm toán thêm tải tệp
    xuất, bắt đầu tải lên và lần mở thư mục bị từ chối.
- **Mở thư mục.** `EVE_BRAIN_OPEN_ROOTS` do máy chủ đặt; trình duyệt chỉ gửi số thứ tự gốc và đường
  dẫn tương đối, không bao giờ thấy đường dẫn máy chủ. Từ chối thư mục ẩn, `..`, liên kết, thư mục
  đã là (hoặc nằm trong, hoặc chứa) ghi chú của Brain khác kể cả trong Thùng rác, và thư mục chứa dữ
  liệu, khoá, bản sao lưu của Eve.
- Tệp tạm của xuất/nhập ở `data/.brain-io/`; nginx cho phép thân yêu cầu 33 MB và tắt đệm chỉ ở hai
  đường dẫn tải phần lên và tải tệp xuất về.
