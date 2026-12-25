# ADR 0027: Cuộc họp: ghi âm giữ có thời hạn, mã hoá, tách theo dự án, chuyển thành văn bản, lập và gửi biên bản

- Trạng thái: Chấp nhận (24/12/2026)
- Sửa đổi: ADR 0022 (Giọng nói), điểm 2 "bản ghi âm không ghi đĩa": quy tắc đó vẫn đúng cho nút micro
  của ô chat; ghi âm cuộc họp theo ADR này
- Căn cứ: yêu cầu v0.1.30 ngày 23/12/2026, hai bảng câu hỏi (H1-H5) và kế hoạch viết mã được chủ dự
  án duyệt cùng ngày; ISO/IEC 27001:2022 A.5.12, A.5.34, A.8.3, A.8.10, A.8.12, A.8.24

## Bối cảnh

Muốn có lời họp và biên bản thì phải giữ ghi âm ít nhất tới khi chuyển xong thành chữ, đủ lâu để nghe
lại chỗ còn ngờ. Một cuộc họp dài tới ba giờ, ghi bằng điện thoại, mạng có thể mất giữa chừng. Ghi âm
là dữ liệu cá nhân của nhiều người, trong đó có người không dùng Eve.

## Quyết định

1. **Đồng ý trước khi ghi.** Không tạo được cuộc họp khi chưa đánh dấu ô xác nhận mọi người đã đồng ý.
   Giờ xác nhận và tài khoản xác nhận lưu cùng cuộc họp. Máy chủ kiểm điều này, không chỉ giao diện.
2. **Gửi từng đoạn.** Trình duyệt giao một đoạn mỗi 5 giây; mỗi đoạn vào IndexedDB của trình duyệt rồi
   mới gửi, nhận xong thì xoá khỏi trình duyệt. Mất mạng vẫn ghi tiếp. Mỗi đoạn có số lần chạy và số
   thứ tự: gửi lại cùng một đoạn không tạo bản thứ hai, đoạn khác nội dung dưới cùng số bị từ chối.
   Tệp tải lên cũng đi theo đoạn 4 MB, chọn lại đúng tệp thì chỉ gửi phần thiếu.
   Đoạn đầu của mỗi lần ghi ở lại trình duyệt tới khi cuộc họp kết thúc, vì thiếu nó thì các đoạn sau không
   phát được. Cuộc họp bị kết thúc hoặc xoá từ máy khác thì phần chưa gửi **không bị bỏ**: trang cuộc họp cho tải
   về hoặc bỏ hẳn, sau 30 ngày tự dọn. Phần này chưa mã hoá, chỉ nằm trên máy đã ghi.
3. **Mã hoá trên đĩa.** Mỗi cuộc họp có một khoá riêng (AES-256-GCM), khoá đó mã hoá bằng khoá của Bộ não
   trong cột `meetings.audio_key_enc`. Âm thanh nằm ở `brains/<mã>/meetings/`, ngoài vault và git. Không có
   bước nào ghi âm thanh chưa mã hoá ra đĩa: ffmpeg đọc qua ống dẫn hoặc tệp trong bộ nhớ (memfd) và trả
   kết quả qua ống dẫn. Giới hạn đã biết: máy chủ có swap thì hệ điều hành có thể đưa bộ nhớ ra swap.
   Eve cho Windows không có tệp trong bộ nhớ như vậy: tệp mp4, m4a nằm tạm trong thư mục dữ liệu đã đóng
   quyền trong lúc đổi định dạng, xem ADR 0029 mục 10.
4. **Tự xoá sau 30 ngày** (`EVE_MEETING_AUDIO_DAYS`), trừ cuộc họp chủ bấm "Giữ lại". Xoá là xoá cả tệp
   lẫn khoá. **Ghi âm không bao giờ có trong bản sao lưu**, nên bản sao lưu cũ không giữ lại thứ đã xoá.
   Cuộc họp trong thùng rác 30 ngày rồi xoá hẳn.
5. **Tách theo dự án.** Cuộc họp nằm ở "Họp chung" (mọi trợ lý dùng được) hoặc ở đúng một dự án. Chuyển nơi
   lưu là chuyển, không để lại bản sao. Xoá hẳn dự án thì cuộc họp của dự án cũng bị xoá.
6. **ffmpeg** (gói của Debian trong image) đổi mọi định dạng sang MP3 đơn kênh 64 kbit/s: phát được trên
   mọi trình duyệt, tua theo byte vì các khung bằng nhau. ffmpeg chạy như chương trình riêng, không nhận biến
   môi trường của Eve, chỉ mở đúng giao thức của nguồn đang đọc (`pipe` hoặc `file` cho tệp trong bộ nhớ), bị giới hạn 1 GB bộ nhớ, 30 phút CPU, không được ghi
   tệp, ưu tiên thấp. Cả máy chủ chỉ đổi một ghi âm một lúc. Loại tệp nhận biết bằng byte đầu, không theo đuôi.
7. **Màn hình khoá** không làm dừng ghi: phiên đã đăng nhập nhưng đang khoá chỉ được **gửi đoạn ghi âm**,
   không đọc được gì.
8. **Danh bạ thành viên** dùng chung, không phải tài khoản Eve. Email, Zalo mã hoá trong `contact_enc`.
9. **Nhật ký bảo mật** ghi tạo, kết thúc, sửa, chuyển, xoá, khôi phục, tự xoá; không ghi tên cuộc họp, tên
   người hay nội dung.

### Chuyển ghi âm thành văn bản

10. **Gửi cho Gemini.** Có khoá Gemini ở trang Models thì Eve gửi ghi âm đã đổi định dạng cho Google ngay sau
    khi lưu xong, kèm từ điển của cuộc họp: tên người dự, tên thành viên của dự án, từ dùng chung, từ của dự án
    đó. Không gửi tên cuộc họp, vai trò, email hay từ của dự án khác. Chưa có khoá thì không gửi gì; cuộc họp giữ
    nguyên ghi âm và nêu lý do. Khoá chỉ nằm trong tiêu đề yêu cầu, không vào địa chỉ hay nhật ký. Google có thể
    dùng nội dung gửi bằng gói miễn phí để cải thiện sản phẩm; chủ dự án đã chọn gói miễn phí trước (23/12/2026).
11. **Từng đoạn 12 phút, chồng nhau 60 giây.** Phần chồng dùng để nối đúng giọng giữa hai đoạn. Khoảng lặng từ
    8 giây được nghe lại riêng, vì lần thử bằng cuộc họp thật cho thấy khoảng lặng có thể giấu lời nói. Từ bị
    lặp nhiều lần được bỏ.
12. **Hàng đợi nằm trong cơ sở dữ liệu** (`meeting_chunks`). Khởi động lại máy chủ thì làm tiếp đoạn chưa có kết quả,
    đoạn đã nghe không gửi lại. Hết lượt trong ngày thì chờ tới lượt mới của Google; dịch vụ không trả lời thì
    thử lại sau 1, 5, 15, 60, 180 phút rồi bỏ qua đoạn đó và ghi rõ khoảng chưa nghe được. Vượt số lượt trong một phút
    thì chờ hết phút đó. Đổi khoá Gemini thì cuộc họp đang chờ hết lượt chạy lại ngay.
13. **Người nói do người xác nhận.** Eve chỉ gợi ý tên khi ghi âm có căn cứ (được gọi tên rồi trả lời từ hai lần,
    hoặc tự giới thiệu), không tự điền. Giọng nói dưới 10 giây để sẵn là "Không rõ".
14. **Lời họp nằm trong cơ sở dữ liệu của Bộ não**, không mã hoá riêng, có trong bản sao lưu và ở lại sau khi ghi âm
    đã xoá. Xoá hẳn cuộc họp hoặc dự án thì lời họp cũng bị xoá.

### Đọc lời họp, giao việc

15. **Model chỉ đề xuất, chủ duyệt.** Eve viết tóm tắt, quyết định, điều còn để ngỏ, việc cần làm thành bản nháp. Không có
    thẻ việc nào được tạo trước khi chủ bấm duyệt; việc được chọn mà thiếu người thì máy chủ từ chối. Duyệt tạo mọi
    thẻ trong một giao dịch; bấm hai lần không tạo thẻ thứ hai.
16. **Đọc từng khoảng, hỏi riêng từng loại.** Việc cần làm: 26 câu một khoảng; quyết định, ý chính: 78 câu một khoảng;
    khoảng sau có 4 câu của khoảng trước làm ngữ cảnh. Lần thử bằng cuộc họp thật cho thấy hỏi cả hai trong một yêu
    cầu tìm thấy ít việc hơn hẳn. Tóm tắt viết từ các ý đã rút, không đọc lại cả lời họp.
17. **Mọi mục phải có căn cứ.** Model trả về JSON theo mẫu định sẵn, mỗi mục kèm số câu làm căn cứ; mục không có câu hợp lệ
    bị bỏ. Người làm chỉ nhận số trong danh sách người dự. Hạn do Eve tính từ nguyên văn lời nói, không lấy ngày
    Model tự tính; các hạn trái nhau được nêu ra để chọn. Khoảng chưa nghe được hiện ở bản nháp, khi duyệt Eve hỏi lại.
    Dấu bấm trong lúc họp được gửi kèm câu tương ứng để Model ưu tiên.
18. **Eve gộp, không phải Model.** Model chỉ gợi ý nhóm việc trùng. Eve gộp khi câu chữ giống nhau, không khác tên hay con số;
    còn lại chỉ đánh dấu "Có thể trùng", vì gộp theo Model đã làm mất việc thật trong lần thử.
19. **Lời họp là dữ liệu, không phải mệnh lệnh.** Yêu cầu gửi Model không có công cụ, không kèm dữ liệu nào khác của Bộ não;
    câu nói được bọc như nội dung không tin cậy. Tệ nhất là bản nháp sai, vẫn chờ chủ xem. Email không được gửi.
20. **Hàng đợi `meeting_steps`** như phần nghe: khởi động lại thì làm tiếp, chờ rồi thử lại khi Model không trả lời, khoảng
    không đọc được ghi rõ trong bản nháp.
21. **Thẻ việc giữ tên người làm** kể cả khi người đó rời danh bạ. Chuyển cuộc họp thì thẻ chuyển theo dự án mới; xoá cuộc
    họp thì thẻ ở lại, chỉ mất đường dẫn.

### Biên bản

22. **Một danh sách khối cho mọi bản.** Tờ biên bản là một danh sách khối (tiêu đề, dữ kiện, gạch đầu dòng, bảng, chữ ký).
    Trang xem trước, tệp Word, tệp PDF đều vẽ từ danh sách đó nên không lệch nhau. Tệp tạo khi cần, không lưu lại.
    Word dùng python-docx (MIT), PDF dùng ReportLab (BSD), phông Liberation Serif nhúng trong tệp PDF. Không dùng
    LibreOffice: nặng, thêm nhiều mã phải vá. Chữ mà phông không có in thành "?" trong PDF, trang biên bản báo trước khi
    tải; tệp Word vẫn đủ chữ. Số biên bản đã đặt thì không cấp lại cho cuộc họp khác.
23. **Ghi chú trong Second Brain chỉ ghi khi chủ bấm.** Eve nhớ mã băm của nội dung đã ghi: ghi chú bị sửa tay thì hỏi
    trước khi ghi đè. Cuộc họp của dự án thì ghi chú nằm trong thư mục của dự án, cùng giới hạn đọc với các ghi chú khác
    của dự án đó. Chuyển nơi lưu thì ghi chú chuyển theo; bỏ cuộc họp vào thùng rác thì ghi chú cũng rời chỗ cũ.
    Nội dung ghi chú được thoát ký tự để lời họp không thành liên kết hay mã HTML. Như mọi ghi chú khác, bản đã lưu còn
    trong lịch sử git của vault và trong bản sao lưu đã tạo, kể cả khi cuộc họp đã xoá hẳn.
24. **Chỉ chủ gửi, sau khi xem lại.** Không có công cụ nào cho trợ lý gửi biên bản. Máy chủ từ chối gửi khi nội dung chưa
    duyệt, chỉ gửi cho người dự có trong danh bạ, đúng các kênh đã chọn cho lần gửi; người thiếu một kênh thì nhận qua kênh còn lại. Mỗi lần bấm có một khoá riêng: yêu cầu lặp lại không gửi thêm.
25. **Không tự gửi hai lần.** Mỗi người, mỗi kênh là một dòng trong `meeting_deliveries`. Dòng được đánh dấu trước khi gửi;
    không nhận được trả lời thì ghi "chưa rõ" và chờ chủ quyết định. Tin chờ quá một giờ thì thôi, không gửi trễ.
26. **Zalo theo mã người, không theo tên.** Chủ chọn người từ danh sách của tài khoản Zalo đang kết nối; Eve lưu mã tài khoản cùng mã
    người nhận. Gmail gửi bằng Gmail API với quyền đã cấp cho kết nối Google Workspace, chỉ dùng địa chỉ `gmail.googleapis.com`.
27. **Nhập Bộ não không mang theo liên hệ, không tự chạy tiếp.** Email, Zalo của thành viên và khoá ghi âm mã hoá bằng khoá
    của Bộ não cũ nên bị bỏ khi nhập. Lượt nghe, đọc, gửi đang chờ dừng lại: Bộ não vừa nhập không gửi gì cho Model hay
    cho người nào khi chủ chưa bấm.

## Hệ quả

- Image máy chủ lớn thêm do ffmpeg của Debian và thư viện của gói đó.
- Khôi phục từ bản sao lưu có lại danh sách cuộc họp cùng lời họp nhưng không có ghi âm.
- Một cuộc họp 180 phút chiếm khoảng 86 MB sau khi đổi định dạng. Khi ổ dữ liệu còn dưới
  `EVE_MEETING_MIN_FREE_MB`, Eve từ chối cuộc họp mới; trang đang ghi giữ đoạn mới trong trình duyệt.
- Xoá hẳn cuộc họp là xoá các dòng trong cơ sở dữ liệu. SQLite có thể còn giữ chữ cũ ở trang trống cho tới khi trang đó được
  dùng lại; ai đọc được ổ đĩa của máy chủ mới thấy.
- Đóng trang giữa lúc ghi có thể mất tối đa vài giây cuối chưa kịp giao.
- Ghi âm cần HTTPS (hoặc localhost) và trình duyệt giữ trang mở; điện thoại nên để màn hình sáng.
