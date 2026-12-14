# Cài đặt

Mở bằng thanh bên > **Cài đặt hệ thống**, hoặc menu tài khoản > **Cài đặt chung**. Mỗi mục có địa
chỉ riêng (ví dụ `/settings/backup`), nên đánh dấu trang được.

## Cài đặt chung

| Mục | Có gì | Lưu ở đâu |
|---|---|---|
| **Hiển thị** | **Chế độ màu** (Sáng, Tối, Hệ thống, Theo giờ), **Bảng màu** (6 bảng), **Cỡ chữ**, **Ngôn ngữ**, **Định dạng ngày**, **Định dạng giờ**, **Múi giờ** | Mỗi dòng ghi rõ "Trình duyệt này" hay "Mọi thiết bị" |
| **Thông báo** | Bật thông báo đẩy trên trình duyệt hoặc điện thoại, **Gửi thử**; **Bộ lọc thông báo** (mức báo từng nhóm, luật riêng, thay đổi gần đây, thống kê 7 ngày) | Thông báo đẩy: từng trình duyệt; bộ lọc: máy chủ |
| **Giọng nói** | **Nói thành chữ**: bật/tắt ChatGPT, OpenAI, Groq, Gemini (Eve thử từ trên xuống, chỉ dịch vụ đã kết nối ở Models AI), **Ngôn ngữ khi nói**, **Sửa câu sau khi nghe** (Model chạy nền thêm dấu câu). **Đọc to**: **Giọng đọc** (giọng của trình duyệt, FPT.AI cần **Khoá API FPT.AI**, Piper chạy trong máy chủ), giọng, **Tốc độ đọc**, **Tự đọc câu trả lời mới**, **Nghe thử** | Máy chủ (tên giọng trình duyệt có trên từng thiết bị) |
| **Tạo ảnh** | Tài khoản ChatGPT dùng để tạo ảnh (đã đăng nhập hay chưa), số ảnh đã tạo hôm nay, **Số ảnh mỗi ngày** (mỗi bộ não, 0 là tắt, mặc định 30), **Chất lượng mặc định** (Thấp, Vừa, Cao) | Máy chủ |
| **Tài khoản và bảo mật** | Ảnh đại diện và tên hiển thị (**Sửa thông tin**), **Đổi mật khẩu** (cần mật khẩu hiện tại; thêm mã 6 số nếu đã bật xác thực 2 lớp), **Xác thực 2 lớp** (bật bằng mật khẩu và mã QR, nhận 10 mã khôi phục; tắt cần mật khẩu và mã hiện tại hoặc mã khôi phục; tạo bộ mã khôi phục mới), **Đăng xuất**; **Tự động khoá** (thời gian không dùng thì khoá; tắt cần mã xác thực); **PIN mở khoá nhanh** (6 số, dùng chung mọi thiết bị); **Thiết bị đang đăng nhập** (đăng xuất từ xa); **Khoá khôi phục sao lưu** (xem mã, tải lại tệp: cần mật khẩu và mã 6 số); **Nhật ký bảo mật** | Máy chủ |
| **Phím tắt** | Danh sách phím theo màn hình (cũng mở bằng `?`) | |

Ở mọi chỗ trong tài liệu ghi "cần mã xác thực" hay "mã 6 số": khi tài khoản chưa bật xác thực 2 lớp, Eve hỏi **mật khẩu hoặc PIN** thay cho mã đó (v0.0.3 Đợt 5, ADR 0020).

## Hệ thống

| Mục | Có gì |
|---|---|
| **Bộ não** | Tạo, đổi tên, sắp xếp, **Đặt mặc định**, **Tạm dừng** / **Chạy lại**, **Xuất** (**Chỉ tri thức (.zip)** hoặc **Toàn bộ (.eve-brain, mã hoá)**: cần mật khẩu tệp và mã xác thực, tệp tự xoá khỏi máy chủ sau 30 phút), nhập, **Xoá** (vào Thùng rác 30 ngày) |
| **Models AI** | Model chính (MAIN) và Model dự phòng theo **Thứ tự dùng**, khoá API, đăng nhập gói (Claude, ChatGPT), Ollama, Model cho việc nền. Xem [models/huong-dan-models.md](../models/huong-dan-models.md) |
| **Công cụ** | Mọi công cụ Eve được dùng: mức quyền (Chỉ đọc, An toàn, Toàn quyền), bật/tắt từng công cụ, plugin trên máy chủ. Xem [tools/huong-dan-cong-cu.md](../tools/huong-dan-cong-cu.md) |
| **Sao lưu** | Trạng thái, sao lưu lên Google Drive / OneDrive bằng link và mã ngắn, Tệp khoá khôi phục, mã hoá, lịch tự động, khôi phục (có quay lại), đồng bộ GitHub 2 chiều, các bản sao lưu đã có. Xem [13-sao-luu.md](13-sao-luu.md) và [ops/sao-luu-khoi-phuc.md](../ops/sao-luu-khoi-phuc.md) |
| **Cập nhật** | Bản đang chạy; khung **Kiểm tra bản mới** có nút **Kiểm tra lại** và **Cập nhật ngay** (bấm là chạy); khi có bản mới, khung **Có gì mới** kèm điều cần biết trước khi cập nhật (cập nhật xong thì tự ẩn); quay lại bản trước; **Lịch sử phiên bản** dạng dòng thời gian (bản mới, bản đang dùng); cuối trang là nhật ký cập nhật trên máy. Xem [ops/trinh-cap-nhat.md](../ops/trinh-cap-nhat.md) |

## Mức dùng

**Cài đặt > Mức dùng** cho biết số token và số lượt trả lời theo ngày, tháng, năm, xem được theo Model, nhà cung cấp, trợ lý và cuộc trò chuyện. Chỉ đếm token; Eve không tính tiền. Trả lời của chatbot khách, việc nền và tạo ảnh được đếm riêng theo nguồn (tên Model có thể để trống với ảnh).

## Việc hay làm

| Việc | Cách làm |
|---|---|
| Đặt PIN để mở khoá nhanh | Tài khoản và bảo mật > **PIN mở khoá nhanh** > nhập 6 số |
| Bật hoặc tắt xác thực 2 lớp (tuỳ chọn, tuỳ nhu cầu; đều cần mật khẩu, tắt thì thêm mã 6 số hoặc mã khôi phục) | Tài khoản và bảo mật > **Xác thực 2 lớp** > **Bật xác thực 2 lớp** > nhập mật khẩu > quét mã QR bằng ứng dụng xác thực > nhập mã 6 số > chép 10 mã khôi phục ra chỗ an toàn |
| Quên mật khẩu (còn mã khôi phục; có hay không bật xác thực 2 lớp) | Màn hình đăng nhập > **Quên mật khẩu?** > nhập tên đăng nhập, **một mã khôi phục** (dùng một lần) và mật khẩu mới hai lần > **Đặt mật khẩu mới**. Mọi thiết bị đang đăng nhập bị đăng xuất, chủ nhận thông báo, nếu đang bật xác thực 2 lớp thì lần đăng nhập sau vẫn cần mã 6 số hoặc mã khôi phục khác, còn đang tắt thì mật khẩu mới là đủ. Sai nhiều lần thì bị tạm khoá. Hết mã khôi phục hoặc chưa từng tạo bộ mã (Xác thực 2 lớp > **Tạo bộ mã khôi phục mới**, dùng được cả khi chưa bật xác thực 2 lớp): quản trị máy chủ chạy `docker compose run --rm eve-server eve owner reset-password <tên>` |
| Mất điện thoại có ứng dụng xác thực | Đăng nhập, ở ô mã nhập một **mã khôi phục** (mỗi mã dùng một lần); vào Xác thực 2 lớp tắt rồi bật lại với điện thoại mới. Mất cả mã khôi phục: quản trị máy chủ chạy `docker compose exec eve-server eve owner reset-totp <tên> --off` |
| Đăng xuất một máy bị mất | Tài khoản và bảo mật > **Thiết bị đang đăng nhập** > đăng xuất máy đó; rồi đổi mật khẩu |
| Xem ai đã làm gì | Tài khoản và bảo mật > **Nhật ký bảo mật** (đăng nhập, đổi khoá, bật kênh, thêm tài khoản Zalo...) |
| Đưa Eve sang máy mới | Máy mới: **Thiết lập lần đầu** > **Khôi phục từ bản sao lưu** (xem [13-sao-luu.md](13-sao-luu.md)) |
| Dùng giọng FPT.AI | Đăng ký ở console.fpt.ai, tạo khoá API > Giọng nói > **Khoá API FPT.AI** > dán > **Lưu khoá** > **Giọng đọc**: FPT.AI > chọn giọng > **Nghe thử**. Gói miễn phí đọc 100.000 ký tự mỗi tháng |
| Đổi giao diện tối theo giờ | Hiển thị > **Chế độ màu** > Theo giờ > **Sáng từ**, **Tối từ** |

## Lưu ý an toàn

- Chỉ tắt **Tự động khoá** trên máy riêng; quản trị có thể cấm tắt bằng `EVE_SESSION_ALLOW_NO_LOCK=false`.
- Tệp xuất **Toàn bộ** chứa khoá của bộ não (đã mã hoá bằng mật khẩu tệp): cất nơi an toàn, không
  gửi qua chat hay email.
