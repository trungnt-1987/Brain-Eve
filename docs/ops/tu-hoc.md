# Vận hành tự học (Mức 1) và cải tiến có duyệt

Mốc M6, ADR [0008](../adr/0008-tu-hoc-muc-1-va-sandbox-cai-tien.md). Rủi ro R07, R50–R54.

## 1. Eve tự học những gì

Sau khi một cuộc trò chuyện im lặng 10 phút và có ít nhất 2 tin mới của anh, Eve đọc đoạn mới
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

Cuộc trò chuyện dài hơn giới hạn (`EVE_LEARNING_TRANSCRIPT_CHARS`, mặc định 24000 ký tự) được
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
trang Tự học. Trò chuyện trong dự án không dùng để tự học.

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
| `EVE_LEARNING_IDLE_MINUTES` | `10` | Chờ cuộc trò chuyện im bao lâu |
| `EVE_LEARNING_MIN_USER_MESSAGES` | `2` | Số tin mới tối thiểu của anh |
| `EVE_LEARNING_MIN_CONFIDENCE` | `0.7` | Ngưỡng độ tin cậy |
| `EVE_LEARNING_MAX_PER_RUN` | `5` | Tối đa ký ức mỗi lần |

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
