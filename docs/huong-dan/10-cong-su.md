# Cộng sự: trợ lý, quy trình và Eve Core

Cộng sự là những trợ lý riêng bạn tạo cho từng loại việc (vd "Người viết", "Kiểm chứng viên"), và
những quy trình nối nhiều trợ lý thành dây chuyền (vd nghiên cứu rồi viết rồi soát lỗi). **Eve
Core** là trợ lý điều phối: biết mọi trợ lý và quy trình, tạo hay sửa chúng bằng lời. Mở ở: thanh
bên > Công việc & học tập > **Cộng sự**.

## Trên màn hình có gì

| Phần | Nội dung |
|---|---|
| Cột trái | Hai tab **Trợ lý** và **Quy trình**; ô tìm (gõ không dấu cũng được); bộ lọc tag (tab Quy trình: lọc nhóm); **Eve Core** luôn ở đầu; mỗi dòng có tên, vai trò, số tin chưa đọc, dấu ghim, dấu tắt thông báo; nút **⋮** mở thao tác. Cuối cột: **Tạo trợ lý** / **Tạo quy trình**, **Nhập (.zip)** |
| Giữa | Khung chat với cộng sự đang chọn. Chat ở đây không lẫn vào danh sách chat chính |
| Cột phải, trợ lý | **Cài đặt trợ lý** (Tên, Vai trò, System prompt, Skills, Model; thanh lưu báo "Có thay đổi chưa lưu"; `Ctrl`+`S` để lưu), **Tài liệu & link**, quyền dùng công cụ, **Hội thoại** (mở lại hay tạo hội thoại mới), **Đã học**, **Bộ nhớ riêng** |
| Cột phải, quy trình | **Tiến độ** lần chạy đang xem, **Các bước**, **Sửa**, **Xuất**, **Hội thoại**, **Lịch sử chạy** (bấm một lần chạy để xem đầu vào, kết quả từng bước và công cụ đã gọi) |
| Cột phải, Eve Core | **Model của Eve Core** (chọn Model trong ô chat của Core cũng đổi mục này), hội thoại |

## Việc hay làm

| Việc | Cách làm |
|---|---|
| Tạo trợ lý | Tab **Trợ lý** > **Tạo trợ lý** > điền Tên (bắt buộc), Vai trò, System prompt, tick Skills, chọn Model > **Tạo trợ lý** |
| Nhờ Eve Core tạo trợ lý | Chọn **Eve Core**, nhắn vd "Tạo trợ lý viết email bán hàng, giọng thân mật". Dòng "Đã tạo …" dưới câu trả lời có **Hoàn tác** |
| Gắn tài liệu cho trợ lý | Cột phải > **Tài liệu & link** > **Gắn ghi chú** hoặc dán link `https://` > **Gắn link**. Nút ghim: Eve nạp sẵn nội dung ghi chú vào mỗi lượt (tối đa 2.000 ký tự một ghi chú, 6.000 ký tự tổng). Nút X chỉ gỡ khỏi trợ lý, không xoá ghi chú |
| Gắn tag | **⋮** > **Gắn tag**: bấm tag để gắn/bỏ, ô **Tag mới** tạo tag mới. Đổi tên hay xoá tag: chọn tag ở bộ lọc rồi **Đổi tên tag** / **Xoá tag** (chỉ gỡ nhãn, không xoá trợ lý) |
| Tạo quy trình | Tab **Quy trình** > **Tạo quy trình** > Tên, Mô tả, Nhóm (trống = "Chung") > từng bước: chọn trợ lý, viết Nhiệm vụ (dùng `{{input}}` = tin bạn gửi, `{{prev}}` = kết quả bước trước), tuỳ chọn **Kiểm chứng** bằng một trợ lý khác và **Số lần sửa** (0–5) > **Lưu**. Nút ↑ ↓ đổi thứ tự, ✕ xoá bước, bấm hàng tiêu đề để gập/mở bước |
| Chạy quy trình | Chọn quy trình, gửi một tin: tin đó là `{{input}}`. Tiến độ từng bước hiện ở cột phải; kết quả cuối là câu trả lời. Tin tiếp theo trong cùng hội thoại chạy lại kèm "Kết quả lần trước" |
| Dạy trợ lý một luật | Cột phải > **Đã học** > ô **Thêm luật** (áp dụng mọi nơi). Hoặc nói thẳng trong chat, vd "từ nay nhắn Zalo thì không dùng markdown": trợ lý ghi vào mục `## Luật chủ dặn` trong bộ nhớ riêng, có **Hoàn tác** |
| Thu hồi bài học | **Đã học** > **Thu hồi** (có **Hoàn tác** trong 8 giây). Bài học bị thu hồi không được nạp nữa và trợ lý không tự học lại đúng câu đó |
| Tắt thông báo một cộng sự | **⋮** > Tắt thông báo: Trong 1 giờ, Trong 4 giờ, Đến 8:00 sáng, Đến khi mở lại |
| Chia sẻ | **⋮** > **Xuất (.zip)**: trợ lý kèm skill của nó, hoặc quy trình kèm các trợ lý và skill nó dùng. Bên nhận: **Nhập (.zip)** > xem danh sách > **Thêm vào Brain**. Thứ bộ não đã có thì giữ bản của bộ não, không ghi đè |
| Xoá | **⋮** > **Xoá**, xác nhận. Bộ nhớ riêng (`memory/agents/<mã>/`) vẫn còn. Trợ lý đang được chatbot dùng thì chưa xoá được |

## Menu lệnh "/" trong ô chat

Gõ `/` ở đầu ô chat hoặc sau một dấu cách: một menu hiện phía trên ô nhập. Dùng mũi tên lên/xuống,
`Enter` hoặc `Tab` để chọn, `Esc` để đóng; "+" > **Lệnh và kỹ năng** cũng mở menu này.

| Nhóm | Lệnh |
|---|---|
| Lệnh phiên (chỉ ở đầu ô) | `/new`, `/reset` mở hội thoại mới; `/stop` dừng câu trả lời |
| Lệnh hệ thống (chỉ ở đầu ô) | `/help` danh sách lệnh; `/status` Model, bộ não, số tin; `/model` xem hoặc đổi Model (`/model tên-model`); `/brain` xem hoặc chuyển bộ não (`/brain tên`); `/retry` gửi lại câu hỏi gần nhất; `/usage` token đã dùng hôm nay và từ trước tới nay (theo Model; Eve chưa có bảng giá nên không tính tiền); `/tasks` mở Nhiệm vụ; `/compact` nén hội thoại ngay (giữ nguyên 2 tin gần nhất, các tin cũ thành một bản tóm tắt); `/memory` mở Tự học; `/export` tải hội thoại |
| Cộng sự, Quy trình (chat chính) | Mở cộng sự đó trên trang Cộng sự |
| Kỹ năng | Chèn `/mã-kỹ-năng ` đúng chỗ con trỏ; gửi đi thì Eve dùng kỹ năng đó cho yêu cầu. Gọi được cả giữa câu, vd "viết `/viet-email` cho khách" |

Kết quả lệnh hệ thống chỉ hiện trên màn hình của bạn, không gửi cho Model và không lưu vào hội thoại.

## Lưu ý an toàn

- Trợ lý tự học bài học từ hội thoại (tối đa 12 bài học mỗi nơi nạp vào một lượt, 40 bài đang dùng
  mỗi nơi). Hội thoại có nội dung lạ (web, tệp đính kèm, `sources/`) thì trợ lý **không** tự học gì
  từ đó.
- Ghim một ghi chú lạ (nằm trong `sources/` hoặc bị đánh dấu không tin cậy) làm mọi hội thoại của
  trợ lý đó bị coi là không tin cậy: công cụ gửi dữ liệu ra ngoài sẽ hỏi bạn từng lần.
- Chạy quy trình bằng tay thì các công cụ cần hỏi được tự cho phép trong lần chạy đó (bạn đã bấm
  chạy); mọi lời gọi công cụ được ghi đủ trong **Lịch sử chạy** để xem lại. Bước kiểm chứng chỉ được
  đọc, không được ghi.
- Ngoại lệ: khi một bước đã đọc nội dung lạ (web, `sources/`, tài liệu không tin cậy), công cụ gửi
  dữ liệu ra ngoài hoặc ghi vào vùng được bảo vệ **không** được tự cho phép. Lần chạy hỏi bạn trong
  ô chat; không có ai trả lời thì lời gọi bị từ chối. Từ bước đó, lần chạy không tự học bài học nào.
- Trợ lý, quy trình, kỹ năng **nhập từ `.zip`** hoặc do trợ lý tạo trong một hội thoại có nội dung lạ
  được đánh dấu chưa tin cậy (biểu mẫu hiện một cảnh báo): chat với chúng như hội thoại có nội dung lạ, kỹ năng nhập về ở trạng
  thái tắt, ghim tài liệu bị bỏ. Trước khi nhập, xem vai trò, nội dung và tệp của từng mục. Đọc lại rồi
  bấm **Lưu và tin cậy** trong biểu mẫu để bỏ dấu này.
- Mọi thay đổi trợ lý, quy trình, tag, tài liệu là một commit của bộ não: lấy lại được từ lịch sử
  ghi chú.
