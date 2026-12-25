# Phát hành bản Windows và ký để Eve tự cập nhật

Áp dụng từ khi bản Windows được gộp vào `eve`. Lý do: [ADR 0029](../adr/0029-eve-cho-windows.md) mục 9.
ISO/IEC 27001:2022: A.8.19 (cài phần mềm), A.8.24 (dùng mật mã), A.8.32 (quản lý thay đổi).

Bộ cài `.exe` không có chứng chỉ ký mã của Windows. Vì vậy Eve chỉ cài bản mới khi có thẻ git
`windows-vX.Y.Z` ký bằng **khoá phát hành sẵn có** ([ky-tag-phat-hanh.md](ky-tag-phat-hanh.md)). Khoá bí mật chỉ
nằm trên máy của chủ dự án, GitHub không có.

## 0. Trước khi phát hành

Bản Docker nhận bản vá của ffmpeg, Git, Node.js khi dựng lại image. Bản Windows dùng các bản **ghim cứng** ở đầu
`desktop/windows/thanh-phan.py`, không có công cụ nào tự nhắc. Trước mỗi bản, soát bản mới của ffmpeg (đọc tệp của
người lạ nên quan trọng nhất), Git, Node.js, rclone, cloudflared; có bản vá bảo mật thì đổi số phiên bản cùng SHA-256.

Chạy workflow **Windows package** bằng tay trên nhánh sắp gộp (**Actions > Windows package > Run workflow**, khoảng 30 phút):
nó cài, dùng, cập nhật rồi gỡ thật trên máy sạch. Workflow này không tự chạy khi mở pull request.

## 1. Các bước của một bản

| # | Ai làm | Việc |
|---|---|---|
| 1 | Chủ dự án | Ký và đẩy tag `eve-vX.Y.Z` như mọi bản |
| 2 | GitHub | Workflow **Phát hành cho Windows** tạo bộ cài từ đúng commit đó, cài thử trên máy sạch, rồi đưa lên trang Release: `EveBrain-Setup.exe`, `EveBrain-Setup-Web.exe` (bản nhỏ tự tải tệp trước), `EveBrain-Setup.exe.sha256`, `EveBrain-windows.json`, `EveBrain-windows.sigstore.json` (chứng thực nguồn gốc), hai tệp điều khoản và thông báo quyền riêng tư (khoảng 40 phút) |
| 3 | Chủ dự án | Chạy lệnh ở mục 2: tải bộ cài, kiểm nguồn gốc, so SHA-256, cài thử, gõ số phiên bản để ký và đẩy tag `windows-vX.Y.Z` |
| 4 | GitHub | Kiểm chữ ký, so lại với bộ cài trên trang, đăng `EveBrain-windows.update`. Từ lúc này Eve trên Windows báo có bản mới |

Người tải bộ cài mới từ trang Release dùng được ngay sau bước 2. Bước 3 chỉ dành cho máy đã cài Eve.

## 2. Lệnh ký

Cần **GitHub CLI**, cài một lần, không phải đăng nhập:

```powershell
winget install --id GitHub.cli
```

Trong **PowerShell**, tại thư mục kho dùng để ký tag `eve-vX.Y.Z` (thay `X.Y.Z` ở dòng đầu):

```powershell
$v = "X.Y.Z"
git verify-tag "refs/tags/eve-v$v"; if ($?) { git switch --detach "refs/tags/eve-v$v"; if ($?) { powershell -ExecutionPolicy Bypass -File desktop\windows\ky-ban.ps1 -Version $v } }; git switch eve
```

**Không chạy `ky-ban.ps1` từ nhánh vừa `git pull`.** Lệnh trên lấy đúng tệp script nằm trong tag do chính chủ dự án
ký. Ai chiếm được tài khoản GitHub có thể sửa nhánh `eve`, nhưng không sửa được nội dung của tag đã ký.

Kết quả cần có: ba dòng `Good "git" signature for release@eve`, ba lần `Verification succeeded` (tệp mô tả, bộ cài đủ, bộ cài nhỏ), cuối cùng
là `Xong.`. Lệnh dừng mà không ký khi tag `eve-vX.Y.Z` sai chữ ký, bộ cài không phải do GitHub tạo từ đúng
commit của tag đó, SHA-256 không khớp hoặc số gõ vào khác số phiên bản.

Vì sao phải kiểm nguồn gốc: ai chiếm được tài khoản GitHub có thể thay cả bộ cài lẫn tệp mô tả trên trang
Release, khi đó SHA-256 vẫn khớp. Chứng thực (attestation) gắn từng tệp với workflow và commit đã tạo ra nó.
Commit được so với tag do chủ dự án tự ký, nên bộ cài tạo từ mã nguồn khác bị từ chối trước khi mở.
Khi cài thử, nên dùng **Windows Sandbox** hoặc máy ảo thay cho máy đang giữ khoá ký.

Lần phát hành đầu tiên cũng là lần đầu bước kiểm nguồn gốc chạy với chứng thực thật. Nếu nó báo lỗi thì
đừng ký: người dùng vẫn cài mới được, chỉ chưa tự cập nhật.

## 3. Khi có sự cố

| Tình huống | Cách xử lý |
|---|---|
| Bản đã ký có lỗi | Phát hành bản mới hơn. Eve không hạ phiên bản, xoá tag không thu hồi được bản đã cài |
| Muốn dừng ngay việc cập nhật | Xoá tệp `EveBrain-windows.update` trên trang Release. Máy chưa cài thì không thấy bản đó nữa, máy đã thấy từ trước vẫn cài được |
| Chưa muốn phát hành cho Windows | Không làm bước 3 |
| Khoá bị lộ | Phát hành bản có khoá mới trong `server/eve/desktop/signed.py` (`KEYS`), ký bản đó bằng khoá cũ. Bản kế tiếp bỏ khoá cũ. Làm thêm các bước ở [ky-tag-phat-hanh.md](ky-tag-phat-hanh.md) mục 4 |
| Điều khoản sử dụng thay đổi | Sửa hai tệp `desktop/windows/bo-cai/dieu-khoan.*.txt`, tăng `TERMS` trong `bo-cai.nsi`: lần cập nhật đó hỏi đồng ý lại |
