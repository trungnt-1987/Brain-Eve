# Vận hành tự học và cải tiến có duyệt

Mốc M6, ADR [0008](../adr/0008-tu-hoc-muc-1-va-sandbox-cai-tien.md) và
[0023](../adr/0023-bo-nho-va-vong-tu-hoc.md) (v0.0.3 Đợt 5). Rủi ro R07, R50–R54, R162–R166.

Từ v0.0.3 Đợt 5, mục lục bộ nhớ, ghi nhớ trong chat, chế độ học, công tắc theo loại và nguồn
học mới được mô tả ở mục 7 và 8; các mục 1-6 vẫn đúng trừ chỗ mục 7 ghi khác.

## 1. Eve tự học những gì

Sau khi một cuộc trò chuyện im lặng 15 phút và có đủ số tin mới của người dùng (mặc định 1, tự
chỉnh 1-4, mục 7), Eve đọc đoạn mới
và rút ra tối đa 5 ký ức lâu dài: sở thích, hồ sơ, dự án đang làm. Mỗi ký ức là một tệp trong
`memory/learned/` của vault và một commit git, ví dụ:

```markdown
---
title: Công cụ MikroTik
source: eve-learning
category: preference
confidence: 0.9
conversation: 59bc1f28...
messages: [12]
tags: [eve-learned, preference]
---
Anh Trung cấu hình MikroTik bằng Winbox.
```

Eve **không** ghi: mật khẩu, khoá, token, mã OTP, số thẻ; câu có dạng ra lệnh cho AI; điều chỉ
trợ lý nói hoặc không khớp với tin của anh mà model trích dẫn; ký ức trùng với ký ức đã có.

**Chỉ dẫn cố định** (loại `instruction`, ví dụ "luôn trả lời bằng tiếng Việt") làm thay đổi cách
Eve hành xử, nên Eve **không tự ghi** mà tạo một **đề xuất cải tiến** (người tạo `eve-learning`)
ở mục 4. Chỉ dẫn chỉ có hiệu lực sau khi anh chạy thử và duyệt.

Cuộc trò chuyện dài hơn giới hạn (`EVE_LEARNING_TRANSCRIPT_CHARS`, mặc định 48000 ký tự) được
đọc thành nhiều lượt liên tiếp, từ cũ đến mới, nên không đoạn nào bị bỏ qua.

## 2. Xem, sửa, xoá, hoàn tác

Web: menu **Tự học** (M9 PR8b, câu hỏi vòng 11). Đầu trang có một dòng tóm tắt: Đang bật, Đang
tạm dừng hoặc Đã tắt trên máy chủ, lần học gần nhất và số điều Eve đang nhớ. Trang có 3 tab:

| Tab | Nội dung |
|---|---|
| **Chờ anh duyệt** (có số) | Đề xuất cải tiến chưa xử lý (mục 4). Mở trước tiên khi có đề xuất đang chờ. Đề xuất đã xử lý gom ở "Đã xử lý (N)" bên dưới |
| **Eve đã nhớ** | Các điều Eve đã học, chia theo loại (Sở thích, Hồ sơ, Dự án, Dữ kiện, Chỉ dẫn) có số đếm, ô tìm không phân biệt dấu |
| **Hoạt động** | Công tắc "Tạm dừng tự học", 3 thông số của Bộ não (mục 3), các lần học gần đây, thông tin kỹ thuật |

Mỗi thẻ ghi nhớ có tiêu đề, 2 dòng nội dung, độ tin cậy bằng chữ (Cao từ 85%, Vừa từ 70%, Thấp
dưới 70%), "Học từ: <tên cuộc trò chuyện>" (bấm mở đúng tin nhắn Eve đã trích, đường dẫn
`/chat?c=<id>&m=<id tin>`) và ngày học. Bấm thẻ mở ngăn bên phải:

| Nút | Tác dụng | Có lấy lại được không |
|---|---|---|
| Sửa nội dung | Gõ là tự lưu sau 2 giây (commit mới, đánh dấu `reviewed_by`); ghi chú bị đổi ở nơi khác thì báo "vừa đổi ở nơi khác" | Có, qua lịch sử git trong Second Brain |
| Hoàn tác | `git revert` commit đã tạo ký ức (chỉ khi chưa sửa) | Có, revert lại commit revert |
| Xoá | Biến mất ngay, hiện "Đã xoá · Hoàn tác" 8 giây; hết 8 giây mới gửi lệnh xoá tệp (commit mới). Rời trang, chuyển tab hoặc đóng tab thì lệnh xoá được gửi ngay (`keepalive`) để không bị mất | Trong 8 giây: bấm Hoàn tác. Sau đó: từ lịch sử git |

Ký ức bị xoá/hoàn tác cho tín hiệu âm trong evidence store, nên ghi chú cùng đường dẫn sẽ bị
context runtime bỏ qua trong khoảng 1–2 tháng. **Eve không học lại đúng điều đã xoá hoặc hoàn
tác** (vòng 11, H3): trước khi ghi ký ức mới, Eve so với nội dung của 200 ký ức đã xoá/hoàn tác
gần nhất (đọc từ lịch sử git, cùng ngưỡng giống nhau như khi chống trùng) và bỏ qua nếu khớp;
lượt chạy ghi `rejected.forgotten`. Eve không bao giờ dùng lại đường dẫn của ký ức đã xoá cho ký
ức mới, nên ký ức mới không bị "vạ lây". Evidence quá 365 ngày được xoá tự động mỗi ngày một lần.

Trong **Trò chuyện**, cột phải có mục **Eve đã nhớ**: các điều học từ cuộc đang mở, mỗi điều có
nút Hoàn tác (ký ức đã sửa thì nút này xoá), nút **Học thêm** màu vàng cam nằm cùng hàng tiêu đề
(tên đầy đủ "Học thêm từ cuộc này" hiện khi rê chuột; chạy được cả khi đang tạm dừng) và lối sang
trang Tự học. Từ v0.0.3 Đợt 5, trò chuyện trong dự án cũng được học (mục 8).

**Học thêm có danh sách chọn** (bảng giữ/bỏ PR8b, ghi chú C1): bấm **Học thêm**, Eve
đọc phần mới của cuộc trò chuyện rồi mở hộp **Eve gợi ý ghi nhớ**, **chưa ghi gì vào kho**. Mỗi
gợi ý có ô tích, tiêu đề, nội dung (dài thì hiện 2 dòng, bấm **Xem đủ** để mở hết), loại và độ tin
cậy; mục tin cậy Cao/Vừa tích sẵn, mục Thấp để trống; mục loại Chỉ dẫn khi được tích sẽ thành đề
xuất chờ duyệt như cũ. Điều Eve đã biết hoặc anh đã xoá trước đó không hiện trong danh sách. Bấm ra
ngoài hộp không đóng hộp, phải bấm **Đóng** hoặc Esc.

| Thao tác | Kết quả |
|---|---|
| **Ghi nhớ N mục** | Chỉ ghi các mục đã tích. Mục không tích **không được học**; cuộc trò chuyện được đánh dấu đã đọc tới cùng tin nhắn, nên tự học nền không đưa lại các gợi ý đó (`rejected.not_chosen`) |
| **Không nhớ gì từ đoạn này** (bỏ tích hết) | Không ghi gì, cuộc trò chuyện vẫn được đánh dấu đã đọc |
| **Đóng** hoặc Esc, rời cuộc trò chuyện, đóng hoặc tải lại tab | Không ghi gì, cuộc trò chuyện giữ nguyên; lần tự học nền sau xử lý như thường, kể cả các gợi ý anh đã thấy trong danh sách. Muốn bỏ hẳn thì chọn **Không nhớ gì từ đoạn này** |
| Để quá 15 phút | Danh sách hết hạn (lượt chạy ghi `expired`), như Đóng |
| Ghi lỗi (kho git hoặc ổ đĩa lỗi) trước khi ghi được mục nào | Lượt chạy ghi `unsaved` ("Chưa ghi được"); tự học nền **không** tự thử lại cuộc này (để không ghi cả mục anh không tích), anh bấm **Học thêm** lại để chọn và ghi |
| Cuộc trò chuyện bị xoá hoặc chuyển vào dự án trong lúc danh sách mở | Ghi nhớ bị từ chối, danh sách đóng, không ghi gì |

Trong lúc danh sách đang mở, tự học nền không đọc cuộc trò chuyện đó. Danh sách chỉ nằm trong bộ
nhớ máy chủ (tối đa 20 danh sách; khởi động lại thì mất, như hết hạn) và bị xoá khỏi bộ nhớ ngay khi
hết 15 phút. Tự học nền vẫn tự ghi như trước, không qua danh sách. API cũ `POST
/api/learning/extract/{id}` (ghi thẳng, không danh sách) vẫn còn cho lệnh gọi API, giao diện không
dùng nữa. API: `POST /api/learning/extract/{id}/preview` (trả `preview_id` và các gợi ý),
`POST /api/learning/previews/{preview_id}` thân `{"chosen": [0, 2]}`, `DELETE
/api/learning/previews/{preview_id}`; đều cần phiên và mã CSRF, chỉ cho cuộc trò chuyện của người
gọi. Kiểm toán (chỉ ghi số, không ghi nội dung): `learning.preview` (số gợi ý hiện ra, `run`),
`learning.extract` kèm `chosen`, `preview: true`, `run` khi anh ghi nhớ, `learning.preview.close`
kèm `reason` (`closed`, `replaced`, `expired`, `evicted`, `not_learnable`, `no_vault`) khi danh sách
đóng mà không ghi.

## 3. Cấu hình

Biến môi trường là **giá trị mặc định** cho mọi Bộ não:

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `EVE_LEARNING_ENABLED` | `true` | Tắt toàn bộ Mức 1 (công tắc trên web khi đó không có tác dụng) |
| `EVE_LEARNING_PROVIDER` | (trống) | Trống = nhà cung cấp của cuộc trò chuyện. `ollama` để dữ liệu ở trong LAN |
| `EVE_LEARNING_IDLE_MINUTES` | `15` | Chờ cuộc trò chuyện im bao lâu |
| `EVE_LEARNING_MIN_USER_MESSAGES` | `1` | Số tin mới tối thiểu ban đầu (vòng học tự chỉnh 1-4, mục 7) |
| `EVE_LEARNING_MIN_CONFIDENCE` | `0.7` | Ngưỡng độ tin cậy |
| `EVE_LEARNING_MAX_PER_RUN` | `5` | Tối đa ký ức mỗi lần |
| `EVE_LEARNING_TRANSCRIPT_CHARS` | `48000` | Số ký tự tối đa mỗi mẻ |
| `EVE_LEARNING_MESSAGE_CHARS` | `3000` | Mỗi tin của người dùng cắt còn bấy nhiêu ký tự (tin của trợ lý một nửa) |
| `EVE_LEARNING_MIN_INTERVAL_SECONDS` | `90` | Khoảng cách ngắn nhất giữa hai mẻ tự động |
| `EVE_MEMORY_INDEX_MAX` | `20000` | Độ dài tối đa của mục lục `memory/MEMORY.md` đưa cho Model |
| `EVE_REPORT_REPO` | `trungnt-1987/Brain-Eve` | Kho GitHub mà link báo lỗi mở ra |

Trên web, tab **Hoạt động** đổi riêng cho từng Bộ não (bảng `learning_settings`, migration Brain
`0014_learning_settings`), chọn "Mặc định (X)" là quay về giá trị của biến môi trường:

| Mục | Giá trị nhận | Ghi chú |
|---|---|---|
| Tạm dừng tự học | bật/tắt | Chỉ dừng việc Eve tự đọc trò chuyện; "Học thêm" vẫn chạy |
| Thời gian chờ | 1–1440 phút | Web cho chọn 5 phút đến 24 giờ |
| Độ tin cậy tối thiểu | 0,5–0,95 | |
| Số điều tối đa mỗi lần | 1–20 | |

API `GET/PATCH /api/learning/settings` (PATCH chỉ đổi trường được nêu, `null` = về mặc định,
cần phiên và mã CSRF). Mỗi lần đổi ghi kiểm toán `learning.settings` kèm giá trị trước/sau.

**Thông báo** (vòng 11, H8): có đề xuất mới chờ duyệt thì Eve gửi tin loại **Tự học** ("Eve có
đề xuất mới chờ anh duyệt", bấm mở đúng đề xuất `/learning?proposal=<id>`; mặc định Chuông và
Điện thoại). Mỗi ngày từ **20:00 theo múi giờ của anh**, nếu hôm đó Eve có nhớ thêm điều gì còn
giữ, Eve gửi một tin **Tóm tắt Tự học** "Eve đã nhớ N điều hôm nay" kèm tối đa 10 tiêu đề (mặc
định chỉ Chuông). Đổi kênh nhận ở **Cài đặt > Thông báo**. Tiêu đề đề xuất và tên các điều đã
nhớ được viết từ nội dung trò chuyện (có thể đã đọc trang web hoặc kênh), nên **chỉ hiện trên trang
Thông báo của Eve**: điện thoại và Telegram/Zalo chỉ nhận tiêu đề chung, kể cả khi máy chủ bật
`EVE_PUSH_SHOW_BODY`.

**Nhập Brain từ tệp**: 3 thông số trên về "Mặc định" (tệp không được chọn độ tin cậy hay nhịp ghi
vào kho), công tắc Tạm dừng giữ như cũ (giá trị lạ được coi là đang tạm dừng). Nếu bảng
`learning_settings` có số nằm ngoài phạm vi (sửa tay CSDL), Eve coi như "Mặc định" và trang vẫn
mở để anh chọn lại.

**Hạ migration** `0014` (rollback) xoá bảng `learning_settings`: công tắc Tạm dừng và 3 thông số
mất, Tự học chạy lại theo mặc định máy chủ, và ngày đó có thể có thêm một tin Tóm tắt. Sau khi
nâng lại, vào Tự học > Hoạt động bật lại Tạm dừng nếu cần.

Lệnh trên máy chủ:

```bash
docker compose exec eve-server eve learn status   # trạng thái, số liệu
docker compose exec eve-server eve learn sweep    # chạy một lượt ngay
docker compose exec eve-server eve learn prune    # xoá evidence quá 365 ngày (tự chạy hằng ngày)
```

## 4. Đề xuất cải tiến (sandbox + duyệt)

Áp dụng cho ghi chú làm thay đổi hành vi: `memory/`, `skills/`, `agents/`, `workflows/`.

Mỗi thẻ đề xuất ở tab **Chờ anh duyệt** có: **Vì sao**, **Thay đổi gì** (tệp, kiểu thay đổi,
các dòng thêm tô xanh, dòng bớt tô đỏ, nút "Xem toàn văn trước/sau") và **Kết quả chạy thử**
(số ca đạt trước/sau, từng bước kiểm ✓/✗).

1. **Tạo đề xuất**: Eve tự tạo cho chỉ dẫn cố định rút từ hội thoại (mục 1). Anh tự tạo ở
   "Tạo đề xuất thủ công" cuối tab: ghi chú đích, nội dung mới, lý do. Đề xuất có bí mật (trong
   nội dung, tên hoặc lý do) bị từ chối ngay.
2. **Chạy thử**: Eve chép vault sang thư mục tạm (bỏ `.git`, symlink), chạy các ca đánh giá
   trước và sau thay đổi, kiểm tra frontmatter đọc lại đúng như sẽ ghi, bí mật, câu lệnh chèn,
   ghi chú gốc chưa bị sửa.
3. **Duyệt**: nút chỉ bấm được khi chạy thử đạt. Hộp xác nhận của Eve One nêu tệp thay đổi và số
   dòng thêm/bớt (không hỏi mã 2 lớp, vòng 11 H5). Eve chạy thử lại trên vault hiện tại rồi ghi
   một commit. **Từ chối** đóng đề xuất. Đề xuất đã áp dụng có nút **Hoàn tác** (commit revert).

Ca đánh giá là ghi chú trong `evals/` (đề xuất không được sửa thư mục này):

```markdown
---
type: context-eval
query: "Nhắc anh sao lưu NAS"
expect: [skills/sao-luu.md]
forbid: []
---
Khi anh nhắc sao lưu, kỹ năng sao lưu phải được nạp.
```

[Khuyến nghị] Viết 5–10 ca cho các kỹ năng quan trọng trước khi dùng đề xuất thường xuyên, vì
không có ca nào thì sandbox chỉ kiểm tra tĩnh.

## 5. Kiểm tra sau triển khai

1. `eve learn status` có `"vault_is_git": true`.
2. Trò chuyện 2 câu nói rõ một sở thích, chờ hơn 10 phút (hoặc `eve learn sweep`).
3. Trang Tự học > Eve đã nhớ có thẻ mới (và mục "Eve đã nhớ" ở cột phải của cuộc trò chuyện đó); Second Brain → lịch sử có commit `eve-learning: remember ...`.
4. Bấm Hoàn tác, tệp biến mất và lịch sử có commit revert.

## 6. Trạng thái lượt chạy (`eve learn status`, bảng `learning_runs`)

| Trạng thái | Ý nghĩa |
|---|---|
| `ok` / `empty` | Xong, có / không có ký ức mới |
| `partial` | Ghi được một phần rồi gặp lỗi; các tin đã đọc không đọc lại để tránh trùng |
| `error` | Lỗi Model hoặc vault; tự thử lại sau 30 phút |
| `running` | Đang chạy; quá 15 phút (tiến trình bị dừng giữa chừng) thì tự chuyển `error` |

## 7. Vòng tự học (v0.0.3 Đợt 5)

Tự học > **Hoạt động** có thẻ **Vòng tự học**:

| Mục | Ý nghĩa |
|---|---|
| **Tự ghi** (mặc định) | Eve ghi ngay vào bộ nhớ; mỗi ghi nhớ hoàn tác được |
| **Đề xuất** | Mọi điều học được vào **Chờ duyệt**, duyệt rồi mới ghi; điều về dự án thành đề xuất loại **Ghi nhớ dự án** |
| **Chạy thử** | Eve chỉ ghi vào nhật ký điều sẽ học, không ghi gì vào bộ nhớ |
| Công tắc theo loại | **Ghi nhớ**, **Wiki** bật mặc định; **Kỹ năng**, **Cộng sự**, **Quy trình**, **Việc** tắt mặc định, bật thì chỉ đề xuất (mục 9) |
| **Dừng** | Dừng mẻ đang chạy; các tin đã đọc dở sẽ được đọc lại ở lần sau |
| **Hoàn tác lần học gần nhất** | Bỏ mọi ghi nhớ và trang Wiki của mẻ gần nhất còn giữ; điều người dùng đã sửa sau đó được giữ lại |

Quy tắc của vòng học (như mẫu):

- Lời chào, "ok", cảm ơn không được gửi đi học.
- Ngưỡng số tin tự chỉnh, xét 6-12 mẻ tự động gần nhất: từ 3/4 số mẻ không học được gì thì Eve
  chờ thêm một tin (tối đa 4); không quá 1/4 số mẻ trống thì bớt một tin (tối thiểu 1). Mỗi lần
  đổi có thông báo loại Tự học và việc đếm bắt đầu lại.
- Mỗi tin cắt còn `EVE_LEARNING_MESSAGE_CHARS` ký tự và che bí mật trước khi gửi Model; mỗi mẻ tối
  đa `EVE_LEARNING_TRANSCRIPT_CHARS` ký tự.
- Hai mẻ tự động cách nhau ít nhất `EVE_LEARNING_MIN_INTERVAL_SECONDS` giây; khi mọi tài khoản của
  Model học đang nghỉ (hết lượt) thì vòng học chờ.
- "Học thêm" trong chat đọc 12 tin gần nhất.
- Sau khi người dùng nói Eve "học sai" (công cụ `eve_memory`), mẻ kế tiếp chạy trên Model chính
  của thẻ thay vì Model nhẹ; nhật ký lượt học ghi `stronger`.

Trạng thái mới của lượt chạy: `dry_run` (Chạy thử), `stopped` (bấm Dừng, thử lại sau 30 phút),
`waiting` (chưa đủ số tin), `trivial` (chỉ có lời chào). API: `PATCH /api/learning/settings`
nhận thêm `mode` (`auto`, `suggest`, `dry_run`) và `kinds`; `POST /api/learning/stop`,
`POST /api/learning/runs/last/undo`, `GET /api/learning/metrics`, `GET /api/learning/commits`,
`GET /api/learning/log`. Migration Brain `0031_learning_modes`; hạ migration thì mất chế độ,
công tắc loại và nhật ký chi tiết, vòng học quay về Tự ghi.

## 8. Nguồn học và nơi ghi

| Nguồn | Ghi vào |
|---|---|
| Trò chuyện thường | `memory/learned/` (loại Về người dùng, Sở thích, Công việc, Quyết định, Nơi tra cứu); Chỉ dẫn vào Chờ duyệt |
| Trò chuyện trong dự án | Điều về công việc của dự án vào **ghi nhớ của dự án**; điều về người dùng vào `memory/learned/`. Dự án bật "chỉ dùng ghi nhớ riêng" giữ mọi điều trong dự án |
| Kết quả việc lặp | Ghi thẳng như mẫu (nguồn `source`), tối đa 5 kết quả mỗi mẻ; bỏ việc chạy Model cục bộ |
| Chat từ kênh, chatbot | Học như trò chuyện thường (như mẫu) |
| Kiến thức chung người dùng nói | Trang mới `wiki/<tên>.md` (chỉ tạo mới, không ghi đè trang có sẵn) |

**Mục lục bộ nhớ** `memory/MEMORY.md` do Eve dựng lại sau mỗi lần ghi; không sửa tay tệp này
(sửa ghi nhớ thì mục lục tự cập nhật). Model có công cụ chỉ nhận mục lục; Model không có công cụ
nhận mục lục và 8 ghi nhớ khớp nhất.

**Ghi nhớ trong chat** (`eve_memory`): người dùng dặn nhớ, sửa, quên, bật/tắt tự học, sửa hồ sơ
người dùng ngay trong chat; mỗi lần ghi có nút Hoàn tác dưới câu trả lời. Công cụ bị chặn khi lượt
đó đã đọc nguồn ngoài (web, tệp, tin kênh). **Sửa trợ lý, kỹ năng, quy trình** (`eve_improve`):
mỗi lần sửa có mã `#N`, xem lại bằng "lịch sử sửa", hoàn tác bằng "hoàn tác #N"; sổ ghi ở
`<thư mục Brain>/improve-changes.json` (giữ 300 mục). Sửa được mọi tệp chữ trong `agents/`,
`skills/`, `workflows/`, `loops/`, `memory/`; lượt của việc lặp chủ đã đặt được coi là của chủ.

**Hồ sơ người dùng** nằm ở `<thư mục dữ liệu>/user_profile.md` (quyền 600, tối đa 4.000 ký tự),
có trong bản sao lưu là `core/user_profile.md`.

## 9. Tự học mức 2 (v0.0.3 Đợt 5, 5G)

| Phần | Mặc định | Giới hạn | Nơi lưu |
|---|---|---|---|
| Wiki học như mẫu | Bật (loại **Wiki**) | Gộp vào trang có tên trùng hoặc gần trùng; cả mẻ một commit | `wiki/*.md`, `wiki/index.md`, `wiki/log.md`, `wiki/_open-questions.md` |
| Hướng dẫn khi học | Trống | 12 dòng, 1.500 ký tự | `learning_settings.guidance` |
| Curator | Tắt | Mỗi 24 giờ; tối đa 8 gợi ý; đọc toàn bộ wiki lần đầu và mỗi 30 ngày; bỏ qua bộ não 14 ngày không ai trò chuyện | `learning_runs` (mã hội thoại `curator`), `learning_settings.curator_at` |
| Kỹ năng, Cộng sự, Quy trình | Tắt | Chỉ đề xuất, chạy thử rồi Chờ duyệt | Đề xuất cải tiến (mục 4) |
| Việc | Tắt | Tối đa 3 thẻ mỗi mẻ, cột **Chưa làm**, chờ ở **Phê duyệt** (nguồn "Tự học"): Duyệt = giao cho Eve ngay, Từ chối = xoá thẻ | Bảng Việc (nhãn "tự học"), CSDL Brain `approvals` |
| Bài học Team, góp ý đồng đội | Bài học: khi Tự học bật; góp ý: luôn có | 3 góp ý mỗi lượt, 600 ký tự; đọc 5 góp ý không quá 30 ngày | `agent_lessons` (phạm vi `team:<mã>`), `team_peer_feedback` |
| Cải tiến kỹ năng | Chủ bấm | 13-40 ví dụ; một lần chạy mỗi bộ não | `skills/<slug>/examples.json`, `<thư mục Brain>/skill-runs/ilr_*.json` |
| Học từ lỗi | Tắt | Chấm 40 lần mỗi ngày; 3 lỗi mới chạy; 1 lần chạy mỗi ngày; mỗi mục nghỉ 3 ngày; ca 16-24 | `auto_episodes`, `auto_mistakes`, `auto_runs`, `auto_skips`, `auto_counters` |

Kiểm tra nhanh:

- `GET /api/learning/curator`: Curator bật hay tắt, lần chạy theo lịch gần nhất, các lần chạy mới
  nhất kèm gợi ý.
- `GET /api/learning/auto`: số lần chấm, số lần chạy hôm nay, các lần chạy và lỗi gần nhất.
- `GET /api/learning/skill-runs/<slug>`: ví dụ đã sẵn sàng chưa, lần chạy gần nhất.
- Nhật ký: `learning.curator`, `learning.settings`, `learning.skill_examples`,
  `learning.skill_run`, `learning.skill_run_cancel|apply|undo`.

Học từ lỗi giữ bản chép lượt chat (yêu cầu, câu trả lời, tin kế tiếp) trong `auto_episodes`,
chấm trên Model nền cho mọi chat (như mẫu, bảng 5G G5); bản chép tự hết hạn, không bị xoá theo
cuộc trò chuyện. Như mẫu (G6), số đề xuất Kỹ năng/Cộng sự/Quy trình mỗi mẻ và các tệp
`wiki/log.md`, `wiki/_open-questions.md` không bị giới hạn.

**Nhật ký hội thoại** (G1): `memory/conversations/<YYYY-MM-DD>.md` theo múi giờ của Brain, mỗi
lượt chat hoàn tất một mục `## HH:MM` (lời chủ, câu trả lời của Eve), che bí mật, tin trên 4.000
ký tự giữ 2.800 đầu và 1.000 cuối. Quyền 600, trong `.gitignore` (dòng `memory/conversations/`
được thêm vào vault cũ khi khởi động), có trong bản sao lưu, không phải ghi chú. Wiki dẫn nguồn
`[[conversations/<ngày>]]`; Curator không coi liên kết này là gãy.

Một lần cải tiến đang chạy khi máy chủ khởi động lại được đánh dấu lỗi `interrupted`; chạy
lại từ hộp thoại. Áp dụng bị từ chối khi tệp kỹ năng đã đổi sau lúc bắt đầu chạy (xung đột 409).
Migration Brain `0033_learning_l2`; hạ migration thì mất hướng dẫn, Curator, Học từ lỗi và góp ý
đồng đội (bài học đã ghi vẫn còn).
