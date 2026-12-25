# 03. Tải và cài đặt Eve

Cách cài Eve bằng bộ cài một lệnh, các lựa chọn khi cài, đăng nhập lần đầu, cài cho người khác, gỡ cài. Phiên bản áp dụng: v0.1.33. Từ khoá: cài đặt, install, bộ cài, eve-cai-dat.sh, một lệnh, tải Eve, cài Eve, Ubuntu, tài khoản chủ, mã thiết lập, gỡ cài, uninstall.

## Cài đặt bằng một lệnh

### Cài Eve như thế nào? Lệnh cài là gì?
Từ khoá: cài Eve, lệnh cài, curl, sudo bash, eve-cai-dat.sh, bộ cài.
Trên máy Ubuntu 24.04 hoặc 26.04 có sudo, chạy hai lệnh:
curl -fsSLO https://raw.githubusercontent.com/trungnt-1987/Brain-Eve/eve/deploy/eve-cai-dat.sh
sudo bash eve-cai-dat.sh
Lệnh đầu tải bộ cài của bản phát hành mới nhất (nhánh eve luôn là bản phát hành mới nhất). Lệnh sau chạy bộ cài. Bộ cài tự cài các gói còn thiếu (kể cả Docker), lấy bản phát hành đã ký, tạo cấu hình, build và chạy Eve, cài trình cập nhật, rồi hỏi tài khoản chủ. Chỉ nên tải bộ cài từ đúng địa chỉ kho này.

### Bộ cài làm những bước nào?
Từ khoá: các bước cài, 9 bước, bộ cài làm gì, quy trình cài.
Bộ cài chạy 9 bước: (1) kiểm tra máy (Ubuntu, kiến trúc, RAM, đĩa), (2) cài các gói còn thiếu từ kho apt chính thức, (3) tạo hoặc chọn tài khoản hệ thống sở hữu mã Eve, (4) kiểm tra quyền đọc kho mã, (5) lấy bản phát hành đã ký mới nhất và kiểm chữ ký, (6) tạo tệp cấu hình .env (cổng, mạng), (7) build và chạy Eve (lần đầu khoảng 5 đến 15 phút), (8) cài trình cập nhật, (9) tạo tài khoản chủ. Mã Eve đặt ở /opt/brain-eve. Eve tự chạy lại khi máy khởi động (dịch vụ eve-compose).

### Bộ cài hỏi những gì khi cài?
Từ khoá: câu hỏi khi cài, mở Eve thế nào, cổng, tài khoản chủ, mạng LAN, chỉ máy này.
Bộ cài hỏi theo thứ tự: (1) cổng, chỉ khi cổng 8080 đang bị dùng (bộ cài đề xuất cổng trống gần nhất); (2) "Mở Eve thế nào": 1 là Mạng LAN (mặc định: máy khác trong mạng mở được http://<IP máy>:<cổng>; Eve luôn đòi đăng nhập), 2 là Chỉ máy này (127.0.0.1, kín nhất, dùng kèm Cloudflare Tunnel hoặc đường hầm SSH); (3) cài để tự dùng (1, mặc định) hay cài cho người khác (2); (4) nếu tự dùng: tên đăng nhập (Enter là admin) và mật khẩu (ít nhất 12 ký tự, nhập hai lần; Enter ở ô mật khẩu thì Eve tự tạo mật khẩu 20 ký tự và in ra một lần).

### Chọn "Chỉ máy này" hay "Mạng LAN" khi cài?
Từ khoá: chỉ máy này, mạng LAN, 127.0.0.1, 0.0.0.0, bind, truy cập từ máy khác, chọn mạng.
Mạng LAN (mặc định): Eve nghe ở 0.0.0.0, máy khác trong cùng mạng vào ngay bằng http://<IP máy>:<cổng>, tiện cho máy ảo hoặc máy nhà. Eve luôn đòi đăng nhập và tự nhận địa chỉ IP của máy cho Host/Origin, nên đổi IP máy sau này không phải sửa .env. Nhưng chạy http thường nên ai nghe được mạng LAN có thể thấy mật khẩu lúc thiết lập và Docker bỏ qua UFW nên cần chặn ở firewall mạng nếu mạng không tin cậy. Chỉ máy này: Eve chỉ nghe ở 127.0.0.1, không lộ ra mạng; muốn vào từ máy khác thì dùng đường hầm SSH hoặc bật Truy cập từ xa (Cài đặt > Hệ thống > Truy cập từ xa). Phù hợp VPS có IP công khai và người ưu tiên an toàn.

### Cài xong thì mở Eve ở đâu và đăng nhập thế nào?
Từ khoá: mở Eve, địa chỉ Eve, đăng nhập lần đầu, localhost, 8080, tên đăng nhập, mật khẩu.
Bộ cài in địa chỉ ở cuối: http://localhost:<cổng> khi chọn "Chỉ máy này" (mở được trên chính máy đó), hoặc http://<IP máy>:<cổng> khi chọn Mạng LAN. Đăng nhập bằng tên đăng nhập và mật khẩu đã đặt (hoặc mật khẩu Eve tự tạo, chỉ hiện một lần: nên chép lại, đăng nhập rồi đổi). Xác thực 2 lớp chưa bật khi mới cài và là tuỳ chọn (bật hoặc tắt tuỳ nhu cầu ở Cài đặt > Tài khoản và bảo mật > Xác thực 2 lớp).

### Cài trên máy chủ không có màn hình thì mở Eve bằng cách nào?
Từ khoá: đường hầm SSH, ssh -L, máy chủ không màn hình, truy cập từ máy khác, localhost.
Nếu chọn "Chỉ máy này" và máy chủ ở xa, từ máy tính của người dùng chạy: ssh -L 8080:127.0.0.1:8080 <tài khoản>@<máy chủ> (đổi 8080 theo cổng đã chọn), giữ cửa sổ SSH mở, rồi mở http://localhost:8080 trên trình duyệt của máy mình. Cách khác lâu dài và có HTTPS: bật Truy cập từ xa (file 05).

### Cài Eve trên máy Linux cá nhân có giao diện (Ubuntu Desktop) thì làm thế nào?
Từ khoá: máy cá nhân, Linux desktop, Ubuntu Desktop, may-ca-nhan, biểu tượng Eve Brain, menu ứng dụng, thư mục Eve, cửa sổ riêng.
Từ v0.1.26, trên Ubuntu Desktop 24.04 hoặc 26.04 chạy hai lệnh: curl -fsSLO https://raw.githubusercontent.com/trungnt-1987/Brain-Eve/eve/deploy/eve-cai-dat.sh rồi sudo bash eve-cai-dat.sh --may-ca-nhan (chạy từ tài khoản thường của người dùng máy, không chạy từ root). Chế độ này: Eve chỉ mở trên chính máy đó (127.0.0.1); thư mục làm việc chung là thư mục Eve trong thư mục nhà của người dùng; bộ cài hỏi tên đăng nhập và mật khẩu ngay (không hỏi cài cho ai); và tạo biểu tượng Eve Brain trong menu ứng dụng cùng lối tắt trên Desktop. Bấm biểu tượng thì Eve mở thành cửa sổ riêng không thanh địa chỉ nếu máy có Chrome, Chromium, Edge hoặc Brave; chỉ có Firefox thì Eve mở trong một tab. Lối tắt trên Desktop (GNOME) lần đầu có thể cần bấm chuột phải chọn Allow Launching. Gỡ bằng sudo bash eve-cai-dat.sh --go: gỡ cả biểu tượng, giữ nguyên dữ liệu và thư mục Eve của người dùng. Hướng dẫn đầy đủ: docs/deploy/cai-dat-may-ca-nhan-linux.md.

### Cài Eve trên máy tính Windows thì làm thế nào?
Từ khoá: Windows, Windows 10, Windows 11, bộ cài exe, EveBrain-Setup, tải về, phần mềm máy tính, SmartScreen, Run anyway.
Từ v0.1.33, trên Windows 10 bản 22H2 hoặc Windows 11, 64 bit (x64): mở trang https://github.com/trungnt-1987/Brain-Eve/releases/latest rồi tải EveBrain-Setup-Web.exe (dưới 1 MB, tự tải phần còn lại) hoặc EveBrain-Setup.exe (khoảng 500 MB, có đủ mọi thứ). Mở tệp, đọc điều khoản, tick Tôi đã đọc và đồng ý, chọn nơi lưu phần mềm và dữ liệu hoặc giữ nguyên, bấm Cài đặt. Bộ cài chưa có chữ ký số nên Windows hiện "Windows protected your PC": bấm More info rồi Run anyway. Máy Windows 11 đang bật Smart App Control thì chưa cài được. Máy thiếu Microsoft Edge WebView2 thì bộ cài tự tải từ Microsoft, cần mạng. Lần mở đầu Eve hỏi tên gọi, múi giờ, có chạy cùng Windows không; sau đó vào Cài đặt > Models AI để kết nối một Model. Dữ liệu nằm ở C:\Users\<tên>\EveBrain nếu không chọn nơi khác. Gỡ ở Settings > Apps > Installed apps > EveBrain > Uninstall, thư mục dữ liệu được giữ lại. Hướng dẫn đầy đủ: docs/deploy/cai-dat-windows.md.

### Bản Windows khác gì bản trên máy chủ Ubuntu?
Từ khoá: Windows, khác biệt, script kỹ năng, chatbot 24/7, máy tắt, mã PIN, khoá Eve, trình duyệt.
Bản Windows mở bằng cửa sổ riêng, vào thẳng bằng tài khoản Windows (đặt thêm mã PIN 6 số được), có biểu tượng ở khay cạnh đồng hồ. Khác bản máy chủ ở các điểm: máy tắt hoặc ngủ thì Eve dừng, nên Chatbot trực cả ngày hãy đặt trên máy chủ; chưa chạy script của kỹ năng do người khác viết; trên chính máy đó không đăng nhập bằng trình duyệt, từ thiết bị khác thì vào qua Truy cập từ xa sau khi đặt mật khẩu; cập nhật bằng dòng báo ở đầu cửa sổ thay cho trang Cập nhật. Chuyển dữ liệu giữa hai bản bằng bản sao lưu kèm Tệp khoá khôi phục.

## Sau khi cài

### Phải làm gì ngay sau khi cài xong?
Từ khoá: sau khi cài, việc đầu tiên, khoá chủ, master.key, kết nối Model, sao lưu.
Làm theo thứ tự: (1) đăng nhập và đổi mật khẩu nếu dùng mật khẩu tự tạo; (2) sao lưu tệp khoá chủ /opt/brain-eve/deploy/volumes/keys/master.key ra chỗ an toàn ngoài máy (mất tệp này là mất mọi bí mật như khoá API, token kênh); (3) kết nối ít nhất một Model ở Cài đặt > Models AI (file 06); (4) tuỳ nhu cầu, bật xác thực 2 lớp; (5) thiết lập sao lưu (file 16); (6) bật Truy cập từ xa nếu cần dùng ngoài mạng (file 05).

### Eve đã cài đúng chưa? Kiểm tra bằng cách nào?
Từ khoá: kiểm tra Eve chạy, health, docker compose ps, healthy, /api/health.
Mở trang Eve được và đăng nhập được là dấu hiệu chính. Trên máy chủ: curl -s http://127.0.0.1:<cổng>/api/health phải trả {"status":"ok","version":"..."}. Trong thư mục /opt/brain-eve/deploy, lệnh sudo docker compose ps phải cho thấy eve-server và eve-web ở trạng thái healthy. Nhật ký cài đặt ở /var/log/eve/eve-cai-dat.log (chỉ root đọc; không chứa mật khẩu, mã thiết lập hay khoá).

### Cài lỗi giữa chừng thì làm gì?
Từ khoá: cài lỗi, lỗi bộ cài, chạy lại, cài lại, cài không được, sửa lỗi cài.
Đọc thông báo lỗi và nhật ký /var/log/eve/eve-cai-dat.log, sửa nguyên nhân rồi chạy lại đúng lệnh cũ (sudo bash eve-cai-dat.sh). Bộ cài bỏ qua các bước đã xong và chỉ làm tiếp phần còn thiếu. Nguyên nhân thường gặp: không đủ RAM hoặc đĩa, mất mạng, hết chỗ trống khi build, cổng bị dùng. Xem thêm file 19.

## Cài cho người khác và các tuỳ chọn

### Cài Eve giúp người khác mà không biết mật khẩu của họ được không?
Từ khoá: cài cho người khác, mã thiết lập, setup code, --cho-nguoi-khac, cài hộ, giao máy.
Được. Chọn "cài cho người khác" (hoặc chạy với --cho-nguoi-khac): bộ cài không tạo tài khoản mà in một mã thiết lập dùng một lần, hết hạn sau 24 giờ. Người cài gửi mã cho người dùng qua kênh riêng. Người dùng mở Eve, thấy trang "Thiết lập lần đầu", nhập mã rồi tự đặt tên đăng nhập và mật khẩu. Người cài không biết mật khẩu. Cần mã mới: chạy sudo docker compose exec eve-server eve owner setup-code trong /opt/brain-eve/deploy.

### Bộ cài có những tuỳ chọn dòng lệnh nào?
Từ khoá: tuỳ chọn bộ cài, --cong, --mang, --tu-dong, --thu-muc, --help, cài tự động.
sudo bash eve-cai-dat.sh --help liệt kê đầy đủ. Các tuỳ chọn chính: --cong SỐ (cổng web, mặc định 8080); --mang lan hoặc --mang may-nay (mở cho mạng LAN hay chỉ máy này); --thu-muc DIR (nơi đặt mã, mặc định /opt/brain-eve); --tai-khoan TÊN (tài khoản hệ thống sở hữu mã); --cho-nguoi-khac (in mã thiết lập thay vì tạo tài khoản); --may-ca-nhan (máy Linux cá nhân có giao diện: chỉ mở trên máy này, thư mục Eve trong thư mục nhà, biểu tượng ứng dụng); --tu-dong (không hỏi gì, tài khoản admin, mật khẩu tự tạo ghi vào /root/eve-mat-khau-chu.txt); --go (gỡ Eve, giữ dữ liệu); --chi-cap-nhat (máy đã cài từ trước: chỉ nâng trình cập nhật, không build, không khởi động lại Eve; xem file 04).

### Khoá ký bản phát hành là gì? Người cài có phải so dấu vân tay không?
Từ khoá: khoá ký, chữ ký, dấu vân tay, fingerprint, SHA256, xác minh bản phát hành, an toàn bộ cài.
Mọi bản phát hành Eve được ký bằng khoá SSH của người phát hành và bộ cài chỉ chạy mã đã kiểm chữ ký. Từ v0.1.0 bộ cài có sẵn khoá công khai này, tự kiểm và tự ghim nên người cài không phải so dấu vân tay. Dấu vân tay công bố để đối chiếu: SHA256:2TeGoxCUc/TDbjhe2X28+6yBW/FeHVHs6C87bvzbX+U (cũng ghi trong README của kho). Ở bản v0.0.3 trở về trước, bộ cài hỏi người dùng so dấu vân tay này và gõ "co" nếu khớp. Mọi bản cập nhật sau đó chỉ được cài khi ký bằng đúng khoá đã ghim.

### Gỡ cài Eve như thế nào? Dữ liệu có mất không?
Từ khoá: gỡ cài, uninstall, xoá Eve, --go, mất dữ liệu.
Chạy sudo bash eve-cai-dat.sh --go rồi gõ "go" để xác nhận. Eve dừng, bỏ tự chạy và gỡ trình cập nhật nhưng giữ lại mã, dữ liệu (thư mục deploy/volumes), khoá ký đã ghim và bản sao lưu. Lệnh in sẵn câu lệnh xoá hẳn nếu người dùng muốn; xoá hẳn là mất toàn bộ dữ liệu nên cần sao lưu trước.

### Có cài Eve từ kho riêng (Private) của mình được không?
Từ khoá: kho riêng, private repo, deploy key, fork, --repo.
Được, dành cho người dùng nâng cao: sudo bash eve-cai-dat.sh --repo git@github.com:<chủ kho>/<tên kho>.git. Bộ cài tạo một deploy key chỉ đọc riêng của máy đó, in ra một dòng khoá công khai để người dùng thêm vào Settings > Deploy keys của kho GitHub (không đánh dấu quyền ghi). Kho Eve chính thức là công khai nên người dùng thường không cần cách này.

### Có thể cài Eve không dùng Docker không?
Từ khoá: không Docker, cài thủ công, systemd, venv, chạy trực tiếp.
Về kỹ thuật có thể chạy phần server bằng Python và systemd (tài liệu triển khai có mục "Chạy không dùng Docker"), nhưng cách này chỉ chạy API; giao diện web cần tự dựng nginx. Nhiều tính năng (hộp cát, Zalo cá nhân, Truy cập từ xa, Claude Code, Codex) dựa vào các container Docker. Khuyến nghị cài bằng bộ cài một lệnh dùng Docker.
