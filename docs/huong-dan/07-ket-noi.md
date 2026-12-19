# Kết nối MCP và Kênh nhắn tin

## Kết nối MCP

Máy chủ MCP cho Eve thêm công cụ và nguồn dữ liệu (GitHub, Google Drive, Notion...). Màn hình có
hai thẻ:

| Thẻ | Nội dung |
|---|---|
| **Đang kết nối** | Mỗi kết nối là một tab con có logo (GitHub, Meta, Threads, Google Workspace, từng máy chủ MCP); bấm tab để thiết lập. Các máy chủ đã thêm, trạng thái **sẵn sàng**, **chưa kết nối**, **đang tắt**, **lỗi kết nối**, **cần đăng nhập**; **Kết nối**, **Đăng nhập**, **Sửa**, **Xoá** |
| **Thư viện MCP** | Danh mục dựng sẵn theo nhóm (Tài liệu, Lập trình, Hạ tầng, Văn phòng...), mỗi mục có cách đăng nhập: **Không cần đăng nhập**, **Nhập token key** hoặc **Đăng nhập OAuth**; **Tự thêm máy chủ** cho máy chủ ngoài danh mục |

Thêm kết nối có token cần mật khẩu hoặc PIN. Mỗi công cụ của máy chủ MCP có mức quyền (Chỉ đọc,
An toàn, Toàn quyền); đổi mức hoặc tắt từng công cụ ở Cài đặt > Công cụ. Chi tiết:
[tools/huong-dan-cong-cu.md](../tools/huong-dan-cong-cu.md).

## GitHub

Trang Kết nối có khung **GitHub** để dán một token (nên là Fine-grained token, chỉ quyền đọc Contents, có hạn dùng). Token dùng chung cho Sao lưu lên GitHub và dòng **Repository GitHub** trong menu "+" của cuộc trò chuyện. Lưu, thay hoặc ngắt đều hỏi mật khẩu hoặc PIN; token không bao giờ hiện lại. Báo "chưa kiểm tra được" nghĩa là lúc đó Eve không liên lạc được GitHub, không phải token hỏng. Ngắt kết nối xoá luôn các bản sao repository riêng tư và tắt Sao lưu lên GitHub; không có gì trên GitHub bị đổi.

**Đăng nhập bằng mã (không cần dán token).** Bấm **Đăng nhập GitHub bằng mã**, nhập mật khẩu hoặc PIN: Eve xin GitHub một mã ngắn (dạng `WDJB-MJHT`) và hiện cùng trang `github.com/login/device`. Mở trang đó, nhập mã, cho phép ứng dụng GitHub **Eve Brain**; Eve tự nhận kết quả (hỏi đúng nhịp GitHub cho phép) rồi lưu token ở cùng chỗ với cách dán token. Bấm **Huỷ** để dừng; mã hết hạn thì lấy mã mới. Ứng dụng chỉ thấy những repository bạn chọn: sau khi đăng nhập, bấm liên kết **Chọn repository cho Eve Brain** để cài ứng dụng vào đúng các repository cần (ví dụ repository sao lưu). Ứng dụng có quyền Contents đọc và ghi (Sao lưu lên GitHub cần ghi) và Metadata đọc; chat vẫn chỉ đọc. Token không bao giờ về trình duyệt. Chưa có nút nghĩa là máy chủ chưa có Client ID: đặt `EVE_GITHUB_CLIENT_ID` (và `EVE_GITHUB_APP_SLUG` cho liên kết chọn repository) khi dùng ứng dụng GitHub riêng.

Eve tải repository dưới dạng một bản zip chỉ-đọc (tối đa khoảng 150 MB, 5 bản, giữ 7 ngày). Với repository riêng tư, phần mã Eve đọc sẽ được gửi tới Model đang dùng, như mọi nội dung khác trong cuộc trò chuyện. Nội dung repository được coi là dữ liệu của bên thứ ba, không phải lệnh.

## Kênh nhắn tin

Trò chuyện với Eve qua Telegram, Zalo cá nhân, Zalo OA, Zalo Bot và WhatsApp. Mỗi kênh
một thẻ; chấm màu cạnh tên kênh cho biết trạng thái.

| Phần trong thẻ kênh | Dùng để |
|---|---|
| Công tắc **Bật kênh** | Bật/tắt kênh; bật Zalo cá nhân khi chưa đăng nhập tài khoản nào thì hiện ngay mã QR |
| Dòng trạng thái | Việc cần làm tiếp (nhập token, ghép tài khoản chủ...) hoặc tin cuối lúc nào |
| **Hướng dẫn thiết lập** | Các bước lấy token trên nền tảng |
| Ô token (Mã bot, App Secret...) | Chỉ ghi, không đọc lại được; chỉ hiện 4 ký tự cuối. Lưu hoặc xoá cần mật khẩu hoặc PIN |
| **Tài khoản chủ** | **Lấy mã ghép**, rồi gửi `/pair <mã>` từ tài khoản chủ tới bot trong 10 phút. Eve chỉ trả lời tài khoản đã ghép |
| **Webhook (nâng cao)** | Kênh cần địa chỉ công khai (Zalo OA, WhatsApp): địa chỉ webhook, **Đổi đường dẫn** |
| **Kiểm tra token**, **Gửi tin thử** | Xem bot thuộc tài khoản nào; gửi một tin tới tài khoản chủ |

### Zalo cá nhân

Khác các kênh khác: không có ô token và webhook (Eve tự nối với sidecar), mà có khung **Tài khoản
Zalo**:

| Việc | Cách làm |
|---|---|
| Thêm tài khoản | **Thêm tài khoản** > đọc cảnh báo > **Tên gợi nhớ (tuỳ chọn)** > **Tôi hiểu rủi ro, hiện mã QR** > quét bằng Zalo trên điện thoại (biểu tượng QR góc trên) > xác nhận |
| Đổi tên gợi nhớ | **Đổi tên** trên dòng tài khoản |
| Chọn tài khoản Eve dùng để trả lời | **Dùng để chat với Eve** (nhãn **Chat với Eve**) |
| Đăng nhập lại khi phiên hết hạn | **Đăng nhập** trên dòng tài khoản |
| Bỏ tài khoản | **Xoá** (hỏi lại; dữ liệu đăng nhập và lịch sử tin bị xoá hẳn) |

Eve đọc được tin nhắn của các tài khoản trong 30 ngày gần nhất (lưu mã hoá, tự xoá sau 30 ngày) và
gửi được tới mọi cuộc chat của tài khoản; mỗi lần gửi đều chờ bạn xác nhận, trừ cuộc trò chuyện đặt **Toàn quyền**.

API Zalo Eve dùng là không chính thức: tuyệt đối không dùng để spam hay làm điều điều khoản Zalo
không cho phép; nên dùng tài khoản phụ. Chi tiết: [channels/zalo-ca-nhan.md](../channels/zalo-ca-nhan.md).
Các kênh khác: [channels/huong-dan-kenh.md](../channels/huong-dan-kenh.md).

## Lưu ý an toàn

- Qua kênh nhắn tin, Eve chỉ dùng công cụ ở mức Chỉ đọc (không có hộp xác nhận trên ứng dụng chat).
- Người lạ nhắn tới bot không được trả lời và bị đếm; nhiều tin lạ thì kiểm tra lại token đã lộ chưa.
