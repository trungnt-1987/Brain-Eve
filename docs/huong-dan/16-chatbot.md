# Chatbot (bot trả lời khách)

Chatbot là bot trả lời người ngoài (khách hàng, nhóm đại lý, học viên) trên **Telegram**,
**Zalo cá nhân** và **Messenger** (Page Facebook), bằng giọng của một **Trợ lý**. Bot chỉ đọc tài liệu của Trợ lý đó cùng thư mục
riêng của bot, không đọc ghi chú khác trong bộ não. Mở ở: thanh bên > Công việc & học tập >
**Chatbot**. Chỉ chủ (người quản trị chính) mở được trang này.

Trang có bốn thẻ: **Hội thoại** (mở mặc định), **Bot**, **Kênh**, **Thống kê**. Số đỏ trên thẻ
Hội thoại là số cuộc chat đang cần bạn.

## Chuẩn bị

| Bước | Cách làm |
|---|---|
| 1. Trợ lý | Tạo (hoặc chọn) một Trợ lý ở trang **Trợ lý**: vai trò, cách nói chuyện. Thêm tài liệu khách cần biết (bảng giá, chính sách) vào mục Tài liệu của Trợ lý |
| 2. Kênh Telegram | Tạo một bot **mới** ở @BotFather (khác bot dùng để nói chuyện với Eve). Muốn bot đọc tin trong nhóm: Bot Settings > Group Privacy > **Turn off** |
| 3. Thêm kênh | Thẻ **Kênh** > **Thêm bot Telegram**: dán token, bấm **Thêm**. Eve kiểm tra token với Telegram rồi cất vào kho bí mật; token không hiện lại |
| 4. Kênh Zalo | Đăng nhập tài khoản Zalo ở **Kênh nhắn tin** > Zalo cá nhân trước. Rồi thẻ **Kênh** > **Thêm tài khoản Zalo cá nhân**, chọn tài khoản, bấm **Thêm** |
| 5. Kênh Messenger | Trong Meta for Developers, mở ứng dụng của bạn, mục Messenger > Webhooks: dán **Địa chỉ gọi lại** và **Mã xác minh** hiện ở thẻ **Kênh** > **Thêm Page Messenger**, đăng ký các sự kiện `messages`, `messaging_postbacks`, `message_echoes`. Rồi dán **Page access token** và **App secret** vào hai ô của form và bấm **Thêm**. Eve kiểm tra với Meta, đăng ký Page và cất hai giá trị vào kho bí mật; chúng không hiện lại |

**Messenger:** Meta gửi tin tới Eve nên Eve phải truy cập được từ internet (bật Truy cập từ xa ở Cài đặt; chưa có địa chỉ công khai thì ô Địa chỉ gọi lại báo chưa có). Dùng một Page khác Page đang nói chuyện với Eve. Bot chỉ trả lời tin nhắn riêng, bằng chữ thường (không định dạng), trong 24 giờ sau tin cuối của khách (quy định của Meta). Khi nhân viên tự trả lời trong hộp thư của Page, bot nhường cuộc chat đó. Chưa hỗ trợ: bình luận dưới bài viết, Instagram, nút bấm, gửi tệp. Khi ứng dụng Meta chưa được duyệt quyền `pages_messaging`, chỉ người trong nhóm của ứng dụng nhận được trả lời. Chưa thử với Page thật.

Một tài khoản chỉ phục vụ một bot. Trên cùng một tài khoản Zalo: người đã ghép đôi với Eve vẫn nói
chuyện với Eve, người khác do bot trả lời.

## Tạo bot

Thẻ **Bot** > **Tạo bot**:

| Mục | Ý nghĩa |
|---|---|
| Tên bot | Tên khách thấy và gọi (ví dụ "Nhi ơi") |
| Trợ lý | Bot nói bằng vai trò và cách nói của Trợ lý này; sửa Trợ lý là bot đổi theo |
| Trả lời trên kênh | Các tài khoản bot dùng |
| Ai được bot trả lời | **Mọi chat riêng và các nhóm được cho phép** (mặc định); **Chỉ người và nhóm được cho phép**; **Mọi cuộc chat, kể cả mọi nhóm** (cần xác nhận rủi ro) |
| Trong nhóm, bot nói khi | **Được gọi tên, tag hoặc trả lời tin của bot** (mặc định); **Mọi tin trong nhóm**; **Tự đánh giá** (Bộ phán xử quyết khi nào nên lên tiếng, xem dưới) |
| Mức quyền | Xem bảng dưới |
| Giờ trực | Ngoài giờ bot im lặng. Để **Cả ngày** nếu không cần |
| Nhường khi chủ tài khoản tự nhắn tay | Zalo: khi ai đó gõ tay trên chính tài khoản đó trong một cuộc chat, bot im ở chat đó trong số phút này (mặc định 10). Khách nhắn trong lúc đó thì hết giờ nhường bot trả lời nếu chưa ai trả lời |
| Chờ khách gõ xong | Chat riêng: gom các tin liên tiếp rồi trả lời một lần |
| Ghi hồ sơ ngắn cho mỗi khách | Bot nhớ khách là ai, cần gì, cách xưng hô (mã hoá) |
| Tên khác khách hay gọi bot | Chỉ hiện khi chọn Tự đánh giá. Ví dụ "Bé Na, Shop": gọi các tên này là gọi bot (tối đa 10). Tên tài khoản kênh từ 4 chữ trở lên cũng được tính |
| Nhãn Zalo bot không tham gia | Ví dụ "Gia đình": chat gắn nhãn này bot không trả lời |
| Zalo: tự nhận lời mời kết bạn | Tắt mặc định. Bật thì mỗi giờ Eve nhận tối đa 10 lời mời (trong giờ trực, khi bot đang bật, trừ chế độ "Chỉ người và nhóm được cho phép"); người mới hiện ở Hội thoại với thẻ "Bạn mới" |

Bot mới luôn **tắt**. Bấm **Bật bot** khi đã thử xong.

Ô **Dùng tài liệu hướng dẫn Eve để trả lời** tắt mặc định: bot chỉ đọc tài liệu của mình và không thấy
tài liệu hướng dẫn của Eve. Chỉ bật cho chatbot hỗ trợ khách hàng của chính sản phẩm Eve; tài liệu có
nội dung cài đặt và quản trị nên không bật cho bot khác. Khi bật, câu khách hỏi về Eve được tra sẵn
trong tài liệu hướng dẫn (chỉ đọc) và bot trả lời dựa vào đó; bot vẫn không có công cụ `eve_help`.

### Mức quyền

| Mức | Bot làm được |
|---|---|
| Chỉ đọc | Trả lời bằng đoạn tài liệu Eve tra sẵn cho câu hỏi |
| Đọc tài liệu | Tự tìm và mở tài liệu của bot |
| Được ghi | Như trên, thêm lưu ghi chép cho chủ (đơn hàng, yêu cầu khách để lại) vào `chatbot/<tên-bot>/ghi-chep/` |
| Toàn quyền | Như trên; mọi công cụ khác (tạo việc, lời nhắc, ghi chú ngoài thư mục bot, gửi ra ngoài, đọc ghi chú khác, công cụ MCP) **chờ duyệt** ở nút **Phê duyệt** cạnh chuông. Mỗi bot có tối đa 20 việc chờ duyệt cùng lúc |

Chọn **Được ghi**, **Toàn quyền** hoặc **Mọi cuộc chat** lần đầu cần đánh dấu ô xác nhận rủi ro.

Ở nút **Phê duyệt**: **Duyệt** chạy đúng thao tác đã hiện, một lần; **Từ chối** hoặc **Yêu cầu sửa**
thì bot báo lại khách lịch sự. Việc chờ quá 3 ngày tự hết hạn.

## Tài liệu của bot

| Tài liệu | Ai thấy |
|---|---|
| Tài liệu của Trợ lý | Mọi khách của bot |
| `chatbot/<tên-bot>/` (Eve tạo sẵn, có `README.md`) | Mọi khách của bot |
| `chatbot/<tên-bot>/rieng-theo-nhom/<mã chat>/` | Chỉ cuộc chat có mã đó (ví dụ bảng giá sỉ cho nhóm đại lý). Tên thư mục phải viết đúng `rieng-theo-nhom` |
| `chatbot/<tên-bot>/ghi-chep/` | Ghi chép bot lưu cho chủ; bot không dùng làm tài liệu để trả lời |

Mã chat của nhóm Telegram: gõ `/id` trong nhóm. Mã chat Zalo: xem ở mục **Chờ cho phép**.

## Tài liệu gửi cho khách (link Google Doc)

Mặc định bot không nhắc đường link với khách. Muốn bot gửi một tài liệu (ví dụ mô tả công việc cho ứng viên):

1. Nhờ Eve tạo Google Doc ở Trò chuyện (xem [02-tro-chuyen.md](02-tro-chuyen.md)), hoặc có sẵn địa chỉ Google Docs, Sheets, Slides, Drive.
2. Vào Chatbot > **Bot** > **Sửa** bot. Bật **Cho bot gửi link tài liệu cho khách**, chọn mức **Được ghi** trở lên rồi **Lưu**.
3. Trong mục **Tài liệu gửi cho khách**: chọn tài liệu Eve đã tạo hoặc dán địa chỉ, đặt tên, ghi **Gửi khi nào** (ví dụ "Khi khách xin mô tả công việc") rồi **Thêm vào danh sách**.

| Quy tắc | Chi tiết |
|---|---|
| Ai chỉnh danh sách | Chỉ chủ ở trang này. Trợ lý và Team không chỉnh được |
| Bot gửi thế nào | Bot chọn tài liệu theo số, Eve gửi link đã lưu ngay sau câu trả lời. Hầu hết địa chỉ web bot tự viết ra bị Eve xoá (kể cả dạng viết lách như hxxps hay tên miền rút gọn), chỉ link trong danh sách mới được gửi |
| Kênh và chat | Chat riêng trên Messenger và Zalo cá nhân. Không gửi trong nhóm, bình luận, Telegram |
| Giới hạn | Tối đa 2 link mỗi câu trả lời; cùng một link không gửi lại cho một khách trong 10 phút; tối đa 10 link mỗi khách mỗi ngày |
| Bản nào | Khách luôn nhận bản mới nhất của tài liệu (link trỏ đúng tài liệu đó) |
| Không có trong danh sách | Bot nói sẽ nhờ người phụ trách gửi, không tự tìm link khác |
| Theo dõi | Link gửi đi hiện như tin thường trong **Hội thoại**; nhật ký bot có dòng "Gửi link: …" |
| Ngừng gửi | Tắt ô **Cho gửi** hoặc xoá khỏi danh sách. Tài liệu trên Google không bị xoá; muốn thu hồi quyền xem thì đổi chia sẻ trong Google Drive |

## Mỗi ngày

Bấm **Thử · Chờ cho phép · Bot bí** trên thẻ bot:

| Mục | Việc |
|---|---|
| Chờ cho phép | Nhóm (hoặc người, ở chế độ "Chỉ người và nhóm được cho phép") vừa gọi bot. **Cho phép** hoặc **Bỏ qua** |
| Bot bí | Câu khách hỏi mà tài liệu chưa có. Bổ sung vào thư mục bot rồi bấm **Đã xử lý** |
| Thử | Gõ câu khách có thể hỏi, xem bot trả lời và tài liệu đã dùng. Không gửi gì cho ai |

## Hội thoại

Mọi cuộc chat của các kênh, kể cả kênh chưa gắn bot (chỉ ghi lại). Danh sách tự làm mới mỗi 5 giây.

| Nhóm | Nghĩa là |
|---|---|
| **Cần bạn** | Khách đang chờ mà chưa ai trả lời, A.I. đã soạn câu chờ bạn duyệt, có người gọi bot ở chat chưa được cho phép, hoặc bạn đang tiếp quản và khách đang chờ bạn |
| **A.I. đang xử lý** | Bot tự trả lời, hoặc soạn sẵn cho bạn duyệt |
| **Bạn đang xử lý** | Bạn đã tiếp quản, bot im ở chat này |
| **Chỉ ghi lại** | Kênh không có bot, bot tắt, chat chưa được cho phép hoặc đã chặn |

Trên danh sách có nút lọc **Tất cả**, **Cần bạn** và **A.I. xử lý**. Chat thuộc hai nhóm còn lại xem trong **Tất cả**.

Lọc theo tài khoản, thẻ, trạng thái (chưa đọc, khách đang chờ, đã ghim, đã ẩn/chặn), loại chat; tìm
theo tên, số điện thoại, email hoặc chữ trong tin cuối của cuộc chat.

Trong một cuộc chat:

| Việc | Cách làm |
|---|---|
| Chọn ai trả lời | **A.I. tự trả lời**, **A.I. soạn, tôi duyệt** (A.I. viết sẵn, bạn bấm Gửi, Bỏ hoặc Viết lại theo ý), **Tôi trả lời** |
| Tự trả lời | Gõ vào ô **Nhập tin gửi khách**, bấm nút **Gửi** (biểu tượng tròn bên phải). Gửi tay ở chat bot đang tự trả lời là **tiếp quản**: bot im ở đây tới khi bạn chọn lại A.I. Trong nhóm Zalo, tin được gắn tên người vừa nhắn |
| Nhờ A.I. | **Nhờ A.I. trả lời tin này** dưới tin cuối của khách; hoặc gõ ý rồi bấm **A.I. soạn nội dung** trong ô nhập (màn hẹp chỉ còn biểu tượng) |
| Bot học câu bạn duyệt | Khi gửi câu A.I. soạn, để dấu **Bot học câu này**: câu hỏi và câu đã gửi được lưu vào `chatbot/<tên-bot>/da-xac-nhan.md` (giữ 300 câu mới nhất) và bot dùng làm tài liệu |
| Thông tin | **Tên** (lấy từ Zalo, không sửa), **Xưng hô**, số điện thoại, email và **Hồ sơ** (bot tự nhận và tự viết; rê chuột vào vùng này, bấm biểu tượng **bút** để mở bảng sửa rồi bấm **Lưu**; bot đọc đúng nội dung bạn sửa; Xưng hô do bạn đặt thì bot không ghi đè; chỉ với chat riêng), **Ghi chú của bạn** (chỉ bạn thấy), **Thẻ**, **Tin đã ghim**, **Chỉ dặn cho khách này** (tối đa 10 câu, bot luôn làm theo với khách này) |
| Bàn với Trợ lý | Hỏi riêng Trợ lý của bot về khách này (ví dụ "nên trả lời thế nào?"). Không gì ở đây gửi cho khách. Câu gợi ý có thể **Đưa vào ô soạn**; bài học có thể **Lưu cho mọi khách** (bài học "khách hàng" của Trợ lý) hoặc **Chỉ cho khách này** |
| Khác | Ghim, Ẩn, Đánh dấu chưa đọc, **Chặn** (bot im; chat riêng Zalo bị chặn luôn trên Zalo), **Rời nhóm** (Zalo), **Xoá khỏi Eve**, **Xuất JSON**, **Xoá mọi dữ liệu của khách** |

## Ảnh, video và tin thoại của khách

Từ v0.1.32, bot xem được ảnh, xem được video ngắn và nghe được tin thoại khách gửi trên **Zalo cá nhân**,
**Telegram** và **Messenger**, rồi trả lời dựa trên nội dung đó cùng tài liệu của bot.

| Khách gửi | Bot làm gì |
|---|---|
| Ảnh | Xem tối đa 4 ảnh mới nhất của một lượt. Đọc chữ, mã lỗi, giá, tên thiết bị trong ảnh rồi tìm tài liệu phù hợp |
| Video | Xem các khung hình trải đều trong **3 phút đầu** và nghe lời nói trong video. Video dài hơn 3 phút thì bot nói rõ mới xem 3 phút đầu. Gửi nhiều video một lúc thì bot xem video mới nhất |
| Tin thoại | Chuyển thành chữ bằng Model đã chọn ở **Giọng nói**, tối đa 10 phút |

- **Chat riêng:** ảnh gửi lúc bot chưa trả lời (bot tắt, ngoài giờ trực, bạn đang tiếp quản) được xem cùng câu hỏi sau,
  trong 24 giờ. Khách hỏi tiếp trong 10 phút hoặc nhắc tới "ảnh", "video" trong 24 giờ thì bot xem lại đúng ảnh đó.
- **Trong nhóm:** bot chỉ xem ảnh, video của **chính người gọi bot**, gửi trong 3 phút trước câu hỏi. Không xem ảnh của người khác,
  không nhắc lại nội dung ảnh của người khác.
- **Model của bot không xem được ảnh:** Eve nhờ Model khác đã kết nối đọc ảnh thành chữ. Không có Model nào xem
  được thì bot nói thật là chưa xem được, nhờ khách mô tả; bot được dặn không đoán.
- **Video có tiếng nhưng chưa có Model nào nghe được:** bot trả lời theo hình và nói rõ là chưa nghe được phần tiếng.
- Máy chủ mở lần lượt từng video. Nhiều khách cùng gửi video thì bot trả lời chậm hơn, có thể báo chưa xem kịp rồi nhờ
  gửi lại; tin chữ không bị ảnh hưởng. Ảnh, tin thoại có hàng đợi riêng nên ít khi phải chờ.
- Tệp tối đa 25 MB (Telegram 20 MB). Ảnh PNG, WebP, GIF tối đa 20 triệu điểm ảnh, JPEG tối đa 60 triệu. Một người gửi
  tối đa 60 tệp một giờ. Quá mức thì bot nói rõ là chưa xem được.
- Ảnh trong **bình luận công khai** không được tải về.
- Bot chỉ xem khi sắp trả lời. Cuộc chat bạn đã tiếp quản thì ảnh vẫn hiện ở Hội thoại nhưng chưa có phần chữ.

**Eve giữ những gì**

| Dữ liệu | Nơi lưu | Giữ bao lâu |
|---|---|---|
| Tệp ảnh, video, tin thoại | Thư mục riêng `chatbot-media/` trên máy chủ, không mã hoá, chỉ tài khoản chạy Eve đọc được; không có trong bản sao lưu | **24 giờ**, tự xoá. Tối đa 2 GB cho cả máy chủ, 200 MB một cuộc chat; đầy thì xoá tệp cũ nhất trước |
| Nội dung đọc được (chữ) | Second Brain, `chatbot/<tên-bot>/anh-video/<khách>/<ngày>.md`; có trong bản sao lưu | Tới khi bạn xoá |

Bot chỉ dùng nội dung này trong **đúng cuộc chat đó**: không khách nào thấy được nội dung khách khác gửi. Hai loại dữ
liệu trên **không bao giờ lên GitHub**. **Xoá mọi dữ liệu của khách**, xoá cuộc chat hoặc xoá kênh là xoá cả tệp lẫn chữ
(xoá dữ liệu khách xoá luôn ghi chép bot đã lưu từ tin của khách đó trong `ghi-chep/`; ghi chép trong nhóm có từ trước
v0.1.32 không ghi tên người nên bạn tự xoá). Nếu trong nhóm người này nhờ bot ghi lại lời của người khác thì ghi chép
mang tên người nhờ: xem lại `ghi-chep/` khi cần xoá hết dữ liệu của một người.
Trong Hội thoại, bạn xem ảnh, phát video và tin thoại ngay trong khung chat; sau 24 giờ chỗ đó ghi "Ảnh đã xoá sau 24
giờ" (riêng ảnh Zalo cũ có thể vẫn hiện vì được đọc lại từ Zalo).

Ảnh, khung hình và âm thanh được gửi tới Model bạn đã kết nối để đọc. Với gói miễn phí, nhà cung cấp có thể dùng nội
dung gửi lên để cải thiện sản phẩm của họ; nên báo cho khách biết đang nói chuyện với bot.

## Kênh

Mỗi kênh hiện số cuộc chat và số đang cần bạn. Kênh chưa gắn bot vẫn ghi lại hội thoại vào Hội
thoại để bạn tự trả lời; đánh dấu **Không cần bot** thì các chat đó không vào nhóm "Cần bạn".

## Thống kê

Hôm nay, 7 ngày hoặc 30 ngày, cho mọi tài khoản hoặc một tài khoản: tin khách nhắn, câu A.I. trả
lời, câu bạn trả lời, thời gian khách chờ trung bình, số cuộc chat có tin, số đang cần bạn; mỗi số
kèm số của kỳ trước. Bên dưới chia theo bot và theo kênh.

## Bộ phán xử nhóm

Khi bot ở chế độ **Tự đánh giá**, mỗi tin trong nhóm đi qua **Bộ phán xử**. Bộ phán xử chỉ quyết
bot **nên nói hay im**; câu trả lời vẫn do Trợ lý viết. Không có gì phải chỉnh: bot học dần từ
phản ứng trong nhóm và nút **Đúng/Sai** của bạn.

| Bước | Làm gì |
|---|---|
| Có gọi bot không | Tag, trả lời tin của bot, gọi tên ("Bé Na ơi", "@Shop") là **chắc chắn gọi**: bot luôn trả lời, không cần hỏi Model. Tên của Trợ lý không tính (thường là tên một người trong nhóm) |
| Lọc thô | Tin quá ngắn, chuyện riêng không có dấu hỏi, tin gắn tên người khác: bot im, không tốn lượt Model |
| Hỏi Model nền | Với tin đáng cân nhắc: Model nền đọc vai của bot, bài học, ca tương tự, 8 tin gần nhất và đoạn tài liệu khớp, cho điểm 0-1. Bot nói khi điểm đạt **ngưỡng** của nhóm đó (mặc định 0,60) |
| Chờ 20 giây | Lên tiếng khi không ai gọi: bot chờ 20 giây; nếu bạn hoặc ai khác nói trước thì bot thôi |
| Không có tài liệu thì im | Tự lên tiếng cần tài liệu của bot nói về chuyện đó |

Lỗi gì (Model chậm, trả lời sai khuôn) thì bot **im** cho an toàn, trừ khi được gọi chắc chắn.
Không giới hạn số lần hỏi Model (như mẫu); mỗi lúc tối đa 3 lần hỏi chạy cùng nhau, còn lại chờ.

**Bot học thế nào**

- Khách hỏi lại "sao không trả lời" sau khi bot im: lần im đó là **lẽ ra nên nói**, ngưỡng của nhóm
  hạ một chút. Ai đó nói "đừng chen", "ai hỏi bot": lần nói đó là **chen ngang**, ngưỡng tăng.
  Khách cảm ơn hoặc nói tiếp với bot: **đúng**.
- Mỗi người lạ tạo tối đa 3 nhãn mỗi giờ; mỗi bot tối đa 50 ca mới mỗi ngày (đếm trong bộ nhớ,
  khởi động lại thì đếm lại, như mẫu). Nhóm bot bị chặn hoặc chưa được phép thì không dạy được bot.
- Bạn **Tiếp quản** một nhóm (trả lời tay từ Hội thoại): những lần bot tự lên tiếng 10 phút trước
  đó tính là chen ngang. **Nhờ A.I. trả lời** tin bot đã im: lần im đó là lẽ ra nên nói.
- Zalo: khách thả tim, like... vào câu bot vừa tự lên tiếng là tín hiệu "đúng"; thả giận là "chen
  ngang". Bot cũng có thể thả cảm xúc vào tin khách khi im; Model được dặn "đừng thả cho mọi tin"
  (như mẫu).
- **Chủ bot**: người được dạy bot ngay trong nhóm. Ở bảng Bộ phán xử, bấm **Đặt làm chủ bot** trên
  một dòng của người đó. Chủ bot gọi bot và nói như "đừng chen chuyện phiếm" hoặc "ai gọi Bé Na là
  gọi em": Eve rút thành bài học hoặc tên gọi mới (nhận mọi tên, như mẫu; tối đa 10 tên). Người
  khác không dạy được.
- **Tự soát hằng ngày**: khi có đủ 8 nhãn mới hoặc 40 lần im, tối đa mỗi ngày một lần, Model chính
  đọc báo cáo của bot đó và sửa tối đa 3 chỗ (bài học, ca, ngưỡng một nhóm, mức hăng hái), mỗi chỗ
  có bằng chứng; đổi ngưỡng hay mức hăng hái cần ít nhất 2 lần đã chấm. Bài học tự soát viết ra chỉ
  là dữ liệu tham khảo, không phải luật như bài học của bạn. Không xoá những gì bạn viết, không đổi
  núm bạn vừa chỉnh. Chuông báo bạn mỗi lần.
  Sau đó Eve tự đo: tỉ lệ sai tăng quá 15% thì tự hoàn lại.

**Bảng Bộ phán xử** (thẻ Bot > nút **Bộ phán xử**): số lần cân nhắc, im, đã chấm; danh sách từng
lần với lý do và điểm/ngưỡng; nút **Đúng/Sai** (mạnh nhất); chủ bot; bài học; ca đã học (xoá
được); hồ sơ vai soạn từ Trợ lý (sửa được); thay đổi gần đây với **Hoàn lại**; **Quên hết**.
Trong Hội thoại, dưới tin khách bot im có dòng "Bot im: lý do".

Hỏi Eve trong chat ("bộ phán xử của Nhi dạo này thế nào", "đặt mức hăng hái của Nhi thấp xuống")
cũng được: Eve dùng hai công cụ chỉ dành cho chủ, đề xuất trước rồi mới đổi. Bot khách không bao
giờ có hai công cụ này.

**Dữ liệu**: lưu chữ thường trong cơ sở dữ liệu của bộ não (như mẫu). Mỗi tin giữ tối đa 400 ký tự,
14 ngày (đã chấm 180 ngày); ca đã học 180 ngày, riêng ca của bạn và nhật ký thay đổi giữ mãi (dọn
mỗi giờ). Xoá dữ liệu khách, xoá cuộc chat, xoá kênh, xoá bot hoặc
**Quên hết** là xoá theo, kể cả ca bạn hay tự soát đã thêm từ tin của người đó và chữ còn lưu trong
nhật ký thay đổi (thay đổi đó thôi hoàn lại được). Xuất dữ liệu khách có cả ca đã học từ tin của họ.
Chat riêng không qua bộ phán xử.

**Bản sao "đã học" trong bộ não** (như mẫu): mỗi 10 phút Eve ghi `memory/learned/bots/<bot>.json`
(hồ sơ vai, núm chỉnh, bài học, ngưỡng từng nhóm, ca khởi đầu; không có chữ khách) và `memory/learned/bots/<bot>.private.json` (ca học từ chat của khách; không vào lịch sử git).
Từ v0.1.32 cả hai tệp không lên GitHub, chỉ đi theo khi chép cả thư mục bộ não hoặc khôi phục bản sao lưu. Chép bộ não sang máy khác hoặc khôi
phục: bot cùng tên nhận lại những phần đang trống (bot đã có bài học thì giữ bài học của nó). Xoá dữ
liệu khách, **Quên hết** và xoá bot cập nhật hai tệp này ngay.

## Lưu ý an toàn

- Bot trả lời người ngoài thay mặt tài khoản của bạn. Người ngoài có thể cố lừa bot; vì vậy bot
  không đọc ghi chú khác, không tự gửi ra ngoài; mọi việc ngoài phạm vi phải qua **Phê duyệt**.
  Lời nhắn trong chat không bao giờ duyệt thay bạn.
- Tin nhắn, hồ sơ khách, ghi chú, câu A.I. soạn và câu "Bot bí" được mã hoá trong cơ sở dữ liệu
  của bộ não. Xoá bot thì hội thoại vẫn ở Hội thoại (chỉ ghi lại), thư mục tài liệu giữ lại. Xoá
  kênh là xoá mọi hội thoại và hồ sơ khách của kênh đó.
- Zalo cá nhân dùng API chưa chính thức: nên dùng tài khoản phụ, báo cho khách biết đang nói
  chuyện với bot.
- Một cuộc chat nhận quá 60 câu trả lời của bot trong một giờ thì bot tạm dừng ở chat đó (chặn hai
  bot tự trả lời nhau mãi).
