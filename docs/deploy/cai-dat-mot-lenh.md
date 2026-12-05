# Cài Eve bằng một lệnh và cài cho người thử

Áp dụng từ v0.0.3 (Đợt 1: A11, A12, D1–D5). Lý do thiết kế:
[ADR 0016](../adr/0016-cai-dat-cho-nguoi-thu-bang-deploy-key.md).
ISO/IEC 27001:2022: A.5.15, A.5.18 (cấp và thu hồi quyền), A.8.32 (quản lý thay đổi), A.8.9 (cấu hình).

Bộ cài là một tệp `deploy/eve-cai-dat.sh` (khoảng 25 KB). Mã lấy từ kho GitHub Private bằng một
**deploy key chỉ đọc của riêng máy đó**: bộ cài tạo khoá ngay trên máy, người cài dán khoá công khai
lên GitHub. Sau đó máy tự thấy bản mới, người dùng chỉ bấm "Cập nhật ngay".

## 1. Điều kiện của máy cài

| Hạng mục | Yêu cầu |
|---|---|
| Hệ điều hành | Ubuntu 24.04 hoặc 26.04, amd64 hoặc arm64 |
| RAM, đĩa | Ít nhất 2 GB RAM, 10 GB trống |
| Quyền | Một tài khoản có `sudo` |
| Mạng | Ra Internet được; tới `github.com` cổng 22 (SSH) để lấy mã và bản cập nhật |

Bộ cài tự kiểm tra các điều kiện này trước khi làm gì, và tự cài các gói còn thiếu từ kho apt chính
thức (Docker Engine từ kho của Docker, kèm buildx và compose; các gói khác từ kho Ubuntu).

## 2. Lấy bộ cài

Dùng bộ cài của chính bản phát hành đã ký, lấy từ bản clone của bạn (Git Bash trên Windows):

```bash
git fetch origin --tags
git show eve-vX.Y.Z:deploy/eve-cai-dat.sh > eve-cai-dat.sh
```

Chép `eve-cai-dat.sh` lên máy cài (WinSCP hoặc `scp`).

## 3. Cài cho một máy

1. Đăng nhập SSH vào máy bằng tài khoản có `sudo`, chạy:

   ```bash
   sudo bash eve-cai-dat.sh
   ```

2. **Deploy key:** bộ cài in một dòng `ssh-ed25519 AAAA… eve-deploy@<tên máy>`. Trên GitHub, mở kho
   Brain-Eve > **Settings > Deploy keys > Add deploy key**:
   - **Title:** tên máy (để sau này biết khoá nào của máy nào);
   - **Key:** dán dòng vừa in;
   - **KHÔNG** đánh dấu "Allow write access".

   Bấm **Add key**, quay lại cửa sổ SSH và bấm Enter. Bộ cài thử đọc kho; chưa được thì in lại khoá
   và chờ tiếp.
3. **Dấu vân tay khoá ký:** so với dấu vân tay của khoá ký bạn giữ
   (`ssh-keygen -lf eve_release_signing.pub`), khớp thì gõ `co`. Đây là lúc ghim khoá: mọi bản cập
   nhật sau chỉ được cài khi ký bằng khoá này.
4. **Mở Eve thế nào:** `1` chỉ máy này (127.0.0.1, mặc định; dùng kèm Cloudflare Tunnel hoặc đường
   hầm SSH) hoặc `2` mạng LAN.
5. **Cổng:** mặc định 8080. Nếu 8080 đã có dịch vụ khác dùng, bộ cài báo tên dịch vụ đó và đề xuất
   cổng trống gần nhất; bấm Enter để dùng, hoặc gõ cổng khác.
6. Cuối cùng bộ cài in địa chỉ mở Eve và **mã thiết lập** (dùng một lần, hết hạn sau 24 giờ). Gửi mã
   cho người dùng qua kênh riêng. Người dùng mở Eve, nhập mã, tự đặt tên đăng nhập, mật khẩu và quét
   mã QR vào ứng dụng xác thực. Người cài không biết mật khẩu hay khoá xác thực của họ (ADR 0015).
   Ở chế độ mạng LAN, Eve chạy `http` thường: ai nghe được mạng LAN thấy mã thiết lập, mật khẩu và
   khoá xác thực lúc thiết lập. Nên thiết lập qua đường hầm SSH
   (`ssh -L 8080:127.0.0.1:<cổng> <tài khoản>@<máy Eve>`, rồi mở `http://localhost:8080`), hoặc
   đặt Eve sau HTTPS trước khi dùng thật.
7. Sao lưu `deploy/volumes/keys/master.key` ra chỗ an toàn ngoài máy, theo
   [khoa-chu-va-sao-luu.md](../security/khoa-chu-va-sao-luu.md).

Bộ cài làm những gì: tạo tài khoản sở hữu mã (người gọi `sudo`, hoặc tài khoản hệ thống `evehost`),
tạo deploy key trong `~/.ssh` của tài khoản đó (quyền 600, không rời máy), đặt mã ở `/opt/brain-eve`
(không thừa kế ACL) và lấy bản phát hành đã ký mới nhất, tạo `.env`, thư mục dữ liệu đúng quyền,
build, khoá chủ, CSDL, tự chạy khi khởi động (`eve-compose.service`), và trình cập nhật (kiểm tra mỗi
ngày 03:00, nút "Cập nhật ngay"). Không kèm Claude Code (D4): ai cần thì bật `EVE_EXTRAS=claude-code`
trong `.env` rồi build lại.

Tuỳ chọn: `sudo bash eve-cai-dat.sh --help`. Chạy không hỏi (ví dụ qua script):
`--tu-dong --van-tay SHA256:… --mang lan|may-nay` (deploy key phải được thêm trên GitHub trước).

Nhật ký: `/var/log/eve/eve-cai-dat.log` (chỉ root đọc). Không ghi mã thiết lập, mật khẩu hay khoá bí
mật. Lỗi giữa chừng thì sửa nguyên nhân rồi chạy lại đúng lệnh cũ: bước nào đã xong sẽ được bỏ qua.

## 4. Bản mới

Không phải làm gì trên máy. Khi có tag `eve-vX.Y.Z` mới đã ký trên nhánh `eve`, trình cập nhật thấy
bản mới trong lần kiểm tra lúc 03:00 (hoặc khi bấm **Kiểm tra lại**). Người dùng mở
**Cài đặt > Cập nhật** và bấm **Cập nhật ngay**. Máy chủ kiểm chữ ký, sao lưu, kiểm tra sức khoẻ
3 phút và tự quay lại nếu lỗi ([trinh-cap-nhat.md](../ops/trinh-cap-nhat.md)).

Chạy lại bộ cài trên máy đã cài không đổi phiên bản Eve; nó chỉ sửa những bước còn thiếu.

## 5. Ngừng cho một máy, gỡ

- **Ngừng cấp quyền cho một máy:** GitHub > Brain-Eve > **Settings > Deploy keys**, xoá khoá mang tên
  máy đó. Máy không lấy được mã hay bản mới nữa; các máy khác không ảnh hưởng.
- **Gỡ Eve khỏi máy:**

  ```bash
  sudo bash eve-cai-dat.sh --go
  ```

  Gõ `go` để xác nhận. Eve dừng, bỏ tự chạy và trình cập nhật. **Giữ lại** mã, dữ liệu
  (`/opt/brain-eve/deploy/volumes`), khoá ký đã ghim và bản sao lưu. Lệnh in sẵn câu lệnh xoá hẳn nếu
  muốn (mất toàn bộ dữ liệu), và nhắc xoá deploy key trên GitHub.

## 6. Mở thử nghiệm (A12)

- Kho mã vẫn **Private**. Người thử là người chủ dự án chọn; bản cài cho họ là v0.0.3 đầy đủ, không
  có gói thử riêng (P3).
- Ai có `sudo` trên máy thử đọc được deploy key, nên đọc được toàn bộ mã và lịch sử của kho, kể cả
  `docs/isms` (D5: giữ nguyên), cho tới khi khoá bị xoá. Chỉ cài cho người thử đã chọn.
- Quét bí mật toàn bộ lịch sử (B3, 05/12/2026): không có bí mật thật; một cảnh báo sai đã ghi vào
  `.gitleaksignore`.
- Rà danh sách Deploy keys định kỳ (gợi ý: mỗi bản phát hành) và xoá khoá của máy không còn dùng.
