# Trợ lý: trợ lý, quy trình và Eve Core

Trợ lý là những trợ lý riêng bạn tạo cho từng loại việc (vd "Người viết", "Kiểm chứng viên"), và
những quy trình nối nhiều trợ lý thành dây chuyền (vd nghiên cứu rồi viết rồi soát lỗi). **Eve
Core** là trợ lý điều phối: biết mọi trợ lý và quy trình, tạo hay sửa chúng bằng lời. Mở ở: thanh
bên > Công việc & học tập > **Trợ lý**.

## Trên màn hình có gì

| Phần | Nội dung |
|---|---|
| Cột trái | Hai tab **Trợ lý** và **Quy trình**; mỗi trợ lý có hình đại diện; ô tìm (gõ không dấu cũng được); bộ lọc tag (tab Quy trình: lọc nhóm); **Eve Core** luôn ở đầu; mỗi dòng có tên, vai trò, số tin chưa đọc, dấu ghim, dấu tắt thông báo; nút **⋮** mở thao tác. Cuối cột: **Tạo trợ lý** / **Tạo quy trình**, **Nhập (.zip)** |
| Giữa | Khung chat với trợ lý đang chọn. Chat ở đây không lẫn vào danh sách chat chính |
| Cột phải, trợ lý | Ba tab. **Lịch sử** (mở sẵn khi chọn một trợ lý): hội thoại đã có và nút tạo hội thoại mới, kèm quyền dùng công cụ. **Công việc**: danh sách việc của trợ lý (lọc theo Nguồn và Trạng thái), Quy trình đã duyệt, Đã học, Bài học trình bày, Cách làm đã thử, Người review, Mục tiêu, Nhịp chủ động (Auto), Bộ nhớ riêng. **Cài đặt**: hình đại diện, Tên, Vai trò, **Tài liệu của trợ lý**, System prompt, Skills, Model, **Mức suy luận** (thanh lưu báo "Có thay đổi chưa lưu"; `Ctrl`+`S` để lưu) |
| Cột phải, quy trình | **Tiến độ** lần chạy đang xem, **Các bước**, **Sửa**, **Xuất**, **Hội thoại**, **Lịch sử chạy** (bấm một lần chạy để xem đầu vào, kết quả từng bước và công cụ đã gọi) |
| Cột phải, Eve Core | **Model của Eve Core** (chọn Model trong ô chat của Core cũng đổi mục này), hội thoại |

Trên điện thoại, trang mở ra danh sách đầy đủ: hai tab, ô tìm, bộ lọc, từng dòng, cuối trang là **Tạo trợ lý** cùng
**Nhập (.zip)**. Chạm một dòng để vào chat; mũi tên trái quay về danh sách.

## Việc hay làm

| Việc | Cách làm |
|---|---|
| Tạo trợ lý | Tab **Trợ lý** > **Tạo trợ lý** > chọn hình đại diện (tải ảnh lên hoặc **Đổi hình đại diện** để chọn linh vật: hai bộ Thú nhỏ và Robot, 10 màu, 3 biểu cảm), điền Tên (bắt buộc), Vai trò, System prompt, tick Skills, chọn Model, Mức suy luận (mặc định **Theo Model**) > **Tạo trợ lý** |
| Nhờ Eve Core tạo trợ lý | Chọn **Eve Core**, nhắn vd "Tạo trợ lý viết email bán hàng, giọng thân mật". Dòng "Đã tạo …" dưới câu trả lời có **Hoàn tác** |
| Gắn tài liệu cho trợ lý | Cột phải > tab **Cài đặt** > **Mở tài liệu** (trợ lý phải đã lưu) > **+ Thêm tài liệu**, rồi chọn một trong bốn cách: **Tìm trong brain** (gắn ghi chú hay tệp có sẵn), **Tải từ máy lên** (tệp được lưu vào `agent-files/<mã trợ lý>` rồi gắn), **Dán link** (`https://`) hoặc **Repository GitHub** (cần kết nối GitHub ở Kết nối; Eve chụp bản repo vào từng cuộc trò chuyện của trợ lý, chỉ đọc, tối đa 5 repo). Nút ghim: Eve nạp sẵn nội dung ghi chú vào mỗi lượt (tối đa 2.000 ký tự một ghi chú, 6.000 ký tự tổng). Nút X chỉ gỡ khỏi trợ lý, không xoá ghi chú |
| Gắn tag | **⋮** > **Gắn tag**: bấm tag để gắn/bỏ, ô **Tag mới** tạo tag mới. Đổi tên hay xoá tag: chọn tag ở bộ lọc rồi **Đổi tên tag** / **Xoá tag** (chỉ gỡ nhãn, không xoá trợ lý) |
| Tạo quy trình | Tab **Quy trình** > **Tạo quy trình** > Tên, Mô tả, Nhóm (trống = "Chung") > từng bước: chọn trợ lý, viết Nhiệm vụ (dùng `{{input}}` = tin bạn gửi, `{{prev}}` = kết quả bước trước), tuỳ chọn **Kiểm chứng** bằng một trợ lý khác và **Số lần sửa** (0–5) > **Lưu**. Nút ↑ ↓ đổi thứ tự, ✕ xoá bước, bấm hàng tiêu đề để gập/mở bước |
| Chạy quy trình | Chọn quy trình, gửi một tin: tin đó là `{{input}}`. Tiến độ từng bước hiện ở cột phải; kết quả cuối là câu trả lời. Tin tiếp theo trong cùng hội thoại chạy lại kèm "Kết quả lần trước" |
| Dạy trợ lý một luật | Cột phải > **Đã học** > ô **Thêm luật** (áp dụng mọi nơi). Hoặc nói thẳng trong chat, vd "từ nay nhắn Zalo thì không dùng markdown": trợ lý ghi vào mục `## Luật chủ dặn` trong bộ nhớ riêng, có **Hoàn tác** |
| Thu hồi bài học | **Đã học** > **Thu hồi** (có **Hoàn tác** trong 8 giây). Bài học bị thu hồi không được nạp nữa và trợ lý không tự học lại đúng câu đó |
| Tắt thông báo một trợ lý | **⋮** > Tắt thông báo: Trong 1 giờ, Trong 4 giờ, Đến 8:00 sáng, Đến khi mở lại |
| Chia sẻ | **⋮** > **Xuất (.zip)**: trợ lý kèm skill của nó, hoặc quy trình kèm các trợ lý và skill nó dùng. Xuất một trợ lý lẻ theo cùng luật với xuất Team: không kèm trò chuyện, bộ nhớ, khoá hay mật khẩu; văn bản có dạng khoá bí mật thì việc xuất dừng lại. Bên nhận: **Nhập (.zip)** > xem danh sách > **Thêm vào Brain**. Thứ bộ não đã có thì giữ bản của bộ não, không ghi đè |
| Xoá | **⋮** > **Xoá**, xác nhận. Bộ nhớ riêng (`memory/agents/<mã>/`) vẫn còn. Trợ lý đang được chatbot dùng thì chưa xoá được |

## Menu lệnh "/" trong ô chat

Gõ `/` ở đầu ô chat hoặc sau một dấu cách: một menu hiện phía trên ô nhập. Dùng mũi tên lên/xuống,
`Enter` hoặc `Tab` để chọn, `Esc` để đóng; "+" > **Lệnh và kỹ năng** cũng mở menu này.

| Nhóm | Lệnh |
|---|---|
| Lệnh phiên (chỉ ở đầu ô) | `/new`, `/reset` mở hội thoại mới; `/stop` dừng câu trả lời |
| Lệnh hệ thống (chỉ ở đầu ô) | `/help` danh sách lệnh; `/status` Model, bộ não, số tin; `/model` xem hoặc đổi Model (`/model tên-model`); `/brain` xem hoặc chuyển bộ não (`/brain tên`); `/retry` gửi lại câu hỏi gần nhất; `/usage` token đã dùng hôm nay và từ trước tới nay (theo Model; Eve chưa có bảng giá nên không tính tiền); `/tasks` mở Nhiệm vụ; `/compact` nén hội thoại ngay (giữ nguyên 2 tin gần nhất, các tin cũ thành một bản tóm tắt); `/memory` mở Tự học; `/export` tải hội thoại |
| Trợ lý, Quy trình (chat chính) | Mở trợ lý đó trên trang Trợ lý |
| Kỹ năng | Chèn `/mã-kỹ-năng ` đúng chỗ con trỏ; gửi đi thì Eve dùng kỹ năng đó cho yêu cầu. Gọi được cả giữa câu, vd "viết `/viet-email` cho khách" |

Kết quả lệnh hệ thống chỉ hiện trên màn hình của bạn, không gửi cho Model và không lưu vào hội thoại.

## Auto và Cộng hưởng

Ở cột phải của mỗi trợ lý có thêm các mục:

| Mục | Nội dung |
|---|---|
| **Nhịp chủ động (Auto)** | Công tắc **Bật Auto** (hỏi xác nhận mỗi lần bật). Khi bật, trợ lý tự thức theo nhịp để xem có gì mới trong vai của mình và chỉ nhắn khi đáng; tối đa 12 lần thức mỗi ngày. Khi tự thức, trợ lý dùng mọi công cụ đã kết nối ở mức Toàn quyền, không hỏi lại. Auto chỉ tắt khi bạn tắt. Nhịp bắt đầu 1 ngày, nhanh nhất 1 giờ; tin nhắn ít được đón nhận thì nhịp giãn dần tới 1 tháng rồi ngủ đông cho tới khi bạn trả lời. Mục tiêu của trợ lý chờ bạn quá 24 giờ được nhắc lại một lần trong lần thức. Bên dưới là **Mốc tự kiểm lại** trợ lý tự đặt (ví dụ sáng hôm trước một cuộc hẹn), bấm ✕ để huỷ |
| **Mục tiêu** | **Giao mục tiêu**: tên, cách hiểu (không bắt buộc), tiêu chí đạt (tối đa 8, mỗi tiêu chí chọn **Ai kiểm**), kiểu mục tiêu (**Đạt một lần** hoặc **Duy trì**), ràng buộc, ghi chú kết quả (không bắt buộc), hạn, số lượt làm tối đa, **Điều kiện phải giữ**. Trợ lý làm dần trong nền, tự chấm theo tiêu chí và báo trong chat. Thẻ mục tiêu hiện khung mục tiêu (cách hiểu, lời của bạn, thời hạn, giả định, ràng buộc, chỉ tiêu, câu hỏi còn mở), lý do đang chờ, cách làm đang dùng, **Sản phẩm đã nộp** (bấm **Xem trước**) và **Diễn biến** |
| **Người review** | Chọn một trợ lý khác để duyệt sản phẩm của các mục tiêu **mới**. Hạn mức chia đôi giữa người làm và người review; người review yêu cầu sửa tối đa 2 lần, lần thứ 3 thì mục tiêu dừng chờ bạn |
| **Cách làm đã thử** | Khi một mục tiêu làm mãi chưa đạt, trợ lý thử cách **Rà đủ ý trước khi trả** trên một trường hợp cũ và trường hợp hiện tại; chỉ áp dụng khi cách mới tốt hơn. Danh sách này ghi lại các lần thử và kết quả |
| **Bài học trình bày** | Khi bạn bấm **Chưa ổn** cùng một kiểu hai lần, trợ lý đề xuất cách trình bày mới (**Nhắn ngắn gọn hơn** hoặc **Nhắn ít hơn**, có bản trước và sau). Chỉ áp dụng khi bạn bấm **Áp dụng**; **Thu hồi** để bỏ. Đề xuất chưa duyệt tự hết hạn sau 14 ngày |

### Ai kiểm tiêu chí

| Ai kiểm | Cách hoạt động |
|---|---|
| **Code kiểm** | Điền **Ít nhất bao nhiêu ký tự** và/hoặc **Phải có các cụm từ**; Eve tự đếm và tìm, không tốn lượt Model |
| **Chủ xác nhận** | Khi các tiêu chí khác đã đạt, mục tiêu chờ bạn bấm **Đạt** hoặc **Cần chỉnh** (ghi góp ý để trợ lý sửa). Xác nhận chỉ áp dụng cho đúng bản sản phẩm bạn đã xem. Tiêu chí viết bằng một câu bình thường (và tiêu chí kiểu "Model chấm" của bản cũ) đều thuộc loại này |

### Nút trên thẻ mục tiêu

| Nút | Ý nghĩa |
|---|---|
| **Cho phép ghi** / **Không** / **Thu hồi quyền ghi** | Cho hay không cho trợ lý ghi sản phẩm vào ghi chú kết quả |
| **Tạm dừng** / **Làm tiếp** / **Huỷ mục tiêu** | Dừng, chạy tiếp hoặc dừng hẳn |
| **Nới hạn mức (+3)** | Thêm lượt làm (có người review thì +4) |
| **Góp ý** / **Sửa cách hiểu** | Góp ý cho lần làm tiếp, hoặc sửa tên và tiêu chí (làm lại từ đầu) |
| **Bỏ** (ở Điều kiện phải giữ) | Bỏ một điều kiện; mục tiêu đang dừng vì điều kiện đó thì chạy tiếp |
| **Bỏ hạn chót** | Hạn chót bạn đặt chỉ bạn đổi hay bỏ được; bỏ thì mục tiêu chuyển sang tự rà định kỳ |
| **Bỏ yêu cầu review** | Từ giờ chỉ tiêu chí quyết định mục tiêu đạt hay chưa |
| **Quay lại cách cũ** | Bỏ cách làm mới đã áp dụng cho mục tiêu này |

Trong chat riêng với trợ lý, bạn có thể giao mục tiêu bằng lời ("đặt mục tiêu viết 5 bài trước thứ Sáu"). Hạn
chót và chỉ tiêu chỉ được ghi nhận khi trợ lý trích đúng lời bạn; không thì đó chỉ là mốc tự rà
hoặc giả định. Trợ lý cũng có thể nộp sản phẩm ngay trong chat; sản phẩm vẫn phải qua tiêu chí và
chờ **Cho phép ghi** trước khi vào ghi chú.

Trong chat với trợ lý, dưới mỗi câu trả lời có 6 biểu tượng cảm xúc (❤️ 😮 👍 😂 😢 😡): cảm xúc
tốt làm nhịp Auto dày lên, cảm xúc xấu hoặc để một ngày không phản hồi làm nhịp giãn ra. Tin trợ lý
tự nhắn có thêm **Đáng lẽ nên nói** / **Nên im**. Tin báo kết quả mục tiêu có **Tin này thế nào?**
(**Hữu ích** / **Chưa ổn** kèm lý do Dài quá, Nhắn nhiều quá, Khó hiểu).

Dưới mỗi tin bạn gửi trong chat với trợ lý có nút **Theo đuổi tin này**: trợ lý đọc tin (một lượt
gọi Model) và lập một mục tiêu, cách hiểu phải trích đúng một đoạn trong tin của bạn. Mỗi tin chỉ
một mục tiêu; bấm lại không lập thêm. Mục tiêu mới hiện ở mục **Mục tiêu** bên cạnh, chưa được ghi
ghi chú cho tới khi bạn bấm **Cho phép ghi**.

## Quy trình đã duyệt

Trong khung bên phải của một Trợ lý, mục **Quy trình đã duyệt**:

1. Gõ **Nội dung quy trình** (10 đến 2.000 ký tự) > **Lưu bản nháp**. Câu bảo bỏ qua luật của bạn,
   dòng đổi Model hay quyền, dấu điều khiển của Eve bị từ chối.
2. Ở bản nháp, chọn nơi dùng: **Trò chuyện riêng**, **Team**, **Quy trình nhiều bước** > đánh dấu
   **Đã đọc và đối chiếu với luật của Trợ lý** > **Áp dụng**. Tệp Trợ lý không đổi; trò chuyện bắt
   đầu trước lúc áp dụng giữ lời dặn cũ.
3. **Hoàn tác** bất cứ lúc nào. Sửa lời dặn hay **Luật chủ dặn** của Trợ lý thì quy trình tạm dừng.
4. Khi Trợ lý có quy trình đang dùng, điều Tự học đề xuất thêm cho nó thành bản nháp ở đây (nguồn
   "Tự học đề xuất") để bạn đọc.
5. **Đề xuất cho Trợ lý khác**: chép quy trình sang Trợ lý khác thành bản nháp "chưa thử".

## Lưu ý an toàn

- Trợ lý tự học bài học từ hội thoại (tối đa 12 bài học mỗi nơi nạp vào một lượt, 40 bài đang dùng
  mỗi nơi). Hội thoại có nội dung lạ (web, tệp đính kèm, `sources/`) thì trợ lý **không** tự học gì
  từ đó.
- Ghim một ghi chú lạ (nằm trong `sources/` hoặc bị đánh dấu không tin cậy) làm mọi hội thoại của
  trợ lý đó bị coi là không tin cậy: công cụ gửi dữ liệu ra ngoài sẽ hỏi bạn từng lần (trừ khi cuộc trò chuyện đặt **Toàn quyền**).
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
- **Auto** cho trợ lý dùng mọi công cụ đã kết nối ở mức Toàn quyền khi tự thức (bạn xác nhận mỗi lần
  bật). Khi lần tự thức đã đọc nội dung bên ngoài (hoặc mốc kiểm lại được đặt từ một hội thoại có
  nội dung lạ), các công cụ cần hỏi không chạy nữa và bạn nhận thông báo "Cần thêm quyền". Trợ lý bị
  sửa ở nơi khác ngoài biểu mẫu Cài đặt trợ lý (qua chat, sửa ghi chú, hoàn tác) thì Auto tự tắt và
  báo bạn bật lại; trợ lý mang dấu chưa tin cậy thì chưa bật Auto được. Lời nói trong chat
  không bật được Auto, không cho mục tiêu quyền ghi và không áp dụng bài học trình bày: chỉ nút
  trên trang này làm được.
- Mục tiêu tạo qua chat luôn chờ bạn bấm **Cho phép ghi** trước khi ghi ghi chú kết quả. Trợ lý không
  ghi đè ghi chú bạn đã sửa tay hay ghi chú có sẵn từ trước mà giữ bản nháp và báo bạn; bấm **Ghi bản
  nháp (ghi đè)** nếu muốn ghi đè. **Làm tiếp** không trả lại quyền ghi đã thu hồi. Ba lần lỗi liên
  tiếp thì mục tiêu dừng ở **Bị chặn**.
