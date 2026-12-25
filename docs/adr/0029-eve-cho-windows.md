# ADR 0029: Eve cho Windows 10 và 11

- Trạng thái: Chấp nhận (24/12/2026), đang làm trên nhánh riêng, chưa phát hành
- Căn cứ: các quyết định W1 đến W7 của chủ dự án ngày 24/12/2026; kết quả chạy thử kỹ thuật trên
  máy Windows của GitHub cùng ngày; ISO/IEC 27001:2022 A.5.15, A.5.23, A.8.2, A.8.9, A.8.19, A.8.24,
  A.8.25, A.8.32

## Bối cảnh

Eve chạy trên Linux bằng năm container. Người dùng laptop hoặc PC Windows cần một phần mềm bình
thường: tải về, cài, bấm biểu tượng là mở, không cần Docker, không mở trong trình duyệt, không
làm nặng máy.

## Quyết định

1. **Chạy thẳng trên Windows** (W1), không Docker, không WSL. Chỉ Windows 10 22H2 (19045) và
   Windows 11, x64 (W2). Windows Server không thuộc phạm vi.
2. **Hai chương trình.** `EveBrain.exe` (Rust, Tauri 2, WebView2 có sẵn trong Windows) là cửa sổ,
   khay hệ thống và người canh. Lõi là máy chủ Eve sẵn có, chạy bằng Python đóng kèm, chỉ nghe ở
   `127.0.0.1`. Cửa sổ khởi động lõi trong một Job Object: cửa sổ tắt kiểu gì thì mọi chương trình
   con cũng tắt theo.
3. **Cách hai bên nói chuyện.** Cửa sổ đưa khoá ngẫu nhiên 256 bit qua đầu vào chuẩn của lõi, không
   qua dòng lệnh hay biến môi trường. Lõi tự giữ cổng ngay khi mở (Windows không cho phần mềm khác
   chiếm chung) rồi ghi số cổng vào `start.json` khi đã sẵn sàng; cửa sổ chỉ tin tệp đó, không dò
   cổng. Khoá mở `/api/desktop/shell/*`, chỉ từ chính máy này. Lõi báo
   tin cho cửa sổ bằng một yêu cầu chờ dài 25 giây. Trang web nói với cửa sổ bằng một danh sách từ
   cố định (`eve-window:minimize`, `close`...), không có cầu nối nào khác tới Windows.
4. **Đăng nhập** (W5). Tài khoản Windows là lớp bảo vệ ban đầu: cửa sổ đổi một vé dùng một lần, sống
   30 giây, lấy phiên. Muốn khoá Eve thì đặt mã PIN kèm mật khẩu Eve. Từ lúc đó các bước nhạy cảm
   hỏi lại PIN hoặc mật khẩu. Truy cập từ xa chỉ bật được khi đã có mật khẩu. Phiên của cửa sổ hết
   hiệu lực mỗi lần lõi khởi động lại. Trình duyệt trên chính máy này không đăng nhập bằng mật khẩu
   được: nếu cho phép thì phần mềm khác có thể thử sai liên tục để khoá mật khẩu của chủ. Từ xa vẫn
   đăng nhập như bản máy chủ. Đã có PIN thì mỗi lần mở Eve đều bắt đầu ở màn hình khoá. Khoá
   theo thời gian không dùng để tắt sẵn, vì Windows đã tự khoá màn hình và Eve khoá theo.
5. **Dữ liệu** ở thư mục người dùng chọn lúc cài (mặc định `%USERPROFILE%\EveBrain`), ngoài thư mục phần
   mềm: cập nhật hay gỡ Eve không mất dữ liệu. Thư mục chỉ cho
   tài khoản đó, nhóm quản trị và Windows mở. Trước khi phiên bản mới đổi dữ liệu, Eve tự sao lưu.
   Phiên bản cũ hơn dữ liệu thì từ chối mở. Tên tệp kiểu Windows có thể đánh lừa (`GIT~1`, `CON`, dấu
   chấm cuối, `:`) bị từ chối ở mọi chỗ nhận tên tệp (`hostos.plain_name`).
   Khôi phục đổi chỗ từng phần dữ liệu và ghi lại đang ở bước nào: máy tắt giữa chừng thì lần mở sau
   làm tiếp, không trộn hai bộ dữ liệu. Phần này dùng chung với bản Linux; ở đó container làm nốt việc
   khôi phục trước khi kiểm tra khoá. Khoá được thử giải mã dữ liệu trước khi dùng. Thiếu khoá thì Eve báo
   thiếu khoá, không tự tạo khoá mới đè lên dữ liệu cũ; tệp khoá khôi phục chép vào thư mục dữ liệu
   được chuyển vào `keys` sau khi dùng.
6. **Khi lõi lỗi**, cửa sổ thử lại ba lần, sau đó hiện trang nêu lý do với nút Thử lại, Khôi phục bản
   sao lưu và Mở nhật ký. Lõi im quá 120 giây coi là treo thì được khởi động lại.
   Giới hạn số yêu cầu không tính cửa sổ của Eve, để phần mềm khác trên máy không làm cửa sổ bị chặn.
   Lõi chỉ nhận tên máy `127.0.0.1`, `localhost` và địa chỉ của Truy cập từ xa khi đang bật
   (`EVE_STRICT_HOSTS`). Yêu cầu qua địa chỉ công khai phải mang địa chỉ người truy cập do Cloudflare
   báo, không phải địa chỉ của chính máy này: phần mềm khác trên máy không giả làm khách để dùng hết
   lượt thử mật khẩu của cửa sổ.
7. **Ba mức dùng máy.** Mức đặt giới hạn bộ nhớ, CPU và số việc nền cùng lúc bằng Job Object. Vòng lặp
   nền trên Windows thức dậy ít hơn ba lần so với máy chủ.
8. **Thành phần đóng kèm** (`desktop/windows/thanh-phan.py`): Git, Node.js, rclone, cloudflared,
   Codex, Piper và giọng đọc, Zalo cá nhân. Mỗi tệp ghim phiên bản và SHA-256; thư viện Python, Rust,
   Node đều có tệp khoá kèm mã băm. Chương trình phụ chỉ
   chạy khi tính năng của nó đang bật. Zalo cá nhân chạy khi kênh đang bật, khi có Chatbot dùng
   hoặc trong một phút sau lần mở gần nhất. Nó tự lấy cổng trống rồi ghi số cổng vào thư mục riêng; Eve
   chỉ nói chuyện với đúng chương trình mình đã mở, nên không phần mềm nào đứng vào nhận thay. Claude Code không phải mã nguồn mở nên không
   nằm trong bộ cài (chủ dự án chọn ngày 24/12/2026): Eve tự tải ngầm ở lần mở đầu, không hỏi (ngày 25/12/2026), từ tệp Anthropic phát hành trên PyPI, chỉ nhận đúng phiên bản và SHA-256 ghi trong gói. Nó nằm ở
   thư mục `claude-code` cạnh `app`, được giữ khi Eve cập nhật. Người dùng đăng nhập trong
   cửa sổ của chính nó.
   WebView2 là một phần của Windows, nhưng Windows 10 mới cài hoặc không cập nhật có thể chưa có. Khi thiếu, bộ
   cài tự tải bộ cài nhỏ (Evergreen Bootstrapper) của Microsoft rồi chạy ngầm, không cần quyền quản trị. Địa chỉ đó
   luôn trỏ tới bản mới nhất nên không ghim được SHA-256; Eve chỉ chạy tệp có chữ ký hợp lệ của
   "Microsoft Corporation". Không tải được thì Eve vẫn cài xong rồi đề nghị lại ở lần mở đầu.
9. **Phát hành qua GitHub bằng bộ cài `.exe` chưa ký** (chủ dự án chọn ngày 24/12/2026, thay W6).
   - Bộ cài làm bằng NSIS 3.12, cài cho đúng một tài khoản, không cần quyền quản trị. Người dùng chọn
     thư mục phần mềm và thư mục dữ liệu; chữ tiếng Việt trước, đổi sang tiếng Anh ngay trong hộp thoại.
     Phải tick đồng ý điều khoản và miễn trừ trách nhiệm mới cài được, kể cả khi cài bằng dòng lệnh
     (`/ACCEPT`). Điều khoản đổi số thì lần cập nhật sau hỏi lại.
   - Bên cạnh bộ cài đủ có `EveBrain-Setup-Web.exe`, dưới 1 MB (`desktop/windows/tai-ve`, chủ dự án yêu cầu
     ngày 25/12/2026). Nó mang sẵn địa chỉ, kích thước và SHA-256 của đúng bộ cài cùng lần dựng, tải về
     thư mục tạm chỉ tài khoản đó mở được, tải tiếp khi đứt mạng, kiểm rồi mở. Mọi câu hỏi và điều khoản
     vẫn ở bộ cài đủ.
   - Lối tắt và cửa sổ mang chung mã `EveOne.EveBrain`. Nhờ vậy Windows 11 bản mới cho Eve xin ghim vào
     taskbar: Eve xin đúng một lần, sau hai bước đầu, bằng câu hỏi của chính Windows. Gỡ Eve thì bỏ ghim.
   - Thư mục phần mềm chỉ cho tài khoản đó, nhóm quản trị và Windows ghi. Không nhận ổ mạng, ổ rời, ổ
     không có phân quyền, thư mục đang có tệp khác, hay thư mục dữ liệu nằm trong thư mục phần mềm.
     Một chương trình nhỏ (`desktop/windows/thu-muc`) lo phần NSIS không làm được: tạo thư mục kín ngay
     từ đầu, xoá mà không đi theo liên kết, từ chối thư mục của tài khoản khác, nhận ra thư mục cha mà
     tài khoản khác đổi tên được. Eve kiểm lại thư mục dữ liệu mỗi lần mở.
   - Trong thư mục phần mềm, chương trình nằm ở `app`. Bản mới bung ở `moi`, bản cũ chờ ở `cu` rồi mới
     đổi tên thay nhau, tất cả bên trong thư mục đã kín nên tài khoản khác không chen vào được. Mất
     điện giữa chừng thì lần cài sau nhận lại bản cũ. Tệp `.evebrain` đánh dấu thư mục của bộ cài.
   - **Tự cập nhật.** Windows không biết ai làm ra tệp chưa ký, nên Eve tự kiểm: chỉ tin thẻ git
     `windows-vX.Y.Z` ký bằng khoá phát hành, nội dung ghi kích thước và SHA-256 của bộ cài. Khoá công
     khai nằm trong Eve. Eve hỏi GitHub
     hai lần mỗi ngày, chỉ tải và cài khi người dùng bấm. Không bao giờ hạ phiên bản.
   - Chứng thực được tạo ngay trong job dựng bộ cài, trước khi đem tệp đi cài thử ở một máy khác.
   - **Trước khi ký,** máy của chủ dự án kiểm chứng thực nguồn gốc (attestation) của bộ cài: đúng workflow
     của kho này, đúng commit mà tag `eve-vX.Y.Z` do chủ dự án ký đang chỉ tới. Ai chiếm được tài khoản
     GitHub thì thay được tệp trên trang Release nhưng không qua được bước này. Script ký cũng được lấy
     từ chính tag đó, không lấy từ nhánh.
   - Tự khởi động cùng Windows bật sẵn ở bước chào mừng, người dùng tắt được ngay tại đó (chủ dự án chọn ngày 25/12/2026).
   - Lần mở đầu chỉ hỏi tên, múi giờ (sẵn giờ Việt Nam) rồi cách chạy cùng Windows. Kết nối Model nằm trong
     Models AI bên trong Eve, không hỏi ở ngoài (chủ dự án chọn ngày 25/12/2026).
10. **Cuộc họp, video và ảnh của khách.** ffmpeg 9.1 (bản dựng LGPL) đi kèm gói. Windows không có `setrlimit`
    và không có tệp chỉ nằm trong bộ nhớ, nên: tiến trình đọc tệp lạ nằm trong một Job Object giới hạn bộ
    nhớ, thời gian CPU, số tiến trình và kết thúc cùng tiến trình đã mở nó; tệp phải đọc ngược xuôi (mp4, m4a) được
    đặt tạm trong `tam` của thư mục dữ liệu, nơi chỉ tài khoản đó mở được. Windows tự xoá khi đóng, kể cả khi Eve bị
    tắt ngang; mất điện thì lần mở sau dọn. Trần bộ nhớ của tiến trình tính theo **Mức dùng máy**, tệp của khách
    mở lần lượt từng tệp, vì máy chủ Eve dùng chung một trần với chúng. Tiến trình này chạy bằng chính tài khoản
    Windows của người dùng: chưa có lớp ngăn như container của bản Docker. Không có giới hạn số tệp
    được ghi như trên Linux: ffmpeg chỉ được chỉ định ghi ra đầu ra. Biên bản PDF dùng Times New Roman có sẵn
    của Windows.
11. **Chưa có ở bản đầu** (W3): chạy script của kỹ năng do người khác viết, vì hộp cát hiện là
    container Linux.

## Phương án đã loại

| Phương án | Vì sao loại |
|---|---|
| Docker Desktop | Nặng, giấy phép trả phí với công ty lớn, người dùng phải tự cài |
| WSL2 kèm bộ cài Linux | Cần bật tính năng Windows và khởi động lại, tốn RAM cố định, khó cập nhật |
| Electron | Nặng hơn WebView2 khoảng 150 MB đĩa và nhiều RAM hơn |
| Viết lại lõi bằng ngôn ngữ khác | Hai bộ mã phải giữ giống nhau |
| Gói MSIX qua Microsoft Store | Store cần tài khoản công ty vì Eve giữ API key; chủ dự án là cá nhân. Mã của gói này còn trong lịch sử git |
| Inno Setup, WiX | NSIS đủ dùng, giấy phép zlib tự do, đổi ngôn ngữ ngay trên trang đang mở được |

## Rủi ro còn lại

- Bộ cài chưa ký nên trình duyệt và SmartScreen cảnh báo ở lần cài đầu. Máy bật **Smart App Control**
  chặn hẳn phần mềm chưa ký, không có nút bỏ qua cho từng phần mềm: các máy đó chưa dùng được Eve.
  Mua chứng chỉ ký mã sau này thì chỉ thêm một bước vào lúc đóng gói.
- Lần cài đầu, người dùng dựa vào HTTPS và trang GitHub; SHA-256 đăng kèm chỉ giúp phát hiện tệp hỏng
  hoặc bị thay ở nơi khác. Từ lần cập nhật đầu tiên trở đi mới có chữ ký của khoá phát hành.
- Ai chặn được đường tới GitHub, hoặc chiếm được tài khoản GitHub, có thể giấu bản mới để máy ở lại bản
  cũ. Eve không cài bản lạ, nhưng cũng không tự biết là có bản mới. Vì vậy Cài đặt chỉ ghi "Không có bản mới"
  kèm giờ kiểm tra.
- Chứng thực nguồn gốc dựa vào GitHub Actions và Sigstore. Hai nơi này bị xâm nhập thì bước kiểm không còn
  giá trị; việc cài thử trong máy ảo trước khi ký là lớp còn lại.

- `O_NOFOLLOW` không có trên Windows: `hostos.open_fd` tự kiểm liên kết và junction trước rồi sau khi
  mở. Có khe rất ngắn giữa hai bước, chỉ phần mềm đang chạy bằng chính tài khoản đó lợi dụng được.
- Phần mềm khác chạy cùng tài khoản Windows đọc được thư mục dữ liệu, như với mọi phần mềm máy tính.
  Dữ liệu mật trong đó vẫn mã hoá bằng khoá chính, nhưng khoá nằm cùng thư mục.
- SmartScreen của WebView2 để tắt: cửa sổ chỉ mở Eve trên chính máy này, còn bật lên thì địa chỉ các
  trang được gửi về Microsoft. Trang ngoài luôn mở bằng trình duyệt của người dùng, nơi có SmartScreen.
  Vì vậy tệp người khác gửi qua Chatbot hay Hộp thư, khi lưu từ Eve, không được WebView2 chấm uy tín;
  Microsoft Defender và cảnh báo của Windows khi mở tệp vẫn làm việc.
- Khôi phục một bản sao lưu tạo trước khi đặt PIN thì Eve trở lại lúc chưa có PIN, mở ra không khoá.
  Người khôi phục được bản đó đã mở được thư mục dữ liệu của tài khoản Windows ấy.
- Máy GitHub là Windows Server. Trước khi phát hành phải thử trên Windows 10 22H2 và Windows 11 thật.
