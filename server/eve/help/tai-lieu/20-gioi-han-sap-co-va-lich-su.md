# 20. Giới hạn, tính năng sắp có và chưa có

Những điều Eve chưa làm được hoặc chưa kiểm chứng, những thay đổi của bản v0.1.0 so với v0.0.3 và cách nói về tính năng chưa phát hành. Phiên bản áp dụng: v0.1.33. Từ khoá: sắp có, chưa có, giới hạn, hạn chế, v0.1.0, v0.2.0, giao diện mới, lộ trình, roadmap, chưa kiểm chứng, thử nghiệm, tính năng mới.

NGUYÊN TẮC: không hứa ngày phát hành. Chỉ nói điều đã có trong bản người dùng đang chạy. Với tính năng "sắp có", nói rõ là chưa có và không có ngày cụ thể. Nếu người dùng cần gấp, gợi ý mở Issue trên kho GitHub để nêu nhu cầu.

## Giới hạn hiện tại

### Những gì Eve chưa làm được hoặc chưa kiểm chứng thật?
Từ khoá: giới hạn, chưa làm được, chưa kiểm thử, OneDrive, Synology, WhatsApp, Zalo OA, Zalo Bot, Messenger chatbot, đa người dùng.
Một số điểm cần nói rõ: (1) Eve là một chủ sở hữu mỗi bản cài, không phải hệ thống nhiều người dùng. (2) Chatbot cho khách có Telegram, Zalo cá nhân và (từ v0.1.0) Messenger; Zalo OA, Zalo Bot, WhatsApp hiện chỉ là kênh để chủ nhắn với Eve. Chatbot Messenger chỉ trả lời tin nhắn riêng bằng chữ trong 24 giờ sau tin cuối của khách (quy định của Meta); bình luận dưới bài viết, Instagram và Threads có từ v0.1.3; chưa hỗ trợ nút bấm hay mẫu tin và bot không gửi tệp; khi ứng dụng Meta chưa được duyệt quyền pages_messaging thì chỉ người trong nhóm của ứng dụng nhận được trả lời. (3) OneDrive đang ẩn và chưa thử nghiệm thật; Synology ghi là đang phát triển. (4) WhatsApp, Zalo Bot, Zalo OA, Messenger (kể cả chatbot Messenger cho khách) viết theo tài liệu nền tảng nhưng chưa được thử với tài khoản thật đầy đủ, nên có thể phát sinh lỗi. (5) Zalo cá nhân dùng API chưa chính thức, có rủi ro khoá tài khoản. (6) Đăng nhập ChatGPT và Claude bằng gói là cách phụ thuộc chính sách của nhà cung cấp, có thể thay đổi. (7) Chưa có ứng dụng điện thoại gốc; dùng web hoặc cài PWA. (8) Bản cho Windows 10 và 11 có từ v0.1.33, bộ cài chưa có chữ ký số nên Windows cảnh báo khi mở. Chưa có bản cài cho macOS, Windows Server, Windows trên chip ARM: cần Ubuntu (có thể trong máy ảo).

### Eve đang ở giai đoạn thử nghiệm nghĩa là gì?
Từ khoá: thử nghiệm, beta, ổn định, dữ liệu quan trọng, báo lỗi, Issues.
Eve ở các bản 0.x: giao diện, cách cài và một số dữ liệu vẫn có thể thay đổi giữa các bản. Nên dùng cho thử nghiệm và việc không quá nhạy cảm, luôn có sao lưu và Tệp khoá khôi phục. Gặp lỗi: mô tả bước làm, bản đang chạy, thông báo nguyên văn (không kèm mật khẩu, khoá, token, ảnh chụp có thông tin riêng) và mở Issue tại kho GitHub trungnt-1987/Brain-Eve; lỗ hổng bảo mật thì báo riêng qua mục Security > Report a vulnerability.

## Các bản sau v0.1.3

### Các bản sau v0.1.3 có gì mới, xem ở đâu?
Từ khoá: bản mới nhất, lịch sử phiên bản, có gì mới, CHANGELOG, các bản sau v0.1.3, Giới thiệu.
Tệp này tóm tắt từng bản tới v0.1.3. Thay đổi của mọi bản sau đó xem ở Cài đặt hệ thống > Cập nhật > Lịch sử phiên bản (mỗi bản có phần thay đổi) hoặc tệp CHANGELOG.md trong kho mã. Các tệp 01 tới 24 của bộ tài liệu mô tả tính năng theo bản ghi ở dòng "Phiên bản áp dụng" đầu mỗi tệp; bản đang chạy xem ở chân thanh bên hoặc Cài đặt hệ thống > Giới thiệu.

## Bản v0.1.3 so với v0.1.2

### Bản v0.1.3 có gì mới so với v0.1.2?
Từ khoá: v0.1.3 có gì mới, khác v0.1.2, Google Workspace, Kết nối Meta, Fanpage, Instagram, Threads, bình luận.
v0.1.3 thêm hai kết nối ở Kết nối MCP > Thư viện MCP. (1) Google Workspace: Gmail, Lịch, Drive, Docs, Sheets, Slides, Tasks, Chat, Danh bạ bằng máy chủ MCP chính thức của Google (tệp 23). (2) Kết nối Meta: nhiều Fanpage trong một lần đăng nhập, công cụ xem số liệu, đăng và hẹn giờ bài, Chatbot nhận bình luận Facebook, tin nhắn và bình luận Instagram, bình luận Threads (tệp 24). Trang đã nối từ bản trước tiếp tục chạy. Mọi phần mới là tuỳ chọn. Phần Threads và phần Instagram cần ứng dụng Meta đã Live chưa được thử với tài khoản thật.

## Bản v0.1.2 so với v0.1.1

### Bản v0.1.2 có gì mới so với v0.1.1?
Từ khoá: v0.1.2 có gì mới, khác v0.1.1, kênh chọn Trợ lý, cập nhật dự án EveOne, ghi thẳng vào wiki, Toàn quyền.
v0.1.2 có đổi cơ sở dữ liệu, vẫn cập nhật bằng nút Cập nhật ngay (trình cập nhật tự sao lưu trước, lỗi thì tự quay lại). Thay đổi: mỗi kênh nhắn tin chọn được Trợ lý trả lời; Trợ lý dùng Model không gọi được công cụ vẫn đọc được wiki; công tắc "Cập nhật dự án EveOne" (tắt sẵn) chép mô tả dự án từ eveone.vn vào wiki mỗi ngày; công tắc "Ghi thẳng vào wiki, không cần duyệt" (tắt sẵn) cho lệnh "học về X"; mức "Toàn quyền" chạy công cụ mà không hỏi, chỉ chọn được trong từng cuộc trò chuyện, không đặt được cho Dự án.

## Bản v0.1.1 so với v0.1.0

### Bản v0.1.1 có gì mới so với v0.1.0?
Từ khoá: v0.1.1 có gì mới, bản vá, sửa lỗi v0.1.1, khác v0.1.0.
v0.1.1 là bản vá, không đổi cơ sở dữ liệu, cập nhật bằng nút Cập nhật ngay như thường. Thay đổi: bật Zalo cá nhân không còn bảng tích "Tôi hiểu rủi ro", bật công tắc là hiện mã QR; nhiều Bộ não thì Eve nói rõ Bộ não nào đang giữ Zalo; xoá tài khoản Zalo cuối cùng hoặc đóng mã QR khi chưa quét thì kênh tự tắt; trang Cập nhật có khung "Có gì mới" riêng (tự ẩn sau khi cập nhật) và hai khung trên cân nhau; trên điện thoại, nút "Tạo trợ lý" mở ngay bảng nhập và ô nhập tin không còn tràn mép; một bot Telegram chỉ dùng cho kênh của chủ hoặc cho Chatbot khách, không dùng chung; bộ cài --chi-cap-nhat nói rõ Eve đã ở bản mới nhất hay chưa; cấu hình khuyến nghị chính thức 2 CPU, 4 GB RAM, 40 GB đĩa.

## Bản v0.1.0 so với v0.0.3

### Bản v0.1.0 có gì mới so với v0.0.3?
Từ khoá: v0.1.0 có gì mới, thay đổi, nâng cấp, so sánh v0.0.3, tính năng mới v0.1.0.
Các thay đổi chính: Truy cập từ xa bật trên giao diện (kiểu Nhanh hoặc Tên miền riêng); Claude Code luôn có sẵn, không cần EVE_EXTRAS; Zalo cá nhân không cần cài tập lệnh, chỉ bật và quét QR; Zalo OA và Messenger kết nối bằng nút đăng nhập; Messenger dùng được làm chatbot trả lời khách; tìm kiếm web DuckDuckGo bật sẵn; trình cập nhật tự cập nhật sau mỗi lần cập nhật thành công; nút Cập nhật ngay cạnh Kiểm tra lại; Lịch sử phiên bản dạng dòng thời gian; nút Phê duyệt cạnh chuông; bộ cài một lệnh ghim khoá ký bản phát hành; bỏ lời nhắc "chưa có token dự phòng"; sao lưu thủ công không bị cảnh báo giả (màn Sao lưu không hứa lần chạy tiếp khi chưa bật lịch). Dán Client ID và Client secret Google ngay ở màn Sao lưu (không sửa .env), sai secret thì báo ngay. Bộ cài mặc định mở mạng LAN (Eve luôn đòi đăng nhập, tự nhận địa chỉ Host/Origin) và đặt sẵn hộp cát nhỏ trên máy dưới khoảng 5 GB RAM. Trò chuyện: menu "+" có thêm Gợi ý câu tiếp theo, Kế hoạch việc dài, Ghim thư mục làm việc (có sẵn thư mục chung volumes/work), Hoàn tác thay đổi của Eve và Repository GitHub; lệnh /plan và /goal; Kết nối > GitHub (dán token hoặc Đăng nhập GitHub bằng mã). Cài đặt > Mức dùng đếm token và lượt trả lời (cả chatbot khách, việc nền, ảnh). Team: Xuất team và Nhập team, emoji của chủ trên tin trợ lý thành bài học khen hoặc chê; xuất một trợ lý lẻ theo luật xuất Team; dán link Google Docs hoặc Sheets làm tài liệu dự án; Quên mật khẩu bằng mã khôi phục ở trang đăng nhập. Máy cài từ v0.0.3 trở về trước chạy một lần sudo bash eve-cai-dat.sh --chi-cap-nhat để nâng trình cập nhật, rồi cập nhật bằng nút (xem tệp 04).

### Phần nào của v0.1.0 người dùng cần chú ý khi nâng cấp?
Từ khoá: nâng cấp v0.0.3 lên v0.1.0, build lâu hơn, dung lượng, container tunnel, zalo-personal, tự chép đăng nhập Zalo.
Lần build đầu lâu hơn và nặng hơn vì ảnh Eve có thêm Claude Code (khoảng 430 MB), build thêm container zalo-personal và container tunnel (khoảng 80 MB, nằm chờ khi chưa bật Truy cập từ xa). Máy đã cài Zalo cá nhân bằng tập lệnh cũ thì lần chạy đầu Eve tự chép đăng nhập cũ sang nơi mới, không phải quét QR lại. Nên kiểm tra đĩa trống và RAM trước và sao lưu. Chi tiết ở tệp 04.

## Sắp có và chưa có

### Giao diện mới (redesign) bao giờ có?
Từ khoá: giao diện mới, redesign, UI/UX, thiết kế lại, v0.2.0, khi nào ra, giao diện đẹp hơn.
Giao diện mới (thiết kế lại toàn bộ bằng công cụ UI/UX) được dự kiến ở bản v0.2.0, sau v0.1.0. Không có ngày cụ thể và chatbot không được hứa ngày. Giao diện hiện tại vẫn đầy đủ chức năng; nội dung hướng dẫn sẽ được cập nhật khi giao diện mới ra.

### Những dòng "Sắp có" trong menu "+" của ô chat là gì?
Từ khoá: Sắp có, menu cộng, tính năng chưa có, dòng mờ, coming soon.
Ở v0.1.0 cả 11 dòng của menu "+" cạnh ô nhắn đã dùng được (Đính kèm file, Tạo ảnh, Ghim thư mục làm việc, Repository GitHub, Hoàn tác thay đổi của Eve, Chọn ghi chú, Lệnh và kỹ năng, Kết nối, Gọi trợ lý hoặc quy trình, Gợi ý câu tiếp theo, Kế hoạch việc dài). Dòng nào còn mờ ghi "Sắp có" ở một màn hình nào đó là chưa dùng được ở đó, bấm vào chưa chạy; bản cũ hơn v0.1.0 có thể còn nhiều dòng mờ hơn. Chatbot không nên mô tả chi tiết tính năng chưa có trên giao diện; chỉ nói là chưa có và không có ngày.

### Còn những việc nào đang làm thêm cho Eve?
Từ khoá: lộ trình, đang phát triển, kế hoạch, roadmap, sẽ có, tính năng tới.
Tại thời điểm viết, các hạng mục đang được hoàn thiện hoặc cân nhắc (không cam kết ngày): thử các kênh Messenger, Zalo OA, Zalo Bot, WhatsApp với tài khoản thật, OneDrive và Synology, giao diện mới ở v0.2.0. (Các mục từng nằm ở đây đã có trong v0.1.0: lệnh một lần nâng trình cập nhật cho máy cài cũ, mặc định RAM thân thiện với máy nhỏ, nhập Client ID Google ngay ở màn Sao lưu, chia sẻ team, emoji của chủ, kết nối GitHub, Mức dùng, các dòng trong menu "+".) Người dùng nên xem CHANGELOG.md và trang Phát hành trên GitHub để biết điều gì đã thực sự có trong bản mình đang chạy.

### Làm sao biết một tính năng mình hỏi đã có trong bản mình chưa?
Từ khoá: có tính năng này chưa, kiểm tra tính năng, CHANGELOG, Releases GitHub, Cập nhật, Có gì mới.
Cách kiểm tra: mở Cài đặt hệ thống > Cập nhật > Lịch sử phiên bản (mỗi bản có phần thay đổi); xem dòng phiên bản ở chân thanh bên; đọc CHANGELOG.md hoặc trang Releases trong kho GitHub trungnt-1987/Brain-Eve. Nếu tính năng không có trong tài liệu này, trả lời "mình không chắc tính năng này đã có chưa" thay vì đoán.
