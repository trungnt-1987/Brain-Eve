# 04. Cập nhật Eve và quay lại bản cũ

Cách cập nhật Eve bằng nút "Cập nhật ngay", điều xảy ra khi cập nhật, quay lại bản trước, xử lý khi cập nhật lỗi, và những điểm khác nhau giữa v0.0.3 và v0.1.0. Phiên bản áp dụng: v0.1.17. Từ khoá: cập nhật, update, nâng cấp, upgrade, Cập nhật ngay, Kiểm tra lại, quay lại bản trước, rollback, phiên bản mới, lịch sử phiên bản, trình cập nhật.

## Cập nhật bằng nút

### Làm sao để cập nhật Eve lên bản mới?
Từ khoá: cập nhật Eve, Cập nhật ngay, update now, lên bản mới, nâng cấp Eve.
Chỉ chủ sở hữu thấy và dùng được. Mở Cài đặt hệ thống > Cập nhật. Trong khung "Kiểm tra bản mới", bấm Kiểm tra lại để hỏi ngay (Eve cũng tự kiểm tra mỗi ngày lúc 03:00). Nếu có bản mới, trang hiện thêm khung "Có gì mới" (ngay trên "Quay lại bản trước") kèm các điều cần biết trước khi cập nhật; cập nhật xong thì khung này tự ẩn. Bấm Cập nhật ngay: Eve làm luôn, không hỏi xác nhận thêm. Khi đang là bản mới nhất thì nút Cập nhật ngay bị mờ, rê chuột vào sẽ thấy lý do.

### Khi bấm Cập nhật ngay, Eve làm những gì?
Từ khoá: quy trình cập nhật, sao lưu trước khi cập nhật, kiểm tra chữ ký, tự quay lại, 3 phút.
Trình cập nhật chạy trên máy chủ (không nằm trong container Eve) và làm tuần tự: kiểm chữ ký của bản phát hành, sao lưu dữ liệu và khoá (giữ 3 bản gần nhất, cộng bản mà việc quay lại còn cần), lấy mã mới, build lại, khởi động và chạy các migration cơ sở dữ liệu, rồi kiểm tra sức khoẻ trong 3 phút. Nếu Eve không chạy ổn hoặc báo sai số phiên bản thì trình cập nhật tự quay về bản cũ. Eve ngừng phục vụ vài phút trong lúc cập nhật; tin nhắn gửi tới kênh trong thời gian đó thường được nền tảng gửi lại khi Eve chạy.

### Có nên làm gì trước khi cập nhật?
Từ khoá: trước khi cập nhật, chuẩn bị cập nhật, sao lưu, đĩa trống, RAM, lưu ý.
Nên: đọc mục "Điều cần biết" trong khung Kiểm tra bản mới (nhất là khi có migration hoặc container mới); kiểm tra đĩa trống (df -h) và RAM (free -h) vì bản mới có thể tải thêm thành phần và build lâu hơn; bấm Sao lưu ngay (Cài đặt > Sao lưu) nếu muốn có thêm một bản riêng; không tắt máy trong lúc cập nhật. Trình cập nhật vẫn tự sao lưu trước khi làm.

### Eve có tự cập nhật không?
Từ khoá: tự cập nhật, tự động cập nhật, auto update, kiểm tra hằng ngày.
Eve tự kiểm tra bản mới mỗi ngày lúc 03:00 và hiện chấm báo ở mục Cập nhật, nhưng không tự cài. Người dùng phải bấm Cập nhật ngay. Từ v0.1.0, chính trình cập nhật tự cập nhật sau mỗi lần cập nhật thành công (lấy tập lệnh từ bản đã kiểm chữ ký, chạy thử rồi mới thay), nên người dùng không phải chép tay trình cập nhật nữa (máy còn ở v0.0.3 chỉ cần chạy một lần sudo bash eve-cai-dat.sh --chi-cap-nhat, xem mục "Khác biệt giữa v0.0.3 và v0.1.0").

### Làm sao biết đang chạy phiên bản nào?
Từ khoá: phiên bản đang chạy, version, kiểm tra phiên bản, mã commit.
Nhìn dòng phiên bản ở chân thanh bên (dạng "Eve v0.1.0 · mã commit"), hoặc Cài đặt hệ thống > Giới thiệu (mục đầu tiên, từ v0.1.16: phiên bản, ngày phát hành, website và thông tin bản quyền), hoặc Cài đặt hệ thống > Cập nhật. Trên máy chủ: curl -s http://127.0.0.1:<cổng>/api/health trả trường "version".

### Lịch sử phiên bản xem ở đâu?
Từ khoá: lịch sử phiên bản, version history, changelog, có gì mới.
Cài đặt hệ thống > Cập nhật có mục Lịch sử phiên bản dạng dòng thời gian (mỗi phiên bản một dòng, bấm để xem thay đổi; hiện cả bản mới và bản đang dùng). Cuối trang là nhật ký các lần cập nhật trên máy. Chi tiết đầy đủ từng bản ở tệp CHANGELOG.md trong kho GitHub.

## Quay lại và xử lý lỗi

### Cập nhật xong thấy lỗi thì quay lại bản cũ thế nào?
Từ khoá: quay lại bản trước, rollback, hoàn tác cập nhật, bản cũ, hạ phiên bản.
Dùng nút Quay lại bản trước ở Cài đặt > Cập nhật, trong vòng 7 ngày sau lần cập nhật. Eve hỏi mã xác thực 6 số (hoặc mật khẩu hay PIN nếu chưa bật xác thực 2 lớp). Trình cập nhật đưa mã và dữ liệu về như trước khi cập nhật, nên các thay đổi (hội thoại, ghi chú mới) từ sau lần cập nhật đó có thể mất. Trình cập nhật không bị hạ theo.

### Trang Cập nhật báo "Đã tự quay lại" nghĩa là gì?
Từ khoá: đã tự quay lại, auto revert, cập nhật thất bại, bản mới không chạy.
Bản mới không chạy ổn trong 3 phút (hoặc báo sai số phiên bản) nên trình cập nhật tự đưa Eve về bản cũ. Eve vẫn dùng được ở bản cũ. Nên xem nhật ký (journalctl -u eve-updater-apply --since today --no-pager và sudo docker compose logs eve-server trong /opt/brain-eve/deploy) và báo lỗi ở mục Issues của kho GitHub (không kèm mật khẩu hay khoá).

### Trang báo "Không thành công, Eve vẫn chạy bản cũ" là sao?
Từ khoá: cập nhật không thành công, build lỗi, kho bẩn, thiếu chỗ, cập nhật lỗi.
Lỗi xảy ra trước khi dừng Eve, ví dụ build lỗi, đĩa hết chỗ, mã trên máy bị sửa tay hoặc mất mạng. Eve chưa bị đụng tới. Đọc nhật ký để biết nguyên nhân, sửa rồi bấm Cập nhật ngay lại.

### Trang báo "Cần xử lý" hoặc "Bị dừng giữa chừng" thì làm gì?
Từ khoá: cần xử lý, revert_failed, interrupted, bị dừng giữa chừng, cập nhật hỏng, needs-attention.
"Cần xử lý" nghĩa là bản mới lỗi và trình cập nhật cũng không chạy lại được bản cũ; "Bị dừng giữa chừng" nghĩa là máy tắt hay khởi động lại khi đang cập nhật. Trình cập nhật khoá mọi lần cập nhật mới cho tới khi người quản trị xử lý bằng tay. Đây là tình huống cần người quản trị: cần dừng Eve, đưa mã và dữ liệu về từ bản sao lưu trong /var/backups/eve-updater rồi xoá tệp cờ needs-attention. Nên làm theo từng bước trong sổ tay vận hành (mục 5.6) hoặc nhờ người quản trị, không tự xoá thư mục sao lưu.

### Nút Cập nhật ngay bị mờ hoặc báo trình cập nhật chưa được cài?
Từ khoá: trình cập nhật chưa được cài, nút mờ, không cập nhật được, updater.
Nút mờ vì đang là bản mới nhất, hoặc vì bước cập nhật của trình cập nhật chưa được cài (máy cài không bằng bộ cài một lệnh), hoặc trình cập nhật bị lỗi. Máy cài bằng bộ cài một lệnh được cài sẵn trình cập nhật. Kiểm tra: systemctl status eve-updater-apply.path eve-updater-check.timer. Nếu chưa cài thì chạy một lần sudo bash eve-cai-dat.sh --chi-cap-nhat để cài trình cập nhật (không build, không khởi động lại Eve); hoặc cập nhật bằng tay theo sổ tay vận hành (mục 5.2).

### Cập nhật bằng tay không dùng nút thì làm thế nào?
Từ khoá: cập nhật thủ công, git pull, docker compose build, cập nhật bằng lệnh.
Trên máy chủ, trong /opt/brain-eve/deploy: dừng (docker compose down), sao lưu thư mục volumes/data và volumes/keys, lấy bản mới (git fetch --tags rồi git checkout eve-vX.Y.Z), build (docker compose build), chạy (docker compose up -d; Eve tự chạy migration), rồi kiểm tra bằng docker compose ps và /api/health. Rollback an toàn nhất là trả lại bản sao lưu dữ liệu và checkout lại tag cũ. Nên dùng nút Cập nhật ngay vì nó làm đủ các bước này kèm kiểm chữ ký.

## Khác biệt giữa v0.0.3 và v0.1.0

### Từ v0.0.3 lên v0.1.0 có gì khác khi dùng và khi cập nhật?
Từ khoá: v0.0.3 lên v0.1.0, khác biệt, nâng cấp, --chi-cap-nhat, nâng trình cập nhật, EVE_EXTRAS, Zalo cá nhân.
Máy đang ở v0.0.3 trở về trước (kể cả máy không cài bằng bộ cài một lệnh) chạy một lần, trên máy chủ: sudo bash eve-cai-dat.sh --chi-cap-nhat (thêm --xem-truoc để chỉ xem tệp nào sẽ đổi). Lệnh này chỉ nâng trình cập nhật lên bản mới, kiểm chữ ký, chạy thử rồi mới thay (giữ bản cũ ở tệp .prev); không build, không khởi động lại Eve, không đụng .env và dữ liệu. Sau đó cập nhật lên v0.1.0 (tag eve-v0.1.0) bằng nút Cập nhật ngay như thường; từ đó trình cập nhật tự cập nhật chính nó, không phải làm tay nữa. Không làm bước này thì nút Cập nhật ngay vẫn chạy như cũ. Từ v0.1.1, cuối lệnh này bộ cài nói rõ Eve đã ở bản mới nhất (không cần bấm nút) hay cần bấm Cập nhật ngay để lên bản nào. Bản build lần đầu lâu hơn: ảnh eve-server thêm Claude Code (khoảng 430 MB) và có thêm container tunnel (Truy cập từ xa, khoảng 80 MB, nằm chờ khi chưa bật). Máy đã cài Zalo cá nhân bằng script cũ tự chuyển đăng nhập cũ sang volume mới, không phải quét QR lại.

### Những tính năng nào chỉ có từ v0.1.0?
Từ khoá: tính năng v0.1.0, mới ở v0.1.0, so sánh v0.0.3 v0.1.0.
(1) Claude Code luôn có sẵn trong bản build: ở v0.0.3 phải thêm EVE_EXTRAS=claude-code vào .env rồi build lại. (2) Zalo cá nhân không cần cài: ở v0.0.3 phải chạy script zalo-personal-setup.sh và đặt EVE_ZALO_PERSONAL_ENABLED=true. (3) Truy cập từ xa bật ngay trên giao diện (Cài đặt > Hệ thống > Truy cập từ xa): ở v0.0.3 phải sửa cloudflared.env và các biến EVE_PUBLIC_URL, EVE_ALLOWED_HOSTS. (4) Zalo OA và Messenger kết nối bằng nút đăng nhập (Kết nối nhanh): ở v0.0.3 phải chép token tay. (5) Tìm kiếm web DuckDuckGo bật sẵn, không cần khoá. (6) Trình cập nhật tự cập nhật. (7) Bộ cài có sẵn khoá ký nên không hỏi so dấu vân tay. (8) Thông báo đẩy Safari và MCP OAuth tự dùng địa chỉ công khai, bớt các dòng .env. (9) Màn hình Sao lưu không cảnh báo khi người dùng chỉ sao lưu bằng tay. (10) Không còn thông báo nhắc "chưa có token dự phòng" của Claude Code.
