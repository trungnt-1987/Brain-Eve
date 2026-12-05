# Cài Eve bằng một lệnh và cài cho người thử

Áp dụng từ v0.0.3 (Đợt 1: A11, A12, D1–D5). Lý do thiết kế: [ADR 0016](../adr/0016-goi-cai-dat-cho-nguoi-thu.md).
ISO/IEC 27001:2022: A.8.32 (quản lý thay đổi), A.5.17 (thông tin xác thực), A.8.9 (cấu hình).

Một tệp `eve-vX.Y.Z.run` (khoảng 6 MB) chứa bộ cài và mã của bản phát hành đã ký. Máy người thử
**không cần GitHub**, không cần deploy key. Cùng tệp đó dùng để nạp bản mới cho máy đã cài.

## 1. Điều kiện của máy cài

| Hạng mục | Yêu cầu |
|---|---|
| Hệ điều hành | Ubuntu 24.04 hoặc 26.04, amd64 hoặc arm64 |
| RAM, đĩa | Ít nhất 2 GB RAM, 10 GB trống |
| Quyền | Một tài khoản có `sudo` |
| Mạng | Ra Internet được (tải Docker, image gốc và thư viện lúc build) |

Bộ cài tự kiểm tra các điều kiện này trước khi làm gì, và tự cài các gói còn thiếu từ kho apt chính
thức (Docker Engine từ kho của Docker, kèm buildx và compose; các gói khác từ kho Ubuntu).

## 2. Tạo tệp cài đặt (trên máy người phát hành)

Làm sau khi đã ký và đẩy tag `eve-vX.Y.Z` theo [ky-tag-phat-hanh.md](../ops/ky-tag-phat-hanh.md).
Trong bản clone dùng để ký (Git Bash trên Windows):

```bash
git fetch origin eve:eve --tags
bash deploy/tao-goi-cai-dat.sh eve-vX.Y.Z
```

Kết quả cần có: `Good "git" signature for release@eve`, rồi `Đã tạo eve-vX.Y.Z.run` kèm mã SHA-256.

Lệnh dừng nếu tag không có chữ ký hợp lệ hoặc không nằm trên nhánh `eve`. Bộ cài trong tệp lấy từ
chính tag đó, không lấy từ thư mục làm việc.

## 3. Cài cho một máy

1. Chép `eve-vX.Y.Z.run` lên máy (WinSCP hoặc `scp`).
2. Kiểm tệp trước khi chạy: tệp chạy bằng root, và bộ cài bên trong không tự kiểm được chính nó.

   ```bash
   sha256sum eve-vX.Y.Z.run
   ```

   Kết quả phải trùng mã SHA-256 mà lệnh tạo tệp đã in (mục 2). Lấy mã đó từ máy phát hành, không
   lấy từ cùng chỗ với tệp. Khác thì không chạy.
3. Đăng nhập SSH bằng tài khoản có `sudo`, chạy:

   ```bash
   sudo bash eve-vX.Y.Z.run
   ```

4. Bộ cài hỏi ba việc:
   - **Dấu vân tay khoá ký**: so với dấu vân tay của khoá ký bạn giữ
     (`ssh-keygen -lf eve_release_signing.pub`), khớp thì gõ `co`. Đây là lúc ghim khoá: mọi bản
     cập nhật sau chỉ được cài khi ký bằng khoá này.
   - **Mở Eve thế nào**: `1` chỉ máy này (127.0.0.1, mặc định; dùng kèm Cloudflare Tunnel hoặc đường
     hầm SSH) hoặc `2` mạng LAN.
   - **Cổng**: mặc định 8080. Nếu 8080 đã có dịch vụ khác dùng, bộ cài báo tên dịch vụ đó và đề xuất
     cổng trống gần nhất; bấm Enter để dùng, hoặc gõ cổng khác.
5. Cuối cùng bộ cài in địa chỉ mở Eve và **mã thiết lập** (dùng một lần, hết hạn sau 24 giờ). Gửi mã
   cho người dùng qua kênh riêng. Người dùng mở Eve, nhập mã, tự đặt tên đăng nhập, mật khẩu và quét
   mã QR vào ứng dụng xác thực. Người cài không biết mật khẩu hay khoá xác thực của họ (ADR 0015).
   Ở chế độ mạng LAN, Eve chạy `http` thường: ai nghe được mạng LAN thấy mã thiết lập, mật khẩu và
   khoá xác thực lúc thiết lập. Nên thiết lập qua đường hầm SSH
   (`ssh -L 8080:127.0.0.1:<cổng> <tài khoản>@<máy Eve>`, rồi mở `http://localhost:8080`), hoặc
   đặt Eve sau HTTPS trước khi dùng thật.
6. Sao lưu `deploy/volumes/keys/master.key` ra chỗ an toàn ngoài máy, theo
   [khoa-chu-va-sao-luu.md](../security/khoa-chu-va-sao-luu.md).

Bộ cài làm những gì: tạo tài khoản sở hữu mã (người gọi `sudo`, hoặc tài khoản hệ thống `evehost`),
đặt mã ở `/opt/brain-eve` (không thừa kế ACL), gói mã ở `/var/lib/eve-goi/eve.bundle`, tạo `.env`,
thư mục dữ liệu đúng quyền, build, khoá chủ, CSDL, tự chạy khi khởi động (`eve-compose.service`), và
trình cập nhật (kiểm tra mỗi ngày 03:00, nút "Cập nhật ngay"). Không kèm Claude Code (D4): ai cần thì
bật `EVE_EXTRAS=claude-code` trong `.env` rồi build lại.

Tuỳ chọn: `sudo bash eve-vX.Y.Z.run --help`. Chạy không hỏi (ví dụ qua script):
`--tu-dong --van-tay SHA256:… --mang lan|may-nay`.

Nhật ký: `/var/log/eve/eve-cai-dat.log` (chỉ root đọc). Không ghi mã thiết lập, mật khẩu hay khoá bí mật.
Lỗi giữa chừng thì sửa nguyên nhân rồi chạy lại đúng lệnh cũ: bước nào đã xong sẽ được bỏ qua.

## 4. Đưa bản mới tới máy đã cài

1. Tạo `eve-vX.Y.Z.run` của bản mới (mục 2) và chép lên máy.
2. Chạy `sudo bash eve-vX.Y.Z.run`. Bộ cài thấy Eve đã cài nên chỉ nạp gói bản mới (vài giây), không
   build, không đổi gì của Eve đang chạy.
3. Người dùng mở **Cài đặt > Cập nhật**, thấy bản mới, bấm **Cập nhật ngay**. Máy chủ kiểm chữ ký,
   sao lưu, kiểm tra sức khoẻ 3 phút và tự quay lại nếu lỗi, như mọi lần
   ([trinh-cap-nhat.md](../ops/trinh-cap-nhat.md)).

Muốn chạy lại toàn bộ cài đặt (sửa một bản cài hỏng): thêm `--cai-lai`.

## 5. Gỡ

```bash
sudo bash eve-vX.Y.Z.run --go
```

Gõ `go` để xác nhận. Eve dừng, bỏ tự chạy và trình cập nhật. **Giữ lại** mã, dữ liệu
(`/opt/brain-eve/deploy/volumes`), khoá ký đã ghim, gói mã và bản sao lưu. Lệnh in sẵn câu lệnh xoá
hẳn nếu muốn (mất toàn bộ dữ liệu).

## 6. Mở thử nghiệm (A12)

- Kho mã vẫn **Private**. Người thử là người chủ dự án chọn; bản cài cho họ là v0.0.3 đầy đủ, không
  có gói thử riêng (P3).
- Tệp `.run` chứa toàn bộ lịch sử mã của nhánh `eve`, kể cả `docs/isms` (D5: giữ nguyên). Ai có tệp
  đọc được mã. Chỉ gửi tệp cho người thử đã chọn, qua kênh riêng; không đăng công khai.
- Quét bí mật toàn bộ lịch sử (B3, 05/12/2026): không có bí mật thật; một cảnh báo sai đã ghi vào
  `.gitleaksignore`.
- Ngừng thử nghiệm với một máy: gỡ theo mục 5; không cần thu hồi gì trên GitHub.

## 7. Cách cũ: lấy mã từ GitHub

Không có gói (chạy `deploy/eve-cai-dat.sh` trực tiếp) thì bộ cài lấy mã từ GitHub bằng một deploy
key chỉ đọc của riêng máy đó: bộ cài tạo khoá, in khoá công khai, chờ thêm vào kho
(**Settings > Deploy keys**, không đánh dấu "Allow write access"), rồi làm tiếp như mục 3. Khoá máy
chủ của github.com được kiểm theo dấu vân tay công bố của GitHub.
