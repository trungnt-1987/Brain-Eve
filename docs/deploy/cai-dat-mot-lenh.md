# Cài Eve bằng một lệnh và cài cho người thử

Áp dụng từ v0.0.3 (Đợt 1: A11, A12, D1–D5). Lý do thiết kế:
[ADR 0017](../adr/0017-cong-khai-kho.md) (kho công khai) và
[ADR 0016](../adr/0016-cai-dat-cho-nguoi-thu-bang-deploy-key.md) (kho riêng, deploy key).
ISO/IEC 27001:2022: A.5.15, A.5.18 (cấp và thu hồi quyền), A.8.32 (quản lý thay đổi), A.8.9 (cấu hình).

Bộ cài là một tệp `deploy/eve-cai-dat.sh` (khoảng 25 KB). Mã lấy từ kho GitHub công khai qua
https, **không cần khoá hay tài khoản GitHub**. Sau đó máy tự thấy bản mới, người dùng chỉ bấm
"Cập nhật ngay". Cài từ một kho riêng (Private) thì xem mục 7.

> **Máy Linux cá nhân có giao diện (Ubuntu Desktop):** dùng thêm `--may-ca-nhan` để có biểu tượng
> Eve Brain, thư mục `~/Eve` và Eve chỉ mở trên máy này. Xem
> [cai-dat-may-ca-nhan-linux.md](cai-dat-may-ca-nhan-linux.md) (từ v0.1.26).

## 1. Điều kiện của máy cài

| Hạng mục | Yêu cầu |
|---|---|
| Hệ điều hành | Ubuntu 24.04 hoặc 26.04, amd64 hoặc arm64 |
| RAM, đĩa | Ít nhất 2 GB RAM, 10 GB trống |
| Khuyến nghị | 2 CPU, 4 GB RAM, 40 GB đĩa trống (không chặn, chỉ là mức nên dùng) |
| Quyền | Một tài khoản có `sudo` |
| Mạng | Ra Internet được, tới `github.com` (https) để lấy mã và bản cập nhật |

Bộ cài tự kiểm tra các điều kiện này trước khi làm gì, và tự cài các gói còn thiếu từ kho apt chính
thức (Docker Engine từ kho của Docker, kèm buildx và compose; các gói khác từ kho Ubuntu).

## 2. Lấy bộ cài

Trên máy cài, tải bộ cài của bản phát hành mới nhất (nhánh `eve` luôn là bản phát hành mới nhất,
không phải tra số bản):

```bash
curl -fsSLO https://raw.githubusercontent.com/trungnt-1987/Brain-Eve/eve/deploy/eve-cai-dat.sh
```

Cần đúng một bản cụ thể thì thay `eve` bằng tag, ví dụ `eve-v0.1.0`.

Kết quả cần có: tệp `eve-cai-dat.sh` trong thư mục hiện tại (`ls -l eve-cai-dat.sh`). Tệp đến qua
https từ chính kho trên GitHub; mã Eve mà bộ cài lấy về thì được kiểm chữ ký trước khi cài (mục 3,
bước 2). Chỉ tải bộ cài từ đúng địa chỉ kho này.

Cách khác: lấy từ bản clone của bạn (`git show eve-vX.Y.Z:deploy/eve-cai-dat.sh > eve-cai-dat.sh`)
rồi chép lên máy (WinSCP hoặc `scp`).

## 3. Cài cho một máy

1. Đăng nhập SSH vào máy bằng tài khoản có `sudo`, chạy:

   ```bash
   sudo bash eve-cai-dat.sh
   ```

2. **Khoá ký:** từ v0.1.0 bộ cài có sẵn khoá công khai ký bản phát hành Eve (dấu vân tay
   `SHA256:2TeGoxCUc/TDbjhe2X28+6yBW/FeHVHs6C87bvzbX+U`, ghi cả trong `README.md`), kiểm nó ký hợp lệ
   tag rồi tự ghim, không hỏi. Chỉ khi khoá đó không ký tag nào (đã đổi khoá) bộ cài mới in dấu vân
   tay lấy từ chữ ký của tag để so, khớp thì gõ `co`. Mọi bản cập nhật sau chỉ được cài khi ký bằng
   khoá đã ghim.
3. **Mở Eve thế nào:** `1` mạng LAN (mặc định, như bản Docker của mã nguồn mẫu: máy khác trong mạng
   mở được `http://<IP máy>:cổng`; Eve luôn đòi đăng nhập, không có chế độ tắt) hoặc `2` chỉ máy này
   (127.0.0.1, dùng kèm Cloudflare Tunnel hoặc đường hầm SSH). Bộ cài không còn ghi
   `EVE_ALLOWED_HOSTS`, `EVE_ALLOWED_ORIGINS`, `EVE_COOKIE_SECURE`: đổi IP máy không phải sửa gì
   (xem [Địa chỉ truy cập](../ops/dia-chi-truy-cap.md)). Máy đã có `.env` giữ nguyên cấu hình cũ.
4. **Cổng:** mặc định 8080. Nếu 8080 đã có dịch vụ khác dùng, bộ cài báo tên dịch vụ đó và đề xuất
   cổng trống gần nhất; bấm Enter để dùng, hoặc gõ cổng khác.
5. **Tài khoản chủ** (ADR 0020): bộ cài hỏi `1` cài để tự dùng (mặc định) hay `2` cài cho người
   khác.
   - **Tự dùng:** nhập tên đăng nhập (Enter = `admin`) và mật khẩu (ít nhất 12 ký tự, nhập hai lần).
     Bấm Enter ở ô mật khẩu thì Eve tự tạo mật khẩu 20 ký tự và in ra màn hình **một lần**: chép
     ngay, đăng nhập rồi đổi sang mật khẩu của bạn. Mật khẩu không ghi vào nhật ký hay `.env`.
   - **Cho người khác** (hoặc chạy với `--cho-nguoi-khac`): bộ cài in **mã thiết lập** (dùng một
     lần, hết hạn sau 24 giờ). Gửi mã cho người dùng qua kênh riêng. Người dùng mở Eve, nhập mã, tự
     đặt tên đăng nhập và mật khẩu. Người cài không biết mật khẩu của họ (ADR 0015).
   - Xác thực 2 lớp không bắt buộc. Người dùng bật sau ở Cài đặt > Tài khoản và bảo mật > Xác thực 2
     lớp (nên bật).
   - Với `--tu-dong` (không hỏi gì): tài khoản `admin`, mật khẩu tự tạo.
   Ở chế độ mạng LAN, Eve chạy `http` thường: ai nghe được mạng LAN thấy mã thiết lập và mật khẩu
   lúc thiết lập. Nên thiết lập qua đường hầm SSH
   (`ssh -L 8080:127.0.0.1:<cổng> <tài khoản>@<máy Eve>`, rồi mở `http://localhost:8080`), hoặc
   đặt Eve sau HTTPS trước khi dùng thật.
6. Sao lưu `deploy/volumes/keys/master.key` ra chỗ an toàn ngoài máy, theo
   [khoa-chu-va-sao-luu.md](../security/khoa-chu-va-sao-luu.md).

Bộ cài làm những gì: tạo tài khoản sở hữu mã (người gọi `sudo`, hoặc tài khoản hệ thống `evehost`),
đặt mã ở `/opt/brain-eve`
(không thừa kế ACL) và lấy bản phát hành đã ký mới nhất, tạo `.env`, thư mục dữ liệu đúng quyền,
build, khoá chủ, CSDL, tự chạy khi khởi động (`eve-compose.service`), và trình cập nhật (kiểm tra mỗi
ngày 03:00, nút "Cập nhật ngay"). Từ v0.1.0 bản build luôn kèm Claude Code (đăng nhập Claude bằng
tài khoản Pro/Max ở trang Models), giống bản mẫu; không cần bật gì thêm. Quyết định D4 cũ (không
kèm, phải đặt `EVE_EXTRAS=claude-code`) đã bỏ ngày 10/12/2026.

Tuỳ chọn: `sudo bash eve-cai-dat.sh --help`. Chạy không hỏi (ví dụ qua script):
`--tu-dong --van-tay SHA256:… --mang lan|may-nay`.

Nhật ký: `/var/log/eve/eve-cai-dat.log` (chỉ root đọc). Không ghi mã thiết lập, mật khẩu hay khoá bí
mật. Lỗi giữa chừng thì sửa nguyên nhân rồi chạy lại đúng lệnh cũ: bước nào đã xong sẽ được bỏ qua.

## 4. Bản mới

Không phải làm gì trên máy. Khi có tag `eve-vX.Y.Z` mới đã ký trên nhánh `eve`, trình cập nhật thấy
bản mới trong lần kiểm tra lúc 03:00 (hoặc khi bấm **Kiểm tra lại**). Người dùng mở
**Cài đặt > Cập nhật** và bấm **Cập nhật ngay**. Máy chủ kiểm chữ ký, sao lưu, kiểm tra sức khoẻ
3 phút và tự quay lại nếu lỗi ([trinh-cap-nhat.md](../ops/trinh-cap-nhat.md)).

Chạy lại bộ cài trên máy đã cài không đổi phiên bản Eve; nó chỉ sửa những bước còn thiếu.

### 4.1. Máy đã cài Eve từ trước (không qua bộ cài)

Máy cài bằng tay (như VPS cài trước v0.0.3) có thể lên trình cập nhật bằng **một lệnh**, dùng chính
bộ cài này, không build lại và không khởi động lại Eve:

```bash
curl -fsSLO https://raw.githubusercontent.com/trungnt-1987/Brain-Eve/eve/deploy/eve-cai-dat.sh
sudo bash eve-cai-dat.sh --chi-cap-nhat --xem-truoc   # chỉ liệt kê tệp sẽ đổi, chưa ghi gì
sudo bash eve-cai-dat.sh --chi-cap-nhat               # làm thật
```

Bộ cài tự tìm thư mục Eve từ unit trình cập nhật đang có (hoặc `eve-compose.service`), tự lấy tài
khoản sở hữu mã từ chính kho, rồi lấy tag đã ký mới nhất, kiểm chữ ký bằng khoá đã ghim (chưa ghim
thì ghim như mục 3, bước 2), thử chạy trình cập nhật mới (`selftest`) và chỉ khi đạt mới thay:
script trong `/usr/local/lib/eve-updater` và sáu unit systemd của trình cập nhật, tính theo đường
dẫn và tài khoản của máy (`--repo`, `User=`). Tệp nào đổi thì bản cũ giữ cạnh nó với đuôi `.prev`.
Đường dẫn khác `/opt/brain-eve`: thêm `--thu-muc /đường/dẫn`.

Không đụng: `.env`, dữ liệu và khoá, quyền thư mục dữ liệu, container, bản Eve đang chạy. Từ lần
sau trình cập nhật tự cập nhật chính nó sau mỗi lần **Cập nhật ngay**. Chạy lại lệnh khi đã đúng bản
thì không đổi gì. Nếu máy có sửa tay `ReadWritePaths=` hoặc đường dẫn trong unit, đọc kết quả của
`--xem-truoc` trước và sửa lại sau khi chạy (bản cũ ở `*.prev`).

## 5. Gỡ

```bash
sudo bash eve-cai-dat.sh --go
```

Gõ `go` để xác nhận. Eve dừng, bỏ tự chạy và trình cập nhật. **Giữ lại** mã, dữ liệu
(`/opt/brain-eve/deploy/volumes`), khoá ký đã ghim và bản sao lưu. Lệnh in sẵn câu lệnh xoá hẳn nếu
muốn (mất toàn bộ dữ liệu).

## 6. Mở thử nghiệm (A12)

- Kho mã **công khai** trong giai đoạn thử nghiệm (ADR 0017). Bản cài cho người thử là v0.0.3 đầy
  đủ, không có gói thử riêng (P3).
- Người thử báo lỗi ở mục **Issues** của kho, theo mẫu báo lỗi. Lỗ hổng bảo mật thì báo kín theo
  [SECURITY.md](../../SECURITY.md), không mở Issue công khai.
- Quét bí mật toàn bộ lịch sử (B3, 05/12/2026): không có bí mật thật; một cảnh báo sai đã ghi vào
  `.gitleaksignore`.

## 7. Cài từ kho riêng (Private) bằng deploy key

Dùng khi cài từ một bản sao riêng của kho, hoặc nếu kho chính quay lại Private
([ADR 0016](../adr/0016-cai-dat-cho-nguoi-thu-bang-deploy-key.md)):

```bash
sudo bash eve-cai-dat.sh --repo git@github.com:<chủ kho>/<tên kho>.git
```

Bộ cài tạo một **deploy key chỉ đọc của riêng máy đó** và in một dòng
`ssh-ed25519 AAAA… eve-deploy@<tên máy>`. Trên GitHub, mở kho > **Settings > Deploy keys >
Add deploy key**: **Title** là tên máy, **Key** là dòng vừa in, **KHÔNG** đánh dấu "Allow write
access". Bấm **Add key**, quay lại cửa sổ SSH và bấm Enter. Khoá máy chủ github.com được kiểm theo dấu
vân tay GitHub công bố; trình cập nhật dùng cùng khoá. Ngừng cấp quyền cho một máy: xoá khoá mang tên
máy đó trong **Deploy keys**; các máy khác không ảnh hưởng.
