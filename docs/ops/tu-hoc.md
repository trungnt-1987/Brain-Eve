# Vận hành tự học (Mức 1) và cải tiến có duyệt

Mốc M6, ADR [0008](../adr/0008-tu-hoc-muc-1-va-sandbox-cai-tien.md). Rủi ro R07, R40–R44.

## 1. Eve tự học những gì

Sau khi một cuộc trò chuyện im lặng 10 phút và có ít nhất 2 tin mới của anh, Eve đọc đoạn mới
và rút ra tối đa 5 ký ức lâu dài: sở thích, hồ sơ, dự án đang làm, chỉ dẫn cố định. Mỗi ký ức là
một tệp trong `memory/learned/` của vault và một commit git, ví dụ:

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
trợ lý nói; ký ức trùng với ký ức đã có.

## 2. Xem, sửa, xoá, hoàn tác

Web: **Tự học và cải tiến → Ký ức đã học**.

| Nút | Tác dụng | Có hoàn tác được không |
|---|---|---|
| Sửa | Lưu nội dung mới (commit mới), đánh dấu `reviewed_by` | Có, qua lịch sử git trong Second Brain |
| Hoàn tác | `git revert` commit đã tạo ký ức (chỉ khi chưa sửa) | Có, revert lại commit revert |
| Xoá | Xoá tệp (commit mới), Eve ghi nhận "bị bác bỏ" | Có, từ lịch sử git |

Ký ức bị xoá/hoàn tác cho tín hiệu âm trong evidence store, nên ghi chú cùng đường dẫn sẽ bị
context runtime bỏ qua trong khoảng 1–2 tháng.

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
docker compose exec eve-server eve learn prune    # xoá evidence quá 365 ngày
```

## 4. Đề xuất cải tiến (sandbox + duyệt)

Áp dụng cho ghi chú làm thay đổi hành vi: `memory/`, `skills/`, `agents/`, `workflows/`.

1. **Tạo đề xuất** (Đề xuất cải tiến → Tạo đề xuất): ghi chú đích, nội dung mới, lý do.
   Đề xuất có bí mật bị từ chối ngay.
2. **Chạy thử (sandbox)**: Eve chép vault sang thư mục tạm, chạy các ca đánh giá trước và sau
   thay đổi, kiểm tra frontmatter, bí mật, câu lệnh chèn, ghi chú gốc chưa bị sửa.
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
