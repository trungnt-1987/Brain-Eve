# Kiểm thử chấp nhận bản ứng viên v0.0.0 trên VM (EVE-062 chạy lại), 20/11/2026

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 20/11/2026, 10:30–11:10 (Asia/Ho_Chi_Minh) |
| Bản kiểm thử | Lần 1: `eve-dev` tại `ab3850f` (merge PR #17; so với `876957d` chỉ khác tài liệu giấy phép). Lần 2: `7713ded`, gồm thêm PR #18 (sửa N-2) và PR #19 (biên bản này), xem mục 7. Lần 3: `24f71fc`, **bản phát hành** (tag `eve-v0.0.0` trên merge commit `5feee48`, cùng nội dung), gồm thêm PR #21 và PR #22 (MIT, tên Eve One), xem mục 8 |
| Căn cứ | [docs/release/v0.0.0.md](../../release/v0.0.0.md) mục 6; ISO/IEC 27001:2022 A.8.29 (kiểm thử bảo mật), A.8.32 (quản lý thay đổi), A.8.13 (sao lưu) |
| Người thực hiện | Chủ dự án (thao tác trên VM và trình duyệt), Claude (hướng dẫn từng bước, phân tích kết quả) |
| Kết luận | **Đạt, không có lỗi chặn phát hành, trên cả `ab3850f`, `7713ded` và bản phát hành `24f71fc`.** 2 hạng mục hoãn có lý do (chat thật, điện thoại thật), 3 lỗi nhỏ ghi nhận, N-2 đã sửa và kiểm chứng |

## 1. Môi trường

Giống biên bản [2026-11-19-eve-062-kiem-thu-vm.md](2026-11-19-eve-062-kiem-thu-vm.md) mục 1:
VM `brain-eve` (VMware Workstation, NAT VMnet8), Ubuntu 26.04, IP `192.168.116.15`, Docker Compose
v5.8.0, Python 3.14.4, curl 8.18.0. `.env`: `EVE_WEB_BIND=192.168.116.15`, `EVE_WEB_PORT=8080`,
`EVE_ALLOWED_HOSTS` và `EVE_ALLOWED_ORIGINS` có IP của VM. Chưa cấu hình engine nào.

## 2. Chuẩn bị và sao lưu trước thay đổi (A.8.32)

| Bước | Kết quả |
|---|---|
| Hiện trạng trước cập nhật | Nhánh `eve-dev`, không có tệp sửa tay, commit `80ef2c0` (PR #13); 2 container `healthy` |
| Dừng hệ thống | `docker compose down` để SQLite đóng sạch trước khi sao lưu |
| Sao lưu | `/root/eve-before-v0.0.0-20261120-104542.tgz` (20 KB, quyền `600 root`), gồm `volumes/` và `.env`, giữ nguyên quyền `700/600` và UID `10001`. Đã liệt kê nội dung: có `eve.db`, `master.key`, vault `brain/`, `.env`; không có tệp `-wal`/`-shm` |
| Điểm rollback | Mã: `git checkout 80ef2c0`; dữ liệu: giải nén bản sao lưu trên (CSDL đã nâng lên `0007`) |

## 3. Kết quả theo mục 6

| # | Việc | Kết quả | Bằng chứng |
|---|---|---|---|
| 1 | `git pull`, `docker compose build`, `up -d` | **Đạt** | `80ef2c0` → `ab3850f`; 2 image build xong; `eve-server` `healthy` sau 5,9 s, `eve-web` `healthy`; `eve db current` = `0007_chat_untrusted` |
| 2 | `bash tests/security/eve062-vm-check.sh` | **Đạt: 38 đạt, 0 lỗi** | Log `~/eve062-20261120-105108.log` trên VM (chi tiết mục 4) |
| 3 | Đăng nhập web | **Đạt** | Đăng nhập `trung` + TOTP, WebSocket "Đã kết nối" |
| 3 | Gửi một câu chat | **Chưa kiểm thử** | Cả 6 engine "(chưa cấu hình)", Ollama offline. Chủ dự án chọn hoãn tới EVE-063/064. Đã có kiểm thử giả lập (pytest, E2E) |
| 3 | Tạo ghi chú | **Đạt** | `notes/kiem-thu-v0.0.0.md` lưu xong; còn nguyên sau khi tải lại trang (F5) |
| 3 | Tạo nhắc hẹn, "Chạy ngay" | **Đạt** | Thời điểm trong quá khứ bị từ chối đúng (`run_at must be in the future`). Nhắc hẹn "Một lần", "Nhắc tôi"; "Chạy ngay" → `Lần chạy gần nhất: 11:01:08 20/11/2026 (ok)`, lịch không đổi |
| 3 | Hộp thư có mục mới | **Đạt** | Mục "Nhắc hẹn – Kiểm thử v0.0.0" lúc 11:01:08, trạng thái "Đang nhận trực tiếp". Thông báo đẩy không khả dụng vì chạy HTTP (đúng thiết kế, cần HTTPS) |
| 4 | Mở trên điện thoại cùng LAN | **Hoãn** | VM dùng NAT VMnet8, điện thoại không tới được `192.168.116.15`. Chủ dự án chọn không mở port forwarding (tránh mở trang đăng nhập cho cả LAN và gộp IP qua NAT); kiểm thử bằng điện thoại thật ở EVE-071 (Cloudflare Tunnel, HTTPS) |
| 5 | `eve backup create` | **Đạt** | `eve-backup-20261120T040423Z.tar.gz` (24 873 byte), xoá 0 bản cũ |
| 5 | `eve backup restore-test` | **Đạt** | `OK`; checksum 45 tệp; `integrity_check ok`; revision `0007_chat_untrusted`; vault `git fsck ok, 3 commits` |

## 4. Chi tiết script EVE-062 (38/38)

| Nhóm | Đạt | Nội dung |
|---|---|---|
| 0. Khởi động lại | 1/1 | Cả 2 container `healthy` sau restart |
| C1. Host lạ (DNS rebinding, gồm F14) | 7/7 | Đối chứng 200; `evil.example`, `localhost@evil.com`, `127.0.0.1.nip.io`, `IP:8080.evil.com`, `IP:evil`, `IP:` đều 400 |
| C2. Origin lạ (CSRF) | 6/6 | Đối chứng 422; 4 Origin lạ và thiếu Origin đều 403 |
| C3. CORS | 2/2 | Không có header `Access-Control-Allow-*` |
| C4. Header bảo mật | 5/5 | CSP `frame-ancestors 'none'`, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`; không lộ phiên bản nginx |
| C5. Giả mạo `X-Real-IP` | 2/2 | 401; log ghi `client_ip = 192.168.116.15` |
| F5/F7. Quyền tệp, cổng | 9/9 | `volumes/*` 700, `eve.db` và `master.key` 600, UID 10001; `.env` 600; `eve-web` chỉ mở `192.168.116.15:8080`; `eve-server` không mở cổng |
| Đăng nhập thật | 6/6 | 200; cookie HttpOnly, SameSite=Strict; CSDL tìm thấy phiên theo SHA-256 của token; đăng xuất 204; dùng lại cookie 401 |

Không chạy `--rotate` (mục 6 không yêu cầu, tránh đổi `master.key`).

## 5. Phát hiện

| Mã | Mức | Phát hiện | Xử lý |
|---|---|---|---|
| N-1 | Thấp | Script `eve062-vm-check.sh` đọc mã TOTP bằng `read -rp` (thiếu `-s`), nên mã hiện trên màn hình khi gõ. Mã không vào tệp log (terminal tự hiện ký tự gõ, không qua `tee`) và chỉ dùng được một lần, nhưng có thể lộ qua ảnh chụp màn hình hoặc người nhìn | Việc riêng: đổi thành `read -rsp` |
| N-2 | Thấp (hiển thị) | Lỗi tạo nhắc hẹn hiện nguyên văn tiếng Anh từ API (`run_at must be in the future`) trên giao diện tiếng Việt | Đã sửa ở PR #18 (mã lỗi riêng cho từng lý do, dịch ở web); kiểm chứng trên VM ở mục 7 |
| N-3 | Tài liệu | `docs/release/v0.0.0.md` mục 6 và `docs/ops/van-hanh.md` ghi "Mọi dòng `PASS`", trong khi script in `[DAT]`/`[LOI]` và dòng `KET QUA: N dat, 0 loi` | Đã sửa cùng biên bản này |

## 6. Việc còn lại

| Việc | Ghi chú |
|---|---|
| Kiểm thử chat với engine thật | EVE-063 (khoá API) hoặc EVE-064 (Ollama) |
| Kiểm thử trên điện thoại thật | EVE-071 (Cloudflare Tunnel, HTTPS); kiểm luôn thông báo đẩy |
| Xác nhận bộ lập lịch tự chạy | Nhắc hẹn `Kiểm thử v0.0.0` được giữ lại, đến hạn 10:59 21/11/2026. Mong đợi: Hộp thư có thêm 1 mục, nhắc hẹn chuyển "không còn lần nào". Sau đó có thể xoá |
| Sửa N-1 | Ngoài phạm vi phát hành v0.0.0 |
| Dọn sao lưu tạm | Xoá `/root/eve-before-v0.0.0-*.tgz` khi v0.0.0 đã ổn định. Tệp chứa CSDL và khoá chủ chưa mã hoá |

## 7. Kiểm thử lại trên bản phát hành `7713ded` (20/11/2026, 12:00–12:05)

Sau lần 1, `eve-dev` nhận PR #18 (sửa N-2, đổi mã nguồn server và web: mã lỗi API của nhắc hẹn
chuyển từ `invalid_schedule`/`invalid_job` sang mã chi tiết) và PR #19 (biên bản này). Bản phát
hành vì thế khác bản đã kiểm thử, nên phải chạy lại phần liên quan trước khi merge vào `eve`
(A.8.32). PR #18 không có migration CSDL, nên không sao lưu lại; bản sao lưu ở mục 2 vẫn là điểm
rollback.

| Bước | Việc | Kết quả |
|---|---|---|
| R.1 | `git pull --ff-only` | `ab3850f..7713ded` fast-forward, 17 tệp (đúng PR #18, #19) |
| R.2 | `docker compose build && docker compose up -d` | 2 image build xong; `eve-server` `healthy` sau 6,7 s; `eve-web` `healthy` (script kiểm ở bước 0) |
| R.3 | `bash tests/security/eve062-vm-check.sh` | **38 đạt, 0 lỗi**, trùng từng nhóm với mục 4. Log `~/eve062-20261120-120107.log` |
| R.4 | Tạo nhắc hẹn "Một lần" với thời điểm `11/20/2026 12:03 PM` (đã qua) | Bị từ chối; hiện **"Có lỗi: Thời điểm nhắc phải ở tương lai."**, không còn câu tiếng Anh. **N-2 đóng** |

Không kiểm lại ghi chú, sao lưu và khôi phục: PR #18 chỉ đổi phần nhắc hẹn và cũng không có
migration. CI trên `7713ded` đạt 20/20 check, gồm E2E Playwright.

## 8. Kiểm tra nhanh trên bản phát hành `24f71fc` (20/11/2026, 12:35–12:40)

Sau lần 2, `eve-dev` nhận PR #21 (mục 7 của biên bản này) và PR #22 (ADR 0011: giấy phép MIT, tên
hiển thị "Eve One"). PR #22 chỉ đổi chuỗi hiển thị, header SPDX và metadata, không có migration
và không đổi `.env`, nên chỉ kiểm tra nhanh.

| Bước | Việc | Kết quả |
|---|---|---|
| K.1 | `git pull --ff-only` | `7713ded..24f71fc` fast-forward, 259 tệp, có `docs/adr/0011-giay-phep-mit-va-ten-eve-one.md` |
| K.2 | `docker compose build && docker compose up -d` | 2 image build xong; `eve-server` `healthy` sau 6,7 s; `eve-web` `healthy` (script kiểm ở bước 0) |
| K.3 | `bash tests/security/eve062-vm-check.sh` | **38 đạt, 0 lỗi**. Log `~/eve062-20261120-123642.log`. Đăng nhập bằng mục TOTP đăng ký từ trước vẫn đạt (200), dù nhà phát hành đã đổi thành "Eve One" |
| K.4 | Giao diện web sau Ctrl+F5 | Đầu trang hiện **"Eve One"**; khung chat trống hiện "Hãy gửi câu hỏi đầu tiên cho Eve One."; dữ liệu cũ (Hộp thư, phiên) còn nguyên |

CI trên `24f71fc` đạt 21/21 check, gồm E2E Playwright và build image Docker.

## 9. Phát hành

| Mục | Giá trị |
|---|---|
| PR | #20 "Release v0.0.0" (`eve-dev` → `eve`), chủ dự án merge lúc 15:08 ngày 20/11/2026 |
| Commit merge trên `eve` | `5feee48`, nội dung giống hệt `24f71fc` (đã đối chiếu: chênh lệch 0 dòng) |
| Tag | `eve-v0.0.0` → `5feee48`, tạo qua GitHub Release (giao diện web; VM chỉ có deploy key chỉ đọc) |
| Release | "Eve One v0.0.0", Latest, không phải pre-release, đăng lúc 15:16 ngày 20/11/2026 |

