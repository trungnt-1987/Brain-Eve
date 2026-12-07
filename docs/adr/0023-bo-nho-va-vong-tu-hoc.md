# ADR 0023: Bộ nhớ có mục lục, công cụ ghi nhớ trong chat và vòng tự học như mẫu

- Trạng thái: Chấp nhận (07/12/2026)
- Sửa đổi: ADR 0008 (tự học Mức 1): thêm chế độ học, loại học, nhịp học và nguồn học mới
- Căn cứ: v0.0.3 Đợt 5, bảng câu hỏi 1 (H1-H4, H10, H14-H21) và bảng 2 (N2-N4), chủ dự án trả
  lời 05-06/12/2026; mã nguồn mẫu 0.692.0 (mục lục bộ nhớ, công cụ ghi nhớ, vòng học, sửa
  trợ lý và kỹ năng theo lời chủ); ISO/IEC 27001:2022 A.5.12, A.5.33, A.8.10, A.8.12, A.8.28

## Bối cảnh

Trước Đợt 5, Eve học ở Mức 1: khi cuộc trò chuyện im 10 phút, Eve rút tối đa 5 ký ức vào
`memory/learned/`, chỉ dẫn lâu dài thì thành đề xuất. Mọi ký ức khớp câu hỏi được nạp vào lời nhắc,
nên kho lớn dần thì lời nhắc dài dần. Chat không có cách ghi, sửa, quên ký ức khi chủ dặn; trò
chuyện trong dự án và kết quả việc nền không được học; không có chế độ chạy thử hay đề xuất.

Bảng câu hỏi Đợt 5 chọn làm như mẫu: mục lục bộ nhớ (H14, chỉ nạp mục lục), loại ghi nhớ của
mẫu (H15, N4, chuyển một lần những gì Eve đã học), công cụ ghi nhớ trong chat (H1, N3), sửa trợ
lý, kỹ năng, quy trình bằng lời (H10), nút báo lỗi điền sẵn (H19), vòng học như mẫu (H20, H21) và
học từ chat dự án, kết quả việc nền (H2, H3).

## Quyết định

1. **Mục lục bộ nhớ** `memory/MEMORY.md` do Eve dựng lại sau mỗi lần ghi, gom theo loại; dài quá
   `EVE_MEMORY_INDEX_MAX` (mặc định 20.000 ký tự) thì rút gọn theo bậc và tách sang
   `memory/muc-luc-*.md`. Model có công cụ chỉ nhận mục lục và tự đọc ghi nhớ cần dùng; Model
   không có công cụ nhận mục lục và 8 ghi nhớ khớp nhất (N2).
2. **Loại ghi nhớ** như mẫu: `user`, `preference`, `business`, `decision`, `reference`. Chỉ dẫn
   (`instruction`) vẫn luôn thành đề xuất. Frontmatter có `type`, `provenance` (người dùng, nguồn
   ngoài, trợ lý), `origin` (`eve-learned` hoặc `eve-chat`), `status`, `superseded_by`. Ghi nhớ
   kiểu Sở thích và Quyết định có mục "Vì sao" và "Áp dụng". Ghi nhớ cũ trong `memory/learned/`
   được chuyển một lần (một commit, có Hoàn tác); tệp chủ tự viết không bao giờ bị sửa.
3. **Công cụ `eve_memory`** trong chat (mức SAFE, chặn khi lượt đã đọc nguồn ngoài): xem, đọc,
   nhớ, sửa, quên, bật/tắt tự học, hồ sơ người dùng, bài học. Mỗi lần ghi có biên nhận Hoàn tác.
   Việc nền và trợ lý chạy một mình chỉ được đọc; team và chatbot không có công cụ này. Câu trả
   lời nói "đã ghi nhớ" mà không ghi thì Eve hiện cảnh báo.
4. **Hồ sơ người dùng** như mẫu: một tệp `<thư mục dữ liệu>/user_profile.md` (quyền 600, tối đa
   4.000 ký tự), nạp vào mọi cuộc trò chuyện (trừ dự án chỉ dùng ghi nhớ riêng). Mỗi bản cài Eve
   là của một người trên máy riêng, dữ liệu độc lập, nên không cần hồ sơ theo tài khoản (bảng 5F,
   F1). Tệp nằm trong bản sao lưu (`core/user_profile.md`) và được khôi phục, hoàn tác cùng CSDL lõi.
5. **Công cụ `eve_improve`** sửa mọi tệp chữ của trợ lý, kỹ năng, quy trình, việc lặp và bộ nhớ
   theo lời chủ (bảng 5F, F6 như mẫu): mỗi lần sửa một commit, mã `#N`, Hoàn tác được (từ chối khi
   tệp đã bị sửa sau đó, trừ khi chủ ép), sổ ghi `improve-changes.json` (giữ 300 mục). Lượt của
   việc lặp chủ đã đặt (`job:`) được coi là của chủ như mẫu; lượt khác không phải của chủ (kênh
   lạ) chỉ tạo đề xuất chờ duyệt; bí mật bị từ chối; dấu `untrusted` và `created_by` được giữ
   trong tệp `.md`. Lệnh `report` tạo link GitHub Issue điền sẵn (kho `EVE_REPORT_REPO`), chủ tự
   bấm gửi.
6. **Vòng tự học** như mẫu: chế độ **Tự ghi**, **Đề xuất** (mọi điều học được vào Chờ duyệt),
   **Chạy thử** (chỉ ghi nhật ký); công tắc theo loại (Ghi nhớ, Wiki; Kỹ năng, Cộng sự, Quy
   trình, Việc có ở phần sau); bỏ lời chào và "ok"; ngưỡng số tin tự chỉnh 1-4 theo kết quả 4 lần
   gần nhất; mẻ 48.000 ký tự, mỗi tin cắt 3.000 ký tự và che bí mật trước khi gửi Model; hai mẻ tự
   động cách nhau ít nhất 90 giây; chờ khi mọi tài khoản của Model học đang nghỉ; nút **Dừng** và
   **Hoàn tác lần học gần nhất**; chỉ số, nhật ký theo ngày, danh sách commit.
7. **Nguồn học mới**: chat trong dự án (điều về dự án vào ghi nhớ của dự án; dự án "chỉ dùng ghi
   nhớ riêng" giữ mọi điều trong dự án; chế độ Đề xuất tạo đề xuất loại "Ghi nhớ dự án", bảng 5F
   F8), kết quả việc lặp (ghi thẳng như mẫu, F3; bỏ việc chạy Model cục bộ), trang Wiki mới
   (`wiki/<tên>.md`, chỉ tạo mới, không ghi đè). Chat từ kênh và chatbot được học như chat thường
   (như mẫu, F4). Sau khi chủ nói Eve "học sai", mẻ kế tiếp chạy trên Model chính của thẻ thay vì
   Model nhẹ. Wiki kiểu mẫu (mâu thuẫn, câu hỏi mở, mục lục, nhật ký) làm ở phần 5G (F5).

## Hệ quả

- Lời nhắc không còn dài theo số ghi nhớ; Model có công cụ phải đọc thêm khi cần.
- Chủ dặn trong chat là Eve nhớ, sửa, quên ngay, có Hoàn tác; thay đổi nằm trong lịch sử git.
- Trò chuyện trong dự án nay được học (bảng Đợt 5 H2 thay quyết định vòng 5 W2).
- Migration Brain `0031_learning_modes`; hạ migration làm mất chế độ, công tắc loại và nhật ký
  chi tiết, vòng học quay về Tự ghi.
- Rủi ro R162-R166, tài sản TS82.
