# Chatbot (bot trả lời khách)

Chatbot là bot trả lời người ngoài (khách hàng, nhóm đại lý, học viên) trên **Telegram** và
**Zalo cá nhân**, bằng giọng của một **Cộng sự**. Bot chỉ đọc tài liệu của Cộng sự đó cùng thư mục
riêng của bot, không đọc ghi chú khác trong bộ não. Mở ở: thanh bên > Công việc & học tập >
**Chatbot**. Chỉ chủ (người quản trị chính) mở được trang này.

Trang có bốn thẻ: **Hội thoại** (mở mặc định), **Bot**, **Kênh**, **Thống kê**. Số đỏ trên thẻ
Hội thoại là số cuộc chat đang cần bạn.

## Chuẩn bị

| Bước | Cách làm |
|---|---|
| 1. Cộng sự | Tạo (hoặc chọn) một Cộng sự ở trang **Cộng sự**: vai trò, cách nói chuyện. Thêm tài liệu khách cần biết (bảng giá, chính sách) vào mục Tài liệu của Cộng sự |
| 2. Kênh Telegram | Tạo một bot **mới** ở @BotFather (khác bot dùng để nói chuyện với Eve). Muốn bot đọc tin trong nhóm: Bot Settings > Group Privacy > **Turn off** |
| 3. Thêm kênh | Thẻ **Kênh** > **Thêm bot Telegram**: dán token, bấm **Thêm**. Eve kiểm tra token với Telegram rồi cất vào kho bí mật; token không hiện lại |
| 4. Kênh Zalo | Đăng nhập tài khoản Zalo ở **Kênh nhắn tin** > Zalo cá nhân trước. Rồi thẻ **Kênh** > **Thêm tài khoản Zalo cá nhân**, chọn tài khoản, bấm **Thêm** |

Một tài khoản chỉ phục vụ một bot. Trên cùng một tài khoản Zalo: người đã ghép đôi với Eve vẫn nói
chuyện với Eve, người khác do bot trả lời.

## Tạo bot

Thẻ **Bot** > **Tạo bot**:

| Mục | Ý nghĩa |
|---|---|
| Tên bot | Tên khách thấy và gọi (ví dụ "Nhi ơi") |
| Cộng sự | Bot nói bằng vai trò và cách nói của Cộng sự này; sửa Cộng sự là bot đổi theo |
| Trả lời trên kênh | Các tài khoản bot dùng |
| Ai được bot trả lời | **Mọi chat riêng, và các nhóm được cho phép** (mặc định); **Chỉ người và nhóm được cho phép**; **Mọi cuộc chat, kể cả mọi nhóm** (cần xác nhận rủi ro) |
| Trong nhóm, bot nói khi | **Được gọi tên, tag hoặc trả lời tin của bot** (mặc định); **Mọi tin trong nhóm**; **Bot tự đánh giá** (câu hỏi và tài liệu có đoạn khớp) |
| Mức quyền | Xem bảng dưới |
| Giờ trực | Ngoài giờ bot im lặng. Để **Cả ngày** nếu không cần |
| Nhường khi chủ tài khoản tự nhắn tay | Zalo: khi ai đó gõ tay trên chính tài khoản đó trong một cuộc chat, bot im ở chat đó trong số phút này (mặc định 10). Khách nhắn trong lúc đó thì hết giờ nhường bot trả lời nếu chưa ai trả lời |
| Chờ khách gõ xong | Chat riêng: gom các tin liên tiếp rồi trả lời một lần |
| Ghi hồ sơ ngắn cho mỗi khách | Bot nhớ khách là ai, cần gì, cách xưng hô (mã hoá) |
| Nhãn Zalo bot không tham gia | Ví dụ "Gia đình": chat gắn nhãn này bot không trả lời |
| Zalo: tự nhận lời mời kết bạn | Tắt mặc định. Bật thì mỗi giờ Eve nhận tối đa 10 lời mời (trong giờ trực, khi bot đang bật, trừ chế độ "Chỉ người và nhóm được cho phép"); người mới hiện ở Hội thoại với thẻ "Bạn mới" |

Bot mới luôn **tắt**. Bấm **Bật bot** khi đã thử xong.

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
| Tài liệu của Cộng sự | Mọi khách của bot |
| `chatbot/<tên-bot>/` (Eve tạo sẵn, có `README.md`) | Mọi khách của bot |
| `chatbot/<tên-bot>/rieng-theo-nhom/<mã chat>/` | Chỉ cuộc chat có mã đó (ví dụ bảng giá sỉ cho nhóm đại lý). Tên thư mục phải viết đúng `rieng-theo-nhom` |
| `chatbot/<tên-bot>/ghi-chep/` | Ghi chép bot lưu cho chủ; bot không dùng làm tài liệu để trả lời |

Mã chat của nhóm Telegram: gõ `/id` trong nhóm. Mã chat Zalo: xem ở mục **Chờ cho phép**.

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

Lọc theo tài khoản, thẻ, trạng thái (chưa đọc, khách đang chờ, đã ghim, đã ẩn/chặn), loại chat; tìm
theo tên, số điện thoại, email (nội dung tin được mã hoá nên không tìm theo chữ trong tin).

Trong một cuộc chat:

| Việc | Cách làm |
|---|---|
| Chọn ai trả lời | **A.I. tự trả lời**, **A.I. soạn, tôi duyệt** (A.I. viết sẵn, bạn bấm Gửi, Bỏ hoặc Viết lại theo ý), **Tôi trả lời** |
| Tự trả lời | Gõ vào ô **Nhập tin gửi khách**, bấm **Gửi**. Gửi tay ở chat bot đang tự trả lời là **tiếp quản**: bot im ở đây tới khi bạn chọn lại A.I. Trong nhóm Zalo, tin được gắn tên người vừa nhắn |
| Nhờ A.I. | **Nhờ A.I. trả lời tin này** dưới tin cuối của khách; hoặc gõ ý rồi bấm **A.I. soạn theo ý này** |
| Bot học câu bạn duyệt | Khi gửi câu A.I. soạn, để dấu **Bot học câu này**: câu hỏi và câu đã gửi được lưu vào `chatbot/<tên-bot>/da-xac-nhan.md` (giữ 300 câu mới nhất) và bot dùng làm tài liệu |
| Thông tin | Số điện thoại, email (bot tự nhận ra khi khách gửi), hồ sơ bot viết, **Ghi chú của bạn** (chỉ bạn thấy), **Thẻ**, **Tin đã ghim**, **Chỉ dặn cho khách này** (tối đa 10 câu, bot luôn làm theo với khách này) |
| Bàn với Cộng sự | Hỏi riêng Cộng sự của bot về khách này (ví dụ "nên trả lời thế nào?"). Không gì ở đây gửi cho khách. Câu gợi ý có thể **Đưa vào ô soạn**; bài học có thể **Lưu cho mọi khách** (bài học "khách hàng" của Cộng sự) hoặc **Chỉ cho khách này** |
| Khác | Ghim, Ẩn, Đánh dấu chưa đọc, **Chặn** (bot im; chat riêng Zalo bị chặn luôn trên Zalo), **Rời nhóm** (Zalo), **Xoá khỏi Eve**, **Xuất JSON**, **Xoá mọi dữ liệu của khách** |

## Kênh

Mỗi kênh hiện số cuộc chat và số đang cần bạn. Kênh chưa gắn bot vẫn ghi lại hội thoại vào Hội
thoại để bạn tự trả lời; đánh dấu **Không cần bot** thì các chat đó không vào nhóm "Cần bạn".

## Thống kê

Hôm nay, 7 ngày hoặc 30 ngày, cho mọi tài khoản hoặc một tài khoản: tin khách nhắn, câu A.I. trả
lời, câu bạn trả lời, thời gian khách chờ trung bình, số cuộc chat có tin, số đang cần bạn; mỗi số
kèm số của kỳ trước. Bên dưới chia theo bot và theo kênh.

## Lưu ý an toàn

- Bot trả lời người ngoài thay mặt tài khoản của bạn. Người ngoài có thể cố lừa bot; vì vậy bot
  không đọc ghi chú khác, không tự gửi ra ngoài, và mọi việc ngoài phạm vi phải qua **Phê duyệt**.
  Lời nhắn trong chat không bao giờ duyệt thay bạn.
- Tin nhắn, hồ sơ khách, ghi chú, câu A.I. soạn và câu "Bot bí" được mã hoá trong cơ sở dữ liệu
  của bộ não. Xoá bot thì hội thoại vẫn ở Hội thoại (chỉ ghi lại), thư mục tài liệu giữ lại. Xoá
  kênh là xoá mọi hội thoại và hồ sơ khách của kênh đó.
- Zalo cá nhân dùng API không chính thức: nên dùng tài khoản phụ, báo cho khách biết đang nói
  chuyện với bot.
- Một cuộc chat nhận quá 60 câu trả lời của bot trong một giờ thì bot tạm dừng ở chat đó (chặn hai
  bot tự trả lời nhau mãi).
