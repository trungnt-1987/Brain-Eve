# ADR 0025: Tự học mức 2: Wiki, Curator, học thành đề xuất, bài học Team, Cải tiến kỹ năng và học từ lỗi

- Trạng thái: Chấp nhận (07/12/2026)
- Sửa đổi: ADR 0008 (tự học Mức 1) và ADR 0023 (vòng tự học): thêm loại học Kỹ năng, Cộng sự,
  Quy trình, Việc; Wiki học như mẫu; Curator; vòng cải tiến có ca kiểm thử niêm phong
- Căn cứ: v0.0.3 Đợt 5, bảng câu hỏi 1 (H5-H9, H12, H13, H20 (h)(i)), bảng 2 (K5), bảng giữ/bỏ
  5F (F5 như mẫu) và bảng giữ/bỏ 5G (G1-G7, cả bảy như mẫu), chủ dự án trả lời 05-07/12/2026; mã nguồn mẫu 0.692.0 (`learn.py`: wiki,
  curator, skills/agents/workflows/tasks; `auto_learning.py`; `improvement_loop*.py`;
  `agent_lessons.py`); ISO/IEC 27001:2022 A.5.12, A.5.33, A.8.10, A.8.25, A.8.28, A.8.32

## Bối cảnh

Sau 5F, vòng tự học chỉ ghi ghi nhớ và tạo trang Wiki mới (không sửa trang có sẵn). Bảng câu hỏi
Đợt 5 chọn tiếp:

- Wiki học như mẫu (F5, H12): gộp vào trang có sẵn, ghi nguồn, mục mâu thuẫn, câu hỏi mở, mục lục
  và nhật ký wiki.
- Curator (H13): dọn dẹp định kỳ, mặc định tắt.
- Kỹ năng, Cộng sự, Quy trình, Việc học từ chat (H5, H20 (h)(i)): mặc định TẮT; bật thì chỉ
  **đề xuất**, không tự ghi.
- Bài học của Cộng sự trong Team và góp ý của đồng đội (H6).
- "Cải tiến" một kỹ năng bằng ví dụ có đáp án, chấm trên ca niêm phong (H7).
- Học từ lỗi (H8, lựa chọn 1): "Có, chỉ đề xuất (kết quả vào Chờ duyệt), mặc định TẮT".
- Ô hướng dẫn cho Eve khi học (H9) và bảng **Bài học** (K5).

## Quyết định

1. **Wiki học như mẫu** (`eve/learning/wiki_pages.py`).
   - Chỉ học điều có ít nhất 2 dữ kiện; tên trang trùng hoặc gần trùng (tỉ lệ 0,88, số phải
     khớp) thì gộp vào trang có sẵn thay vì tạo trang mới.
   - Mỗi điều ghi nguồn `[[conversations/<ngày>]]` như mẫu (G1).
   - **Nhật ký hội thoại theo ngày** (G1, như mẫu): mỗi lượt chat của chủ hoàn tất được ghi thêm
     vào `memory/conversations/<ngày>.md` (giờ, lời chủ, câu trả lời; che bí mật; tin dài giữ
     2.800 ký tự đầu và 1.000 ký tự cuối; tệp quyền 600). Thư mục nằm trong `.gitignore` (không
     vào git, không lên GitHub), có trong bản sao lưu, không phải ghi chú (bộ nhớ, mục lục và
     danh sách Second Brain bỏ qua). Giữ tới khi chủ xoá.
   - Điều trái với trang có sẵn vào mục `## Mâu thuẫn` của trang; điều chưa chắc vào
     `wiki/_open-questions.md`. Trang mới thêm vào `wiki/index.md` (mục `## Tự học`), mọi lần ghi
     thêm một dòng `wiki/log.md`.
   - Cả mẻ là **một** commit; Hoàn tác mẻ học dựng lại mục lục wiki (ba tệp dùng chung không bị
     hoàn tác ngược).
2. **Hướng dẫn cho Eve khi học** (H9): tối đa 12 dòng, 1.500 ký tự, đặt đầu lời nhắc của mỗi mẻ;
   câu có dạng ra lệnh cho máy (`screen()`) bị từ chối.
3. **Curator** (`eve/learning/curator.py`, H13), mặc định tắt.
   - Bật thì chạy mỗi 24 giờ trong vòng nền của Tự học; nút **Chạy ngay** chạy cả khi đang tắt.
   - Dựng lại mục lục bộ nhớ (bỏ dòng của ghi nhớ đã bị thay hoặc xoá; không xoá tệp nào).
   - Soát wiki bằng Model học: tối đa 8 gợi ý (trang trùng, trang lẻ, liên kết hỏng, mâu thuẫn
     còn mở, khoảng trống). Không tự sửa gì: gợi ý vào tab Hoạt động và chuông.
   - Chỉ đọc phần wiki đã đổi; đọc lại toàn bộ khi lần đầu, có trang bị xoá/đổi tên, hoặc mỗi
     30 ngày. Bộ não 14 ngày không ai trò chuyện thì bỏ qua lịch.
4. **Kỹ năng, Cộng sự, Quy trình, Việc học thành đề xuất** (`capabilities.py`,
   `capability_writer.py`, H5, H20 (h)(i)).
   - Mỗi loại có công tắc riêng, mặc định tắt.
   - Kỹ năng, Cộng sự, Quy trình thành đề xuất trong sandbox, chạy thử ngay rồi chờ duyệt.
   - Việc thành thẻ cột **Chưa làm** (nhãn "tự học") và một mục trong nút **Phê duyệt** cạnh
     chuông (G2): Duyệt là thẻ được giao cho Eve và Eve làm ngay; Từ chối là thẻ bị xoá; hết hạn
     (72 giờ) thì thẻ ở lại cho chủ. Tối đa 3 việc một mẻ; việc cần đăng nhập, OTP, gửi hay đăng ra
     ngoài, hoặc chỉ chờ người khác thì bị từ chối.
   - Các cổng của mẫu giữ trong Python:
     - tạo mới không ghi đè; sửa phải nêu đúng mã và lý do;
     - không đụng kỹ năng hệ thống, kỹ năng chủ đã tắt, tệp có `learn_lock: true`;
     - từ chối tên gần trùng (`-v2`, `-moi`, `-ban-sua`);
     - mô tả kỹ năng theo chuẩn kỹ năng;
     - Cộng sự chỉ được **thêm** luật (`## Bổ sung tự học`);
     - quy trình mới tạo ở trạng thái tắt, chỉ gọi Cộng sự có thật;
     - mỗi tệp giữ `## Lịch sử (tự học)` (10 lý do mới nhất).
   - Lượt Model thứ hai, độc lập, coi mọi mục là sai và chỉ giữ mục bảo vệ được. Không trả lời
     thì không giữ gì.
   - "Học thêm" (bấm tay) cũng học các loại này như mẫu "Học ngay" (G7): đề xuất vào Chờ duyệt,
     việc vào Phê duyệt; hộp chọn từng điều chỉ có Ghi nhớ và Wiki.
   - Như mẫu (G6): không giới hạn số đề xuất mỗi mẻ theo "Tối đa mỗi lần", không chặn đề xuất thứ
     hai cho cùng tệp; `wiki/log.md`, `wiki/_open-questions.md` và mục Mâu thuẫn không bị cắt.
5. **Bài học trong Team và góp ý của đồng đội** (`eve/teams/peers.py`, H6).
   - Dòng `EVE_LESSON` (và `EVE_RULE`, vì trong Team không có chủ nói trực tiếp với Cộng sự)
     trong lượt Team vào kho bài học với phạm vi `team:<mã>`. Không vào bộ nhớ riêng của Cộng
     sự, không sang team khác. Chỉ ghi khi kết quả của lượt còn hợp lệ và Tự học đang bật; lượt
     đã đọc nguồn ngoài cũng được ghi như mẫu (G3).
   - Thao tác `peer_feedback`: tối đa 3 góp ý mỗi lượt, mỗi góp ý tối đa 600 ký tự. Lượt sau của
     người nhận đọc tối đa 5 góp ý không quá 30 ngày, mỗi góp ý một lần, ghi rõ "không phải yêu
     cầu của chủ". Eve tự gắn người viết và vai trò. Như mẫu (G4): không đóng khung, không che bí
     mật riêng, không mang dấu "đã đọc nguồn ngoài" sang lượt của người nhận.
   - Góp ý cho việc đã huỷ hoặc đã sửa yêu cầu chỉ giữ làm bằng chứng. Xoá team xoá góp ý.
6. **Bảng Bài học** (K5): tab **Bài học** ở trang Tự học liệt kê bài học đang dùng của mọi Cộng sự
   (chat riêng, Team, với khách) kèm nguồn; **Thu hồi** để bỏ.
7. **Cải tiến một kỹ năng** (`eve/learning/loop.py`, `skill_runs.py`, H7).
   - Ví dụ có đáp án ở `skills/<slug>/examples.json` (13-40).
   - Tách theo họ (`family`): khoảng 1/4 để sửa, còn lại niêm phong (ít nhất 10). Họ đã dùng để
     chấm chuyển sang phần sửa; bộ niêm phong dùng lại thì không bao giờ cho "Tốt hơn".
   - Chỉ thân kỹ năng đi vào vòng sửa (frontmatter giữ nguyên). Chạy chữ thuần, không công cụ.
   - Đáp án chấm bằng mã: JSON theo từng trường, hoặc chữ.
   - Kết luận theo phép thử dấu có cặp: hoà thì bản cũ thắng; làm hỏng ca đang đúng thì giữ bản
     cũ; quá 20% lượt lỗi thì dừng.
   - Một lần chạy mỗi bộ não; tệp kết quả ở `<thư mục bộ não>/skill-runs/`.
   - **Áp dụng** chỉ có khi "Tốt hơn" và tệp kỹ năng còn đúng SHA-256 lúc bắt đầu. Áp dụng là một
     commit, Hoàn tác được. Kỹ năng hệ thống bị từ chối.
8. **Học từ lỗi** (`eve/learning/auto_learning.py`, H8 lựa chọn 1), mặc định tắt.
   - Cần bật **Học từ lỗi** và loại tương ứng (Kỹ năng, Cộng sự, Quy trình).
   - Lượt chat có nạp kỹ năng, lượt chat với Cộng sự, hay quy trình chạy từ chat được ghi lại
     cùng tin kế tiếp của chủ.
   - Model nền chấm "đúng / sai / chưa chắc" (tối đa 40 lần mỗi ngày); dữ liệu đóng khung.
   - Như mẫu (G5): mọi chat, kể cả chat chạy Model cục bộ, được chấm và học trên Model nền;
     bản chép lượt chat không bị xoá khi xoá cuộc trò chuyện, tự hết hạn (chờ chấm 7 ngày, đã
     chấm thì xoá theo hạn giữ).
   - Đủ 3 lỗi trên một mục thì chạy vòng ở mục 7 trên ca Eve tự viết (16-24 ca, có tiêu chí,
     Model chấm). Tối đa 1 lần mỗi ngày, mỗi mục nghỉ 3 ngày.
   - Bản "Tốt hơn" thành **đề xuất** trong Chờ duyệt, không bao giờ tự áp dụng (khác mẫu, nơi
     chế độ Auto tự áp dụng). Chạy thử chỉ chấm.
   - Bản sửa không được đổi chỗ giữ chỗ của quy trình, không chứa dấu `EVE_*` hay `<!--`.
   - Học từ cả chat có nguồn ngoài (theo F4); đầu vào của bước chấm luôn đóng khung.
9. **Migration Brain** `0033_learning_l2`:
   - cột `learning_settings.guidance`, `curator_on`, `curator_at`, `auto_fix`;
   - bảng `team_peer_feedback`, `auto_episodes`, `auto_mistakes`, `auto_runs`, `auto_skips`,
     `auto_counters`.
   - Hạ migration thì mất các bảng và cột này.

## Hệ quả

- Tự học tốn thêm lượt Model nền: Curator (1 lượt mỗi ngày khi bật), chấm lỗi (tối đa 40 mỗi
  ngày), vòng cải tiến (vài chục tới vài trăm lượt mỗi lần; con số ước tính hiện trước khi chạy).
  Mọi phần tốn lượt đều mặc định tắt.
- Chữ trong trò chuyện, góp ý của đồng đội hay kết quả việc có thể lái điều Eve học (R171-R173);
  chủ chấp nhận các phần như mẫu ở bảng 5G.
- Nhật ký hội thoại giữ nội dung trò chuyện dạng chữ trong bộ não (ngoài git, trong bản sao lưu)
  tới khi chủ xoá (R175). Chat chạy Model cục bộ có thể được Học từ lỗi gửi lên Model nền.
  Kỹ năng, Cộng sự, Quy trình, Việc luôn qua tay chủ; ghi nhớ và wiki vẫn ghi thẳng ở chế độ Tự
  ghi như 5F.
- Bài học Team chỉ dùng trong đúng team đó; bảng Bài học là nơi chủ xem và thu hồi.
- Kỹ năng được cải tiến chỉ khi chủ bấm Áp dụng hoặc Duyệt; git giữ mọi bản cũ.
