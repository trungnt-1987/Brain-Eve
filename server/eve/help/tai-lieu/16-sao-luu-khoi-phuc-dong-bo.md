# 16. Sao lưu, khôi phục và đồng bộ GitHub

Cách bảo vệ dữ liệu Eve: sao lưu trên máy, sao lưu lên Google Drive, Tệp khoá khôi phục, mã hoá, lịch tự động, khôi phục khi Eve đang chạy hoặc trên máy mới, đồng bộ ghi chú với GitHub. Phiên bản áp dụng: v0.1.34. Từ khoá: sao lưu, backup, Sao lưu ngay, Kiểm tra khôi phục, Tệp khoá khôi phục, Google Drive, OneDrive, mã hoá, khôi phục, máy mới, Đồng bộ với GitHub, Client ID.

## Khái niệm

### Eve sao lưu những gì và nên sao lưu thế nào?
Từ khoá: sao lưu gồm gì, 3-2-1, bản sao lưu, volumes backups, giữ bao nhiêu bản, mất máy chủ.
Một bản sao lưu là tệp eve-backup-<thời điểm>.tar.gz gồm cơ sở dữ liệu, toàn bộ ghi chú Second Brain kèm lịch sử git, hồ sơ người dùng và tệp cải tiến, kèm tệp kiểm tra toàn vẹn. Khoá chủ (master.key) không nằm trong bản sao lưu để ai lấy được bản sao cũng không đọc được bí mật. Nguyên tắc nên theo: giữ dữ liệu gốc, một bản trên máy chủ và một bản ngoài máy chủ (đám mây hoặc GitHub). Bản trên máy chủ giữ 10 bản mới nhất mặc định. Nếu máy chủ hỏng mà chưa có bản ngoài máy thì có thể mất tất cả.

### Màn Sao lưu có những khung nào?
Từ khoá: màn Sao lưu, Cài đặt Hệ thống Sao lưu, Sao lưu ngay, Kiểm tra khôi phục, Các bản sao lưu, Lịch sao lưu tự động.
Cài đặt > Hệ thống > Sao lưu (chỉ chủ sở hữu): khung Trạng thái (lần sao lưu gần nhất, lần chạy tiếp theo, lần kiểm tra khôi phục; nút Sao lưu ngay và Kiểm tra khôi phục), khung Sao lưu lên đám mây (Tệp khoá khôi phục, Google Drive là đích chính, OneDrive là đích dự phòng nếu có, Mã hoá bản sao lưu trên đám mây, Lịch sao lưu tự động), khung Đồng bộ với GitHub (2 chiều) và khung Các bản sao lưu trên máy chủ (Khôi phục, Tải về). Ô "Lần chạy tiếp theo" chỉ hiện giờ khi có lịch: Lịch sao lưu tự động đang bật, hoặc Eve thấy lịch eve-backup.timer của máy chủ. Nếu người dùng sao lưu bằng tay (chưa bật lịch), ô ghi "Chưa bật" kèm gợi ý bật lịch hoặc bấm Sao lưu ngay, không hứa lần chạy nào và không cảnh báo gì; dòng cảnh báo "chưa có bản sao lưu mới trong 26 giờ qua" chỉ hiện khi đã có lịch (của Eve hoặc eve-backup.timer của máy chủ) mà lịch đó không chạy. Nút Kiểm tra khôi phục thử khôi phục bản mới nhất trên máy vào thư mục tạm; nó kiểm tra bản local mới nhất, chưa phải bản trên đám mây.

## Sao lưu lên đám mây

### Chuẩn bị gì để sao lưu lên Google Drive?
Từ khoá: Google Drive, Client ID, Client secret, Google Cloud, OAuth client, TVs and Limited Input devices, drive.file, invalid_client, ứng dụng Google.
Eve cần một ứng dụng Google (OAuth client) để xin quyền. Eve không kèm sẵn ứng dụng dùng chung: mỗi người cài Eve tự tạo trong Google Cloud Console: tạo project, bật Drive API, cấu hình Google Auth Platform (External, đưa lên In production, chỉ scope drive.file là loại không nhạy cảm), rồi tạo OAuth client loại "TVs and Limited Input devices". Sau đó dán Client ID và Client secret ngay trên màn Sao lưu (dòng Google Drive > Nhập Client ID và Client secret; nhập mật khẩu hoặc PIN để lưu; Client secret chỉ ghi vào, không hiện lại; chưa kết nối Google Drive thì có thể xoá để nhập lại), không phải sửa tệp .env. Máy chủ mà người quản trị đã đặt sẵn EVE_CLOUD_GOOGLE_CLIENT_ID và EVE_CLOUD_GOOGLE_CLIENT_SECRET trong .env thì vẫn chạy và giá trị nhập trên màn Sao lưu được ưu tiên. Secret là bí mật: không dán vào chat, không đưa lên kho mã. Nếu dán sai secret, Google báo invalid_client; từ v0.1.0 Eve báo ngay thẻ Google Drive "Client secret Google không đúng (hoặc Client ID sai)" (ngắt kết nối, nhập lại rồi kết nối lại) thay vì thử lại hàng phút rồi mới báo "copy failed".

### Các bước sao lưu lên Google Drive lần đầu?
Từ khoá: sao lưu đám mây lần đầu, Tải Tệp khoá khôi phục, Nhập lại mã khôi phục, Kết nối Google Drive, Mã ngắn, Lịch sao lưu tự động.
Làm lần lượt: (1) Tải Tệp khoá khôi phục (nhập mật khẩu hoặc PIN, thêm mã 6 số khi đã bật xác thực 2 lớp, tải eve-tep-khoa-khoi-phuc-<ngày>.json) và cất ngoại tuyến (USB, trình quản lý mật khẩu), không gửi qua chat hay email. (2) Nhập lại mã khôi phục trong tệp (dạng XXXXX-XXXXX-…, 6 nhóm) rồi Xác nhận. (3) Google Drive: sửa Tên thư mục (mặc định Eve Brain Backup), bấm Kết nối, nhập mã 6 số; Eve hiện link, mã QR và Mã ngắn: mở trên điện thoại hoặc máy tính, đăng nhập Google, nhập mã ngắn, cho phép. (4) Bật Lịch sao lưu tự động và chọn giờ; máy tắt đúng giờ thì chạy bù khi bật lại. Eve chỉ thấy các tệp do chính Eve tạo.

### OneDrive và Synology có dùng được không?
Từ khoá: OneDrive, Synology, đích dự phòng, chưa kiểm thử, ẩn OneDrive, Microsoft client ID.
Hiện chưa nên dựa vào hai đích này. OneDrive: code có sẵn nhưng dòng OneDrive chỉ hiện khi máy chủ có ứng dụng Microsoft (Client ID) và chưa được thử nghiệm thật trong giai đoạn phát triển; v0.1.0 vẫn giữ OneDrive ẩn. Synology: ghi là "Đang phát triển", chưa kiểm thử. Khuyến nghị thực tế: dùng Google Drive làm đích ngoài máy chủ, kết hợp đồng bộ GitHub riêng tư nếu muốn thêm bản nữa. Không hứa ngày cho OneDrive hoặc Synology.

### Mã hoá bản sao lưu là gì, tắt được không?
Từ khoá: mã hoá sao lưu, Tệp khoá khôi phục, mất tệp khoá, tắt mã hoá, Tôi hiểu rủi ro, Google không đọc được.
Mặc định bật: bản sao lưu được mã hoá bằng mã trong Tệp khoá khôi phục trước khi rời máy chủ, nên Google chỉ lưu tệp đã mã hoá, tên tệp cũng được xáo. Mất Tệp khoá khôi phục (và mã) thì không khôi phục được bản mã hoá; đây là rủi ro lớn nhất, nên cất ở nhiều nơi an toàn. Có thể xem lại mã hoặc tải lại tệp ở Cài đặt hệ thống > Tài khoản và bảo mật > Khoá khôi phục sao lưu (cần mật khẩu hoặc PIN, thêm mã 6 số khi đã bật xác thực 2 lớp). Tắt mã hoá cần mã 6 số và tích "Tôi hiểu rủi ro" (không khuyến khích), việc tắt được ghi vào Nhật ký bảo mật.

## Khôi phục

### Khôi phục khi Eve đang chạy thế nào, có quay lại được không?
Từ khoá: Khôi phục, Khôi phục và khởi động lại, Quay lại dữ liệu trước khi khôi phục, bản sao lưu cũ, 7 ngày.
Chọn bản trong Các bản sao lưu (trên máy chủ) hoặc Xem bản trên đám mây (Google Drive), bấm Khôi phục, nhập mã 6 số (bản từ máy khác cần chọn thêm Tệp khoá khôi phục của máy đó), rồi Khôi phục và khởi động lại. Eve khởi động lại dưới 1 phút với dữ liệu của bản đã chọn, mọi thiết bị phải đăng nhập lại. Dữ liệu ngay trước khi khôi phục được giữ 7 ngày; đầu màn Sao lưu có nút Quay lại dữ liệu trước khi khôi phục (mọi thay đổi sau khi khôi phục sẽ mất). Nên sao lưu mới trước khi khôi phục.

### Chuyển Eve sang máy chủ mới hoặc khôi phục khi máy cũ hỏng thế nào?
Từ khoá: máy mới, chuyển Eve, di chuyển Eve, Thiết lập lần đầu, Khôi phục từ bản sao lưu, mã thiết lập, máy cũ hỏng.
Cần mã thiết lập của máy mới (do người cài Eve đưa) và Tệp khoá khôi phục của Eve cũ. Cài Eve mới (tệp 03), mở trên trình duyệt, ở Thiết lập lần đầu bấm Khôi phục từ bản sao lưu; nhập Mã thiết lập, chọn Tệp khoá khôi phục, chọn nơi có bản sao lưu (Google Drive, OneDrive hoặc thư mục sao lưu trên máy chủ), đăng nhập đúng tài khoản Google đã dùng sao lưu và nhập mã ngắn, chọn thư mục, Xem các bản sao lưu, chọn bản, Khôi phục. Eve khởi động lại rồi đăng nhập bằng tài khoản của Eve cũ. Sau đó vào Sao lưu kết nối lại Google Drive vì đăng nhập đám mây không đi theo bản sao lưu.

## Đồng bộ GitHub

### Đồng bộ với GitHub làm gì, có thay thế sao lưu không?
Từ khoá: Đồng bộ với GitHub, 2 chiều, repository riêng tư, fine-grained token, .conflict, Đồng bộ ngay, Tự đồng bộ.
Đồng bộ ghi chú của mọi bộ não với một repository GitHub riêng tư (Private, bắt buộc; Eve từ chối repository công khai), hai chiều, dùng để có bản ngoài máy chủ hoặc cho nhiều máy dùng chung ghi chú. Cách làm: tạo repo Private, tạo Fine-grained token chỉ cho repo đó với quyền Contents: Read and write, dán địa chỉ và token, Lưu cấu hình, Kiểm tra kết nối, Đồng bộ ngay; có thể bật Tự đồng bộ mỗi N giờ. Hai máy cùng sửa một tệp thì giữ bản mới hơn và lưu bản kia thành tệp .conflict. Không thay thế sao lưu vì không chứa cơ sở dữ liệu (tài khoản, trò chuyện) và khoá. Từ v0.1.32 dữ liệu hội thoại không bao giờ lên GitHub: nhật ký trò chuyện, ảnh trong chat, ghi chép của chatbot, nội dung ảnh và video của khách, câu và bài học của bot. Bản trước có đưa một số tệp loại này lên; lần đồng bộ đầu sau khi cập nhật sẽ gỡ chúng, nhưng lịch sử commit cũ vẫn còn: muốn xoá hẳn thì tạo repository mới, đổi địa chỉ rồi xoá repository cũ. Chỉ cấp quyền ghi cho máy của chính bạn. Token này nằm cùng chỗ với kết nối GitHub ở trang Kết nối (có thể đăng nhập bằng mã ngắn ở đó, xem tệp 15) và cũng dùng cho dòng Repository GitHub trong chat, nên chỉ kết nối một lần; ngắt kết nối GitHub thì Đồng bộ với GitHub tắt theo.
