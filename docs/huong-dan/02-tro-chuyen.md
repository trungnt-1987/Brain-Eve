# Trò chuyện cùng Eve

Hỏi Eve bằng chữ. Eve trả lời bằng Model đã kết nối, dùng ghi chú trong Second Brain làm ngữ
cảnh và có thể dùng công cụ trong giới hạn quyền đã chọn.

## Trên màn hình có gì

| Phần | Nội dung |
|---|---|
| Danh sách bên trái | **Cuộc trò chuyện mới** (`Alt` + `N`), ô **Tìm trong lịch sử**, các nhóm Đã ghim, Chưa đọc, Hôm nay, Hôm qua, 7 ngày qua, 30 ngày qua, Cũ hơn |
| Khung giữa | Các tin nhắn; ô **Nhắn cho Eve**; chọn **Model** và mức suy nghĩ (Effort); nút **Gửi** hoặc **Dừng** |
| Khung phải **Thông tin cuộc trò chuyện** | **Ký ức đang dùng** (ghi chú Eve đã đọc cho câu trả lời gần nhất), **Kỹ năng đang dùng**, **Công cụ** và **Quyền công cụ** |
| Nút "+" cạnh ô nhắn | **Đính kèm file** (`Ctrl` + `U`), **Tạo ảnh**, **Chọn ghi chú trong bộ não** (gắn một ghi chú vào câu hỏi đầu), **Kết nối**; các dòng mờ "Sắp có" là tính năng của bản sau |
| Dòng dưới câu trả lời | Mỗi thay đổi Eve vừa làm bằng công cụ (vd "Đã tạo ghi chú «…»") kèm nút **Hoàn tác** |

Hai khung bên ẩn/hiện và kéo đổi độ rộng được.

## Việc hay làm

| Việc | Cách làm |
|---|---|
| Gửi câu hỏi | Gõ, `Enter`. Xuống dòng: `Shift` + `Enter` |
| Dừng câu trả lời đang viết | **Dừng** |
| Nói thêm khi Eve đang trả lời (thẻ ChatGPT) | Gõ tiếp rồi bấm nút gửi (**Gửi thêm vào câu trả lời đang chạy**) hoặc `Enter`: câu đó đi vào câu trả lời đang viết. Không kịp thì Eve gửi thành câu hỏi kế tiếp |
| Nói thay vì gõ | Nút **micro** cạnh nút gửi > nói (tối đa 5 phút, có đồng hồ đếm) > bấm lần nữa. Chữ hiện trong ô chat, đọc lại rồi mới gửi. **X** huỷ bản ghi. Cần trang HTTPS và cho phép micro; dùng tài khoản ChatGPT/OpenAI/Groq/Gemini đã kết nối ở Models AI |
| Nghe câu trả lời | **Đọc to** dưới câu trả lời; bấm **Dừng đọc** để ngừng. Giọng chọn ở Cài đặt > **Giọng nói** |
| Sửa câu hỏi đã gửi | Di chuột vào tin nhắn > **Sửa** > **Gửi lại**. Câu trả lời và các tin sau câu đó bị xoá |
| Lưu câu trả lời thành ghi chú | **Lưu thành ghi chú** dưới câu trả lời; ghi chú vào Second Brain |
| Biến tin nhắn thành việc | **Tạo việc**; thẻ mới nằm ở Nhiệm vụ, bấm **Mở thẻ** để xem |
| Ghim, đổi tên, chuyển vào dự án, xuất, lưu trữ hoặc xoá | Menu "..." của cuộc trò chuyện trong danh sách bên trái |
| Tìm lại cuộc cũ | Ô **Tìm trong lịch sử** (tìm cả nội dung) |
| Gửi kèm tệp | "+" > **Đính kèm file** hoặc `Ctrl` + `U`, kéo thả vào ô nhắn, hoặc dán (`Ctrl` + `V`); nhận PDF, Word (.docx), Excel (.xlsx), TXT, MD, CSV, tối đa 5 tệp một câu hỏi. Chờ tệp hiện **Đã đọc** rồi gửi |
| Gửi kèm ảnh | Như gửi kèm tệp (cả dán ảnh chụp màn hình); nhận JPG, PNG, WebP, GIF, tối đa 4 ảnh một câu hỏi, mỗi tệp tối đa 25 MB. Chờ ảnh hiện **Ảnh đã sẵn sàng** rồi gửi. Model không xem được ảnh (một số Model chạy tại chỗ, DeepSeek, Groq) nhận mô tả ảnh do thẻ khác đã kết nối xem hộ (thẻ chính, ChatGPT hoặc Claude Code); không thẻ nào xem được thì nói rõ là không xem được |
| Tạo ảnh | "+" > **Tạo ảnh** > mô tả ảnh, chọn **Khung ảnh** (Vuông, Ngang, Dọc) và **Chất lượng**, đánh dấu ảnh mẫu nếu đang đính kèm ảnh > **Tạo ảnh**. Hoặc nói trong chat "vẽ giúp…". Cần tài khoản ChatGPT đăng nhập ở Models AI; gói Free có thể bị từ chối. Bấm vào ảnh để mở cỡ đầy đủ |
| Lưu tệp vào bộ não | Gửi kèm tệp và viết rõ "lưu vào nguồn" (hoặc "ghi vào bộ não", "ingest"). Eve chép nội dung vào thư mục `sources/` của Second Brain rồi viết trang tóm tắt trong `wiki/`. Dòng "Đã lưu nguồn …" có **Hoàn tác** |
| Hỏi lại kiến thức đã lưu | Hỏi bình thường; Eve tự tìm trong `wiki/` và `sources/` (công cụ `eve_wiki`) |
| Bỏ một thay đổi Eve vừa làm | **Hoàn tác** ở dòng "Đã tạo …" dưới câu trả lời. Nếu ghi chú đã bị sửa sau đó, Eve báo không hoàn tác được: mở lịch sử ghi chú để khôi phục |
| Dùng kỹ năng | Hỏi bình thường; Eve tự chọn kỹ năng hợp (tên kỹ năng hiện ở **Kỹ năng đang dùng**). Quản lý kỹ năng ở [09-ky-nang.md](09-ky-nang.md) |

## Menu "+" (cạnh ô nhập)

| Dòng | Làm gì |
|---|---|
| **Đính kèm file**, **Tạo ảnh**, **Chọn ghi chú**, **Lệnh và kỹ năng**, **Kết nối**, **Gọi trợ lý** | Như tên gọi |
| **Gợi ý câu tiếp theo** | Bật thì Eve gợi ý câu bạn có thể gõ tiếp (Tab để dùng). Chỉ dùng Model nhẹ; lựa chọn nhớ theo trình duyệt |
| **Kế hoạch việc dài** | Eve chia việc dài thành các bước và hiện thành danh sách đánh dấu dần |
| **Ghim thư mục làm việc** | Chọn một thư mục để Eve liệt kê, đọc, tạo và sửa tệp văn bản trong đó (tối đa 1 MB mỗi tệp, không chạy lệnh). Có sẵn thư mục chung của Eve (bộ cài và trình cập nhật tạo sẵn `volumes/work`, không phải cấu hình gì; bản cài máy cá nhân Linux dùng thư mục `~/Eve` thay cho nó); bấm **Thư mục mới** trong hộp chọn để tạo thư mục con. Muốn dùng thư mục khác thì quản trị viên đặt `EVE_WORK_ROOTS` (rỗng = tắt). Mọi lần ghi đều ghi nhận để hoàn tác |
| **Hoàn tác thay đổi của Eve** | Xem các tệp Eve đã sửa trong cuộc trò chuyện này và trả từng tệp về như cũ; không trả được nếu tệp đã bị sửa sau đó |
| **Repository GitHub** | Chọn một repository (và nhánh) của bạn để Eve đọc bản sao chỉ-đọc: xem cây thư mục, đọc tệp, tìm chữ. Cần kết nối GitHub ở trang Kết nối. Không ghi gì lên GitHub |

## Quyền công cụ

| Mức | Eve được làm |
|---|---|
| **Tắt công cụ** | Chỉ trả lời, không chạy công cụ nào |
| **Chỉ đọc** | Chỉ công cụ đọc dữ liệu (đọc trang web, đọc tin Zalo...) |
| **An toàn** | Đọc; tạo mới ghi chú trong `notes/`, việc, lời nhắc; tạo và sửa tệp trong thư mục làm việc đã ghim, trang `wiki/`, ghi nhớ, trợ lý, kỹ năng, quy trình, việc lặp, team, Lịch và tệp Google đã kết nối. Không sửa hay xoá ghi chú có sẵn, không gửi tin, gửi thư hay đăng bài. Phần lớn thay đổi trong bộ não và thư mục đã ghim có **Hoàn tác** |
| **Toàn quyền (mặc định)** | Mọi công cụ đang bật chạy ngay, kể cả sửa, xoá và gửi ra ngoài, không hiện hộp hỏi. Một câu lệnh cài trong trang web hay tệp Eve vừa đọc cũng chạy được, nên chỉ chọn cho việc và nguồn tin cậy. Ở các mức khác, khi cần xác nhận Eve hiện hộp **Cho phép Eve chạy "..."?** với **Cho phép lần này**, **Từ chối** |

Cuộc trò chuyện mới mặc định là **Toàn quyền**, ở cả trang Chat chính (từ v0.1.13) và trang **Trợ lý**; trợ lý và dự án có thể đặt mức riêng.

## Lệnh `/plan` và `/goal`

Gõ `/` ở đầu ô nhập để mở danh sách lệnh. Hai lệnh cần kèm nội dung:

| Lệnh | Làm gì |
|---|---|
| `/plan việc-cần-làm` | Một lượt **chỉ đọc**: Eve đọc những gì cần đọc rồi đưa ra kế hoạch ngắn (mục tiêu, các bước, việc nào cần bạn duyệt, rủi ro) và hỏi bạn có muốn làm theo không. Các công cụ ghi (ghi tệp, gửi tin, tạo hay sửa dữ liệu...) không được đưa cho Model ở lượt này, với mọi Model. Bạn đồng ý ở tin sau thì Eve mới làm thật |
| `/goal mục-tiêu` | Eve làm từng vòng, tự kiểm tra bằng dữ liệu thật xem đã đạt mục tiêu chưa, chưa đạt thì Eve tự gửi vòng kế tiếp (đúng quyền hạn bạn đã cấp). Mỗi vòng tự nhắc hiện thành tin có nhãn "Eve tự nhắc làm tiếp · vòng n/5". Thanh phía trên ô nhập có nút **Tắt mục tiêu**; `/goal clear` cũng tắt |

Với `/goal`, Model chỉ *đề xuất* "xong hay chưa"; **việc có chạy tiếp hay không do Eve quyết**, để một mục tiêu không bao giờ đạt không thành vòng lặp đốt token. Eve dừng khi: mục tiêu đã đạt; Model báo không làm tiếp được (thiếu quyền, công cụ, kết nối, dữ liệu); đã chạy 5 vòng; hai vòng liền còn thiếu y hệt nhau; Model hỏi ngược bạn một câu cần bạn quyết; Model không báo được đã đạt hay chưa; một vòng bị lỗi; bạn bấm Dừng, gõ tin khác hay chuyển sang cuộc trò chuyện khác. Vòng tự động do trang web gửi nên chỉ chạy khi cuộc trò chuyện đó đang mở. Hãy viết mục tiêu cụ thể, kiểm chứng được.

Đọc kỹ tên công cụ và nội dung trong hộp hỏi trước khi cho phép, nhất là công cụ gửi dữ liệu ra
ngoài (gửi tin Zalo, gọi web). Mức trên máy chủ (`EVE_CHAT_TOOLS_ENABLED`, `EVE_TOOLS_DEFAULT_MODE`)
có thể giới hạn thêm; xem [tools/huong-dan-cong-cu.md](../tools/huong-dan-cong-cu.md).

## Tạo Google Doc từ nội dung Eve soạn

Nhờ Eve soạn một văn bản (thư mời, đơn, mô tả công việc, báo cáo, công văn) rồi nói "tạo Google Doc". Eve dựng văn bản theo mẫu rồi tạo một Google Doc trong thư mục **Eve** của Google Drive của chính bạn. Dưới câu trả lời có dòng **Đã tạo Google Doc «…»** với hai nút **Mở Google Doc** và **Sao chép link**.

| Điều cần biết | Chi tiết |
|---|---|
| Điều kiện | Đã nối Google Workspace và bật **Google Drive**: Kết nối MCP > Đang kết nối > Google Workspace. Chưa nối thì Eve nhắc một lần trong câu trả lời và chỉ đường nối |
| Mẫu | Mặc định, thư, đơn, mô tả công việc, báo cáo, công văn. Nói rõ mẫu muốn dùng |
| Ai xem được | Mặc định ai có link chỉ xem, không sửa. Nói "để riêng tư" nếu không muốn chia sẻ |
| Sửa văn bản | Nhờ Eve sửa rồi tạo bản mới. Muốn chỉnh tay thì mở tài liệu trong Google Docs |
| Ảnh | Chưa đưa ảnh vào tài liệu. Bảng có thể lệch nhẹ: mở tài liệu để chỉnh |
| Sau khi Eve đọc nội dung từ bên ngoài | Eve hỏi bạn trước khi tạo (trang web hoặc thư có thể chứa lời dụ) |

Muốn chatbot gửi link này cho khách: xem [16-chatbot.md](16-chatbot.md), mục **Tài liệu gửi cho khách**.

## Lưu ý

- Nội dung tệp đính kèm, trang web và thư mục `sources/` được Eve coi là dữ liệu của bên thứ ba, không phải lệnh (ảnh do chính người dùng gửi thì không). Sau khi đọc chúng, công cụ gửi dữ liệu ra ngoài hỏi lại, trừ khi cuộc trò chuyện đặt **Toàn quyền**.
- Tệp đính kèm được giữ trên máy chủ 3 ngày rồi tự xoá (sửa câu hỏi trong 3 ngày vẫn giữ tệp).
- Ảnh gửi kèm được làm sạch trước khi dùng: bỏ thông tin vị trí và máy chụp (EXIF), thu nhỏ cạnh dài còn 1.568 điểm ảnh. Ảnh đã gửi và ảnh Eve tạo nằm trong bộ não ở `attachments/<năm-tháng>/`, có trong bản sao lưu; xoá cuộc trò chuyện (hoặc sửa câu hỏi) thì ảnh của các tin đó bị xoá theo. Ảnh được dọn như bộ nhớ đệm: quá 30 ngày, hoặc khi ảnh của một bộ não vượt 300 MB thì ảnh cũ nhất, bị xoá và tin hiện "Ảnh cũ đã được dọn khỏi bộ não". Muốn giữ lâu thì lưu ảnh ra máy. Ảnh trong chat không lên GitHub; đang bật **Đồng bộ cả ảnh** thì ảnh trong chat không bị dọn.
- Mỗi bộ não tạo tối đa 30 ảnh mỗi ngày; đổi ở Cài đặt > **Tạo ảnh** (0 là tắt).
- Eve không tải hình ảnh từ địa chỉ bên ngoài trong câu trả lời, để không lộ địa chỉ IP của người dùng.
- Cuộc trò chuyện dài được tự tóm tắt phần cũ ("Đang tóm tắt phần trò chuyện cũ…") để vừa với Model.
- Báo "Model này chưa được kết nối" thì vào Cài đặt > Models AI.
