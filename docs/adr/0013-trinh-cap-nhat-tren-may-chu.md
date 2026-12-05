# ADR 0013: Trình cập nhật chạy trên máy chủ, tách khỏi Eve

- Trạng thái: Chấp nhận (28/11/2026). Bước kiểm tra áp dụng ở M9 PR11a; bước cập nhật và quay lại
  bản trước ở PR11b (mục 9).
- Căn cứ: vòng 13 (28/11/2026, câu U1 đến U10) của chủ dự án; ISO/IEC 27001:2022 A.8.2 (quyền
  truy cập đặc quyền), A.8.8 (quản lý lỗ hổng kỹ thuật), A.8.9 (quản lý cấu hình), A.8.19 (cài
  phần mềm lên hệ thống vận hành), A.8.32 (quản lý thay đổi)

## Bối cảnh

Eve chạy trong container `eve-server` với tài khoản uid 10001, không có quyền gì trên máy chủ.
Đến v0.0.x việc lên bản làm bằng tay theo sổ tay vận hành mục 5.2: dừng, sao lưu, `git checkout`
tag mới, build, chạy lại.

Chủ dự án muốn trang Hệ thống > Cập nhật cho biết đang chạy bản nào, có bản mới không, bản mới
mang gì và cần lưu ý gì. Ở bước sau, trang cập nhật bằng một nút, tự sao lưu và tự quay lại khi
lỗi (U5, U9).

Muốn build và chạy lại container thì phải điều khiển Docker trên máy chủ. Gắn `docker.sock` vào
container tương đương cho Eve quyền root trên máy chủ, nên bị loại (U1).

## Quyết định

### 1. Một dịch vụ riêng trên máy chủ

Trình cập nhật là một script Python (`deploy/updater/eve_updater.py`, chỉ dùng thư viện chuẩn,
chạy bằng `python3 -I`) do systemd chạy trên máy chủ, dưới tài khoản đang sở hữu `/opt/brain-eve`.
Tài khoản đó đã có quyền git với kho mã, nên không cần thêm token (U2).

| Unit | Việc |
|---|---|
| `eve-updater-check.service` | Chạy bước kiểm tra một lần (oneshot), có khoá `flock` để hai lần chạy không chồng nhau |
| `eve-updater-check.timer` | Kiểm tra mỗi ngày lúc 03:00 giờ máy chủ, `Persistent=true` (máy tắt lúc 03:00 thì chạy bù khi bật) |
| `eve-updater-check.path` | Chạy kiểm tra khi Eve để lại yêu cầu "Kiểm tra lại" |

Unit dùng `ProtectSystem=strict`, `ProtectHome=read-only`, `NoNewPrivileges`, không capability,
chỉ ghi được vào `/opt/brain-eve/.git` và `deploy/volumes/updater`.

Eve không bao giờ tự hỏi Internet về bản mới. Chỉ trình cập nhật chạy `git fetch`.

### 2. Hai thư mục là ranh giới duy nhất

| Thư mục trên máy chủ | Trong container | Ai ghi | Ai đọc | Quyền |
|---|---|---|---|---|
| `deploy/volumes/updater/state/` | `/var/lib/eve/updater/state` (chỉ đọc, `:ro`) | Trình cập nhật | Eve | Chủ: tài khoản trình cập nhật, `755`; `status.json` là `644` |
| `deploy/volumes/updater/requests/` | `/var/lib/eve/updater/requests` | Eve | Trình cập nhật (đọc rồi xoá) | Chủ: tài khoản trình cập nhật, nhóm 10001, `2770` |

Hai bên chỉ trao đổi tệp. Không có socket, không có cổng mạng, không có lệnh nào Eve gọi được trên
máy chủ.

Mỗi bên coi tệp của bên kia là **đầu vào không tin cậy**:

- Eve mở `status.json` với `O_NOFOLLOW | O_NONBLOCK` và chỉ đọc tệp thường tối đa 1 MB. Eve kiểm
  tra chặt theo lược đồ, bỏ ký tự điều khiển và ký tự đảo chiều (bidi), và hiện mọi chữ dạng văn
  bản, không bao giờ dạng HTML. Mã lỗi lạ đổi thành `internal`.
- Trình cập nhật mở yêu cầu không theo liên kết (symlink) và không chặn (FIFO). Mọi mục khớp
  `check-*.json` (đúng mẫu mà path unit theo dõi) đều bị lấy đi sau mỗi lần chạy: tệp thì xoá,
  thư mục thì đổi sang tên `.bad-<16 hex ngẫu nhiên>`. Nhờ vậy path unit không bị kích lại mãi vì
  một tên lạ. Tệp không phải tệp thường, quá 4 KB, sai tên chặt hoặc sai nội dung thì bị xoá và
  không làm gì. Mỗi mục xử lý riêng, lỗi ở một mục không dừng các mục khác. Tệp tạm `.check-*.tmp`
  của Eve quá 10 phút bị dọn. Tệp tên khác được để nguyên. Yêu cầu hợp lệ cũng chỉ kích hoạt đúng
  một việc là kiểm tra.

### 3. Tệp trạng thái `status.json` (lược đồ 1)

| Trường | Ý nghĩa |
|---|---|
| `schema` | Luôn là `1`; số khác thì Eve báo "không đọc được" |
| `updater` | Phiên bản của trình cập nhật |
| `checked_at` | Lúc kiểm tra xong (ISO 8601, có múi giờ) |
| `check.ok`, `check.error` | Kết quả lần kiểm tra; mã lỗi cố định: `fetch_failed`, `no_branch`, `git_failed`, `changelog_unreadable`, `tag_rejected` (có tag bị loại theo mục 5), `tag_moved` (tag phát hành trên GitHub bị dời sang commit khác), `internal` |
| `host_commit` | Commit đang check out trên máy chủ |
| `releases[]` | Tối đa 10 bản (chủ dự án chọn, bảng giữ/bỏ PR11a B4), mới nhất trước: `tag`, `version`, `commit`, `date`, `migrations` (số migration mới so với bản đang check out, `null` nếu không mới hơn), `sections[]` |
| `sections[]` | Các mục `###` trong `CHANGELOG.md` của tag: `kind` (`features`, `fixes`, `security`, `notes`, `other`), `title`, `items[]` gồm `title` và `summary` (câu đầu) |

Trình cập nhật tự giữ giới hạn của Eve (`migrations` tối đa 999, chữ đã bỏ ký tự vô hình) và giữ
tệp dưới 800 KB: quá thì bớt ghi chú của các bản cũ nhất trước. Eve kiểm từng bản riêng: một bản
sai lược đồ bị bỏ, các bản khác vẫn hiện.

`fetch` lỗi thì trình cập nhật vẫn ghi danh sách bản từ lần lấy được gần nhất, kèm `check.ok =
false`. Lỗi git không bao giờ vào tệp, vì nó có thể chứa địa chỉ kho kèm thông tin đăng nhập. Tệp
chỉ ghi mã lỗi, nhật ký của dịch vụ ghi chi tiết đã che thông tin đăng nhập.

### 4. Yêu cầu "Kiểm tra lại"

Eve ghi `check-<YYYYMMDDTHHMMSSZ>-<8 hex>.json`, nội dung `{schema: 1, action: "check", id,
requested_at, by}`. Eve ghi ra tệp tạm có dấu chấm đầu tên rồi đổi tên, nên path unit không thấy
tệp ghi dở. Tệp có quyền `644`.

Một yêu cầu còn chờ thì dùng lại, không tạo thêm. Mỗi 30 giây tối đa một yêu cầu (`429`). Thư mục
có từ 20 mục trở lên (không tính thư mục `.bad-*` đã bị gạt ra) thì Eve từ chối với
`updater_busy`. Chỉ chủ (vai trò owner) gửi được. Mỗi yêu cầu mới ghi kiểm toán
`system.update_check`.

Giới hạn trên nằm trong Eve, nên không đủ khi Eve đã bị chiếm. Phía máy chủ tự giữ giới hạn riêng:

- trình cập nhật chờ tới khi đủ 30 giây kể từ lần `git fetch` trước (mốc thời gian là tệp
  `.last-fetch` trong thư mục trạng thái), dù ai hỏi; trong lúc chờ, path unit không mở thêm lần
  chạy nào;
- path unit có `TriggerLimitIntervalSec=1min`, `TriggerLimitBurst=10`; service có
  `StartLimitIntervalSec=10min`, `StartLimitBurst=30`, cùng giới hạn CPU, bộ nhớ, số tiến trình và
  độ ưu tiên thấp.

Vì vậy kẻ chiếm được Eve chỉ khiến máy chủ `git fetch` tối đa mỗi 30 giây một lần.

### 5. Bản nào được coi là bản phát hành

Một tag được coi là bản phát hành khi thoả cả bốn điều kiện:

- tên đúng `eve-vX.Y.Z`, không có hậu tố (`-rc1`, `-dev` bị bỏ qua);
- commit của tag nằm trên nhánh `eve` (là tổ tiên của `origin/eve`);
- xếp theo số phiên bản từ cũ tới mới, commit của tag nối tiếp bản phát hành được nhận ngay trước
  nó (là con cháu của commit đó). Tag mang số lớn mà gắn vào commit cũ, ví dụ `eve-v9.0.0` trên
  commit đầu tiên, bị loại;
- `CHANGELOG.md` **của chính tag đó** có mục `## [X.Y.Z]` đúng số phiên bản.

Tag bị loại không bao giờ được đưa ra, và lần kiểm tra ghi `tag_rejected` để chủ biết có người đã
đặt tag lạ. Riêng khi `CHANGELOG.md` của tag không đọc được (thiếu, quá 2 MB, lỗi git), bản đó vẫn
hiện nhưng không có ghi chú và lần kiểm tra ghi `changelog_unreadable`: điều kiện nối tiếp ở trên
vẫn áp dụng, nên trường hợp này không đưa được commit cũ lên.

Trình cập nhật chỉ lấy nhánh `eve` và các tag `eve-v*` (`--no-tags --prune`, không lấy mọi tag về
kho trên máy chủ). Tag đã xoá trên GitHub cũng bị xoá trên máy chủ. Tag phát hành bị dời sang commit
khác thì git từ chối ghi đè, và lần kiểm tra ghi `tag_moved`: bản cũ vẫn giữ nguyên trên máy chủ.

Các điều kiện trên chặn được tag đặt nhầm hay đặt bừa, nhưng không chặn được người có quyền đẩy lên
kho mà cố ý làm đủ cả bốn. Trước PR11b phải có thêm một trong hai lớp (xem "Ghi chú cho PR11b").

**Khác với U6 (anh đã chọn "tag có GitHub Release").** Muốn biết một tag có GitHub Release hay
không thì phải hỏi API GitHub. Khi kho còn private, việc đó cần token, mà U2 đã chọn không dùng
token. Quy trình phát hành (`docs/release/`) luôn tạo tag cùng lúc với Release, nên trong thực tế
hai điều kiện cho cùng kết quả. Khi kho thành public có thể thêm bước hỏi API không cần token. Tag
`eve-v0.0.0` là tag nhẹ (lightweight), nên không thể đòi hỏi tag có chú thích (annotated).

### 6. Báo bản mới

- Trang Hệ thống > Cập nhật đọc `GET /api/system/update` (chỉ chủ, `no-store`).
- Mục "Cập nhật" trong menu có chấm đỏ khi có bản mới, từ `GET /api/system/update/brief`. Trang hỏi
  mỗi 30 phút và khi quay lại tab.
- Một thông báo chuông cho mỗi lần có bản mới, ở Hộp thư của Brain mặc định. Mọi bản mới chưa báo
  đều được ghi là đã báo (sự kiện kiểm toán `system.update_available` mang tên tag), nên thông báo
  không lặp lại sau khi khởi động lại, và một bản lạ đã báo không chặn thông báo của bản sau. Sự
  kiện kiểm toán chỉ ghi sau khi thông báo đã vào Hộp thư, nên lỗi lúc thêm thông báo thì lần sau
  báo lại.
- Nội dung thông báo chỉ có nhãn cố định của Eve và số mục ("Tính năng: 24 mục"), không chép chữ
  từ kho mã, vì thông báo có thể đi tiếp qua thông báo đẩy, Telegram hay Zalo.
- Dải trên cùng giữ như cũ (U8): dải chỉ báo bản giao diện mới khi máy chủ đã chạy bản đó.

### 7. Chia việc

| PR | Phạm vi |
|---|---|
| PR11a | Mọi thứ chỉ đọc: trang Cập nhật, chấm đỏ, thông báo chuông, yêu cầu "Kiểm tra lại", bước kiểm tra của trình cập nhật (git fetch, đọc CHANGELOG, `status.json`, timer, path unit). Nút "Cập nhật ngay" hiện nhưng tắt |
| PR11b | Mọi thứ thay đổi máy chủ: "Cập nhật ngay" và "Quay lại bản trước" (chỉ chủ, kiểm toán `system.update`; mã 2 lớp chỉ cho quay lại, xem 9.3), sao lưu tự động (giữ 3 bản, quyền `600`), kiểm tra sức khoẻ 3 phút rồi tự quay lại khi lỗi, nút quay lại trong 7 ngày, lịch sử cập nhật, tiến trình chạy ngay (U4, U5, U7, U9) |

Bước cập nhật ở PR11b dùng lại ranh giới ở mục 2: Eve chỉ để lại yêu cầu `update` hoặc `rollback`,
trình cập nhật tự kiểm tra tag đích theo mục 5 trước khi làm.

### 8. Ghi chú cho PR11b (rà soát bảo mật PR11a, M1 và N10)

> Đã chốt ở PR11b (28/11/2026): chủ dự án chọn **ký tag bằng khoá SSH**, trình cập nhật cài ra
> `/usr/local/lib/eve-updater`, chủ là root. Chi tiết ở mục 9.

PR11b đưa mã từ tag lên chạy, nên điều kiện ở mục 5 không đủ. Trước khi làm PR11b cần chốt:

- **Ai được đặt tag phát hành.** Một trong hai cách:
  - tag có chú thích và chữ ký (`git tag -s`), trình cập nhật kiểm bằng `git verify-tag` với khoá
    công khai ghim sẵn trên máy chủ; hoặc
  - ruleset của GitHub cho `refs/tags/eve-v*`: chỉ chủ dự án được tạo, không ai được dời hay xoá.
- **Trình cập nhật nằm ngoài kho mã nó cập nhật.** Hiện systemd chạy `eve_updater.py` ngay trong
  `/opt/brain-eve`. Khi PR11b `git checkout` một tag, tag đó sẽ thay luôn trình cập nhật và chạy
  bằng tài khoản máy chủ ở lần sau. PR11b cài trình cập nhật ra chỗ riêng, chủ là `root`, tài khoản
  chạy không ghi được.

### 9. Bước cập nhật và quay lại bản trước (PR11b)

**9.1. Tag phải do chủ dự án ký.** Bản phát hành là tag có chú thích, ký bằng khoá SSH của chủ dự
án (`git tag -s`, chủ chọn ngày 28/11/2026). Khoá công khai được ghim trên máy chủ ở
`/etc/eve-updater/allowed_signers`: tệp thường của root, nhóm và người khác không ghi được, nằm
trong thư mục của root. git chọn chương trình kiểm theo **loại chữ ký có trong tag**, không theo
`gpg.format`: chữ ký OpenPGP hay X.509 sẽ được kiểm bằng `gpg` của chủ kho (keyring của họ, hoặc
chương trình ghi trong cấu hình git của họ). Vì vậy trình cập nhật đọc thẳng đối tượng tag và chỉ
nhận tag có **đúng một** khối `SSH SIGNATURE`, không có khối chữ ký loại khác; rồi chạy
`git verify-tag` với `gpg.format=ssh`, `gpg.ssh.program=ssh-keygen`, `gpg.ssh.allowedSignersFile`
đặt trên dòng lệnh, `gpg.program`, `gpg.openpgp.program`, `gpg.x509.program` đặt thành `/bin/false`,
và `GIT_NO_REPLACE_OBJECTS=1` (rà soát PR11b, M1). Tag phải trỏ vào một commit và tự ghi
đúng tên mình (`%(tag)`), nên tag đã ký của bản khác chép sang tên mới không được nhận. Bước kiểm
tra ghi `signed` cho từng bản vào `status.json`; trang chỉ bật "Cập nhật ngay" khi bản mới nhất có
chữ ký hợp lệ. Kẻ chiếm tài khoản GitHub hay quyền ghi kho không có khoá ký, nên không tạo được bản
phát hành hợp lệ. Giới hạn: tài khoản sở hữu kho trên máy chủ thì được tin gần như root (mục 9.2).

**9.2. Ai làm gì.**

| Phần | Chạy bằng | Việc |
|---|---|---|
| `eve-updater-check.service` | Tài khoản sở hữu kho | Như PR11a, thêm kiểm chữ ký từng tag |
| `eve-updater-apply.service` | root | Cập nhật hoặc quay lại khi Eve để lại yêu cầu; chạy thêm một lần lúc khởi động máy |
| `eve-updater-apply.path` | systemd | Theo dõi `update-*.json` và `rollback-*.json` trong thư mục yêu cầu |
| Eve | uid 10001 trong container | Đọc `apply.json` (chỉ đọc); để lại yêu cầu khi chủ xác nhận (quay lại: kèm mã TOTP) |

Cả hai unit chạy bản sao `/usr/local/lib/eve-updater/eve_updater.py` (chủ root, `644`), không chạy
bản trong kho mã: một tag không thay được chương trình đang kiểm nó. Lên bản có sửa trình cập nhật
thì chủ chép lại bằng `sudo install` theo `docs/ops/trinh-cap-nhat.md`.

Bước apply chạy bằng root vì nó dừng và chạy lại Docker, sao lưu và đặt lại thư mục dữ liệu của
tài khoản 10001. Mọi lệnh git trong bước này chạy bằng tài khoản sở hữu kho (đổi uid, gid, bỏ nhóm
phụ, môi trường sạch, `core.hooksPath=/dev/null`): git không bao giờ làm việc trên kho bằng root.
Unit giới hạn quyền: `ProtectSystem=strict`, chỉ ghi được kho mã, thư mục sao lưu và
`/var/lib/eve-updater`; capability chỉ gồm đổi tài khoản và giữ chủ, quyền của tệp dữ liệu.

**Tài khoản sở hữu kho được tin gần như root.** Nó vốn chạy được `docker compose` (nhóm docker),
tức là đã tương đương root trên máy. Những gì nó đặt được trong kho (cấu hình git, `deploy/.env`,
`docker-compose.override.yml`, các tệp trong thư mục state) đều ảnh hưởng tới bước apply. Bước apply
vẫn tự che những chỗ rẻ: khoá `.lock` phải là tệp thường, chờ tối đa 10 phút; chữ ký chỉ là SSH.
Nếu sau này bỏ tài khoản này khỏi nhóm docker thì phải xem lại ranh giới này (rà soát PR11b, N1).

**9.3. Yêu cầu từ Eve.** `update-<id>.json` (`tag`, `commit` của bản trang đang hiện) hoặc
`rollback-<id>.json` (`update_id`), cùng khuôn và cùng cách quét như yêu cầu kiểm tra (mục 4): mọi
mục khớp mẫu đều bị lấy đi, chỉ tệp thường tối đa 4 KB đúng khuôn mới được đọc. Yêu cầu cũ hơn 15
phút bị bỏ; có nhiều yêu cầu thì lấy cái mới nhất. Bước apply **không tin yêu cầu**: nó tự đọc lại
kho mã và kiểm lại từ đầu.

Phía Eve: chỉ chủ, CSRF, kiểm toán `system.update`. Đang có yêu cầu chờ hoặc đang chạy thì từ chối
(`409 update_blocked`). "Quay lại bản trước" cần mã TOTP (mã 2 lớp), Eve kiểm các điều kiện trước
rồi mới tiêu mã. "Cập nhật ngay" không hỏi mã: chủ dự án bỏ mã ngày 28/11/2026, và bỏ cả hộp
xác nhận ngày 04/12/2026 (v0.0.3, A9; điều cần biết trước nằm sẵn trên trang, ngay trên nút). Lý do chấp nhận được: máy chủ chỉ lên đúng bản mới nhất có chữ ký của chủ, có sao lưu
và tự quay lại; kẻ có phiên của chủ cũng chỉ làm máy lên bản chính chủ đã ký. Quay lại vẫn giữ mã vì
nó có thể trả dữ liệu về lúc trước khi cập nhật.

**9.4. Các bước cập nhật.**

| Bước | Việc | Eve |
|---|---|---|
| verify | Bản yêu cầu là bản mới nhất, có chữ ký, mới hơn và nối tiếp commit đang chạy; kho không bị sửa tay (`tree_dirty`); dữ liệu và khoá là thư mục bind thường (`layout_unsupported`); đủ chỗ trống (`no_space`) | Vẫn chạy |
| code | Gắn tag `:eve-run-before` cho image hiện tại, `git checkout --detach` commit đích | Vẫn chạy |
| build | `docker compose build` | Vẫn chạy |
| stop | Dừng `eve-server` | Ngừng |
| backup | `data.tar.gz`, `keys.tar.gz`, `meta.json` vào `/var/backups/eve-updater/<id>/` (thư mục `700`, tệp `600`) | Ngừng |
| start | `docker compose up -d --no-build` | Khởi động |
| health | Trong 180 giây: `eve-server`, `eve-web` chạy (healthy nếu có health check) và `/api/health` báo đúng số phiên bản của tag | Chạy bản mới |

Thành công: image bản cũ được giữ với tag `:eve-rollback` để quay lại nhanh. Giữ 3 bản sao lưu mới
nhất, cộng bản mà nút quay lại còn cần.

Một bước lỗi: bước `revert` đưa lại mã (cả nhánh nếu trước đó đang ở nhánh), tag image, và dữ liệu
(chỉ khi bản mới đã có thể ghi vào dữ liệu), rồi chạy lại Eve và kiểm sức khoẻ như trên. Kết quả:
`failed` (Eve chưa bị dừng, không đổi gì), `reverted` (đã tự quay lại), `revert_failed` (không tự
quay lại được, cần chủ xử lý theo sổ tay vận hành), `refused` (không làm gì).

**9.5. Quay lại bản trước.** Trong 7 ngày kể từ lần cập nhật thành công gần nhất, một lần. Nếu bản
mới không có migration thì chỉ đổi mã và image, dữ liệu giữ nguyên. Có migration thì phục hồi dữ
liệu từ bản sao lưu trước khi cập nhật (code cũ không chạy được trên cơ sở dữ liệu đã nâng
revision), và **dữ liệu hiện tại được sao lưu riêng trước**. Từ chối khi: không còn gì để quay lại,
kho đã đổi bằng tay, quá 7 ngày, mất bản sao lưu, hay chưa đủ 5 phút từ lần chạy trước.

Cách xử lý dữ liệu khi quay lại là phương án khuyến nghị trong thẻ hỏi chủ dự án ngày 28/11/2026;
thẻ chưa có trả lời, đổi phương án thì sửa mục này.

**9.6. Trạng thái và lịch sử.** `state/apply.json` (`644`, Eve đọc): sẵn sàng hay vì sao không
(`needs_attention`, `repo_owner`, `no_signers`, `signers_unsafe`, `docker`), lần chạy hiện tại hoặc
gần nhất với từng bước, 50 mục lịch sử, lời mời quay lại. Không có đường dẫn sao lưu hay đầu ra lệnh
nào. Lịch sử đầy đủ của root ở `/var/lib/eve-updater/history.json` (`600`, 200 mục); cùng một lời từ
chối lặp lại được đếm, không thêm dòng mới, và chỉ giữ 20 lời từ chối mới nhất, nên một Eve hỏng hay
bị chiếm không đẩy được các lần chạy thật ra khỏi lịch sử. Tên thư mục sao lưu do root tự đặt (thời
điểm và số ngẫu nhiên), id của Eve chỉ để hiển thị.

Lần chạy dở có bản ghi `run.json` (`600`) được viết lại **sau từng bước**: commit cũ, thư mục sao
lưu, Eve đã dừng chưa, bản mới đã chạy trên dữ liệu chưa. Mất điện hay khởi động lại thì lần sau nó
được ghi `interrupted` cùng các thông tin đó, và **không tự chạy tiếp**. Khi systemd dừng lần chạy
(Docker khởi động lại, hết giờ, tắt máy), script bắt SIGTERM và đặt lại như sau một bước lỗi. Sau
`revert_failed` hay `interrupted`, root để tệp `/var/lib/eve-updater/needs-attention`: mọi lần cập
nhật hay quay lại mới bị từ chối (`needs_attention`) cho tới khi người vận hành làm xong sổ tay
5.6 và xoá tệp (rà soát PR11b, M2, L3, L5).

Eve đọc `apply.json` như dữ liệu không tin cậy: mã lỗi lạ đọc thành `internal`, mục lịch sử sai khuôn
bị bỏ riêng. Lần chạy không cập nhật tiến trình quá 2 giờ 10 phút được coi là đã dừng. Khi một lần
chạy xong, Eve báo một lần lên chuông bằng lời cố định của Eve và ghi `system.update_result`.

**9.7. Phát hành.** Trước khi đặt tag `eve-vX.Y.Z`: `server/eve/__init__.py` phải có
`__version__ = "X.Y.Z"`, nếu không bước health thấy sai số phiên bản (`wrong_version`) và tự quay
lại. Cách ký tag: `docs/ops/ky-tag-phat-hanh.md`.

## Hệ quả

Tích cực:

- Container Eve vẫn không có quyền trên máy chủ. Kẻ chiếm được Eve chỉ đọc được tệp trạng thái và
  chỉ khiến trình cập nhật kiểm tra thêm, tối đa mỗi 30 giây một lần (giới hạn giữ ở phía máy chủ,
  mục 4). Với PR11b, kẻ đó cùng lắm khiến máy chủ cập nhật lên đúng bản mới nhất có chữ ký của chủ,
  hoặc quay lại bản trước trong 7 ngày; mỗi lần cách nhau ít nhất 5 phút, có sao lưu và ghi lịch sử.
- Không có token GitHub mới để giữ hay xoay.
- Trang hiện được ghi chú phát hành từ chính `CHANGELOG.md` của tag, kể cả khi kho còn private.

Tiêu cực, chấp nhận:

- Chủ phải cài trình cập nhật một lần bằng `sudo` (`docs/ops/trinh-cap-nhat.md`). Chưa cài thì
  trang ghi "Trình cập nhật chưa được cài" và Eve vẫn chạy bình thường.
- Trình cập nhật chạy bằng quyền git của tài khoản sở hữu kho. Nếu `CHANGELOG.md` của một tag bị
  sửa ác ý thì đó là việc của người có quyền đẩy lên kho, và Eve vẫn chỉ hiện chữ.
- Ghi chú phát hành phải theo quy ước của `CHANGELOG.md` (mục `## [X.Y.Z] - ngày`, các mục `###`,
  mỗi dòng một gạch đầu dòng có tiêu đề in đậm). Mục `### Lưu ý khi cập nhật` hiện trong ô "Trước
  khi cập nhật".
- Số migration đếm theo tệp mới thêm vào thư mục migration giữa bản đang chạy và tag, nên chỉ là ước
  lượng. Thời gian ngừng "1 đến 3 phút" (build trước khi dừng) cũng là ước tính.
- Bước apply chạy bằng root và điều khiển Docker. Lỗi trong script đó ảnh hưởng cả máy chủ, nên nó
  chỉ dùng thư viện chuẩn, lệnh cố định không qua shell, và có rà soát bảo mật riêng.
- Mỗi lần phát hành chủ phải ký tag trên máy mình (thêm một lệnh).
- Build trên máy chủ chậm hơn kéo image dựng sẵn. Image có chữ ký trên GHCR để lại tới khi kho public.
