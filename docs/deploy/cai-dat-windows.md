# Eve cho Windows 10 và 11

> Có từ v0.1.33. Thiết kế: [ADR 0029](../adr/0029-eve-cho-windows.md). ISO/IEC 27001:2022:
> A.5.15 (kiểm soát truy cập), A.8.9 (quản lý cấu hình), A.8.13 (sao lưu), A.8.32 (quản lý thay đổi).

Eve chạy như một phần mềm Windows: có cửa sổ riêng, biểu tượng ở khay cạnh đồng hồ và thông báo của
Windows. Không cần Docker hay WSL, không mở trong trình duyệt.

## 1. Điều kiện của máy

| Hạng mục | Yêu cầu |
|---|---|
| Hệ điều hành | Windows 10 bản 22H2 hoặc Windows 11, 64 bit (x64). Windows Server và máy ARM chưa hỗ trợ |
| RAM | Tối thiểu 8 GB. Từ 16 GB thì dùng được mức Mạnh |
| Đĩa trống | Khoảng 3,2 GB lúc cài, 3,5 GB lúc cập nhật. Phần mềm dùng khoảng 1,3 GB, có Claude Code thì thêm 0,3 GB, thêm chỗ cho dữ liệu. Eve cần luôn còn ít nhất 1 GB trống để mở |
| WebView2 | Có sẵn trong Windows 11 và Windows 10 đã cập nhật. Máy chưa có thì bộ cài tự tải từ Microsoft rồi cài, cần mạng và thêm vài phút. Gỡ Eve thì WebView2 vẫn ở lại vì phần mềm khác cũng dùng |
| Mạng | Cần Internet để dùng Models trực tuyến. Dùng Ollama trên máy thì không cần |
| Smart App Control | Phải tắt. Đây là tính năng của Windows 11 chặn mọi phần mềm chưa ký (mục 2) |

## 2. Tải và cài

1. Mở trang [Releases](https://github.com/trungnt-1987/Brain-Eve/releases/latest), tải
   **EveBrain-Setup.exe**. Chỉ tải ở trang này. Trình duyệt có thể báo tệp ít người tải: chọn giữ lại.
   Có hai tệp: `EveBrain-Setup.exe` (khoảng 500 MB) có đủ mọi thứ, `EveBrain-Setup-Web.exe` (dưới 1 MB) tự tải tệp kia
   của đúng phiên bản đó, kiểm mã băm rồi mở. Mạng hay đứt hoặc cài nhiều máy thì dùng tệp đủ.
2. Mở tệp vừa tải. Bộ cài chưa ký bằng chứng chỉ trả phí nên Windows hiện "Windows protected your PC":
   bấm **More info > Run anyway**. Ai ký, ký những gì: [Code signing policy](../CODE_SIGNING_POLICY.md).
3. Đọc điều khoản, tick **Tôi đã đọc và đồng ý** rồi bấm **Tiếp tục**. Chọn **English** ở góc phải để
   đổi ngôn ngữ, lúc nào cũng được.
4. Chọn nơi lưu, hoặc giữ nguyên hai thư mục có sẵn, rồi bấm **Cài đặt**.

| Thư mục | Mặc định | Ghi chú |
|---|---|---|
| Phần mềm | `C:\Users\<tên>\AppData\Local\Programs\EveBrain` | Chương trình nằm trong thư mục con `app`, được thay toàn bộ mỗi lần cập nhật |
| Dữ liệu | `C:\Users\<tên>\EveBrain` | Hội thoại, ghi chú, tệp, bản sao lưu. Được giữ khi cập nhật hoặc gỡ |

Cả hai phải nằm trên ổ cứng của máy (NTFS). Bộ cài không nhận ổ mạng, USB, thư mục OneDrive. Muốn dùng ổ
khác thì chọn một thư mục mới ngay trong ổ đĩa, ví dụ `D:\EveBrain`. Bộ cài hỏi lại khi tài khoản Windows
khác trên máy có thể đổi tên thư mục chứa nơi vừa chọn. Nó từ chối thư mục của tài khoản khác.

**Kiểm tệp tải về** (không bắt buộc): chạy `Get-FileHash EveBrain-Setup.exe` trong PowerShell rồi so với
tệp `EveBrain-Setup.exe.sha256` trên trang Releases.

**Smart App Control** không có nút bỏ qua cho từng phần mềm. Máy nào đang bật thì xem ở **Windows Security >
App & browser control > Smart App Control settings**. Tắt nó làm máy bớt một lớp bảo vệ với mọi phần
mềm, bản Windows cũ còn không bật lại được. Máy của công ty hãy hỏi người quản trị trước.

**Cài hàng loạt**, không hiện cửa sổ. `/ACCEPT` nghĩa là người cài đồng ý điều khoản; `/D=` phải đứng cuối,
không có dấu ngoặc kép:

```
EveBrain-Setup.exe /S /ACCEPT /DATA=D:\Du-lieu\EveBrain /D=D:\Phan-mem\EveBrain
```

Thêm `/CLAUDE=0` nếu không cần Claude Code.

Mã trả về: 0 xong, 1 người dùng huỷ, 2 không cài được, 3 Windows không phù hợp, 4 chưa đồng ý điều khoản,
5 Eve đang được dùng, 6 ổ đĩa không đủ chỗ. Cài không hiện cửa sổ thì bộ cài từ chối (mã 2) những nơi mà tài khoản khác
có thể thay thư mục.

## 3. Lần mở đầu

Eve hỏi hai bước, bước nào cũng đổi lại được sau này:

1. Tên gọi và múi giờ (chọn sẵn giờ Việt Nam).
2. Có chạy cùng Windows không (bật sẵn), bấm nút đóng thì thu xuống khay hay thoát hẳn.

Sau đó vào **Cài đặt > Models AI** để kết nối một Model: API key, Claude Code hoặc Ollama trên máy.

**Ghim vào taskbar.** Xong hai bước thì Windows 11 bản mới (từ bản cập nhật tháng 2/2026) tự hỏi một lần có
ghim EveBrain vào taskbar không, bấm **Yes** là xong. Windows không cho phần mềm tự ghim mà không hỏi.
Trên Windows 10 và Windows 11 cũ: khi Eve đang mở, bấm chuột phải vào biểu tượng của Eve trên taskbar, chọn
**Pin to taskbar**.

**Trong Start.** EveBrain có sẵn trong danh sách ứng dụng: bấm Start rồi gõ `EveBrain`. Muốn đặt lên phần
**Pinned** thì bấm chuột phải vào EveBrain, chọn **Pin to Start**. Windows không cho phần mềm ngoài Microsoft Store tự làm việc này.

## 4. Khoá Eve

Mặc định ai mở được tài khoản Windows thì mở được Eve. Muốn thêm một lớp: bấm nút khoá, Eve đề nghị
đặt **mã PIN 6 số** kèm **mật khẩu Eve**. Từ đó Eve khoá mỗi lần mở lên, khi bấm nút khoá
hoặc khi Windows khoá màn hình. Các việc nhạy cảm cũng hỏi lại mã PIN hoặc mật khẩu.

Hãy giữ mật khẩu Eve ở nơi an toàn: quên cả mã PIN lẫn mật khẩu thì không mở được dữ liệu từ trong Eve.
Phải đặt mật khẩu trước khi bật **Truy cập từ xa**. Trên chính máy này, Eve chỉ mở bằng cửa sổ
EveBrain, trình duyệt không đăng nhập được. Từ thiết bị khác thì đăng nhập bằng mật khẩu qua Truy cập từ xa.

## 5. Cài đặt riêng của Windows

**Cài đặt hệ thống > Eve trên Windows:**

| Mục | Ý nghĩa |
|---|---|
| Chạy cùng Windows | Bật sẵn ở lần mở đầu. Nhắc hẹn, Chatbot và việc định kỳ chỉ hoạt động khi Eve đang chạy |
| Đóng cửa sổ thì thu xuống khay | Tắt thì nút X thoát hẳn Eve |
| Khoá Eve khi Windows khoá màn hình | Cần đặt mã PIN trước |
| Mức dùng máy | Tiết kiệm: tối đa 1 GB RAM. Cân bằng: tối đa 2 GB. Mạnh: tối đa 4 GB |
| Thư mục dữ liệu, Nhật ký hoạt động | Mở bằng File Explorer |

## 6. Dữ liệu

Mọi dữ liệu nằm ở thư mục chọn lúc cài, xem lại ở **Cài đặt hệ thống > Eve trên Windows**. Chỉ tài khoản đó, quản trị viên của máy và Windows mở được.

| Việc | Cách làm |
|---|---|
| Sao lưu | Màn hình **Sao lưu** trong Eve, như bản trên máy chủ. Trước khi nâng cấp, Eve tự sao lưu |
| Chuyển sang máy khác | Tạo bản sao lưu kèm **Tệp khoá khôi phục**, cài Eve ở máy mới rồi khôi phục |
| Đổi chỗ thư mục dữ liệu | Thoát hẳn Eve, gỡ EveBrain, chuyển cả thư mục sang chỗ mới, chạy lại bộ cài rồi chọn thư mục đó ở ô **Thư mục dữ liệu** |
| Gỡ Eve | **Settings > Apps > Installed apps > EveBrain > Uninstall**. Thư mục dữ liệu được giữ lại, muốn xoá hết thì tự xoá thư mục |

**Eve báo thư mục dữ liệu chưa kín, hoặc bộ cài báo thư mục thuộc tài khoản khác.** Thường gặp sau khi cài lại
Windows, hoặc khi chép dữ liệu bằng một tài khoản khác. Nếu chắc chắn đó là dữ liệu của mình, lấy lại quyền
sở hữu bằng tài khoản quản trị: bấm phải thư mục dữ liệu, **Properties > Security > Advanced**, dòng **Owner** chọn
**Change**, nhập tài khoản đang dùng, tick **Replace owner on subcontainers and objects**, bấm **OK** rồi mở lại Eve.

Không đặt thư mục này trong OneDrive hay phần mềm đồng bộ khác: tệp dữ liệu đang mở có thể hỏng.

Máy tắt giữa lúc đang khôi phục bản sao lưu thì lần mở sau Eve tự làm tiếp. Tên tệp và thư mục theo quy
tắc của Windows: không kết thúc bằng dấu chấm, không dùng các tên `CON`, `NUL`, `COM1`...

Tệp người khác gửi tới Eve cần được cẩn thận như tệp đính kèm trong thư: chỉ mở khi biết người gửi.

## 7. Cập nhật

Eve hỏi GitHub hai lần mỗi ngày. Có bản mới thì một dòng hiện ở đầu cửa sổ:

| Nút | Việc Eve làm |
|---|---|
| Có gì mới | Hiện các thay đổi của bản mới |
| Tối nay | Tải và cài sau 22:00, khi không ai dùng máy trong 10 phút, Eve không có việc đang chạy và không ghi âm cuộc họp. Bản có điều khoản mới thì Eve chờ người dùng bấm **Cập nhật ngay** để đọc và đồng ý |
| Cập nhật ngay | Tải, đóng Eve, cài rồi tự mở lại. Đang ghi âm cuộc họp thì Eve chờ ghi xong mới cài |
| X | Ẩn dòng này cho tới bản sau |

Không bấm thì Eve không tải bản mới. **Kiểm tra bản mới** nằm ở **Cài đặt hệ thống > Eve trên Windows**. Eve chỉ cài
tệp khớp với nội dung chủ dự án đã ký, tệp khác bị bỏ. Cập nhật không thành thì bản đang dùng vẫn chạy, dòng
trên cửa sổ nêu lý do.

**Mất điện giữa lúc thay phần mềm** (vài giây cuối): biểu tượng EveBrain có thể không mở được. Tải
bộ cài **mới nhất** ở trang Releases rồi chạy, không dùng tệp cũ còn trong thư mục Downloads. Dữ liệu không bị
ảnh hưởng.

**Phần mềm diệt virus xoá mất `EveBrain.exe`:** khôi phục tệp trong phần mềm đó, hoặc chạy lại bộ cài vào đúng
thư mục cũ.

**Claude Code** không nằm trong bộ cài. Eve tự tải bản Anthropic phát hành (khoảng 160 MB, chiếm khoảng 310 MB)
ở lần mở đầu, ngầm trong lúc dùng, rồi giữ lại khi cập nhật. Đã cài với `/CLAUDE=0` mà sau này cần thì vào
**Models AI > Claude Code**, bấm **Tải Claude Code**.
Mạng đứt thì Eve tự tải tiếp phần còn thiếu. Phần mềm diệt virus xoá hoặc chặn `claude.exe` thì cho phép tệp đó rồi bấm
**Thử lại**. Trong lúc chờ, Eve trả lời bằng Model kế tiếp đã kết nối.

**Quay lại bản cũ:** tải bản cũ ở trang Releases rồi cài đè lên, không cần gỡ. Dữ liệu đã được bản mới nâng cấp thì
bản cũ không mở; màn hình báo lỗi có nút **Khôi phục bản sao lưu** để dùng bản Eve tự sao lưu ngay trước khi nâng cấp.

## 8. Khi Eve không mở được

Eve tự khởi động lại phần lõi tối đa ba lần. Vẫn lỗi thì cửa sổ nêu lý do kèm các nút:

| Nút | Khi nào dùng |
|---|---|
| Thử lại | Sau khi đã xử lý lý do trên màn hình, ví dụ đĩa đầy |
| Khôi phục bản sao lưu | Dữ liệu hỏng. Eve dùng bản sao lưu tốt gần nhất, dữ liệu đang có được cất riêng |
| Mở thư mục dữ liệu | Màn hình báo thiếu khoá: chép **Tệp khoá khôi phục** (`eve-tep-khoa-khoi-phuc-….json`) vào thư mục này rồi bấm Khôi phục bản sao lưu. Dùng xong Eve cất tệp này vào thư mục `keys` |
| Mở nhật ký | Gửi kèm khi báo lỗi. Nhật ký không chứa mật khẩu và API key |

## 9. Khác với bản trên máy chủ

- **Chưa chạy script của kỹ năng do người khác viết.** Bản sau mới có.
- Máy tắt hoặc ngủ thì Eve cũng dừng. Chatbot cần trực cả ngày nên đặt trên máy chủ.
- **Ghi âm Cuộc họp** chạy tiếp khi cửa sổ thu xuống khay. Máy ngủ hoặc thoát hẳn Eve thì dừng ghi; phần
  đã ghi được giữ lại. Đang ghi mà bấm thoát thì Eve hỏi lại. Lần đầu bấm **Bắt đầu ghi**, Windows hỏi quyền dùng micro: chọn cho phép.
- **Zalo cá nhân** mặc định tắt. Đây là kết nối chưa chính thức: Zalo có thể khoá tài khoản, chỉ nên
  dùng tài khoản phụ.
