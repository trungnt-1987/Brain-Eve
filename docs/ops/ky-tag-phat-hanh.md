# Ký tag phát hành bằng khoá SSH

Áp dụng từ M9 PR11b. Lý do: [ADR 0013](../adr/0013-trinh-cap-nhat-tren-may-chu.md) mục 9.1.

Nút "Cập nhật ngay" chỉ cập nhật lên bản có tag `eve-vX.Y.Z` **ký bằng khoá SSH của chủ dự án**, với
khoá công khai đã ghim trên máy chủ. Tag ký bằng GPG (OpenPGP) hay X.509 không được nhận. Kẻ chiếm
được tài khoản GitHub hay quyền ghi kho cũng không tạo được bản phát hành hợp lệ, vì khoá ký chỉ nằm
trên máy của anh.

Các lệnh dưới chạy trong **PowerShell** trên máy của anh (Windows, Git for Windows), trong thư mục kho
mã Eve. Cần OpenSSH 8.2 trở lên: `ssh-keygen -V` không báo lỗi và `ssh -V` in `OpenSSH_8.2` trở lên.

## 1. Tạo khoá ký (một lần)

```powershell
ssh-keygen -t ed25519 -C "eve-release-signing" -f "$env:USERPROFILE\.ssh\eve_release_signing"
```

- Đặt **passphrase** khi được hỏi. Mỗi lần ký tag git sẽ hỏi lại passphrase này.
- Kết quả: hai tệp `eve_release_signing` (khoá bí mật, **không bao giờ** gửi đi đâu) và
  `eve_release_signing.pub` (khoá công khai, chép lên máy chủ ở
  [trinh-cap-nhat.md](trinh-cap-nhat.md) mục 7.2).
- Đây là khoá riêng cho việc ký, khác khoá dùng để đăng nhập SSH hay đẩy lên GitHub.

Sao lưu khoá bí mật ra chỗ an toàn ngoài máy (ví dụ cùng chỗ với `master.key`, trong
`03-backup`, mã hoá). Mất khoá thì làm lại mục 1 và mục 7.2 trên máy chủ.

### Ký từ nhiều máy (Windows và macOS)

Mỗi máy một khoá riêng, không chép khoá bí mật qua lại. Trên macOS tạo khoá bằng
`ssh-keygen -t ed25519 -C "eve-release-signing-mac" -f ~/.ssh/eve_release_signing` (mục 2 thay
`$env:USERPROFILE\.ssh\` bằng `~/.ssh/`). Trên máy chủ mỗi khoá là một dòng trong
`allowed_signers`, thêm bằng `sudo tee -a` để không ghi đè dòng cũ ([trinh-cap-nhat.md](trinh-cap-nhat.md)
mục 7.2). Mất hay lộ một máy thì chỉ xoá dòng của máy đó (mục 4).

## 2. Cấu hình git trong kho Eve (một lần)

Chỉ đặt cho kho này (không có `--global`):

```powershell
git config gpg.format ssh
git config user.signingkey "$env:USERPROFILE\.ssh\eve_release_signing.pub"
$pub = Get-Content "$env:USERPROFILE\.ssh\eve_release_signing.pub"
Set-Content -Encoding ascii "$env:USERPROFILE\.ssh\eve_allowed_signers" "release@eve namespaces=`"git`" $pub"
git config gpg.ssh.allowedSignersFile "$env:USERPROFILE\.ssh\eve_allowed_signers"
git config --get gpg.format
```

Kết quả cần có: dòng cuối in `ssh`. Tệp `eve_allowed_signers` giúp máy anh tự kiểm chữ ký ở bước 3,
giống hệt cách máy chủ kiểm.

Không bắt buộc: thêm khoá công khai vào GitHub ở **Settings > SSH and GPG keys > New SSH key**, chọn
**Key type: Signing Key**. GitHub sẽ hiện chữ "Verified" cạnh tag. Máy chủ không dựa vào việc này.

## 3. Mỗi lần phát hành

| # | Việc | Lệnh hoặc chỗ kiểm |
|---|---|---|
| 1 | Đang ở nhánh `eve`, đã gộp bản phát hành, kéo về mới nhất | `git switch eve; git pull` |
| 2 | Số phiên bản trong mã đúng bản sắp phát hành | `server/eve/__init__.py`: `__version__ = "X.Y.Z"` |
| 3 | `CHANGELOG.md` có mục `## [X.Y.Z] - YYYY-MM-DD` | Quy ước ở [trinh-cap-nhat.md](trinh-cap-nhat.md) mục 6 |
| 4 | Tạo tag **có chữ ký** | `git tag -s eve-vX.Y.Z -m "Eve One vX.Y.Z"` |
| 5 | Kiểm chữ ký trên máy mình | `git verify-tag eve-vX.Y.Z` |
| 6 | Đẩy tag | `git push origin eve-vX.Y.Z` |

Trước bước 4, chạy `git log -1` rồi so mã commit với commit gộp của PR đã duyệt. Mọi máy chạy Eve tin nội dung
được ký ở bước này, nên không ký khi thấy commit lạ.

Bước 2 và 3 được kiểm sớm hơn, ngay trong PR vào `eve` (từ v0.1.8): việc CI "Release version (PR vào eve)" báo đỏ nếu `__version__` không lớn hơn bản trên `eve`, nếu `web/package.json`, `web/package-lock.json`, dòng "Phiên bản áp dụng" của tài liệu trợ giúp khác số đó, hoặc nếu thiếu mục CHANGELOG và `docs/release/vX.Y.Z.md`. PR đầu tiên của v0.1.8 đã suýt được gộp với số 0.1.7, vì trước đây chỉ kiểm lúc đẩy tag (sau khi gộp).

Kết quả cần có ở bước 5: `Good "git" signature for release@eve with ED25519 key SHA256:...`.

Trang GitHub Release (từ v0.1.7) tự tạo sau bước 6: workflow `.github/workflows/phat-hanh.yml` kiểm
chữ ký của tag bằng khoá ký ghim trong `deploy/eve-cai-dat.sh`, kiểm tag nằm trên `eve` và khớp
`__version__`, rồi tạo Release "Eve vX.Y.Z" (bản mới nhất) với nội dung là mục `## [X.Y.Z]` của
`CHANGELOG.md`. Release đã có thì giữ nguyên. Xem kết quả ở tab Actions, mục "Phát hành". Tag sai
chữ ký, không ở `eve` hoặc thiếu mục CHANGELOG thì lượt chạy báo lỗi và không tạo Release.

Vì sao bước 2 quan trọng: sau khi chạy bản mới, trình cập nhật so số phiên bản Eve báo với số trong
tag. Lệch thì nó coi bản mới lỗi (`wrong_version`) và tự quay lại.

Đặt nhầm tag mà **chưa đẩy**: `git tag -d eve-vX.Y.Z` rồi làm lại bước 4. Đã đẩy rồi thì không dời
tag: máy chủ giữ tag cũ và báo "tag bị chuyển" ([trinh-cap-nhat.md](trinh-cap-nhat.md) mục 4); hãy
phát hành bản kế tiếp.

Muốn bỏ một bản đã phát hành (có lỗi) thì **phát hành bản mới hơn**, không xoá tag: tag đã ký bị xoá
trên GitHub vẫn có thể được ai đó đẩy lại và vẫn hợp lệ, còn trình cập nhật luôn chỉ lên bản mới
nhất.

## 4. Khi khoá bị lộ hoặc nghi bị lộ

1. Trên máy chủ, xoá ngay dòng của khoá đó trong `/etc/eve-updater/allowed_signers` (bằng
   `sudo nano`). Từ lúc đó không bản nào ký bằng khoá này được cập nhật.
2. Tạo khoá mới (mục 1), ghim khoá mới (mục 7.2 của trinh-cap-nhat.md), cấu hình lại git (mục 2).
3. Ghi sự kiện vào `docs/isms/danh-gia/` (ngày, cách phát hiện, cách xử lý).

Các tag cũ ký bằng khoá đã gỡ sẽ không còn được coi là có chữ ký. Bản đang chạy không bị ảnh hưởng;
chỉ cần bản phát hành kế tiếp ký bằng khoá mới.
