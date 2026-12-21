# Cài Eve trên máy Linux cá nhân (có giao diện)

Áp dụng từ v0.1.26. Cùng bộ cài với máy chủ ([cai-dat-mot-lenh.md](cai-dat-mot-lenh.md)), thêm tuỳ chọn
`--may-ca-nhan`. ISO/IEC 27001:2022: A.8.9 (quản lý cấu hình), A.8.32 (quản lý thay đổi),
A.5.15 (kiểm soát truy cập).

Kết quả: bấm biểu tượng **Eve Brain** trong menu ứng dụng hoặc trên Desktop thì Eve mở thành cửa sổ
riêng, không thanh địa chỉ. Eve chỉ mở trên chính máy này. Nút **Cập nhật ngay** trong Eve dùng như
thường.

## 1. Điều kiện của máy

| Hạng mục | Yêu cầu |
|---|---|
| Hệ điều hành | Ubuntu 24.04 hoặc 26.04 (bản Desktop), amd64 hoặc arm64. Các bản Linux khác chưa được hỗ trợ |
| RAM, đĩa | Tối thiểu 2 GB RAM và 10 GB trống. Khuyến nghị 4 GB RAM trở lên và 40 GB trống |
| Quyền | Tài khoản thường của người dùng máy, có `sudo`. Không cài từ tài khoản `root` |
| Mạng | Ra Internet được, tới `github.com` (lấy mã và bản cập nhật) |
| Trình duyệt | Chrome, Chromium, Edge hoặc Brave thì Eve mở thành cửa sổ riêng. Chỉ có Firefox thì Eve mở trong một tab của trình duyệt mặc định |

## 2. Cài

Mở cửa sổ lệnh (Terminal) bằng tài khoản của bạn, chạy lần lượt:

```bash
curl -fsSLO https://raw.githubusercontent.com/trungnt-1987/Brain-Eve/eve/deploy/eve-cai-dat.sh
sudo bash eve-cai-dat.sh --may-ca-nhan
```

Bộ cài hỏi tên đăng nhập và mật khẩu cho tài khoản chủ của Eve (Enter ở ô mật khẩu thì Eve tự tạo
và in một lần). Lần đầu mất khoảng 5 đến 15 phút vì phải dựng các container. Cài xong, bộ cài in địa
chỉ `http://localhost:8080` (cổng có thể khác nếu 8080 đang bận).

Chạy lại đúng lệnh trên khi nào cũng an toàn: bước đã xong thì bỏ qua.

Bộ cài từ chối ngay, trước khi cài gói hay Docker, nếu chạy từ tài khoản `root` hoặc từ tài khoản hệ
thống (uid dưới 1000): hãy đăng nhập bằng tài khoản thường rồi chạy lại bằng `sudo`.

**Máy đã cài Eve từ trước (kiểu máy chủ):** cần Eve đã lên v0.1.26
(bấm **Cập nhật ngay** trong Eve trước), rồi chạy lại hai lệnh ở trên để thêm biểu tượng và thư mục
`~/Eve`. Nếu chạy khi mã còn bản cũ thì bộ cài báo "bản trước v0.1.26" và không thêm biểu tượng. Tệp
`.env` đã có được giữ nguyên: nếu Eve đang mở cho mạng LAN thì vẫn mở (bộ cài báo cảnh báo). Muốn
chỉ mở trên máy này thì đổi `EVE_WEB_BIND=127.0.0.1` trong `/opt/brain-eve/deploy/.env`. Bộ cài dựng
lại và khởi động lại Eve một lần để đổi thư mục làm việc sang `~/Eve`. Tệp đã có trong
`/opt/brain-eve/deploy/volumes/work` vẫn còn trên đĩa nhưng Eve không thấy nữa: chép sang `~/Eve`
nếu cần.

## 3. Bộ cài thay đổi gì trên máy

| Thay đổi | Vị trí | Ghi chú |
|---|---|---|
| Docker Engine (nếu chưa có) | Kho apt chính thức của Docker | Khoá kho được kiểm dấu vân tay |
| Mã Eve | `/opt/brain-eve` | Lấy từ bản phát hành có chữ ký, kiểm bằng khoá đã ghim sẵn |
| Dịch vụ chạy Eve khi bật máy | `eve-compose.service` | Eve tự chạy khi máy khởi động |
| Trình cập nhật | `eve-updater-*` (systemd) | Kiểm tra mỗi ngày 03:00, nút Cập nhật ngay |
| Chỉ mở trên máy này | `EVE_WEB_BIND=127.0.0.1` trong `/opt/brain-eve/deploy/.env` | Máy khác trong mạng không vào được. Muốn mở cho LAN thì thêm `--mang lan` khi cài |
| Thư mục làm việc | `~/Eve` | Xem mục 5 |
| Biểu tượng | `/usr/share/applications/eve-brain.desktop`, `/usr/share/icons/hicolor/512x512/apps/eve-brain.png`, `/usr/local/lib/eve-desktop/eve-mo` (chủ root) | Mục menu ứng dụng |
| Lối tắt Desktop | `Desktop/Eve Brain.desktop` của tài khoản cài (tạo bằng quyền của chính tài khoản đó, chỉ nằm trong thư mục home) | Xem mục 4. Danh sách lối tắt đã tạo nằm ở `/usr/local/lib/eve-desktop/shortcuts.txt` để gỡ cài đặt xoá đúng chúng |
| Nhật ký cài | `/var/log/eve/eve-cai-dat.log` | Không chứa mật khẩu |

## 4. Mở Eve

- Bấm **Eve Brain** trong menu ứng dụng, hoặc lối tắt trên Desktop. Eve đang chạy thì cửa sổ mở ngay.
  Biểu tượng dành cho tài khoản đã cài: tài khoản khác trên máy không đọc được cấu hình nên có thể mở
  nhầm cổng 8080.
- Nếu Eve chưa chạy (ví dụ bạn đã dừng dịch vụ), bộ mở bật dịch vụ và chờ tối đa 2 phút. Hệ thống hỏi
  mật khẩu quản trị một lần.
- Lối tắt trên Desktop (GNOME): lần đầu có thể hiện biểu tượng chưa chạy được. Bấm chuột phải rồi chọn
  **Allow Launching** (Cho phép chạy). Mục trong menu ứng dụng không cần bước này.
- Tên đăng nhập và mật khẩu tài khoản chủ là những gì bạn đặt lúc cài. Mật khẩu do Eve tự tạo ở chế độ
  `--tu-dong` nằm trong `/root/eve-mat-khau-chu.txt` (đọc bằng `sudo cat`). Đăng nhập rồi đổi mật khẩu
  và xoá tệp này.
- Xác thực 2 lớp không bắt buộc: bật sau ở Cài đặt > Tài khoản và bảo mật.

## 5. Thư mục làm việc `~/Eve`

Chat có thể ghim một thư mục con của `~/Eve` để Eve đọc, tạo và sửa tệp văn bản trong đó (mục
"Ghim thư mục làm việc"). Bộ cài tạo `~/Eve` và cấp quyền đọc ghi cho cả bạn lẫn Eve bằng ACL, nên
bạn mở và sửa được tệp Eve tạo, Eve đọc được tệp bạn bỏ vào. Người khác trên máy không có quyền
(kể cả khi thư mục home của bạn cho phép người khác xem). Lưu ý: nếu bạn tự đặt quyền chặt cho
một tệp (ví dụ `chmod 600`) thì Eve không đọc được tệp đó; muốn Eve đọc thì chạy
`chmod 664` hoặc đặt tệp qua chính Eve.
Ở chế độ này `~/Eve` thay thư mục chung `volumes/work` mà bản cài máy chủ dùng cho "Ghim thư mục
làm việc".
Thư mục này **không nằm trong bản sao lưu của Eve** vì là tệp riêng của bạn.

Hệ tệp không hỗ trợ ACL (hiếm gặp) thì bộ cài báo cảnh báo và tính năng này có thể không ghi được.

## 6. Cập nhật

Dùng nút **Cập nhật ngay** trong Eve (Cài đặt > Hệ thống > Cập nhật). Biểu tượng và bộ mở không đổi
theo bản cập nhật vì chúng đọc cổng từ cấu hình mỗi lần mở. Muốn làm mới biểu tượng thì chạy lại lệnh
cài ở mục 2.

## 7. Truy cập từ xa

Dùng chức năng sẵn trong Eve: Cài đặt > Truy cập từ xa ([chi tiết](../ops/dia-chi-truy-cap.md)). Eve chỉ
gọi ra Cloudflare, không mở cổng nào trên router. Chế độ nhanh cho địa chỉ ngẫu nhiên dạng
`trycloudflare.com` (đổi mỗi lần chạy lại, [Cloudflare chỉ dành cho thử nghiệm](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)).
Dùng lâu dài thì dùng tên miền riêng của bạn qua token tunnel.

## 8. Gỡ cài đặt

```bash
sudo bash eve-cai-dat.sh --go
```

Lệnh dừng Eve, bỏ tự chạy, gỡ trình cập nhật và gỡ biểu tượng. **Giữ lại** mã và dữ liệu ở
`/opt/brain-eve`, thư mục `~/Eve`, khoá ký và các bản sao lưu. Bộ cài in lệnh xoá hẳn nếu bạn muốn
mất toàn bộ dữ liệu.

## 9. Sự cố thường gặp

| Triệu chứng | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| Bấm biểu tượng mà không thấy gì | Eve chưa chạy xong | Chờ tối đa 2 phút. Xem `sudo systemctl status eve-compose.service` |
| Lối tắt Desktop không chạy | GNOME chưa tin lối tắt | Chuột phải > Allow Launching |
| Eve mở trong tab thay vì cửa sổ riêng | Máy chỉ có Firefox | Cài Chromium, Chrome hoặc Edge để có cửa sổ riêng. Dùng được bình thường trong tab |
| Bộ cài báo cổng 8080 đang bận | Chương trình khác dùng cổng | Bộ cài tự đề nghị cổng trống kế tiếp. Chấp nhận hoặc nhập cổng khác |
| Bộ cài báo "Chỉ hỗ trợ Ubuntu" | Bản Linux khác | Chưa hỗ trợ ở v0.1.26 |
| Cần xem lại các bước đã làm | | `/var/log/eve/eve-cai-dat.log` |

## 10. Giới hạn của v0.1.26

- Chỉ Ubuntu 24.04 và 26.04. Chưa có gói `.deb` bấm đúp cài.
- Bộ mở và biểu tượng chưa được kiểm trên máy có màn hình thật cho mọi bản Ubuntu Desktop: nếu thấy
  biểu tượng sai hoặc lối tắt không chạy thì ghi lại ảnh chụp để sửa.
- Windows và macOS dùng bộ cài riêng, làm ở giai đoạn sau.
