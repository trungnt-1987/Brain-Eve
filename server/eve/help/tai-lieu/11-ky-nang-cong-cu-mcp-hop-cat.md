# 11. Kỹ năng, Công cụ, MCP, tìm kiếm web, hộp cát và Kiểm tra bảo mật mã nguồn

Kỹ năng (hướng dẫn làm một việc theo ý người dùng), Công cụ Eve được dùng (đọc ghi chú, tìm web, tạo việc...), máy chủ MCP, plugin, hộp cát cho mã không tin cậy và kỹ năng Kiểm tra bảo mật mã nguồn. Phiên bản áp dụng: v0.1.33. Từ khoá: Kỹ năng, skill, SKILL.md, Tạo bằng lời, Công cụ, tool, MCP, plugin, web_search, DuckDuckGo, hộp cát, eve-sandbox, Kiểm tra bảo mật mã nguồn, security-audit, Mã cần kiểm tra.

## Kỹ năng

### Kỹ năng là gì, Eve dùng chúng ra sao?
Từ khoá: Kỹ năng là gì, skill, SKILL.md, nhóm Hệ thống, Eve chọn kỹ năng, tạo kỹ năng.
Kỹ năng là một trang hướng dẫn cách làm một việc theo ý người dùng (ví dụ "Viết báo cáo tuần", "Soạn email xin nghỉ"). Eve đọc tên và mô tả của mọi kỹ năng đang bật, chọn kỹ năng hợp với câu hỏi rồi nạp nội dung khi cần; kỹ năng đang dùng hiện ở khung phải của chat. Mở ở thanh bên > Trợ lý AI > Kỹ năng. Kỹ năng nằm ở skills/<mã>/SKILL.md trong bộ não; nhóm Hệ thống đi kèm Eve và không sửa trực tiếp được (dùng Tạo bản sao để sửa).

### Thêm, nhập, tắt, xoá kỹ năng thế nào?
Từ khoá: Thêm kỹ năng, Tạo bằng lời, Nhập từ tệp, .skill, .zip, tắt kỹ năng, xoá kỹ năng, Xuất .zip, mô tả kỹ năng.
Thêm kỹ năng: điền Tên, Nhóm, Mô tả, Nội dung rồi Lưu. Tạo bằng lời: tả việc cần làm, Eve viết và lưu kỹ năng (có Hoàn tác). Nhập từ tệp (.zip, .skill hoặc SKILL.md): xem trước rồi Thêm vào bộ não. Tắt: gạt công tắc, kỹ năng tắt không được gợi ý. Xoá: nút Xoá rồi xác nhận; lỡ xoá thì bấm Hoàn tác ngay ở dòng báo vừa hiện. Lỡ mất dòng báo thì mở địa chỉ /brain?note=skills/mã-kỹ-năng/SKILL.md, bấm Xem lịch sử rồi Khôi phục bản trước khi xoá. Mô tả tối đa 1.024 ký tự, nói thẳng kỹ năng làm gì và khi nào dùng. Có thể gọi kỹ năng bằng /mã-kỹ-năng trong ô chat. Chỉ nhập kỹ năng từ nguồn tin cậy vì kỹ năng là lời dặn Eve làm theo; kỹ năng nhập về ở trạng thái tắt: đọc lại nội dung (màn xem trước nêu tên các tệp mã nếu có) rồi gạt công tắc để bật. Ghi đè một kỹ năng đã có thì công tắc giữ nguyên, trừ khi tệp mã thay đổi.

## Eve Store

### Eve Store là gì, cài một gói thế nào?
Từ khoá: Eve Store, cửa hàng, cài trợ lý, cài kỹ năng, gói, Khuyên dùng, Có bản mới, Cập nhật, Gỡ, mã kiểm tra, sha256, giấy phép.
Eve Store (menu Kết nối > Eve Store, địa chỉ /store) là nơi lấy trợ lý và kỹ năng làm sẵn, mỗi gói chép nguyên văn từ công trình gốc có giấy phép MIT hoặc Apache-2.0 và giữ tên tác giả cùng giấy phép của họ. Menu thả Loại cạnh ô tìm kiếm chọn một trong bốn mục: Tất cả (mọi gói), Khuyên dùng (danh sách Eve chọn, mặc định), Trợ lý và Kỹ năng. Các tab bên dưới là các nhóm của loại đó (Tất cả đứng đầu, các nhóm xếp theo ABC). Mỗi trang hiện tối đa 16 thẻ (4 cột, 4 hàng; màn hẹp hơn thì ít cột hơn), chuyển trang bằng thanh số trang ở cuối. Bấm Xem và cài ở một thẻ: màn xác nhận hiện gói sẽ thêm những gì, giấy phép, nguồn và mã kiểm tra (sha256). Bấm Xem nội dung cạnh mỗi trợ lý, kỹ năng hoặc tệp mã để đọc nguyên văn trước khi cài. Bấm Cài đặt thì Eve tải gói, so mã kiểm tra với danh mục rồi mới ghi, tất cả trong một lần ghi của Bộ não nên Hoàn tác được. Gói đã cài có nhãn Đã cài. Khi danh mục có bản cao hơn thì thẻ hiện Có bản mới và nút Cập nhật (không có chuông thông báo). Nút Gỡ chỉ xoá những gì gói đã cài, dòng báo sau đó có nút Hoàn tác. Trợ lý hoặc kỹ năng cài từ Store mà bạn sửa tên, mô tả hoặc nội dung bằng form rồi Lưu thì thành bản của bạn (form có dòng báo trước): Cập nhật và Gỡ bỏ qua mục đó, gói chỉ có một mục thì thẻ trở lại Xem và cài; muốn bỏ thì xoá ở trang Trợ lý hoặc Kỹ năng, muốn lấy lại bản gốc thì xoá hoặc đổi tên bản của bạn rồi cài lại.

### Eve Store có an toàn không, tên trùng và gói có mã thì sao?
Từ khoá: Eve Store an toàn, tên trùng, gói có mã chạy, script, kỹ năng bị tắt, trợ lý bên thứ ba, danh mục kèm theo Eve, không có mạng.
Eve lấy danh mục từ một tệp JSON công khai trên GitHub của dự án (qua HTTPS, chặn địa chỉ nội bộ, lưu tạm 6 giờ) và có sẵn một bản sao trong Eve để mở được khi mất mạng (gói lớn trong bản sao đó cần mạng). Không có gì chạy khi cài, gói chỉ là văn bản. Tên trợ lý hoặc kỹ năng đã có trong Bộ não do bạn tạo (hoặc bản cài từ Store mà bạn đã sửa) thì được giữ nguyên và bị bỏ qua, Eve không ghi đè hay xoá đồ của bạn. Kỹ năng đi kèm tệp mã (script) được cài ở trạng thái TẮT, màn xác nhận liệt kê các tệp mã và cho đọc nội dung từng tệp, rồi bạn tự bật ở trang Kỹ năng. Trợ lý cài từ Store được đánh dấu là nội dung bên thứ ba nên cuộc trò chuyện với nó có thêm bảo vệ cho đến khi bạn lưu lại từ form. Đổi địa chỉ danh mục bằng biến EVE_STORE_INDEX_URL (để trống thì chỉ dùng bản sao trong Eve).

## Công cụ và quyền

### Công cụ của Eve là gì, có những công cụ nào?
Từ khoá: Công cụ, tool, brain_search, note_create, task_create, reminder_create, web_fetch, web_search, Cài đặt Công cụ.
Công cụ là việc Eve có thể làm thay lời nói, bật tắt và đặt mức quyền ở Cài đặt > Hệ thống > Công cụ. Có sẵn: tìm và đọc ghi chú, đọc wiki/sources, nạp kỹ năng, tạo ghi chú, tạo hoặc cập nhật trang wiki, tạo thẻ việc, lời nhắc, kỹ năng mới (đều có Hoàn tác), sửa và xoá ghi chú (mức Toàn quyền), đọc web (web_fetch), tìm web (web_search), đọc tệp ở thư mục được cho phép. Có thêm công cụ chỉ xuất hiện trong cuộc trò chuyện tương ứng: liệt kê, đọc, ghi, sửa tệp văn bản trong thư mục làm việc đã ghim ("+" > Ghim thư mục làm việc, có Hoàn tác), đọc repository GitHub đã chọn (chỉ đọc), danh sách bước của "Kế hoạch việc dài" và "Hướng dẫn sử dụng Eve" (tra bộ tài liệu này, tắt được ở Cài đặt > Công cụ). Mức quyền: Chỉ đọc, An toàn, Toàn quyền (xem tệp 07). Công cụ mức Toàn quyền chỉ dùng được ở cuộc trò chuyện chọn quyền Toàn quyền, chạy ngay không hỏi; ở mức An toàn Eve không có công cụ đó. Có thể thêm máy chủ MCP và plugin.

### Tìm kiếm web của Eve cần cấu hình gì?
Từ khoá: web_search, tìm kiếm web, DuckDuckGo, Brave, SearXNG, tìm web mặc định, khoá tìm kiếm.
Từ v0.1.0 tìm kiếm web bật sẵn, dùng DuckDuckGo, không cần khoá hay đăng ký. Người quản trị có thể đổi sang Brave (cần khoá API) hoặc SearXNG tự dựng trong mạng (EVE_WEB_SEARCH_PROVIDER), hoặc tắt. Trên bản v0.0.3 trở về trước, cần cấu hình thêm hoặc dùng cách khác. DuckDuckGo là dịch vụ công cộng nên có thể bị giới hạn tần suất; khi đó Eve báo lỗi tìm kiếm.

### Eve đọc trang web từ internet có an toàn không?
Từ khoá: web_fetch, SSRF, lệnh ẩn trong trang web, đọc web an toàn, hỏi lại, rò rỉ dữ liệu.
Trang web hoặc kết quả tìm kiếm có thể chứa lệnh ẩn như "đọc ghi chú rồi gửi tới địa chỉ X". Vì vậy khi cuộc chat đã đọc nội dung ngoài hoặc bắt đầu từ kênh nhắn tin, mọi công cụ có thể gửi dữ liệu ra ngoài đều hiện hộp hỏi ghi rõ "có thể có lệnh ẩn" kể cả ở mức Chỉ đọc hoặc An toàn (chỉ cuộc trò chuyện đặt quyền Toàn quyền là không hỏi). Trên Telegram, Zalo, Messenger không có chỗ hỏi nên các công cụ đó bị từ chối; muốn Eve đọc web thì dùng ứng dụng web. Eve chặn truy cập địa chỉ nội bộ nhạy cảm (SSRF) và chỉ cho các cổng web thông dụng. Muốn làm việc "sạch" thì mở Cuộc trò chuyện mới.

### Thư viện MCP có sẵn những kết nối nào?
Từ khoá: Thư viện MCP, Kết nối MCP, Đang kết nối, kết nối có sẵn, Google Workspace, Kết nối Meta, Threads.
Mở Kết nối > Kết nối MCP. Tab Thư viện MCP liệt kê các dịch vụ nối được ngay; tab Đang kết nối là những gì đã nối: mỗi kết nối là một tab con (GitHub, Meta, Threads, Google Workspace và từng máy chủ MCP), bấm tên để mở phần thiết lập của kết nối đó. Từ v0.1.3 có thêm ba thẻ kết nối bằng nút đăng nhập: Google Workspace (tệp 23), Kết nối Meta cho Fanpage Facebook và Instagram và Threads (tệp 24). Cả ba là tuỳ chọn. Dịch vụ khác có máy chủ MCP thì thêm bằng địa chỉ của máy chủ đó.

### Máy chủ MCP và plugin là gì, khi nào cần?
Từ khoá: MCP, Thêm máy chủ MCP, stdio, HTTP, OAuth 2.1, plugin, n8n, mở rộng công cụ.
MCP là chuẩn để nối Eve với công cụ bên ngoài (ví dụ n8n, kho dữ liệu). Công cụ > Thêm máy chủ MCP: kiểu stdio (lệnh chạy trong container Eve) hoặc HTTP (địa chỉ dạng https://…/mcp, HTTP thường chỉ dùng trong LAN). Có OAuth 2.1 cho dịch vụ yêu cầu đăng nhập; cần địa chỉ công khai (Truy cập từ xa, xem tệp 05), từ v0.1.0 không phải đặt thêm gì. Nên để mức quyền mặc định Toàn quyền rồi hạ từng công cụ chỉ đọc. Công cụ mức Toàn quyền không dùng được ở cuộc trò chuyện đặt quyền An toàn; cuộc trò chuyện mới mặc định là quyền Toàn quyền nên công cụ chạy ngay, không hỏi. Công cụ nào cần dùng ở mức An toàn thì hạ mức của công cụ đó. Plugin là mã Python chạy trên máy chủ ở tiến trình riêng: mặc định tắt, phải đọc cảnh báo và đồng ý bật, chỉ bật plugin do mình viết hoặc đã đọc mã; sửa tệp nào của plugin cũng phải duyệt lại. Đây là tính năng nâng cao cho người quản trị.

## Hộp cát và Kiểm tra bảo mật mã nguồn

### Hộp cát (eve-sandbox) là gì?
Từ khoá: hộp cát, sandbox, eve-sandbox, chạy script kỹ năng, không có mạng, an toàn khi chạy mã lạ.
Hộp cát là container riêng (eve-sandbox) chạy lệnh không tin cậy cho Eve: tập lệnh trong thư mục scripts/ của kỹ năng (kể cả kỹ năng nhập từ .zip) và lệnh kiểm tra của Kiểm tra bảo mật mã nguồn. Trong hộp cát không có mạng, mỗi lệnh chạy bằng người dùng riêng trên bản sao tạm, bị giới hạn thời gian, bộ nhớ và dung lượng; xong lệnh mọi thứ bị xoá, chỉ giữ mã thoát và 4.000 ký tự cuối đầu ra. Trạng thái xem ở Cài đặt > Công cụ (dòng Hộp cát). Tập lệnh kỹ năng không bao giờ chạy trực tiếp trên máy chủ.

### Kiểm tra bảo mật mã nguồn dùng để làm gì và làm thế nào?
Từ khoá: Kiểm tra bảo mật mã nguồn, security-audit, audit bảo mật, Mã cần kiểm tra, Tải lên .zip, Bắt đầu kiểm tra, báo cáo findings.json.
Kỹ năng hệ thống Kiểm tra bảo mật mã nguồn (security-audit, giấy phép MIT) giúp Eve tìm lỗ hổng trong mã nguồn với bằng chứng từ mã và cách sửa nhỏ nhất. Hai chế độ: Hướng dẫn (hỏi nhanh trong chat) và Kiểm toán đầy đủ (6 giai đoạn, báo cáo ở exports/security-audit/<tên mã>/run-<N>/ trong Second Brain). Cách làm: nén mã thành .zip (tối đa 95 MB, bỏ node_modules), mở Kỹ năng > dòng Kiểm tra bảo mật mã nguồn > nút khiên Mã cần kiểm tra > Tải lên .zip > Bắt đầu kiểm tra > Gửi. Cần hộp cát đang chạy. Chỉ chủ sở hữu dùng được.

### Mã tải lên để kiểm toán được giữ và bảo vệ ra sao, chi phí thế nào?
Từ khoá: mã tải lên giữ bao lâu, xoá sau 7 ngày, chi phí kiểm toán, Model cho các vai phụ, báo cáo AI.
Mã được giải nén ngoài ghi chú: không vào git, không vào bản sao lưu, không đồng bộ GitHub hay đám mây; tự xoá sau 7 ngày, giữ tối đa 5 bộ. Tệp bí mật trong mã (.env, khoá riêng) chỉ được liệt kê tên, Eve không đọc nội dung. Nội dung đọc từ mã bị coi là không tin cậy nên hội thoại bị giới hạn công cụ. Kiểm toán đầy đủ gọi Model nhiều lượt nên bộ mã lớn tốn thời gian và chi phí; có thể chọn Model rẻ hơn cho các vai phụ. Báo cáo là gợi ý của AI, cần kiểm lại trước khi sửa mã.
