# ADR 0026: Cải tiến có kiểm chứng (M0-M8)

- Trạng thái: Chấp nhận (07/12/2026)
- Sửa đổi: ADR 0025 (Tự học mức 2): thêm kho phiên bản bất biến, bộ ca, thử nghiệm và áp dụng
  theo từng Cộng sự; "Cải tiến" của 5G vẫn giữ nguyên
- Căn cứ: v0.0.3 Đợt 5, bảng câu hỏi 2 (H11: làm đủ M0-M8 như mẫu, tự chạy thử và tự kích hoạt
  TẮT như mẫu); bảng giữ/bỏ 5H (I1, I5, I7 làm như mẫu); mã nguồn mẫu 0.692.0 (`improvement_*.py`, `docs/dev/improvement-manual-apply.md`,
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

1. **Gói `eve/improvement/`**, bảng CSDL Brain (migration `0034_improvement`). Như mẫu (bảng
   5H I5), tệp phiên bản nằm trong **một thư mục chung của máy chủ**:
   `<data>/improvement/<sha256(mã Brain)>/<sha256>.enc`, mã hoá bằng khoá chính (như kho bí mật
   của mẫu), ngoài vault và git, có trong bản sao lưu (`core/improvement/`); `eve keys rotate`
   xoay cả các tệp này; xoá hẳn một Brain xoá thư mục con của nó. Mỗi thao tác ghi mang một
   `event_key`: bấm lại hay gửi lại không làm hai lần.
2. **M0 kho phiên bản**: chính sách `off` / `suggest` (mặc định `suggest`, đổi bằng số phiên bản để
   hai tab không ghi đè nhau). "Bắt đầu theo dõi" lưu đúng từng byte của tệp kỹ năng hoặc Cộng sự;
   tệp đã đổi chỉ lưu bản mới khi chủ bấm lại. Như mẫu, tệp được nhận diện theo thiết bị + inode:
   tệp bị xoá rồi tạo lại hay bị thay bằng tệp khác (kể cả khi Eve lưu kỹ năng, vì Eve và mẫu đều
   ghi kiểu thay nguyên tệp) là đích mới, đích cũ ngừng kèm lịch sử. Kỹ năng hệ thống, kỹ năng
   đã tắt, tệp `learn_lock` và liên kết (symlink) bị từ chối.
3. **M1 bộ ca**: mỗi ca là việc cần làm và tiêu chí chấm bằng mã (`contains`, `not_contains`,
   `regex`, `equals`, `json_keys`, `max_chars`, `owner_confirm`); ít nhất một tiêu chí quyết định.
   Như mẫu (bảng 5H I7), chủ khai loại ca (ca luyện / ca niêm phong / ca giữ nguyên) và khoá nguồn
   (family key, 1-500 ký tự) cho từng ca; mỗi khoá chỉ dùng cho một ca nên một nguồn không bao
   giờ nằm hai phía. Nội dung ca mã hoá trong CSDL.
4. **M2 thử nghiệm**: tối đa 2 bản sửa (chủ tự viết hoặc "Eve viết giúp" theo 2 hướng, chỉ đọc ca
   luyện). Kiểm trong mã: phần đầu (frontmatter) giữ nguyên, có thay đổi thật, chỉ trong vùng cho
   sửa (vị trí **byte** UTF-8 trong thân kỹ năng, không cắt đôi một ký tự, như mẫu), không thêm
   câu lệnh chèn hay bí mật (`screen()`). Như mẫu trên máy chủ (bảng 5H I1), **không có trình
   chạy thử**: khả năng `trial` và `activation` tắt (`GET /api/improvement/policy` trả
   `capabilities`), không có nút So sánh; áp dụng là "thử thủ công, chưa chứng minh tốt hơn".
   Bảng câu trả lời và báo cáo cùng luật bằng chứng của mẫu vẫn giữ (báo cáo "loại" thì từ chối;
   báo cáo cuối đạt ngưỡng thí điểm 12/20/12 ca, 2 lần lặp thì "đủ bằng chứng") nhưng máy chủ
   này không tạo báo cáo nào.
5. **Áp dụng (M2E)**: chủ duyệt đúng cặp SHA-256 trước/sau; thu hồi là hết, không duyệt lại. Áp
   dụng tạo một con trỏ cho **một** Cộng sự: khi Cộng sự đó gọi `eve_use_skill` trong trò chuyện
   riêng của nó, Eve đưa bản sửa thay tệp. Tệp kỹ năng không đổi. Tệp đã đổi (khác byte hoặc là
   tệp khác theo inode), kỹ năng tắt hay xoá, duyệt bị thu hồi, báo cáo loại bản sửa, thử nghiệm chốt bản khác, Cộng sự bị xoá: con trỏ tạm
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
    xuất), vì dữ liệu này mã hoá bằng khoá Brain và khoá chính, không rời máy chủ.
13. **Bảng**: như mẫu (bảng 5H I7), mỗi loại con trỏ một bảng: `improvement_activations` (kỹ
    năng, M2E/M3), `improvement_routing_overlays` (M4), `improvement_agent_overlays` (M5),
    `improvement_bundle_activations` (M6).

## Khác mẫu và bảng giữ/bỏ 5H (trả lời 07/12/2026)

| Điểm | Chủ chọn | Hiện tại |
|---|---|---|
| I1 So sánh bằng Model của Eve | Làm như mẫu | Không có trình chạy thử, không nút So sánh |
| I2 Không có nơi "Kanban" cho quy trình | Giữ | Việc Kanban trong Eve do Eve làm, không phải Cộng sự |
| I3 Lượt nền trong trò chuyện riêng nhận quy trình "trò chuyện riêng" | Giữ | Như trên (mục 8) |
| I4 Tạm dừng là vĩnh viễn | Giữ | Như trên (mục 5) |
| I5 Tệp phiên bản theo Brain, nhận diện theo đường dẫn | Làm như mẫu | Thư mục chung, khoá chính, theo inode |
| I6 Lưu mã băm thay chữ (báo cáo mô tả, tên ca, lý do lỗi, nhật ký xuất) | Giữ | Như cũ |
| I7 Tự chia ca, vùng theo ký tự, một bảng con trỏ | Làm như mẫu | Chủ khai ca, vùng theo byte, bảng riêng |
| I8 Giao diện ở 4 chỗ | Giữ | Kỹ năng, Cộng sự, Tự học, Team |

## Hệ quả

- Không gì gọi Model nếu chủ không bấm "Eve viết giúp"; liệt kê, lưu, thử mô tả, áp dụng
  chỉ là mã. Không có bằng chứng số: mọi bản sửa áp dụng là "thử thủ công".
- Eve lưu kỹ năng hay Cộng sự (thay nguyên tệp) là tệp mới: phải "Bắt đầu theo dõi" lại, bộ ca và
  thử nghiệm của đích cũ không chuyển sang (như mẫu). Đồng bộ GitHub, khôi phục bản sao lưu hay
  sửa tay bằng trình soạn ghi kiểu thay tệp cũng làm con trỏ đang dùng tạm dừng.
- Mọi đọc lúc trò chuyện (kỹ năng, quy trình, mô tả) không bao giờ làm hỏng lượt trả lời: nghi ngờ
  là dùng tệp gốc.
- ISMS: tài sản TS85; rủi ro R176-R179.
