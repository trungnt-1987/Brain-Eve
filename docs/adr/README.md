# Architecture Decision Records

Mỗi quyết định kiến trúc quan trọng là một tệp `NNNN-ten-ngan.md` gồm: Bối cảnh, Quyết định,
Hệ quả, Trạng thái (Đề xuất / Chấp nhận / Thay thế bởi NNNN). ADR đã chấp nhận không sửa nội
dung; muốn đổi thì viết ADR mới thay thế (ISO 27001 A.8.27, A.8.32).

| Số | Tiêu đề | Trạng thái |
|---|---|---|
| [0001](0001-modular-monolith-va-cau-truc-repo.md) | Modular monolith và cấu trúc monorepo | Chấp nhận |
| [0002](0002-ci-bao-mat-cho-repo-private.md) | CI bảo mật khi repo còn private | Chấp nhận, bổ sung bởi 0017 |
| [0003](0003-viet-moi-thay-vi-chep-ban-mau.md) | Viết mới thay vì chép bản mẫu | Chấp nhận |
| [0004](0004-xac-thuc-phien-va-bao-ve-web.md) | Xác thực, phiên và bảo vệ web | Chấp nhận |
| [0005](0005-engines-va-chat.md) | Lớp engine AI và kênh chat | Chấp nhận |
| [0006](0006-vault-git-va-sao-luu.md) | Vault git và sao lưu bằng tệp lưu trữ + rclone crypt | Đề xuất |
| [0007](0007-viec-nen-nhac-hen-kanban-inbox-webhook.md) | Việc nền: nhắc hẹn, Kanban, Hộp thư, đẩy, webhook | Chấp nhận |
| [0008](0008-tu-hoc-muc-1-va-sandbox-cai-tien.md) | Tự học Mức 1, evidence store, context runtime, sandbox cải tiến | Chấp nhận |
| [0010](0010-mcp-hub-plugin-cong-cu.md) | MCP Hub, plugin và công cụ | Chấp nhận |
| [0009](0009-kenh-nhan-tin-va-cloudflare-tunnel.md) | Kênh nhắn tin và Cloudflare Tunnel | Chấp nhận |
| [0011](0011-giay-phep-mit-va-ten-eve-one.md) | Giấy phép MIT và tên hiển thị "Eve One" | Chấp nhận |
| [0012](0012-nhieu-brain-tach-biet.md) | Nhiều Brain tách biệt: lưu trữ, khoá, định tuyến | Đề xuất |
| [0013](0013-trinh-cap-nhat-tren-may-chu.md) | Trình cập nhật chạy trên máy chủ, tách khỏi Eve | Chấp nhận |
| [0014](0014-doi-engine-thanh-models.md) | Đổi "Engine" thành "Models" | Chấp nhận |
| [0015](0015-thiet-lap-lan-dau-bang-ma-mot-lan.md) | Thiết lập lần đầu bằng mã một lần | Chấp nhận |
| [0016](0016-cai-dat-cho-nguoi-thu-bang-deploy-key.md) | Cài cho người thử bằng deploy key riêng của từng máy | Thay thế một phần bởi 0017 |
| [0017](0017-cong-khai-kho.md) | Công khai kho Brain-Eve trong giai đoạn thử nghiệm | Chấp nhận |
| [0020](0020-xac-thuc-2-lop-tuy-chon.md) | Xác thực 2 lớp tuỳ chọn và tài khoản tạo ngay khi cài | Chấp nhận |
| [0021](0021-chatgpt-qua-codex.md) | Thẻ ChatGPT chạy qua chương trình Codex, chỉ làm "bộ não" | Chấp nhận |
| [0022](0022-giong-noi.md) | Giọng nói: nói thành chữ bằng Models đã kết nối, đọc to bằng trình duyệt, FPT.AI hoặc Piper | Chấp nhận |
| [0023](0023-bo-nho-va-vong-tu-hoc.md) | Bộ nhớ có mục lục, công cụ ghi nhớ trong chat và vòng tự học như mẫu | Chấp nhận |
| [0024](0024-anh-trong-chat-va-tao-anh.md) | Ảnh trong chat cho mọi Model đọc được ảnh, và Tạo ảnh bằng ChatGPT | Chấp nhận |
| [0025](0025-tu-hoc-muc-2.md) | Tự học mức 2: Wiki, Curator, học thành đề xuất, bài học Team, Cải tiến kỹ năng và học từ lỗi | Chấp nhận |
| [0026](0026-cai-tien-co-kiem-chung.md) | Cải tiến có kiểm chứng (M0-M8): kho phiên bản, bộ ca, thử nghiệm, áp dụng theo Trợ lý | Chấp nhận |
| [0027](0027-ghi-am-cuoc-hop.md) | Ghi âm cuộc họp: giữ có thời hạn, mã hoá, tách theo dự án; việc chỉ giao khi đã duyệt | Chấp nhận |
| [0028](0028-chatbot-xem-anh-video-tin-thoai.md) | Chatbot xem ảnh, video và nghe tin thoại; dữ liệu hội thoại không lên GitHub | Chấp nhận |
| [0029](0029-eve-cho-windows.md) | Eve cho Windows 10 và 11: chạy thẳng trên Windows, cửa sổ riêng, đăng nhập theo tài khoản Windows, bộ cài .exe từ GitHub, tự cập nhật bằng tag đã ký | Chấp nhận |
