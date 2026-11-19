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

Web: **Tự học và cải tiến → Ký ức đã học**.

| Nút | Tác dụng | Có hoàn tác được không |
|---|---|---|
| Sửa | Lưu nội dung mới (commit mới), đánh dấu `reviewed_by` | Có, qua lịch sử git trong Second Brain |
| Hoàn tác | `git revert` commit đã tạo ký ức (chỉ khi chưa sửa) | Có, revert lại commit revert |
| Xoá | Xoá tệp (commit mới), Eve ghi nhận "bị bác bỏ" | Có, từ lịch sử git |

Ký ức bị xoá/hoàn tác cho tín hiệu âm trong evidence store, nên ghi chú cùng đường dẫn sẽ bị
context runtime bỏ qua trong khoảng 1–2 tháng. Eve không bao giờ dùng lại đường dẫn của ký ức
đã xoá cho ký ức mới, nên ký ức mới không bị "vạ lây". Evidence quá 365 ngày được xoá tự động
mỗi ngày một lần.

## 3. Cấu hình

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `EVE_LEARNING_ENABLED` | `true` | Tắt toàn bộ Mức 1 |
| `EVE_LEARNING_ENGINE` | (trống) | Trống = engine của cuộc trò chuyện. `ollama` để dữ liệu ở trong LAN |
| `EVE_LEARNING_IDLE_MINUTES` | `10` | Chờ cuộc trò chuyện im bao lâu |
| `EVE_LEARNING_MIN_USER_MESSAGES` | `2` | Số tin mới tối thiểu của anh |
| `EVE_LEARNING_MIN_CONFIDENCE` | `0.7` | Ngưỡng độ tin cậy |
| `EVE_LEARNING_MAX_PER_RUN` | `5` | Tối đa ký ức mỗi lần |

Lệnh trên máy chủ:

```bash
docker compose exec eve-server eve learn status   # trạng thái, số liệu
docker compose exec eve-server eve learn sweep    # chạy một lượt ngay
docker compose exec eve-server eve learn prune    # xoá evidence quá 365 ngày (tự chạy hằng ngày)
```

## 4. Đề xuất cải tiến (sandbox + duyệt)

Áp dụng cho ghi chú làm thay đổi hành vi: `memory/`, `skills/`, `agents/`, `workflows/`.

1. **Tạo đề xuất** (Đề xuất cải tiến → Tạo đề xuất): ghi chú đích, nội dung mới, lý do.
   Đề xuất có bí mật (trong nội dung, tên hoặc lý do) bị từ chối ngay. Eve cũng tự tạo đề xuất
   cho chỉ dẫn cố định rút từ hội thoại (mục 1).
2. **Chạy thử (sandbox)**: Eve chép vault sang thư mục tạm (bỏ `.git`, symlink), chạy các ca
   đánh giá trước và sau thay đổi, kiểm tra frontmatter đọc lại đúng như sẽ ghi, bí mật, câu lệnh
   chèn, ghi chú gốc chưa bị sửa.
3. **Duyệt và áp dụng**: chỉ khi trạng thái "Đạt thử nghiệm". Eve chạy thử lại trên vault hiện tại
   rồi ghi một commit. **Rollback** tạo commit revert.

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
3. Trang Ký ức đã học có mục mới; Second Brain → lịch sử có commit `eve-learning: remember ...`.
4. Bấm Hoàn tác, tệp biến mất và lịch sử có commit revert.

## 6. Trạng thái lượt chạy (`eve learn status`, bảng `learning_runs`)

| Trạng thái | Ý nghĩa |
|---|---|
| `ok` / `empty` | Xong, có / không có ký ức mới |
| `partial` | Ghi được một phần rồi gặp lỗi; các tin đã đọc không đọc lại để tránh trùng |
| `error` | Lỗi engine hoặc vault; tự thử lại sau 30 phút |
| `running` | Đang chạy; quá 15 phút (tiến trình bị dừng giữa chừng) thì tự chuyển `error` |
