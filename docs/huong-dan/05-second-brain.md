# Second Brain và bộ não

**Second Brain** là kho ghi chú Markdown của bộ não đang mở (tương thích Obsidian), quản lý bằng
git: mọi lần sửa đều có lịch sử và khôi phục được. Eve đọc các ghi chú này làm ngữ cảnh khi trả lời,
và ghi những gì tự học được vào đây.

## Trên màn hình có gì

| Phần | Nội dung |
|---|---|
| **Cách xem** | **Đồ thị** (kiểu **Quả cầu 3D** hoặc **Phẳng 2D**; **Phóng to**, **Thu nhỏ**, **Vừa khung**) hoặc **Danh sách** (Tên, Nhóm, Thẻ, Sửa lần cuối, Liên kết). Trên điện thoại, chọn thứ tự của danh sách trong **⋯**: **Mới sửa trước**, **Theo tên**, **Nhiều liên kết trước** |
| **Lọc theo nhóm** | Ghi chú, Eve đã học, Kỹ năng, Agent, Quy trình, Dự án, Khác |
| Ô **Tìm trong Second Brain** | Tìm theo tên, thư mục, #thẻ; không thấy thì tìm trong nội dung (`/` để nhảy vào ô) |
| Khung ghi chú bên phải | **Xem** / **Soạn**, **Thẻ**, **Liên kết tới ghi chú này**, **Lịch sử ghi chú**, **Hỏi Eve về ghi chú này**, **Xoá ghi chú** |

## Việc hay làm

| Việc | Cách làm |
|---|---|
| Tạo ghi chú | **Ghi chú mới** > tên, thư mục > **Tạo**; hoặc **Nhật ký hôm nay** |
| Soạn | Chọn ghi chú > **Soạn**. Tự lưu ("Đang chờ lưu…", "Đã lưu"); `Ctrl` + `S` lưu ngay; `Ctrl` + `B` đậm, `Ctrl` + `I` nghiêng, `Ctrl` + `K` liên kết |
| Liên kết ghi chú | Gõ `[[Tên ghi chú]]`; liên kết tới ghi chú chưa có thì bấm để **Tạo ghi chú cho liên kết chưa có** |
| Quay về bản cũ | **Lịch sử ghi chú** > chọn bản > **Khôi phục bản này** (lưu thành một lần sửa mới, không mất bản hiện tại) |
| Hỏi Eve về một ghi chú | **Hỏi Eve về ghi chú này**: mở cuộc trò chuyện mới có gắn ghi chú đó |

**Khi hai nơi cùng sửa** (Eve, máy khác hoặc Obsidian): Eve báo "Ghi chú vừa được sửa ở nơi khác"
và cho chọn **Dùng bản mới trên máy chủ** hoặc **Giữ bản bạn đang gõ**. Chữ chưa lưu được giữ trong
trình duyệt và tự khôi phục khi mở lại.

## Đồ thị

| Phần | Nội dung |
|---|---|
| **Thư mục lớn nhất** (góc trái) | Tối đa 8 thư mục có nhiều ghi chú nhất, số ghi chú và % bộ não; bấm một nhãn để rọi sáng cụm đó, bấm lại để bỏ |
| **Dự án** (dưới nhãn thư mục) | Mỗi dự án đang hoạt động có ghi chú trên đồ thị (ghi chú đã gắn vào dự án làm tài liệu, và ghi chú trong thư mục riêng của dự án) có một nhãn màu của dự án, kèm số ghi chú; bấm để rọi sáng các ghi chú đó, bấm lại để bỏ |
| Dải **Trợ lý · Kỹ năng · Quy trình** (dưới đáy) | Số đang có; bấm để mở đúng trang |
| Nút **con mắt** | Ẩn/hiện nhãn thư mục và dải năng lực (nhớ trong trình duyệt, các tab cùng theo) |
| Nút **đồng hồ** | Chiếu lại bộ não lớn lên: ghi chú hiện dần theo ngày vào bộ não, 0,16 giây mỗi ghi chú; liên kết hiện khi đủ hai đầu; bấm lần nữa để dừng |
| Tắt đồ thị | **Cài đặt > Hiển thị > Đồ thị bộ não > Tắt đồ thị**: trang chỉ hiện danh sách, áp dụng mọi thiết bị |

## Việc cần làm (Task) và truy vấn (Dataview)

Viết việc trong ghi chú như Obsidian: `- [ ] Gọi khách 📅 2026-12-10 ⏫`.

| Việc | Cách làm |
|---|---|
| Đánh dấu xong | Ở chế độ **Xem**, bấm ô vuông. Eve lưu vào đúng ghi chú (một lần ghi git); việc có ngày (📅 ⏳ 🛫 🔁) được thêm `✅ <ngày>`, bỏ đánh dấu thì xoá ngày đó |
| Gợi ý khi gõ | Trong **Soạn**, ở cuối một dòng việc gõ dấu cách: chọn 📅 Hạn chót, ⏳ Ngày dự kiến, 🛫 Ngày bắt đầu, ⏫ 🔼 🔽 ưu tiên; rồi **Hôm nay**, **Ngày mai**, **Cuối tuần**, **Tuần sau** hoặc **Chọn ngày...** |
| Danh sách việc từ nhiều ghi chú | Khối ` ```tasks ` (mỗi dòng một điều kiện, ví dụ `not done`, `due before tomorrow`, `tag includes #ban-hang`, `sort by due`, `limit 20`) hoặc ` ```dataview ` với `TASK`, `LIST`, `TABLE` cùng `FROM "thư mục"` / `FROM #thẻ`, `WHERE`, `SORT`, `LIMIT`, các hàm `date()`, `contains()`, `lower()`, `length()` |
| Thêm việc nhanh | Nút **+ Việc** trên khối việc: ghi vào `Task Inbox.md` trong thư mục Dashboard (tạo ở lần đầu) |
| Bộ sổ Bullet Journal | Mỗi bộ não có sẵn `00 - Dashboard` (kèm `Dashboard.md`: quá hạn, hôm nay, sắp tới, chưa có hạn), `01 - Daily Log`, `02 - Weekly Log`, `03 - Monthly Log`, `04 - Future Log`; đã có thư mục cùng loại (ví dụ `Daily`) thì Eve không tạo thêm |

Khối ` ```dataviewjs ` (chạy JavaScript) không được hỗ trợ; dòng nào Eve chưa hiểu thì báo "Bỏ qua
dòng chưa hỗ trợ". Viết `FROM "thư mục"` cụ thể giúp truy vấn nhanh hơn quét cả bộ não.

## Bộ não (nhiều Brain)

Mỗi bộ não là một không gian tách biệt: ghi chú, trò chuyện, dự án, nhiệm vụ, kênh và khoá riêng.

| Việc | Cách làm |
|---|---|
| Đổi bộ não | Nút bộ não trên thanh trên cùng (cạnh đó là số Node) > chọn |
| Tạo, tải lên (.zip), mở thư mục ngoài | Cùng bảng chọn: **Tạo bộ não**, **Tải lên bộ não (.zip)**, **Mở thư mục ngoài** |
| Đổi tên, sắp xếp, tạm dừng, đặt mặc định, xuất, xoá | Bảng chọn > **Quản lý** (Cài đặt > Bộ não); xem [08-cai-dat.md](08-cai-dat.md) |

## Lưu ý

- **Xoá ghi chú** vẫn khôi phục được từ lịch sử git.
- Không ghi mật khẩu, khoá API vào ghi chú: Eve đọc ghi chú làm ngữ cảnh và gửi cho Model.
