# Chính sách quyền riêng tư / Privacy Policy

Ứng dụng: **Eve Brain** (mã nguồn mở, giấy phép MIT) · https://github.com/trungnt-1987/Brain-Eve
Cập nhật lần cuối / Last updated: 25/12/2026

---

## Tiếng Việt

### 1. Eve Brain là gì
Eve Brain là phần mềm **do người dùng tự cài và tự vận hành trên máy hoặc máy chủ của mình**. Mỗi bản cài đặt hoạt động độc lập, có một chủ sở hữu. Người phát triển Eve Brain **không vận hành máy chủ trung tâm** nhận dữ liệu của người dùng, không có tài khoản trung tâm và không gắn mã theo dõi hay thống kê sử dụng vào phần mềm.

### 2. Dữ liệu nằm ở đâu
Ghi chú, hội thoại, tệp và cấu hình của bạn nằm trên máy hoặc máy chủ nơi bạn cài Eve. Người phát triển không nhìn thấy và không nhận được các dữ liệu đó.

Trên **Windows**, dữ liệu nằm trong thư mục bạn chọn lúc cài (mặc định `C:\Users\<tên>\EveBrain`), chỉ tài khoản Windows của bạn, quản trị viên của máy và Windows mở được. Gỡ phần mềm không xoá thư mục này. Hai lần mỗi ngày Eve hỏi GitHub xem có bản mới không, GitHub thấy địa chỉ IP của máy như khi mở một trang web. Eve không gửi kèm mã máy, phiên bản hay nội dung nào của bạn. Eve tự tải Claude Code từ PyPI, nơi Anthropic phát hành, ở lần mở đầu hoặc khi bản mới cần; PyPI cũng thấy địa chỉ IP. Máy nào chưa có Microsoft Edge WebView2 Runtime, phần dùng để hiện cửa sổ, thì bộ cài hoặc Eve tải nó từ Microsoft. Thời điểm bạn đồng ý điều khoản chỉ được ghi trong Windows trên chính máy đó.

### 3. Sao lưu lên Google Drive
Nếu bạn bật **Sao lưu lên đám mây** và kết nối Google Drive:

- Eve xin quyền `https://www.googleapis.com/auth/drive.file`. Quyền này **chỉ cho phép Eve xem và sửa các tệp do chính Eve tạo** trong thư mục sao lưu (mặc định `Eve Brain Backup`). Eve không đọc, liệt kê hay xoá các tệp khác trong Drive của bạn.
- Eve cũng đọc địa chỉ email của tài khoản Google đã kết nối (phạm vi `openid email`), chỉ để hiển thị cho bạn biết đang kết nối tài khoản nào.
- Bản sao lưu được **mã hoá trên máy của bạn trước khi gửi đi** bằng mã trong Tệp khoá khôi phục, mặc định bật. Google chỉ lưu tệp đã mã hoá và không đọc được nội dung.
- Mã truy cập và mã làm mới của Google được lưu **chỉ trên máy chủ Eve của bạn**, trong kho bí mật của Eve. Chúng không được gửi cho người phát triển hay bên thứ ba nào.
- Bạn có thể ngắt kết nối bất cứ lúc nào trong màn hình **Sao lưu**, hoặc thu hồi quyền tại https://myaccount.google.com/permissions.

### 4. Cam kết với dữ liệu người dùng Google
Việc Eve Brain sử dụng và chuyển giao thông tin nhận từ các API của Google tuân thủ [Chính sách Dữ liệu Người dùng của Google API Services](https://developers.google.com/terms/api-services-user-data-policy), bao gồm các yêu cầu về Sử dụng Hạn chế (Limited Use). Cụ thể:

- Chỉ dùng dữ liệu Google để cung cấp tính năng sao lưu và khôi phục mà bạn bật.
- Không bán, không chia sẻ cho bên thứ ba, không dùng cho quảng cáo.
- Không dùng để huấn luyện mô hình AI chung.
- Người phát triển không đọc dữ liệu này; Eve chạy hoàn toàn trên hệ thống của bạn.

### 5. Các dịch vụ khác bạn tự bật
Eve có thể kết nối các dịch vụ bạn chọn (Microsoft OneDrive, GitHub, nhà cung cấp Models AI, Telegram, Zalo, v.v.). Mỗi dịch vụ có chính sách riêng của nhà cung cấp. Dữ liệu chỉ được gửi tới dịch vụ đó khi bạn bật tính năng tương ứng.

### 6. Quyền của bạn và liên hệ
Bạn toàn quyền xem, xuất, xoá dữ liệu trên bản cài của mình cũng như ngắt mọi kết nối. Câu hỏi về quyền riêng tư: mở một Issue tại https://github.com/trungnt-1987/Brain-Eve/issues hoặc báo lỗ hổng theo [SECURITY.md](../SECURITY.md).

Khi chính sách thay đổi, ngày "Cập nhật lần cuối" ở đầu trang sẽ đổi và lịch sử thay đổi nằm trong lịch sử Git của tệp này.

---

## English

### 1. What Eve Brain is
Eve Brain is open-source software (MIT licence) that **you install and run on your own computer or server**. Each installation is independent and has a single owner. The developer **does not operate a central server** that receives your data, has no central accounts, and ships no tracking or usage analytics in the software.

### 2. Where your data lives
Your notes, conversations, files and settings stay on the machine where you installed Eve. The developer does not see or receive them.

On **Windows** the data is in the folder you choose during setup (`C:\Users\<name>\EveBrain` unless you change it). Only your Windows account, the computer's administrators and Windows itself can open it. Removing the program does not delete it. Twice a day Eve asks GitHub whether there is a newer version; GitHub sees the computer's IP address, as with any web page. Eve sends no machine ID, version or content of yours with it. At its first start, or when a new version needs it, Eve downloads Claude Code from PyPI, where Anthropic publishes it; PyPI sees the IP address too. If the computer does not have the Microsoft Edge WebView2 Runtime, which shows the window, the setup or Eve downloads it from Microsoft. The time you agreed to the terms is only written down in Windows on that computer.

### 3. Backup to Google Drive
If you turn on **Cloud backup** and connect Google Drive:

- Eve requests the scope `https://www.googleapis.com/auth/drive.file`. It **only lets Eve see and edit files that Eve itself created** in the backup folder (default `Eve Brain Backup`). Eve cannot read, list or delete any other file in your Drive.
- Eve also reads the email address of the connected Google account (scope `openid email`), only to show you which account is connected.
- Backups are **encrypted on your machine before upload** with the code in your Recovery Key File (on by default). Google stores only encrypted files and cannot read their contents.
- Google access and refresh tokens are kept **only on your own Eve server**, in Eve's secret store. They are never sent to the developer or any third party.
- You can disconnect at any time on the **Backup** screen, or revoke access at https://myaccount.google.com/permissions.

### 4. Google user data
Eve Brain's use and transfer of information received from Google APIs adheres to the [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy), including the Limited Use requirements. In particular:

- Google data is used only to provide the backup and restore features you enable.
- It is not sold, not shared with third parties, and not used for advertising.
- It is not used to develop or train generalised AI models.
- The developer cannot read this data; Eve runs entirely on your own system.

### 5. Other services you enable
Eve can connect services you choose (Microsoft OneDrive, GitHub, AI Model providers, Telegram, Zalo, and others). Each has its own provider policy. Data goes to a service only when you turn the matching feature on.

### 6. Your rights and contact
You can view, export and delete the data on your installation and disconnect any service. For privacy questions, open an issue at https://github.com/trungnt-1987/Brain-Eve/issues, or report vulnerabilities as described in [SECURITY.md](../SECURITY.md).

When this policy changes, the "Last updated" date above changes and the change history is in the Git history of this file.
