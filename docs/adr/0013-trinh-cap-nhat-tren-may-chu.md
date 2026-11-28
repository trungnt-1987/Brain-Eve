# ADR 0013: Trình cập nhật chạy trên máy chủ, tách khỏi Eve

- Trạng thái: Chấp nhận (28/11/2026). Bước kiểm tra áp dụng ở M9 PR11a; bước cập nhật và quay lại
  bản trước làm ở PR11b, sẽ ghi thêm vào mục "Ghi chú triển khai" ở cuối.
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
| PR11b | Mọi thứ thay đổi máy chủ: "Cập nhật ngay" và "Quay lại bản trước" (chỉ chủ, mã 2 lớp, kiểm toán `system.update`), sao lưu tự động (giữ 3 bản, quyền `600`), kiểm tra sức khoẻ 3 phút rồi tự quay lại khi lỗi, nút quay lại trong 7 ngày, lịch sử cập nhật, tiến trình chạy ngay (U4, U5, U7, U9) |

Bước cập nhật ở PR11b dùng lại ranh giới ở mục 2: Eve chỉ để lại yêu cầu `update` hoặc `rollback`,
trình cập nhật tự kiểm tra tag đích theo mục 5 trước khi làm.

### 8. Ghi chú cho PR11b (rà soát bảo mật PR11a, M1 và N10)

PR11b đưa mã từ tag lên chạy, nên điều kiện ở mục 5 không đủ. Trước khi làm PR11b cần chốt:

- **Ai được đặt tag phát hành.** Một trong hai cách:
  - tag có chú thích và chữ ký (`git tag -s`), trình cập nhật kiểm bằng `git verify-tag` với khoá
    công khai ghim sẵn trên máy chủ; hoặc
  - ruleset của GitHub cho `refs/tags/eve-v*`: chỉ chủ dự án được tạo, không ai được dời hay xoá.
- **Trình cập nhật nằm ngoài kho mã nó cập nhật.** Hiện systemd chạy `eve_updater.py` ngay trong
  `/opt/brain-eve`. Khi PR11b `git checkout` một tag, tag đó sẽ thay luôn trình cập nhật và chạy
  bằng tài khoản máy chủ ở lần sau. PR11b cài trình cập nhật ra chỗ riêng, chủ là `root`, tài khoản
  chạy không ghi được.

## Hệ quả

Tích cực:

- Container Eve vẫn không có quyền trên máy chủ. Kẻ chiếm được Eve chỉ đọc được tệp trạng thái và
  chỉ khiến trình cập nhật kiểm tra thêm, tối đa mỗi 30 giây một lần (giới hạn giữ ở phía máy chủ,
  mục 4).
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
  lượng. Thời gian ngừng "3 đến 5 phút" cũng là ước tính.
