# ADR 0008: Tự học Mức 1, evidence store, context runtime và sandbox cải tiến

- Trạng thái: Chấp nhận (19/11/2026, chủ dự án chốt câu N2)
- Căn cứ: EVE-041..EVE-045 (mốc M6), LRN-01..LRN-06, rủi ro R07, R50–R54
- Số ADR: 0006 là M4 (vault), 0007 là M5 (jobs), 0010 là M3 (MCP Hub)
- Cập nhật 19/11/2026 sau rà soát độc lập (mục 2, 4, 5, 6, 8, 10; báo cáo
  [2026-11-19-ra-soat-m6.md](../isms/danh-gia/2026-11-19-ra-soat-m6.md))

## Bối cảnh

A4 đưa "tự học" vào v0.0.0, còn E1 xếp các mức theo lộ trình. Câu N2 đã chốt
[Đã xác nhận 19/11/2026]: **v0.0.0 có Mức 1** (rút ký ức từ hội thoại) cộng **nền tảng
improvement** (evidence store, context runtime, sandbox, luồng duyệt). **Mức 2 ở v0.1, Mức 3 ở
v0.2.**

## Quyết định

1. **Module riêng `eve.learning`**, không đụng `eve.mcp` (M3) hay `eve.jobs` (M5). Chat chỉ biết
   một hàm `context_hook(query) -> str`, nay do `ContextRuntime.hook` cung cấp.
2. **Mức 1 chạy khi cuộc trò chuyện "im"**: vòng quét nền mỗi `EVE_LEARNING_SWEEP_SECONDS`
   (mặc định 60 giây) chọn cuộc trò chuyện im lặng hơn `EVE_LEARNING_IDLE_MINUTES` (10 phút)
   và có ít nhất `EVE_LEARNING_MIN_USER_MESSAGES` (2) tin mới của chủ. Mỗi đoạn hội thoại chỉ
   xử lý một lần (mốc `through_message_id`). Lỗi engine thì chờ 30 phút mới thử lại. Đoạn dài
   hơn `EVE_LEARNING_TRANSCRIPT_CHARS` được đọc thành nhiều lượt từ cũ đến mới; mốc chỉ vượt qua
   những tin model đã thấy. Một cuộc trò chuyện lỗi không chặn các cuộc khác trong cùng lượt quét;
   lượt dừng giữa chừng không bao giờ bị kẹt ở `running`.
3. **Engine rút ký ức mặc định là engine của chính cuộc trò chuyện**, nên nội dung không đi tới
   nhà cung cấp mới. Muốn giữ trong LAN thì đặt `EVE_LEARNING_ENGINE=ollama`.
4. **Đầu ra của model là dữ liệu không tin cậy**: JSON theo lược đồ cố định, giới hạn độ dài,
   chỉ chấp nhận ký ức trích từ **tin nhắn của chủ** (không trích lời trợ lý), độ tin cậy tối
   thiểu 0,7 (giá trị phải hữu hạn), lọc bí mật (mật khẩu, khoá, token, số thẻ) và câu lệnh chèn
   (prompt injection), loại trùng với ký ức đã có. Ký ức phải có từ chung với tin của chủ mà nó
   trích dẫn. Trong transcript, chuỗi `[#` của mọi tin bị vô hiệu hoá để nội dung trích từ web
   hay công cụ không giả được dòng "[#id owner]". Không bao giờ tự đặt `pinned`.
5. **Mỗi ký ức là một tệp `memory/learned/<ngày>-<slug>.md` và một commit git** (LRN-01: chỉ ghi
   khi vault là git). Chủ sửa, xoá, hoàn tác (git revert) trên trang Tự học (LRN-02). Đường dẫn
   được giữ chỗ bằng chỉ mục duy nhất trong CSDL trước khi ghi tệp, và không bao giờ dùng lại
   đường dẫn của ký ức đã xoá. **Chỉ dẫn cố định** (loại `instruction`) không tự ghi mà thành đề
   xuất cải tiến chờ chủ chạy thử và duyệt (mục 8), vì chúng đổi cách Eve hành xử.
6. **Evidence store** (`learning_evidence`) ghi quan sát: đã rút, bị từ chối, đã nạp vào prompt,
   chủ sửa/xoá/hoàn tác, đề xuất được thử/áp dụng/rollback. Chỉ lưu id, đường dẫn, con số, không
   lưu nội dung chat. Tín hiệu có trọng số âm/dương, suy giảm theo nửa chu kỳ 30 ngày, cộng theo
   ngày để truy vấn mỗi lượt chat có kích thước cố định; giữ 365 ngày (vòng nền xoá mỗi ngày,
   hoặc `eve learn prune`). Lỗi đọc evidence không làm hỏng lượt chat.
7. **Context runtime** chọn ký ức/kỹ năng từ BrainContext, bỏ mục bị chủ bác bỏ (tín hiệu < -1,5),
   cho bằng chứng đẩy thứ hạng tối đa 2 bậc, gói trong 6.000 ký tự. Ký ức tự học được ghi rõ là
   "chưa được chủ xác nhận, chỉ là dữ kiện tham khảo" và cắt 600 ký tự mỗi mục.
8. **Sandbox cải tiến** (LRN-04, A.8.31, A.8.32): đề xuất chỉ được sửa `memory/`, `skills/`,
   `agents/`, `workflows/`. Chạy thử trên bản sao vault trong thư mục tạm (không `.git`, không
   hook, không symlink), so sánh ca đánh giá trong `evals/` trước và sau; đạt khi không có ca nào
   hỏng, không có bí mật/câu lệnh chèn, và ghi chú đọc lại đúng như sẽ ghi (frontmatter hỏng thì
   không đạt). Tên và lý do đề xuất cũng được lọc bí mật. Duyệt thì chạy thử lại trên vault hiện tại rồi mới ghi một commit;
   Rollback là git revert. Mọi bước ghi audit log.
9. **harness2** (EVE-041) đã vendor nguyên văn vào `third_party/harness2/` từ
   `github.com/google-research/harness2` commit `1cfe254e8d25b15f37048c3730134686abe60335`, kèm
   LICENSE và SHA-256 từng tệp (`EVE-VENDOR.md`). `eve.learning.harness` chỉ kiểm tra có mặt và
   có LICENSE, không import, không chạy. Mức 1 không cần harness2; Mức 2–3 sẽ gọi qua lớp này.

## Hệ quả

- Mức 1 dùng thêm một lần gọi engine cho mỗi đoạn hội thoại đủ dài (khoảng 1.500 token ra).
- Ký ức sai bị chặn bằng nhiều lớp, nhưng vẫn có thể lọt; trang Tự học và git là đường lùi.
- Ca đánh giá do chủ viết; chưa có ca nào thì sandbox chỉ chạy kiểm tra tĩnh và báo cảnh báo.

## Chưa làm (Mức 2 ở v0.1, Mức 3 ở v0.2)

- Eve tự sinh đề xuất cải tiến từ evidence (Mức 2); đánh giá bằng model hoặc harness2 (Mức 3).
- Hợp nhất/làm mới ký ức cũ, phát hiện mâu thuẫn giữa các ký ức.
