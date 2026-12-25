# Sao lưu, khôi phục và đồng bộ GitHub

Mở bằng **Cài đặt hệ thống > Sao lưu** (`/settings/backup`). Chỉ tài khoản chủ thấy màn hình này.
Phần cài đặt trên máy chủ (thư mục sao lưu, ứng dụng Google và Microsoft) xem ở
[ops/sao-luu-khoi-phuc.md](../ops/sao-luu-khoi-phuc.md).

## Màn hình Sao lưu có gì

| Khung | Có gì |
|---|---|
| Trạng thái | Lần sao lưu gần nhất, lần chạy tiếp theo, lần kiểm tra khôi phục gần nhất; nút **Sao lưu ngay** và **Kiểm tra khôi phục** |
| **Sao lưu lên đám mây** | **Tệp khoá khôi phục**, Google Drive (đích chính), OneDrive (đích dự phòng), Synology (đang phát triển), **Mã hoá bản sao lưu trên đám mây**, **Lịch sao lưu tự động** |
| **Đồng bộ với GitHub (2 chiều)** | Đồng bộ ghi chú của mọi bộ não với một repository GitHub riêng tư |
| **Các bản sao lưu** | Bản trên máy chủ: **Khôi phục**, **Tải về** |

## Sao lưu lên đám mây lần đầu

Làm theo thứ tự, mỗi bước xong mới sang bước sau.

1. **Tải Tệp khoá khôi phục**: nhập mật khẩu (hoặc PIN) và mã 6 số, trình duyệt tải về tệp
   `eve-tep-khoa-khoi-phuc-<ngày>.json`. Cất tệp ngoại tuyến (USB, trình quản lý mật khẩu), không gửi
   qua chat hay email: ai có tệp này và bản sao lưu đều đọc được toàn bộ dữ liệu.
2. **Nhập lại mã khôi phục**: chép mã trong tệp (dòng `code`, dạng `XXXXX-XXXXX-…`, 6 nhóm) vào ô rồi
   bấm **Xác nhận**. Có thể chép mã này ra giấy để dự phòng.
3. Google Drive: sửa **Tên thư mục trên Google Drive** nếu muốn (mặc định `Eve Brain Backup`), bấm
   **Kết nối**, nhập mã 6 số. Eve hiện một link, mã QR và **Mã ngắn**: mở link trên điện thoại hoặc máy
   tính, đăng nhập Google, nhập mã ngắn, cho phép. Màn hình tự chuyển sang **Đã kết nối**.
4. OneDrive (tuỳ chọn, làm đích dự phòng; dòng này chỉ hiện khi máy chủ đã có ứng dụng OneDrive): **Kết nối** như trên. Bản sao lưu nằm trong thư mục ứng
   dụng `Apps/<tên ứng dụng>` của OneDrive.
5. **Lịch sao lưu tự động**: chọn **Giờ sao lưu**, bật công tắc. Từ đó Eve tự sao lưu mỗi ngày rồi gửi
   lên các đám mây đã kết nối; máy tắt đúng giờ thì chạy bù một lần khi bật lại.

Nút **Mở thư mục** mở thư mục sao lưu trên Google Drive. Eve chỉ thấy các tệp do chính Eve tạo
(Google `drive.file`, OneDrive thư mục ứng dụng), không đọc được tệp khác trong tài khoản.

Nếu một dòng ghi "Bản Eve trên máy chủ này chưa có ứng dụng …", người quản trị máy chủ cần đặt
client ID (xem tài liệu vận hành ở trên).

## Mã hoá

Mặc định **Bật**: bản sao lưu được mã hoá bằng mã trong Tệp khoá khôi phục trước khi rời máy chủ,
dịch vụ đám mây không đọc được. **Tắt mã hoá** cần mã 6 số và tích ô "Tôi hiểu rủi ro"; việc tắt được
ghi vào Nhật ký bảo mật. Bản đã gửi trước đó giữ nguyên.

## Xem lại hoặc tải lại khoá khôi phục

**Cài đặt > Tài khoản và bảo mật > Khoá khôi phục sao lưu** (hoặc khung Tệp khoá khôi phục trên màn
Sao lưu): **Xem mã khôi phục** hoặc **Tải lại Tệp khoá khôi phục**, mỗi lần cần mật khẩu (hoặc PIN)
và mã 6 số. Sau khi tạo bộ não mới, tải lại tệp để tệp có khoá của bộ não đó (màn Sao lưu nhắc khi
cần).

## Khôi phục khi Eve đang chạy

1. Chọn bản: trong **Các bản sao lưu** (bản trên máy chủ) hoặc bấm **Xem bản trên đám mây** ở dòng
   Google Drive / OneDrive.
2. Bấm **Khôi phục** ở bản cần lấy lại, nhập mã 6 số. Chỉ khi bản sao lưu đến từ máy khác mới cần chọn
   thêm Tệp khoá khôi phục của máy đó.
3. Bấm **Khôi phục và khởi động lại**. Eve khởi động lại (thường dưới 1 phút) với dữ liệu của bản đã
   chọn; mọi thiết bị phải đăng nhập lại.

Dữ liệu ngay trước khi khôi phục được giữ lại. Trong 7 ngày, đầu màn Sao lưu có dòng **Đã khôi phục
bản …** với nút **Quay lại dữ liệu trước khi khôi phục** (cần mã 6 số): Eve khởi động lại và đưa dữ
liệu về như trước, mọi thay đổi từ sau khi khôi phục sẽ mất.

## Khôi phục trên máy mới

Dùng khi chuyển Eve sang máy chủ khác hoặc máy cũ hỏng. Cần **mã thiết lập** của máy mới (do người cài
Eve đưa) và **Tệp khoá khôi phục** của Eve cũ.

1. Mở Eve mới trên trình duyệt. Ở màn **Thiết lập lần đầu**, bấm **Khôi phục từ bản sao lưu**.
2. Nhập **Mã thiết lập**, chọn **Tệp khoá khôi phục**, chọn bản sao lưu nằm ở đâu: Google Drive,
   OneDrive, hoặc thư mục sao lưu của máy chủ (khi đã chép tệp `eve-backup-….tar.gz` vào đó), bấm
   **Tiếp tục**.
3. Với Google Drive / OneDrive: quét mã QR hoặc mở link, đăng nhập đúng tài khoản đã dùng để sao lưu,
   nhập mã ngắn. Chọn **Thư mục chứa bản sao lưu**, bấm **Xem các bản sao lưu**.
4. Chọn một bản, bấm **Khôi phục**. Eve khởi động lại với dữ liệu cũ rồi tự chuyển sang trang đăng
   nhập: đăng nhập bằng tài khoản của Eve cũ.

Sau khi khôi phục trên máy mới, vào màn Sao lưu kết nối lại Google Drive / OneDrive (đăng nhập đám mây
không đi theo bản sao lưu).

## Đồng bộ với GitHub (2 chiều)

Đồng bộ ghi chú của mọi bộ não với **một repository GitHub riêng tư**, cả hai chiều: thay đổi trên máy
này đi lên, thay đổi từ máy khác đi xuống. Dùng để có bản ngoài máy chủ và để nhiều máy (máy nhà, VPS)
dùng chung dữ liệu. Chỉ tệp chữ được đồng bộ; ảnh tuỳ chọn; video, âm thanh, PDF không bao giờ.

**Dữ liệu hội thoại không bao giờ lên GitHub** (từ v0.1.32): nhật ký trò chuyện `memory/conversations/`, ảnh gửi trong chat
`attachments/<năm-tháng>/`, `zalo-media/`; của Chatbot là `ghi-chep/`, `anh-video/`, `da-xac-nhan.md` cùng mọi thứ bot đã học
(`memory/learned/bots/`). Các
phần này chỉ nằm trên máy chủ và trong bản sao lưu.

Các bản trước v0.1.32 có đưa một số tệp loại này lên repository. Lần đồng bộ đầu tiên sau khi cập nhật sẽ gỡ chúng khỏi repository và
ghi rõ số tệp đã gỡ. **Lịch sử commit cũ trên GitHub vẫn còn bản cũ:** muốn xoá hẳn thì tạo repository mới, đổi địa chỉ ở đây, đồng bộ
xong thì xoá repository cũ. Nhiều máy dùng chung một repository thì tắt **Tự đồng bộ** ở mọi máy, cập nhật hết các máy lên
v0.1.32 rồi mới bật lại; máy còn bản cũ có thể xoá các tệp này ở máy đó khi thấy chúng bị gỡ.

1. Tạo repository mới trên github.com, chọn **Private** (bắt buộc: Eve chỉ nhận github.com và từ
   chối repository công khai).
2. Tạo **Fine-grained token** chỉ cho repository đó, quyền **Contents: Read and write**.
3. Dán địa chỉ repository và token, bấm **Lưu cấu hình**, **Kiểm tra kết nối**, rồi **Đồng bộ ngay**.
   Bật **Tự đồng bộ mỗi** N giờ nếu muốn.

Khi hai máy cùng sửa một tệp, bản sửa mới hơn được giữ; bản kia lưu thành tệp `.conflict-…` để xem
và gộp tay. Một máy xoá, một máy sửa thì giữ bản sửa. Bộ não mới ở máy khác được tạo ngay ở lượt sau;
bộ não bị xoá ở máy khác được đưa vào Thùng rác (khôi phục được). Vì vậy chỉ cấp quyền ghi repository
cho máy của chính bạn. Đồng bộ lỗi 2 lần liên tiếp thì chuông báo.
Bộ não mở từ thư mục có sẵn trên máy chủ không được đồng bộ. Đồng bộ GitHub không thay cho sao lưu:
nó không chứa cơ sở dữ liệu chung (tài khoản, trò chuyện) và khoá.

## Lưu ý an toàn

- Tệp khoá khôi phục, mã khôi phục và tệp tải về từ **Các bản sao lưu** (chưa mã hoá) đều đọc được
  toàn bộ dữ liệu: cất nơi an toàn, xoá khi không cần.
- Ngắt kết nối đám mây (cần mã 6 số) chỉ xoá đăng nhập trên máy này; thư mục và các bản trên đám mây
  giữ nguyên.
- Mọi thao tác kết nối, ngắt, tải khoá, tắt mã hoá, khôi phục đều vào **Nhật ký bảo mật**.
