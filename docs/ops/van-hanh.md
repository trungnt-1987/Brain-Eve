# Sổ tay vận hành Eve (v0.0.0)

| Thuộc tính | Giá trị |
|---|---|
| Đối tượng | Chủ dự án, người vận hành máy chủ Eve |
| Kiểm soát ISO/IEC 27001:2022 | A.5.37 Quy trình vận hành, A.8.13 Sao lưu, A.8.15–8.16 Nhật ký và giám sát, A.8.32 Quản lý thay đổi, A.5.24–5.26 Xử lý sự cố |
| Giả định | Chạy bằng Docker Compose theo [huong-dan-trien-khai.md](../deploy/huong-dan-trien-khai.md), repo ở `/opt/brain-eve`, lệnh chạy trong `/opt/brain-eve/deploy` |

## 1. Bản đồ tài liệu

| Việc | Tài liệu |
|---|---|
| Cài đặt lần đầu, cấu hình `.env`, systemd | [deploy/huong-dan-trien-khai.md](../deploy/huong-dan-trien-khai.md) |
| Đưa webhook ra internet (Cloudflare Tunnel) | [deploy/cloudflare-tunnel.md](../deploy/cloudflare-tunnel.md) |
| Khoá chủ và sao lưu khoá | [security/khoa-chu-va-sao-luu.md](../security/khoa-chu-va-sao-luu.md) |
| Sao lưu, đẩy ngoài site, khôi phục | [sao-luu-khoi-phuc.md](sao-luu-khoi-phuc.md) |
| Tự học, đề xuất cải tiến | [tu-hoc.md](tu-hoc.md) |
| Trình cập nhật trên máy chủ, trang Cài đặt > Hệ thống > Cập nhật | [trinh-cap-nhat.md](trinh-cap-nhat.md) |
| Ký tag phát hành bằng khoá SSH (để dùng nút "Cập nhật ngay") | [ky-tag-phat-hanh.md](ky-tag-phat-hanh.md) |
| Models (Claude, OpenAI, Gemini, Ollama) | [models/huong-dan-models.md](../models/huong-dan-models.md) |
| Công cụ, plugin, máy chủ MCP | [tools/huong-dan-cong-cu.md](../tools/huong-dan-cong-cu.md) |
| Nhắc hẹn, Kanban, Hộp thư, webhook | [jobs/huong-dan-nhac-hen-kanban-webhook.md](../jobs/huong-dan-nhac-hen-kanban-webhook.md) |
| Kênh Telegram, Zalo, Messenger | [channels/huong-dan-kenh.md](../channels/huong-dan-kenh.md), [channels/zalo-ca-nhan.md](../channels/zalo-ca-nhan.md) |
| Phát hành, kiểm thử chấp nhận | [release/v0.0.0.md](../release/v0.0.0.md) |

## 2. Việc định kỳ

| Tần suất | Việc | Lệnh / nơi xem | Đạt khi |
|---|---|---|---|
| Hằng ngày (tự động) | Sao lưu | `eve-backup.timer` | `journalctl -u eve-backup --since -1d` không có lỗi |
| Hằng tuần | Trạng thái container | `docker compose ps` | `eve-server`, `eve-web` đều `healthy` |
| Hằng tuần | Lỗi trong log | `docker compose logs --since 168h eve-server \| grep '"level": "ERROR"'` | Không có, hoặc đã hiểu nguyên nhân |
| Hằng tuần | Đăng nhập lạ | Web: Cài đặt > Tài khoản và bảo mật > Nhật ký bảo mật, Loại "Đăng nhập", 7 ngày, để bật "Chỉ sự kiện quan trọng"; chú ý dòng "Đăng nhập trên thiết bị lạ" (hoặc `docker compose logs --since 168h eve-server \| grep auth.login`); xem cả danh sách Thiết bị đang đăng nhập | Chỉ có lần đăng nhập của anh, không có thiết bị lạ |
| Hằng tuần | Bản cập nhật phụ thuộc | PR của Dependabot trên GitHub | Đã merge hoặc có lý do hoãn |
| Hằng tháng (tự động) | Kiểm tra khôi phục | `eve-restore-test.timer` | `OK`; ghi bằng chứng theo [sao-luu-khoi-phuc.md](sao-luu-khoi-phuc.md) mục 6 |
| Hằng tháng | Cập nhật Ubuntu trên VM | `sudo apt update && sudo apt upgrade` | Khởi động lại nếu có kernel mới |
| Hằng tháng | Dọn evidence tự học | `docker compose exec -T eve-server eve learn prune` | Lệnh chạy xong |
| 6 tháng | Xoay khoá chủ | Mục 4.2 | Đăng nhập, chat bình thường sau khi xoay |
| 6 tháng | Rà sổ rủi ro, sổ tài sản | `docs/isms/` | Có PR cập nhật |
| Sau mỗi lần cập nhật | Kiểm thử bảo mật hồi quy | `bash tests/security/eve062-vm-check.sh` | Mọi dòng `[DAT]`, dòng cuối `KET QUA: N dat, 0 loi` |

## 3. Giám sát

| Tín hiệu | Cách lấy | Ghi chú |
|---|---|---|
| Sống/chết | `curl -s http://127.0.0.1:8080/api/health` (nếu `.env` đặt `EVE_WEB_BIND`, thay `127.0.0.1` bằng địa chỉ đó, ví dụ `192.168.116.15`) | Trả `{"status":"ok","version":"..."}`; không lộ cấu hình |
| Tài liệu API cho người phát triển | Mặc định tắt. Thêm `EVE_API_DOCS=true` vào `deploy/.env` rồi khởi động lại `eve-server` | Khi bật, `/api/docs` và `/api/openapi.json` mở cho mọi người tới được cổng web, không cần đăng nhập; khi tắt cả hai trả 404 |
| Healthcheck Docker | `docker inspect --format '{{.State.Health.Status}}' eve-eve-server-1` | Có thể nối vào Grafana/Prometheus (blackbox exporter) sau |
| Log ứng dụng | `docker compose logs -f eve-server` | JSON một dòng mỗi sự kiện; không chứa nội dung chat, mật khẩu, token. Mỗi dịch vụ giữ tối đa 30 MB gần nhất (3 tệp 10 MB), phần cũ hơn tự xoá |
| Nhật ký kiểm toán | Bảng `audit_events` (sao lưu cùng CSDL), đồng thời in ra log với logger `eve.audit` | Đăng nhập, đổi bí mật, gọi công cụ, kênh, webhook |
| Hộp cát | `docker inspect --format '{{.State.Health.Status}}' eve-eve-sandbox-1`; trong giao diện: Cài đặt > Công cụ (dòng **Hộp cát**) | Chỉ chủ xem được trên giao diện. `unhealthy` thì tập lệnh của kỹ năng và kiểm tra bảo mật mã nguồn không chạy, phần còn lại của Eve vẫn chạy |

## 4. Thao tác thường gặp

### 4.1. Tài khoản

| Việc | Lệnh |
|---|---|
| Đổi mật khẩu khi còn nhớ mật khẩu cũ | Web: Cài đặt > Tài khoản và bảo mật > Mật khẩu > Đổi mật khẩu (cần mật khẩu hiện tại và mã 2 lớp; mọi thiết bị khác bị đăng xuất) |
| Xem và đăng xuất thiết bị | Web: Cài đặt > Tài khoản và bảo mật > Thiết bị đang đăng nhập > Đăng xuất > xác nhận (thiết bị đăng nhập sau máy đang dùng cần thêm mã 2 lớp). Mất ứng dụng xác thực: `eve owner reset-totp`. Tối đa 5 thiết bị cùng lúc (`EVE_SESSION_MAX_PER_USER` trong `.env`); đăng nhập máy thứ 6 thì máy đăng nhập lâu nhất tự bị đăng xuất |
| Xem, tải nhật ký bảo mật (90 ngày) | Web: Cài đặt > Tài khoản và bảo mật > Nhật ký bảo mật (trang hiện tối đa 30 sự kiện mới nhất) > Tải CSV để có đủ. Cũ hơn 90 ngày: bảng `audit_events` trong bản sao lưu |
| Mở khoá tài khoản | `docker compose run --rm eve-server eve owner unlock <user>` |
| Đổi mật khẩu (đăng xuất mọi phiên) | `docker compose run --rm eve-server eve owner reset-password <user>` |
| Cấp lại TOTP (mất điện thoại) | `docker compose run --rm eve-server eve owner reset-totp <user>` |

### 4.2. Khoá chủ và bí mật

> **Cảnh báo:** xoay khoá chủ ghi lại mọi bí mật. Sao lưu `volumes/keys` và `volumes/data` trước.
> Sau khi xoay, sao lưu **khoá mới** ra nơi ngoại tuyến ngay; khoá cũ không giải mã được bản sao
> lưu mới.

```bash
docker compose run --rm eve-server eve keys rotate                # khoá chính (lõi: tài khoản, khoá Models)
docker compose run --rm eve-server eve keys rotate --brain <ID>   # khoá của một Brain; --all: mọi khoá
docker compose run --rm eve-server eve secret list          # chỉ in tên, không in giá trị
docker compose run --rm eve-server eve secret set models.anthropic.api_key   # nhập ẩn
```

### 4.3. Kênh nhắn tin

```bash
docker compose run --rm eve-server eve channel list                  # kênh của Brain mặc định
docker compose run --rm eve-server eve channel list --brain <ID>     # kênh của một Brain khác
docker compose run --rm eve-server eve channel unpair telegram   # gỡ ngay tài khoản đã ghép
```

### 4.4. Bộ não: xoá, xuất, nhập, mở thư mục (M9 PR 2b-2)

Mọi việc dưới đây làm ở **Cài đặt > Hệ thống > Bộ não** (`/settings/brains`).

| Việc | Cách làm | Ghi chú |
|---|---|---|
| Xoá một Brain | Nút **Xoá** trên dòng Brain, đọc danh sách những gì sẽ dừng, nhập mã TOTP | Không xoá được Brain mặc định (đặt Brain khác làm mặc định trước). Brain vào **Thùng rác** 30 ngày, không tính vào `EVE_MAX_BRAINS` |
| Khôi phục | **Thùng rác** > **Khôi phục** (không cần TOTP) | Brain trở lại ở trạng thái **tạm dừng**; từ chối khi đã đủ `EVE_MAX_BRAINS` |
| Xoá vĩnh viễn ngay | **Thùng rác** > **Xoá vĩnh viễn ngay** + mã TOTP | Xoá `brains/<ID>/` và `keys/brains/<ID>.key`. Máy chủ tự xoá Brain quá 30 ngày (kiểm tra mỗi 6 giờ) |
| Xuất "Chỉ tri thức" | **Xuất** > **Chỉ tri thức** | Tệp `.zip`: ghi chú (Markdown, ảnh, âm thanh, video, tài liệu), kỹ năng kèm script và tệp tham khảo, Eve đã học, Dự án. Mục không đi theo (tệp ẩn, chương trình, loại tệp lạ) được đếm và liệt kê ở hộp Xuất. Không có CSDL, không có secret |
| Xuất "Toàn bộ" | **Xuất** > **Toàn bộ** + mã TOTP + mật khẩu tệp (ít nhất 12 ký tự) | Tệp `.eve-brain` mã hoá AES-256-GCM, khoá dẫn từ mật khẩu bằng scrypt. Không có secret, token bot, giá trị header MCP. Máy chủ MCP chạy lệnh (stdio) không được xuất. **Quên mật khẩu thì không mở lại được** |
| Nhập Brain | **Nhập Brain**, chọn tệp `.zip` (của Eve hoặc thư mục Markdown như Obsidian) hoặc `.eve-brain` | Luôn tạo Brain **mới**. Tối đa `EVE_BRAIN_IMPORT_MAX_MB` (mặc định 2048), tải theo phần 32 MB; mất mạng thì Eve tự gửi lại phần đó, vẫn lỗi thì bấm **Tải tiếp**. Tệp "Toàn bộ" cho nhập lại mật khẩu 5 lần, sau đó phải tải tệp lên lại; CSDL trong tệp phải đúng cấu trúc Eve tạo ra (không trigger, view, bảng hay cột lạ), không thì bị từ chối. Bỏ qua tệp ẩn (`.obsidian`, `.git`), chương trình, script ngoài thư mục `skills/`; kỹ năng có kèm tệp mã nhập về ở trạng thái tắt |
| Mở thư mục | **Mở thư mục**, chọn thư mục con của `EVE_BRAIN_OPEN_ROOTS` | Ghi chú dùng tại chỗ (sửa trong Eve hay Obsidian/Syncthing đều thấy nhau). Xoá Brain này **giữ nguyên** thư mục |

Sau khi nhập, Brain mới **tắt sẵn** plugin, máy chủ MCP, công việc định kỳ, nhắc hẹn, việc lặp, webhook
vào và kênh nhắn tin; Auto của trợ lý, mục tiêu đang làm, mục tiêu phòng ban cùng việc dở của Team cũng dừng; Brain nhập từ tệp "Toàn bộ" còn ở trạng thái **tạm dừng** (bấm **Chạy lại** khi đã
xem xong). Máy chủ MCP chạy lệnh (stdio) không bao giờ được nhập từ tệp. Eve gửi một thông báo vào Hộp thư của Brain đó, liệt kê từng mục kèm liên kết tới
màn hình để bật lại. Anh xem lại từng mục rồi mới bật.

**Bật "Mở thư mục" trên Docker** (mặc định tắt):

1. Trên VM tạo thư mục và cấp quyền cho người dùng của container (uid 10001):
   `sudo mkdir -p /srv/ghi-chu && sudo chown -R 10001:10001 /srv/ghi-chu`
2. Trong `deploy/docker-compose.yml`, bỏ dấu `#` ở dòng `- /srv/ghi-chu:/srv/ghi-chu` của
   `eve-server`; trong `deploy/.env` thêm `EVE_BRAIN_OPEN_ROOTS=/srv/ghi-chu`.
3. `docker compose up -d eve-server`, rồi kiểm tra: `docker compose exec eve-server ls /srv/ghi-chu`.

> **Lưu ý:** Lịch sử thay đổi (git) của thư mục mở tại chỗ nằm ở `data/brains/<ID>/vault.git/`,
> không nằm trong thư mục: Eve không tạo, không đọc `.git` có sẵn trong đó (cấu hình git lạ có thể
> chạy lệnh). Bản sao lưu của Eve có cả ghi chú trong thư mục đó và `vault.git`. Nếu thư mục bị
> thay bằng liên kết (symlink) hoặc bị chuyển đi, lần khởi động sau Eve đưa Brain đó vào **Thùng
> rác** (nhật ký `brain.folder_refused`); khôi phục chỉ được khi thư mục về lại đúng chỗ. Brain đang ở Thùng rác không có trong bản sao lưu
> mới (dữ liệu vẫn nằm trên đĩa tới khi bị xoá vĩnh viễn).

Tệp xuất nằm tạm trong `data/.brain-io/exports/` và tự xoá sau 30 phút; phần tải lên dở dang tự
xoá sau 24 giờ. Nhật ký kiểm toán ghi `brain.trash`, `brain.restore`, `brain.purge`,
`brain.export`, `brain.export_download`, `brain.import_upload`, `brain.import`,
`brain.open_folder` (kể cả lần bị từ chối, kết quả `denied`).

### 4.5. Hộp cát eve-sandbox (v0.0.3 2F)

Container `eve-sandbox` chạy lệnh không tin cậy cho Eve: tập lệnh (`scripts/`) của kỹ năng và lệnh
kiểm tra của kỹ năng **Kiểm tra bảo mật mã nguồn**. Một hộp cát dùng chung cho cả máy chủ (Team
của Đợt 4 cũng dùng).

| Thuộc tính | Giá trị |
|---|---|
| Mạng | Không có (`network_mode: none`) |
| Quyền | Gốc hệ thống tệp chỉ đọc; bỏ mọi capability trừ CHOWN, SETUID, SETGID, KILL; `no-new-privileges` |
| Mỗi việc | uid riêng (20001 trở đi), thư mục tạm riêng tên ngẫu nhiên trên tmpfs `/scratch`, môi trường rỗng, giới hạn CPU, kích thước tệp, số tệp mở, số tiến trình; xong việc mọi tiến trình của uid đó bị diệt, thư mục và bộ nhớ dùng chung (System V, POSIX) của nó bị xoá. Không dọn sạch được thì hộp cát tự khởi động lại (nhật ký `restarting for a clean /scratch`). Từ v0.1.28: tiến trình mà một việc bỏ lại sau khi kết thúc được tiến trình số 1 của container thu hồi ngay (trong container có hai tiến trình `agent.py serve`: số 1 chỉ thu hồi, tiến trình con là agent); nếu sau một việc vẫn còn tiến trình của uid đó thì hộp cát cũng tự khởi động lại |
| Kết nối với Eve | Socket Unix trong volume `eve-sandbox-sock`; `eve-server` gắn chỉ đọc, chỉ nhóm 10001 kết nối được |
| Biến `.env` | `EVE_SANDBOX_MEMORY` (1g), `EVE_SANDBOX_CPUS` (1.0), `EVE_SANDBOX_DISK` (512m), `EVE_SANDBOX_SLOTS` (2), `EVE_SANDBOX_MAX_TIMEOUT` (600 giây), `EVE_SANDBOX_TIMEOUT_S` (300), `EVE_AUDIT_MAX_UPLOAD_MB` (95) |

Kiểm tra nhanh sau khi cập nhật:

```bash
docker compose -f deploy/docker-compose.yml ps eve-sandbox
docker compose -f deploy/docker-compose.yml exec eve-sandbox python3 -I /opt/eve-sandbox/agent.py status
```

Lệnh thứ hai in một dòng JSON có `"ok": true` cùng phiên bản Python và Node. Máy chủ ít RAM (vd
VPS 4 GB chạy cả dịch vụ khác): bộ cài (từ v0.1.0) tự đặt `EVE_SANDBOX_MEMORY=512m`, `EVE_SANDBOX_DISK=256m` và
`EVE_SANDBOX_SLOTS=1` trong `.env` khi máy dưới khoảng 5 GB RAM; máy đủ RAM giữ mặc định. Máy cài trước đó thì
thêm ba dòng này tay. Tiến trình Codex giữ sẵn tự co theo RAM trống, không cần đặt.

Mã nguồn tải lên để kiểm tra bảo mật nằm ở `<thư mục bộ não>/audit/<mã>/` (ngoài ghi chú, không vào
git, không vào bản sao lưu), tự xoá sau 7 ngày, tối đa 5 bộ (bộ mới thay bộ cũ nhất). Model của các vai phụ lưu ở
`<thư mục bộ não>/audit/settings.json`. Nhật ký kiểm toán ghi `audit.upload`, `audit.delete`,
`audit.settings`. Báo cáo kiểm tra nằm trong bộ não ở `exports/security-audit/<tên mã>/run-<N>/`.

### 4.6. ChatGPT qua Codex (v0.0.3 Đợt 5, 5C)

Thẻ ChatGPT chạy chương trình `codex` (OpenAI Codex CLI, bản ghim 0.174.0) ngay trong container
`eve-server`, với cấu hình khoá chặt Eve tự ghi (ADR 0021). Không cần cài gì thêm: image mới đã có
chương trình.

| Thuộc tính | Giá trị |
|---|---|
| Chương trình | `/usr/local/bin/codex` (root, 0755); giấy phép ở `/usr/local/share/doc/codex/` |
| Thư mục từng tài khoản | `<data>/codex/accounts/<mã>/` (0700): `config.toml`, `auth.json` (chỉ access token), trạng thái của Codex; `workspace/` rỗng |
| Đường truyền | `<data>/codex/transport.json` ghi lần WebSocket hỏng gần nhất (dùng HTTPS 3 ngày) |
| Công cụ | Cổng MCP chỉ trên `127.0.0.1` trong container, khoá riêng mỗi câu trả lời |
| Biến `.env` | `EVE_CODEX_MODE` (on), `EVE_CODEX_TRANSPORT` (auto), `EVE_CODEX_IDLE_SECONDS` (300), `EVE_CODEX_POOL_MB` (1200) |

Kiểm tra nhanh sau khi cập nhật:

```bash
docker compose -f deploy/docker-compose.yml exec eve-server codex --version
```

Lệnh in `codex-cli 0.174.0`. Máy ít RAM có thể đặt `EVE_CODEX_POOL_MB=0` (không giữ tiến trình
sẵn, mỗi câu khởi động Codex mới, chậm hơn khoảng 1-2 giây). Codex có lỗi thì đặt
`EVE_CODEX_MODE=off`: thẻ ChatGPT quay về chỉ trả lời bằng chữ.

### 4.7. Giọng nói (v0.0.3 Đợt 5, 5E)

Micro trong ô chat và **Đọc to** (ADR 0022). Không cần cài gì thêm: image mới có sẵn Piper và
giọng tiếng Việt.

| Thuộc tính | Giá trị |
|---|---|
| Piper | `/opt/piper/bin/piper` (`piper-tts` 1.9.0, môi trường riêng, root); giọng `/opt/piper/voices/vi_VN-vais1000-medium.onnx`; giấy phép ở `/usr/local/share/doc/piper/` |
| Khoá FPT.AI | Kho bí mật lõi, tên `voice.fpt.api_key` (nhập ở Cài đặt > Giọng nói) |
| Micro | Chỉ chạy trên trang HTTPS (tên miền qua Cloudflare Tunnel) hoặc `localhost`; trang `http://<IP>:8080` không dùng được micro, đọc to vẫn chạy |
| Biến `.env` | `EVE_VOICE_PER_MINUTE` (20), `EVE_VOICE_OPENAI_MODEL`, `EVE_VOICE_GROQ_MODEL`, `EVE_PIPER_BIN`, `EVE_PIPER_VOICES_DIR` |

Kiểm tra nhanh Piper sau khi cập nhật:

```bash
docker compose -f deploy/docker-compose.yml exec eve-server sh -c 'echo "Xin chào" | /opt/piper/bin/piper --model /opt/piper/voices/vi_VN-vais1000-medium.onnx --output_file /tmp/thu.wav && ls -l /tmp/thu.wav && rm /tmp/thu.wav'
```

Lệnh in một tệp `.wav` vài chục KB. Mỗi lần Piper đọc dùng khoảng 100-200 MB RAM, đọc từng lượt một.

### Cuộc họp (v0.1.30)

| Thuộc tính | Giá trị |
|---|---|
| Âm thanh | `<data>/brains/<mã>/meetings/`, mã hoá; **không có trong bản sao lưu**, tự xoá theo hạn. Không sửa hay chép tay |
| ffmpeg | Gói Debian trong image, chạy như tiến trình riêng, mỗi lúc một ghi âm, ưu tiên thấp |
| Dung lượng | Khoảng 29 MB cho mỗi giờ họp sau khi xử lý; tệp tải lên cần chỗ trống gấp đôi cỡ tệp trong lúc xử lý |
| Micro | Chỉ chạy trên trang HTTPS hoặc `localhost` |
| nginx | Đoạn ghi âm tối đa 33 MB mỗi yêu cầu, chuyển thẳng, không đệm ra tệp |
| Chuyển thành văn bản | Khoá Gemini ở trang Models; máy chủ cần ra được `generativelanguage.googleapis.com`. Khoảng 5 yêu cầu cho mỗi giờ họp, thêm một yêu cầu cho mỗi khoảng lặng dài. Token được đếm ở **Cài đặt > Mức dùng**, nguồn Việc nền |
| Tóm tắt, việc cần làm | Model cho việc chạy nền ở trang Models. Khoảng 25 đến 30 yêu cầu cho mỗi giờ họp, đếm vào hạn mức trong ngày của Model đó |
| Biên bản Word, PDF | Tạo khi bấm tải hoặc gửi, không lưu lại. PDF cần gói `fonts-liberation` trong image; tự chạy ngoài Docker mà thiếu gói này thì PDF báo lỗi, Word vẫn chạy |
| Gửi biên bản | Zalo: tài khoản Zalo cá nhân đang kết nối. Email: Google Workspace bật Gmail, **Gmail API** bật trong dự án Google Cloud; máy chủ cần ra được `gmail.googleapis.com`. Trạng thái từng tin ở bảng `meeting_deliveries` |
| Hàng đợi | Bảng `meeting_chunks` (nghe), `meeting_steps` (đọc), `meeting_deliveries` (gửi); khởi động lại máy chủ thì làm tiếp, mỗi lúc một yêu cầu |

| Biến `.env` | Mặc định | Ý nghĩa |
|---|---|---|
| `EVE_MEETING_MAX_MINUTES` | 180 | Cuộc họp dài nhất (phút) |
| `EVE_MEETING_MAX_UPLOAD_MB` | 600 | Tệp tải lên lớn nhất (MB) |
| `EVE_MEETING_AUDIO_DAYS` | 30 | Số ngày giữ ghi âm rồi tự xoá |
| `EVE_MEETING_MIN_FREE_MB` | 300 | Ổ dữ liệu còn ít hơn mức này thì từ chối cuộc họp mới |
| `EVE_MEETING_LISTEN_MODEL` | `gemini-transcribe-1` | Model của Gemini chuyển ghi âm thành văn bản |

### 4.8. Ảnh trong chat và Tạo ảnh (v0.0.3 Đợt 5, 5D)

Gửi ảnh cho Model và tạo ảnh bằng ChatGPT (ADR 0024). Không cần cài thêm: Pillow có sẵn trong
image máy chủ.

| Thuộc tính | Giá trị |
|---|---|
| Nơi lưu ảnh | Vault của từng bộ não `attachments/YYYY-MM/` (ngoài git, quyền 600, có trong bản sao lưu) |
| Số ảnh đã tạo trong ngày | `<thư mục Brain>/image-usage.json` (theo ngày của máy chủ) |
| Cài đặt | Cài đặt > **Tạo ảnh** (bản ghi `images` trong bảng `models_settings` của CSDL lõi) |
| Biến `.env` | `EVE_IMAGE_MODEL` (mặc định `gpt-image-2`): Model ChatGPT dùng để vẽ; `EVE_MEDIA_MAX_AGE_DAYS` (30) và `EVE_MEDIA_MAX_MB` (300): dọn ảnh chat như mẫu, 0 là tắt |
| Nhật ký | `image.generate` (thành công/thất bại, khung, chất lượng, số ảnh mẫu, kích thước), `images.settings` |

Ảnh chiếm chỗ trong bộ não: xem dung lượng bằng
`sudo du -sh volumes/data/brains/*/vault/attachments/20*` (chạy trong `deploy/`). Muốn dọn thì xoá
cuộc trò chuyện cũ trong giao diện (ảnh của nó bị xoá theo), không xoá tay trong thư mục. Eve tự
dọn ảnh quá 30 ngày hoặc khi ảnh của một bộ não vượt 300 MB (tối đa 6 giờ một lần, khi có ảnh mới),
trừ khi bật **Đồng bộ cả ảnh** (ảnh trong chat vẫn không lên GitHub, chỉ là không bị dọn).

## 5. Cập nhật phiên bản và rollback

Từ M9 PR11a, trang **Cài đặt > Hệ thống > Cập nhật** cho biết đang chạy bản nào, có bản mới không, bản mới
mang gì và cần lưu ý gì. Trang lấy thông tin từ trình cập nhật chạy trên máy chủ
([trinh-cap-nhat.md](trinh-cap-nhat.md), ADR 0013).

Từ M9 PR11b, đã cài bước cập nhật (trinh-cap-nhat.md mục 7) thì lên bản bằng nút **Cập nhật ngay**:
trình cập nhật tự sao lưu, cập nhật, kiểm tra sức khoẻ 3 phút và tự quay lại khi lỗi; nút **Quay lại
bản trước** dùng được 7 ngày. Cách làm bằng tay ở 5.1 đến 5.3 vẫn dùng được khi chưa cài, và là
đường lui ở 5.6 khi trình cập nhật không tự quay lại được.

### 5.1. Trước khi cập nhật

| # | Kiểm tra | Lệnh |
|---|---|---|
| 1 | Đọc `CHANGELOG.md` của bản mới, nhất là mục migration và thay đổi hành vi | |
| 2 | Ghi lại bản đang chạy | `git -C /opt/brain-eve rev-parse --short HEAD` và `curl -s http://127.0.0.1:8080/api/health` |
| 3 | Ghi lại revision CSDL đang dùng (đích rollback cách B) | `docker compose run --rm eve-server eve db current` (ví dụ `0006_channels`) |
| 4 | Sao lưu đầy đủ, **dừng dịch vụ trước** để CSDL nhất quán | Mục 5.2 bước 1–2 |

### 5.2. Cập nhật

> **Cảnh báo:** Eve ngừng phục vụ trong vài phút. Kênh nhắn tin sẽ nhận lại tin khi Eve chạy lại
> (nền tảng tự gửi lại webhook trong một khoảng thời gian).

```bash
cd /opt/brain-eve/deploy
docker compose down                                                     # 1. dừng
sudo tar -C /opt/brain-eve/deploy -czf ~/eve-truoc-cap-nhat-$(date +%F).tgz volumes/data volumes/keys   # 2. sao lưu
sudo chmod 600 ~/eve-truoc-cap-nhat-*.tgz
git -C /opt/brain-eve fetch --tags && git -C /opt/brain-eve checkout eve-v0.0.0   # 3. lấy bản mới (tag)
EVE_COMMIT=$(git -C /opt/brain-eve rev-parse --short HEAD) docker compose build   # 4. build (mã commit hiện ở Cài đặt > Giới thiệu)
docker compose up -d                                                    # 5. chạy, tự "eve db upgrade"
docker compose ps && curl -s http://127.0.0.1:8080/api/health           # 6. kiểm tra (chờ eve-web "healthy"; .env có EVE_WEB_BIND thì dùng địa chỉ đó)
bash /opt/brain-eve/tests/security/eve062-vm-check.sh                   # 7. kiểm thử hồi quy
```

Bỏ `EVE_COMMIT=...` ở bước 4 thì Eve vẫn chạy bình thường, chỉ có Cài đặt > Giới thiệu ghi "Không
rõ" ở dòng mã commit. Ngày build luôn được ghi khi build lại máy chủ.

### 5.3. Rollback

Dùng khi bản mới lỗi chặn (không đăng nhập được, mất dữ liệu, lỗi bảo mật).

**Cách A (an toàn nhất, khuyến nghị): trả lại dữ liệu từ bản sao lưu bước 5.2.2.**

```bash
cd /opt/brain-eve/deploy
docker compose down
git -C /opt/brain-eve checkout <commit-hoặc-tag-cũ-ở-5.1.2>
sudo rm -rf volumes/data volumes/keys
sudo tar -C /opt/brain-eve/deploy -xzf ~/eve-truoc-cap-nhat-<ngày>.tgz
docker compose build && docker compose up -d
```

Mất các thay đổi làm sau khi cập nhật (chat, ghi chú mới). Ghi chú vault có thể lấy lại từ git
history trong bản sao lưu mới nhất nếu cần.

**Cách B: hạ CSDL bằng migration** (giữ dữ liệu mới; chỉ khi bản mới có migration và bản cũ
không đọc được CSDL mới). Phải chạy bằng **image của bản mới** (nó biết cách hạ), rồi mới đổi mã:

```bash
docker compose down
docker compose run --rm eve-server eve db downgrade <revision-của-bản-cũ> --brain <mã>   # ví dụ 0043_goal_project; chạy cho từng Bộ não
git -C /opt/brain-eve checkout <bản-cũ> && docker compose build && docker compose up -d
```

> **Cảnh báo:** hạ migration có thể xoá cột/bảng mà bản mới thêm vào, cùng dữ liệu trong đó.
> Luôn làm bước sao lưu 5.2.2 trước. Nếu không chắc, dùng cách A.
>
> Hạ từ 0044 về 0043 xoá các bảng cuộc họp nhưng không xoá tệp ghi âm. Khoá giải mã mất cùng bảng nên
> không ai nghe lại được các tệp đó. Muốn lấy lại chỗ trống thì xoá thư mục `meetings` của từng Bộ não
> (`<EVE_DATA_DIR>/brains/<mã>/meetings`) sau khi hạ xong.
>
> Từ bản sửa migration sau PR4 (26/11/2026), `eve db upgrade`/`downgrade` chạy với khoá ngoại tắt
> trên SQLite, nên việc dựng lại bảng không còn xoá dây chuyền dữ liệu bảng con. Sau mỗi revision,
> lệnh kiểm tra `PRAGMA foreign_key_check`. Nếu có dòng trỏ sai mới phát sinh, lệnh báo lỗi và
> revision đó không được ghi nhận, nên lần khởi động sau lại lỗi đúng chỗ đó (xử lý như đoạn dưới).
> Image cũ hơn bản này **không** có bảo vệ đó: đừng dùng cách B với image cũ.
>
> SQLite không hoàn tác được DDL nếu migration dừng giữa chừng. Nếu máy chủ khởi động lại liên tục
> sau khi cập nhật, chạy `docker compose stop` ngay, gửi `docker compose logs eve-server`, rồi dùng
> cách A.

Sau rollback: chạy lại `eve062-vm-check.sh`, ghi sự kiện vào `docs/isms/danh-gia/` (ngày, bản,
nguyên nhân, cách xử lý).

### 5.4. Lên bản nhiều bộ não: tách dữ liệu một lần (ADR 0012)

Từ bản có M9 PR 2b-1, dữ liệu chia thành `core.db` (tài khoản, phiên, nhật ký, danh sách Brain) và
một thư mục cho mỗi Brain (`brains/<ID>/brain.db`, ghi chú, khoá riêng `keys/brains/<ID>.key`).
Lần đầu bản mới khởi động trên dữ liệu cũ (còn `eve.db`), máy chủ **tự tách**: sao lưu `eve.db` và
thư mục ghi chú (định dạng 1, có kiểm tra bản sao lưu), tạo `core.db` và "Brain chính", rồi mới
chạy. Việc này nằm trong `eve db upgrade` mà container gọi trước `eve serve` (và trong `eve serve`
nếu đặt `EVE_AUTO_MIGRATE=false`). Những lần khởi động sau không tách lại.

> **Cảnh báo:** Eve ngừng phục vụ trong lúc tách (vài phút với dữ liệu nhỏ). Máy chủ ghi khoá mới
> `keys/brains/<ID>.key`; mất khoá này thì không mở được token bot, cấu hình MCP và kết quả công cụ
> của "Brain chính". Sau khi chép, máy chủ không tự so số dòng hay kiểm tra toàn vẹn (anh chọn bỏ
> ngày 27/11), nên bước 9 là bước anh tự kiểm tra. Chụp snapshot VM trước khi bắt đầu.

| # | Việc | Lệnh | Kết quả mong đợi |
|---|---|---|---|
| 1 | Snapshot VM (VMware: VM > Snapshot > Take Snapshot) | | Snapshot có tên, ví dụ `truoc-tach-brain` |
| 2 | Dừng máy chủ, giữ nguyên dữ liệu | `docker compose stop eve-server` | `eve-server` ở trạng thái Exited |
| 3 | Sao lưu thủ công như 5.2 bước 2 | `sudo tar -C /opt/brain-eve/deploy -czf ~/eve-truoc-tach-$(date +%F).tgz volumes/data volumes/keys` | Tệp `.tgz` có trong `~` |
| 4 | Lấy bản mới và build | `git -C /opt/brain-eve pull` rồi `docker compose build eve-server eve-web` | Build xong, không lỗi |
| 5 | Chạy bản mới (máy chủ tự tách) | `docker compose up -d` | Sau vài phút `docker compose ps` báo `eve-server` là `Up (healthy)` |
| 6 | Đọc nhật ký tách | `docker compose logs eve-server \| grep -A30 "eve.db of Eve One"` | Có `split of eve.db: split`, dòng `NEW KEY .../keys/brains/<ID>.key` và `OK` |
| 7 | Sao lưu khoá mới ra nơi ngoại tuyến cùng `master.key` | `sudo ls -l volumes/keys volumes/keys/brains` | Có `master.key` và `brains/<ID>.key`, quyền `-rw-------` |
| 8 | Kiểm tra phiên bản và nginx | `docker compose run --rm eve-server eve db current` rồi `docker compose exec eve-web nginx -t` | `core: c0001_core` (hoặc mới hơn), `<ID> Brain chính: 0012_split_core` (hoặc mới hơn); `syntax is ok` |
| 9 | Đăng nhập web | Mở trang Eve | Địa chỉ có dạng `/b/<ID>/...`, ô "Chọn bộ não" hiện "Brain chính", ghi chú, trò chuyện, dự án và việc nền cũ còn đủ |

Tách lỗi thì `eve-server` thoát mã 78 rồi tự khởi động lại, mỗi lần thử lại từ đầu; `eve.db` và
thư mục ghi chú vẫn nguyên, bản sao lưu của lần lỗi được xoá. Khi đó chạy
`docker compose stop eve-server`, đọc dòng `error:` trong `docker compose logs eve-server` (thiếu
chỗ trống; `eve.db is open in another process`: bản cũ còn chạy ở đâu đó, dừng nó; phiên bản CSDL
quá cũ: chạy bản cũ một lần để nâng tới `0011_chat_list`), sửa nguyên nhân rồi
`docker compose up -d`. Nếu nhật ký báo `core.db is in place` thì việc tách đã qua điểm
chốt; lần khởi động sau chỉ làm nốt phần đổi tên.

`eve.db` cũ được giữ thành `volumes/data/eve.db.truoc-tach`. Máy chủ cũng tạo một bản sao lưu
định dạng 1 trong thư mục sao lưu (tên in ở dòng `backup` của bước 6). Ba bản này (cùng tệp `.tgz`
ở bước 3) còn token bot mã hoá bằng khoá chính và không được `eve keys rotate --brain` xoay theo.
Sau khi dùng ổn vài ngày, anh tự xoá cả ba để không còn bản dữ liệu nằm ngoài quản lý.

Webhook và kênh nhắn tin: URL cũ (`/webhooks/in/...`, `/webhooks/ch/...`) vẫn về "Brain chính", kể
cả khi anh đổi Brain mặc định. Màn hình hiện URL mới có mã Brain; khi tiện thì cập nhật bên gửi sang
URL mới. Một bot (cùng token) chỉ được gắn vào một Brain; Zalo cá nhân chỉ bật ở một Brain.

**Rollback** (theo thứ tự ưu tiên):

1. Quay về snapshot VM ở bước 1.
2. Hoặc khôi phục tệp `.tgz` ở bước 3 như 5.3 cách A, rồi `git checkout` bản cũ và build lại.
3. Hoặc làm tay: `docker compose down`; trong `volumes/data` xoá `core.db` (và `core.db-wal`,
   `core.db-shm` nếu có), chuyển `brains/<ID>/vault` về `brain`, xoá `brains/`; xoá
   `volumes/keys/brains/`; đổi `eve.db.truoc-tach` về `eve.db`; `git checkout` bản cũ, build, chạy.
   Mọi thay đổi làm sau khi tách sẽ mất. Lưu ý: chưa `git checkout` bản cũ mà đã chạy lại thì máy
   chủ thấy `eve.db` và tách lại lần nữa.

### 5.5. Eve trên điện thoại: bản mới, khung trang và cách gỡ service worker (M9 PR10)

Từ PR10a, trình duyệt giữ khung trang của Eve (chỉ `index.html` và `/assets/`, không có dữ liệu
cá nhân) qua service worker `/sw.js`. Việc này chỉ có khi mở Eve bằng HTTPS hoặc localhost. Mở
qua `http://<IP VM>` thì không có service worker, như trước.

Sau mỗi lần cập nhật (mục 5.2), kiểm tra thêm:

| # | Kiểm tra | Lệnh hoặc cách xem | Kết quả đúng |
|---|---|---|---|
| 1 | Mã bản mới | `curl -s http://127.0.0.1:8080/version.json` | `{"build":"<16 ký tự hex>"}`, khác lần trước nếu giao diện đổi |
| 2 | Manifest đúng loại | `curl -sI http://127.0.0.1:8080/manifest.webmanifest` | `Content-Type: application/manifest+json`, `Cache-Control: no-cache` |
| 3 | `sw.js` không lưu đệm | `curl -sI http://127.0.0.1:8080/sw.js` | `Cache-Control: no-cache` |
| 4 | Trang đang mở | Mở lại Eve (F5) hoặc chờ tới 3h sáng | Dải "Eve có bản cập nhật mới · Tải lại". Trang đang mở trong lúc cập nhật thì hiện ngay khi Eve kết nối lại máy chủ |

**Tắt khung trang trên mọi máy** (chỉ khi khung trang gây lỗi không sửa kịp):

1. Thay nội dung `web/public/sw.js` bằng bản chuyển thẳng dưới đây. Bản này giữ thông báo đẩy (đăng ký nhận thông báo của các máy không mất), xoá bộ đệm `eve-` và không xử lý `fetch` nữa, nên mọi trang đi thẳng tới máy chủ. Không dùng `self.registration.unregister()`: lệnh đó xoá luôn đăng ký thông báo đẩy của mọi máy, và trang sẽ đăng ký lại service worker ở lần mở sau.

   ```js
   // SPDX-License-Identifier: MIT
   // Copyright 2026 Ngô Thành Trung and Eve One contributors
   // Eve One service worker, frame switched off: notifications only.
   self.addEventListener('install', (event) => event.waitUntil(self.skipWaiting()));
   self.addEventListener('activate', (event) => {
     event.waitUntil((async () => {
       for (const key of await caches.keys()) if (key.startsWith('eve-')) await caches.delete(key);
       await self.clients.claim();
     })());
   });
   // Chép nguyên phần từ function askChat(…) tới hết tệp sw.js hiện tại vào đây (thông báo đẩy,
   // notificationclose và notificationclick).
   ```

2. Build và chạy lại theo mục 5.2. Mỗi máy nhận bản này ở lần mở Eve kế tiếp (`sw.js` không lưu đệm). Kiểm tra trên một máy: Chrome > F12 > Application > Cache storage không còn `eve-shell-v1`. Trên một máy đơn lẻ có thể xoá tay: Chrome > Cài đặt trang web > Xoá dữ liệu.
3. Sửa xong lỗi thì phát hành lại `sw.js` đầy đủ.

**Rollback:** revert PR10a. Không có migration, không đổi dữ liệu máy chủ. Máy đã giữ khung trang tự bỏ khung cũ ở lần mở sau, vì trang luôn hỏi máy chủ trước.

### 5.6. Khôi phục sau cập nhật: "Cần xử lý" hoặc "Bị dừng giữa chừng" (M9 PR11b)

Trang ghi **Cần xử lý** (`revert_failed`) khi bản mới lỗi và trình cập nhật cũng không chạy lại được
bản cũ; **Bị dừng giữa chừng** (`interrupted`) khi máy tắt hay khởi động lại lúc đang cập nhật.
Trình cập nhật không tự làm gì thêm, và từ chối mọi lần cập nhật hay quay lại mới (`needs_attention`)
cho tới bước 7 dưới đây. Eve có thể đang không chạy.

> **Cảnh báo:** làm từng bước, gửi kết quả từng bước. Không xoá thư mục nào trong
> `/var/backups/eve-updater` hay `volumes/.eve-old-*` cho tới khi Eve chạy ổn lại.

**Bước 1. Xem lần chạy đó làm tới đâu** (lịch sử của root có đủ thông tin, trang không hiện đường dẫn):

```bash
sudo python3 -c "import json; e=next(x for x in json.load(open('/var/lib/eve-updater/history.json')) if x.get('result') in ('revert_failed','interrupted')); print(json.dumps({k: e.get(k) for k in ('id','action','result','error','from','from_ref','to','backup','stopped','touched','data_restored','steps')}, indent=1, ensure_ascii=False))"
sudo cat /var/lib/eve-updater/needs-attention
sudo ls -la /opt/brain-eve/deploy/volumes/ /var/backups/eve-updater/
journalctl -u eve-updater-apply --since "-3h" --no-pager | tail -60
```

Ghi lại: `from.commit` (bản cũ), `from_ref` (nhánh cũ, có thể trống), `backup` (tên thư mục sao lưu
của lần chạy), `touched` (bản mới đã chạy trên dữ liệu chưa) và các bước `done`. Trình cập nhật ghi
những mục này sau từng bước. Nếu `from.commit` hay `backup` trống (máy tắt ngay ở bước đầu), tìm trong
nhật ký (`journalctl` ở trên, dòng `update <id>: ...`) và thư mục sao lưu mới nhất trong
`/var/backups/eve-updater`.

**Bước 2. Dừng Eve:** `cd /opt/brain-eve/deploy && sudo docker compose stop eve-server`.

**Bước 3. Đưa mã về bản cũ** (bằng tài khoản của anh, không `sudo`):

```bash
git -C /opt/brain-eve status --short
git -C /opt/brain-eve checkout <from.commit>      # hoặc tên nhánh trong from_ref, ví dụ eve
git -C /opt/brain-eve rev-parse HEAD
```

**Bước 4. Image của bản cũ.** Nếu còn tag `eve-run-before` thì gắn lại, không phải build:

```bash
sudo docker image ls | grep -E 'eve-(server|web).*(eve-run-before|eve-rollback)'
grep -E '^EVE_IMAGE_TAG=' /opt/brain-eve/deploy/.env || echo "EVE_IMAGE_TAG mặc định: local"
sudo docker image tag eve-server:eve-run-before eve-server:local
sudo docker image tag eve-web:eve-run-before eve-web:local
```

Nếu `.env` đặt `EVE_IMAGE_TAG` thì thay `local` ở hai lệnh cuối bằng giá trị đó.

Không còn tag đó thì build lại: `sudo env EVE_COMMIT=$(git -C /opt/brain-eve rev-parse --short HEAD) docker compose build`.

**Bước 5. Dữ liệu.** Chỉ cần nếu `touched` là `true`, hoặc bước `start` của lần chạy đã `done` hoặc
`failed` (bản mới có thể đã ghi vào dữ liệu). Thư mục hiện tại được **đổi tên giữ lại**, không xoá:

```bash
cd /opt/brain-eve/deploy
B=/var/backups/eve-updater/<backup>
sudo test -f "$B/data.tar.gz" && sudo test -f "$B/keys.tar.gz" && echo "co du ban sao luu"
for n in data keys; do sudo mv volumes/$n volumes/$n.hong-$(date +%F-%H%M); sudo install -d -m 700 volumes/$n; sudo tar -C volumes/$n --numeric-owner --same-owner -xpzf "$B/$n.tar.gz"; done
sudo ls -la volumes/data volumes/keys
```

**Bước 6. Chạy và kiểm tra:** `sudo docker compose up -d --no-build`, rồi `sudo docker compose ps` và
`curl -s http://<EVE_WEB_BIND>/api/health` (version phải là bản cũ). Đăng nhập thử, xem một cuộc trò
chuyện cũ.

**Bước 7. Mở lại cập nhật, dọn và ghi lại.** Khi Eve đã chạy ổn bản cũ:
`sudo rm /var/lib/eve-updater/needs-attention && sudo systemctl start eve-updater-apply.service`
(trang Cập nhật bật lại nút sau vài giây). Sau vài ngày chạy ổn mới xoá `volumes/*.hong-*`,
`volumes/.eve-old-*`, `volumes/.eve-restore-*`. Ghi sự kiện vào `docs/isms/danh-gia/` (ngày, bản,
kết quả của trình cập nhật, cách khôi phục). Lần cập nhật kế tiếp chỉ bấm được sau 5 phút.

## 6. Xử lý sự cố bảo mật

| Tình huống | Làm ngay | Sau đó |
|---|---|---|
| Nghi lộ mật khẩu hoặc TOTP | Còn đăng nhập được: Cài đặt > Tài khoản và bảo mật > Đổi mật khẩu (đăng xuất mọi thiết bị khác). Không thì `eve owner reset-password`; lộ TOTP thì `eve owner reset-totp` (đăng xuất mọi phiên) | Nhật ký bảo mật (Loại "Đăng nhập", Kết quả "Bị từ chối") hoặc log `auth.login` tìm IP lạ; tải CSV làm bằng chứng; đổi mật khẩu nơi khác nếu dùng chung |
| Nghi lộ khoá API / token bot | Thu hồi khoá ở trang nhà cung cấp (Anthropic, BotFather, Zalo, Meta), rồi `eve secret set` khoá mới | Xem audit; ghi sự cố |
| Người lạ điều khiển Eve qua kênh | `eve channel unpair <kênh>`; tắt kênh trên web | Đổi đường dẫn webhook (nút "Đổi đường dẫn"), ghép lại |
| Nghi lộ token Cloudflare Tunnel | Xoay token trong Cloudflare Zero Trust, sửa `deploy/cloudflared.env` | `docker compose --profile tunnel up -d` |
| Nghi lộ `master.key` | Xoay khoá chủ (mục 4.2) **và** thay mọi khoá API/token trong kho (kẻ gian có thể đã giải mã) | Kiểm tra bản sao lưu nào chứa khoá cũ |
| Tự học ghi ký ức sai/độc | Web: Tự học > Eve đã nhớ > bấm thẻ > Hoàn tác (hoặc Xoá), hoặc Second Brain > mở ghi chú > Lịch sử > Khôi phục bản này; hoặc `eve brain history` rồi revert | Tự học > Hoạt động > Tạm dừng tự học cho Bộ não đó; tắt hẳn `EVE_LEARNING_ENABLED=false` nếu lặp lại. Hạ migration Brain `0014` làm mất công tắc Tạm dừng: bật lại sau khi nâng |
| Lỡ dán mật khẩu hay khoá vào ghi chú | Xoá đoạn đó khỏi ghi chú. Xoá ngay trong cùng phiên soạn (10 phút) thì bản có mật khẩu không mở được qua Lịch sử, nhưng vẫn còn trong thư mục git trên máy chủ tới khi git dọn; qua phiên khác thì bản cũ nằm hẳn trong lịch sử git và bản sao lưu | Coi như đã lộ: đổi mật khẩu hay khoá đó. Lịch sử git không bị viết lại để giữ dấu vết kiểm toán |
| Eve không khởi động | `docker compose logs eve-server`; xem bảng xử lý sự cố trong hướng dẫn triển khai mục 11 | Rollback mục 5.3 nếu do bản mới |

Mọi sự cố bảo mật: ghi lại thời gian, dấu hiệu, việc đã làm vào một tệp mới trong
`docs/isms/danh-gia/` (A.5.24–A.5.27). Báo lỗ hổng trong mã: theo [SECURITY.md](../../SECURITY.md).
