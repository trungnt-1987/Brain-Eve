# Eve cho Windows 10 và 11

> **Trạng thái:** đang phát triển, chưa phát hành. Tài liệu này mô tả bản đang thử, sẽ bổ sung chỗ tải
> khi kênh phát hành được chốt. Thiết kế: [ADR 0027](../adr/0027-eve-cho-windows.md). ISO/IEC 27001:2022:
> A.5.15 (kiểm soát truy cập), A.8.9 (quản lý cấu hình), A.8.13 (sao lưu), A.8.32 (quản lý thay đổi).

Eve chạy như một phần mềm Windows: có cửa sổ riêng, biểu tượng ở khay cạnh đồng hồ và thông báo của
Windows. Không cần Docker hay WSL, không mở trong trình duyệt.

## 1. Điều kiện của máy

| Hạng mục | Yêu cầu |
|---|---|
| Hệ điều hành | Windows 10 bản 22H2 hoặc Windows 11, 64 bit (x64). Windows Server và máy ARM chưa hỗ trợ |
| RAM | Tối thiểu 8 GB. Từ 16 GB thì dùng được mức Mạnh |
| Đĩa trống | Khoảng 1,5 GB cho phần mềm, thêm chỗ cho dữ liệu |
| WebView2 | Có sẵn trong Windows 11 và Windows 10 đã cập nhật |
| Mạng | Cần Internet để dùng Models trực tuyến. Dùng Ollama trên máy thì không cần |

## 2. Lần mở đầu

Eve hỏi ba bước, bước nào cũng đổi lại được sau này:

1. Tên gọi và múi giờ.
2. Kết nối một Model: API key, Claude Code hoặc Ollama trên máy. Bấm **Để sau** thì vào Eve ngay.
3. Có chạy cùng Windows không, bấm nút đóng thì thu xuống khay hay thoát hẳn.

## 3. Khoá Eve

Mặc định ai mở được tài khoản Windows thì mở được Eve. Muốn thêm một lớp: bấm nút khoá, Eve đề nghị
đặt **mã PIN 6 số** kèm **mật khẩu Eve**. Từ đó Eve khoá mỗi lần mở lên, khi bấm nút khoá
hoặc khi Windows khoá màn hình. Các việc nhạy cảm cũng hỏi lại mã PIN hoặc mật khẩu.

Hãy giữ mật khẩu Eve ở nơi an toàn: quên cả mã PIN lẫn mật khẩu thì không mở được dữ liệu từ trong Eve.
Phải đặt mật khẩu trước khi bật **Truy cập từ xa**. Trên chính máy này, Eve chỉ mở bằng cửa sổ
Eve Brain, trình duyệt không đăng nhập được. Từ thiết bị khác thì đăng nhập bằng mật khẩu qua Truy cập từ xa.

## 4. Cài đặt riêng của Windows

**Cài đặt hệ thống > Eve trên Windows:**

| Mục | Ý nghĩa |
|---|---|
| Chạy cùng Windows | Mặc định tắt. Nhắc hẹn, Chatbot và việc định kỳ chỉ hoạt động khi Eve đang chạy |
| Đóng cửa sổ thì thu xuống khay | Tắt thì nút X thoát hẳn Eve |
| Khoá Eve khi Windows khoá màn hình | Cần đặt mã PIN trước |
| Mức dùng máy | Tiết kiệm: tối đa 1 GB RAM. Cân bằng: tối đa 2 GB. Mạnh: tối đa 4 GB |
| Thư mục dữ liệu, Nhật ký hoạt động | Mở bằng File Explorer |

## 5. Dữ liệu

Mọi dữ liệu nằm ở `C:\Users\<tên>\Eve Brain`. Chỉ tài khoản đó, quản trị viên của máy và Windows mở được.

| Việc | Cách làm |
|---|---|
| Sao lưu | Màn hình **Sao lưu** trong Eve, như bản trên máy chủ. Trước khi nâng cấp, Eve tự sao lưu |
| Chuyển sang máy khác | Tạo bản sao lưu kèm **Tệp khoá khôi phục**, cài Eve ở máy mới rồi khôi phục |
| Gỡ Eve | **Settings > Apps > Installed apps > Eve Brain > Uninstall**. Thư mục dữ liệu được giữ lại, muốn xoá hết thì tự xoá thư mục |

Không đặt thư mục này trong OneDrive hay phần mềm đồng bộ khác: tệp dữ liệu đang mở có thể hỏng.

Máy tắt giữa lúc đang khôi phục bản sao lưu thì lần mở sau Eve tự làm tiếp. Tên tệp và thư mục theo quy
tắc của Windows: không kết thúc bằng dấu chấm, không dùng các tên `CON`, `NUL`, `COM1`...

Tệp người khác gửi tới Eve cần được cẩn thận như tệp đính kèm trong thư: chỉ mở khi biết người gửi.

## 6. Khi Eve không mở được

Eve tự khởi động lại phần lõi tối đa ba lần. Vẫn lỗi thì cửa sổ nêu lý do kèm các nút:

| Nút | Khi nào dùng |
|---|---|
| Thử lại | Sau khi đã xử lý lý do trên màn hình, ví dụ đĩa đầy |
| Khôi phục bản sao lưu | Dữ liệu hỏng. Eve dùng bản sao lưu tốt gần nhất, dữ liệu đang có được cất riêng |
| Mở thư mục dữ liệu | Màn hình báo thiếu khoá: chép **Tệp khoá khôi phục** (`eve-tep-khoa-khoi-phuc-….json`) vào thư mục này rồi bấm Khôi phục bản sao lưu. Dùng xong Eve cất tệp này vào thư mục `keys` |
| Mở nhật ký | Gửi kèm khi báo lỗi. Nhật ký không chứa mật khẩu và API key |

## 7. Khác với bản trên máy chủ

- **Chưa chạy script của kỹ năng do người khác viết.** Bản sau mới có.
- Máy tắt hoặc ngủ thì Eve cũng dừng. Chatbot cần trực cả ngày nên đặt trên máy chủ.
- Cập nhật đi theo kênh phát hành của Windows, không dùng nút **Cập nhật ngay**.
- **Zalo cá nhân** mặc định tắt. Đây là kết nối chưa chính thức: Zalo có thể khoá tài khoản, chỉ nên
  dùng tài khoản phụ.
