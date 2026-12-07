# ADR 0026: Cải tiến có kiểm chứng (M0-M8)

- Trạng thái: Chấp nhận (07/12/2026)
- Sửa đổi: ADR 0025 (Tự học mức 2): thêm kho phiên bản bất biến, bộ ca, thử nghiệm và áp dụng
  theo từng Cộng sự; "Cải tiến" của 5G vẫn giữ nguyên
- Căn cứ: v0.0.3 Đợt 5, bảng câu hỏi 2 (H11: làm đủ M0-M8 như mẫu, tự chạy thử và tự kích hoạt
  TẮT như mẫu); mã nguồn mẫu 0.692.0 (`improvement_*.py`, `docs/dev/improvement-manual-apply.md`,
  `docs/dev/agent-skill-improvement-m0.md`); ISO/IEC 27001:2022 A.5.12, A.8.24, A.8.25, A.8.29,
  A.8.32

## Bối cảnh

Mẫu có bộ "cải tiến có bằng chứng" chín phần (M0-M8): lưu bản gốc bất biến của kỹ năng và Cộng
sự, bộ ca chấm bằng mã, thử nghiệm với tối đa 2 bản sửa, so sánh có ca niêm phong, áp dụng bằng
con trỏ (không sửa tệp) cho một Cộng sự, áp dụng theo tỉ lệ, mô tả kỹ năng cho bộ chọn, quy trình
của Cộng sự theo nơi dùng, gói, phép thử Team và quản trị. Ở mẫu, chính sách chỉ có `off` và
`suggest`; tự chạy thử và tự kích hoạt tắt; trình chạy thử là SDK Claude chạy trên Windows, nên ở
máy chủ thật mọi bản sửa chỉ có bằng chứng "thử tay" (`manual_trial`).

## Quyết định

1. **Gói `eve/improvement/`**, bảng CSDL Brain (migration `0034_improvement`), tệp phiên bản ở
   `<thư mục Brain>/improvement/<sha256>.enc` mã hoá bằng khoá của Brain (ngoài vault, ngoài git,
   có trong bản sao lưu; `eve keys rotate --brain` xoay cả các tệp này). Mỗi thao tác ghi mang một
   `event_key`: bấm lại hay gửi lại không làm hai lần.
2. **M0 kho phiên bản**: chính sách `off` / `suggest` (mặc định `suggest`, đổi bằng số phiên bản để
   hai tab không ghi đè nhau). "Bắt đầu theo dõi" lưu đúng từng byte của tệp kỹ năng hoặc Cộng sự;
   tệp đã đổi chỉ lưu bản mới khi chủ bấm lại. Kỹ năng hệ thống, kỹ năng đã tắt, tệp `learn_lock`
   và liên kết (symlink) bị từ chối.
3. **M1 bộ ca**: mỗi ca là việc cần làm và tiêu chí chấm bằng mã (`contains`, `not_contains`,
   `regex`, `equals`, `json_keys`, `max_chars`, `owner_confirm`); ít nhất một tiêu chí quyết định.
   Ca chia ca luyện / ca niêm phong (tự chia theo nhóm, nhóm không bao giờ nằm hai phía) / ca giữ
   nguyên. Nội dung ca và câu trả lời mã hoá trong CSDL.
4. **M2 thử nghiệm**: tối đa 2 bản sửa (chủ tự viết hoặc "Eve viết giúp" theo 2 hướng, chỉ đọc ca
   luyện). Kiểm trong mã: phần đầu (frontmatter) giữ nguyên, có thay đổi thật, chỉ trong vùng cho
   sửa, không thêm câu lệnh chèn hay bí mật (`screen()`). So sánh **chỉ khi chủ bấm**, bằng Model
   của Eve, chỉ chữ, không công cụ; ca luyện 1 lần, so sánh cuối 2 lần trên ca niêm phong chưa dùng
   (dùng xong là hết) và ca giữ nguyên. Kết luận bằng phép thử dấu (p < 0,05); làm hỏng ca giữ
   nguyên là loại. Ngưỡng thí điểm 12/20/12 ca, 2 lần lặp như mẫu.
5. **Áp dụng (M2E)**: chủ duyệt đúng cặp SHA-256 trước/sau; thu hồi là hết, không duyệt lại. Áp
   dụng tạo một con trỏ cho **một** Cộng sự: khi Cộng sự đó gọi `eve_use_skill` trong trò chuyện
   riêng của nó, Eve đưa bản sửa thay tệp. Tệp kỹ năng không đổi. Tệp đã đổi, kỹ năng tắt hay xoá,
   duyệt bị thu hồi, so sánh loại bản sửa, thử nghiệm chốt bản khác, Cộng sự bị xoá: con trỏ tạm
   dừng ngay, được ghi lại (sửa tệp về như cũ hay tạo Cộng sự mới cùng tên cũng không dùng lại) và
   Eve đọc lại tệp.
6. **M3 theo tỉ lệ**: chọn bản theo băm (muối, mã cuộc trò chuyện) nên một cuộc trò chuyện luôn
   cùng một bản; mỗi lần đọc ghi một dòng; chủ chấm Đạt/Không đạt; 2 cuộc trò chuyện bản mới bị chấm
   không đạt là tạm dừng; dùng cho mọi cuộc trò chuyện cần 7 ngày và 10 lần chấm. Quyền tự mở thử
   theo tỉ lệ (chỉ khi bản sửa đạt ngưỡng thí điểm) do chủ cấp và thu hồi.
7. **M4 mô tả kỹ năng**: thử mô tả mới bằng chính bộ chọn kỹ năng của Eve trên bộ câu hỏi (phải
   có câu không nên chọn hoặc nên chọn kỹ năng khác); chỉ dùng ở **cuộc trò chuyện chính**.
8. **M5 quy trình Cộng sự**: đoạn 10-2.000 ký tự, từ chối dấu điều khiển của Eve, dòng đổi cài
   đặt (model, quyền…) và câu bảo bỏ qua luật của chủ. Áp dụng cần chủ xác nhận đã đọc; chọn nơi
   dùng: trò chuyện riêng, Team, Quy trình nhiều bước. Sửa phần chủ viết của Cộng sự hay "Luật
   chủ dặn" là tạm dừng; cuộc trò chuyện bắt đầu trước khi áp dụng giữ lời nhắc cũ. Khi Cộng sự có
   quy trình đang dùng, điều Tự học đề xuất thêm cho nó thành bản quy trình nháp. Lượt nền của
   Cộng sự trong chính trò chuyện riêng của nó (Auto, Mục tiêu) cũng nhận quy trình nơi "trò
   chuyện riêng".
9. **M6 gói**: một bản sửa kỹ năng và một quy trình cho cùng Cộng sự, tất cả hoặc không gì; phần
   tử không hoàn tác riêng được; kẹt quá 120 giây là hỏng và gỡ.
10. **M7 Team**: chụp cấu hình Team (trưởng nhóm, chế độ duyệt, mức, thành viên, Model, băm tệp,
    quy trình nơi Team, kỹ năng, tiêu chí nghiệm thu của một việc); hai bản chụp chỉ so được khi
    khác đúng một thay đổi đã khai; chủ ghi kết quả, chỉ tính cho Team đó. Đề xuất quy trình cho
    Cộng sự khác thành bản nháp "chưa thử", không mang kết quả theo.
11. **M8 quản trị**: xếp hạng nên cải tiến gì trước (yêu cầu của chủ, lỗi lặp ở từ 2 việc riêng
    trở lên), giới hạn tinh chỉnh (2 bước, 3 bước không tiến là dừng), xuất/nhập gói quy trình (từ
    chối số điện thoại, email, token, bí mật; nhập vào là nháp chưa thử), **Tạm dừng tất cả** (mọi
    con trỏ và mọi quyền tự mở thử).
12. **Xuất bộ não ra tệp** không mang dữ liệu Cải tiến (mọi bảng `improvement_*` bị xoá ở bản
    xuất), vì dữ liệu này mã hoá bằng khoá Brain không rời máy chủ.

## Khác mẫu (đưa vào bảng giữ/bỏ 5H)

- So sánh chạy bằng Model của Eve, chỉ chữ, không công cụ, chỉ khi chủ bấm (mẫu: SDK Claude trên
  Windows, không có ở máy chủ).
- Không có nơi "Kanban" cho quy trình (việc Kanban trong Eve do Eve làm, không phải Cộng sự).
- Tệp được nhận diện theo đường dẫn, không theo inode (Eve ghi tệp kiểu thay nguyên tệp).
- Ca tự chia theo nhóm; vùng cho sửa đặt bằng vị trí ký tự trong thân kỹ năng.
- Một bảng con trỏ chung cho kỹ năng, mô tả, quy trình, gói.
- Tệp phiên bản nằm ngoài vault và git, trong bản sao lưu.

## Hệ quả

- Không gì gọi Model nếu chủ không bấm "So sánh" hoặc "Eve viết giúp"; liệt kê, lưu, áp dụng chỉ
  là mã.
- Mọi đọc lúc trò chuyện (kỹ năng, quy trình, mô tả) không bao giờ làm hỏng lượt trả lời: nghi ngờ
  là dùng tệp gốc.
- ISMS: tài sản TS85; rủi ro R176-R179.
