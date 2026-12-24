# Hướng dẫn sử dụng Eve theo từng màn hình (EVE-090, M12a D12)

Mỗi trang dưới đây mô tả một màn hình của Eve: dùng để làm gì, trên màn hình có gì, các việc hay
làm và lưu ý an toàn. Tên nút và menu viết đúng như trên giao diện tiếng Việt. Hướng dẫn cài đặt,
vận hành máy chủ và từng kênh nằm ở các thư mục khác (xem cuối trang).

| # | Màn hình | Mở ở đâu | Trang hướng dẫn |
|---|---|---|---|
| 1 | Tổng quan | Thanh bên > **Tổng quan** (trang đầu sau khi đăng nhập) | [01-tong-quan.md](01-tong-quan.md) |
| 2 | Trò chuyện cùng Eve | Thanh bên > **Trò chuyện cùng Eve** | [02-tro-chuyen.md](02-tro-chuyen.md) |
| 3 | Dự án | Thanh bên > Công việc & học tập > **Dự án** | [03-du-an.md](03-du-an.md) |
| 4 | Nhiệm vụ, Thông báo, Webhook | **Nhiệm vụ**, nút chuông **Thông báo**, Kết nối > **Webhook** | [04-nhiem-vu.md](04-nhiem-vu.md) |
| 5 | Second Brain và bộ não | Thanh bên > **Second Brain**; nút bộ não trên thanh trên cùng | [05-second-brain.md](05-second-brain.md) |
| 6 | Tự học | Thanh bên > Công việc & học tập > **Tự học** | [06-tu-hoc.md](06-tu-hoc.md) |
| 7 | Kết nối MCP và Kênh nhắn tin | Thanh bên > Kết nối > **Kết nối MCP**, **Kênh nhắn tin** | [07-ket-noi.md](07-ket-noi.md) |
| 8 | Cài đặt | Thanh bên > **Cài đặt hệ thống**; menu tài khoản > **Cài đặt chung** | [08-cai-dat.md](08-cai-dat.md) |
| 9 | Kỹ năng | Thanh bên > Công việc & học tập > **Kỹ năng** | [09-ky-nang.md](09-ky-nang.md) |
| 10 | Trợ lý (trợ lý, quy trình, Eve Core) và menu "/" | Thanh bên > Công việc & học tập > **Trợ lý** | [10-cong-su.md](10-cong-su.md) |
| 11 | Việc định kỳ (việc lặp, sự cố, nhật ký) | Thanh bên > Công việc & học tập > **Việc định kỳ** | [11-viec-dinh-ky.md](11-viec-dinh-ky.md) |
| 12 | Tệp tin (mọi tệp trong bộ não) | Thanh bên > **Tệp tin** | [12-tep-tin.md](12-tep-tin.md) |
| 13 | Sao lưu, khôi phục, đồng bộ GitHub | Cài đặt hệ thống > **Sao lưu** | [13-sao-luu.md](13-sao-luu.md) |
| 14 | Kiểm tra bảo mật mã nguồn, hộp cát | **Kỹ năng** > Kiểm tra bảo mật mã nguồn | [14-kiem-tra-bao-mat.md](14-kiem-tra-bao-mat.md) |
| 15 | Team (nhóm trợ lý, việc, duyệt, Cài đặt Team) | Thanh bên > Công việc & học tập > **Team** | [15-team.md](15-team.md) |
| 16 | Chatbot (bot trả lời khách), Phê duyệt | Thanh bên > Công việc & học tập > **Chatbot**; nút **Phê duyệt** cạnh chuông | [16-chatbot.md](16-chatbot.md) |
| 17 | Cuộc họp (ghi âm, lời họp, tóm tắt, giao việc, thành viên, từ điển) | Thanh bên > Công việc > **Cuộc họp** | [17-cuoc-hop.md](17-cuoc-hop.md) |

## Quy ước chung trên mọi màn hình

| Việc | Cách làm |
|---|---|
| Xem phím tắt | Bấm `?` khi không gõ chữ (hoặc Cài đặt > Phím tắt) |
| Đóng hộp thoại, menu | `Esc`, hoặc bấm ra ngoài hộp |
| Khoá màn hình ngay | Nút ổ khoá trên thanh trên cùng; mở lại bằng mật khẩu hoặc mã PIN |
| Đổi sáng/tối, ngôn ngữ | Nút mặt trăng và nút `VI`/`EN` ở chân thanh bên |
| Trên điện thoại | Thanh dưới có 5 ô, từ trái sang phải: Thêm, Dự án, Nhiệm vụ, Trò chuyện, Tổng quan; **Thêm** mở menu có mọi màn hình còn lại, nút sáng hoặc tối, ngôn ngữ, **Khoá** và **Cài đặt hệ thống**. Thanh trên có tên màn hình (chạm dòng nhỏ bên dưới để đổi Bộ não), tìm kiếm, dấu cộng, chuông (hai thẻ Thông báo và Phê duyệt) và dấu ba chấm **⋯** chứa các thao tác ít dùng cùng dòng **Giải thích trang này**. Dấu ba chấm ở cuối mỗi dòng mở thao tác của dòng đó; cuộc chat và tin nhắn có thể chạm giữ. Nhiệm vụ hiện các danh sách trước, chạm một ô để mở danh sách đó |
| Thao tác cần xác minh | Lưu token, xoá dữ liệu quan trọng, xuất toàn bộ bộ não... hỏi mật khẩu hoặc mã PIN, có khi thêm mã xác thực 6 số (TOTP) |

## Tài liệu liên quan

- Cài đặt và triển khai: [deploy/huong-dan-trien-khai.md](../deploy/huong-dan-trien-khai.md)
- Vận hành, cập nhật, sao lưu: [ops/van-hanh.md](../ops/van-hanh.md), [ops/trinh-cap-nhat.md](../ops/trinh-cap-nhat.md), [ops/sao-luu-khoi-phuc.md](../ops/sao-luu-khoi-phuc.md)
- Kênh nhắn tin: [channels/huong-dan-kenh.md](../channels/huong-dan-kenh.md), [channels/zalo-ca-nhan.md](../channels/zalo-ca-nhan.md)
- Models: [models/huong-dan-models.md](../models/huong-dan-models.md)
- Công cụ, plugin, MCP: [tools/huong-dan-cong-cu.md](../tools/huong-dan-cong-cu.md)
- Nhắc hẹn, Kanban, webhook: [jobs/huong-dan-nhac-hen-kanban-webhook.md](../jobs/huong-dan-nhac-hen-kanban-webhook.md)
- Kiểm thử giao diện: [release/bang-kiem-tro-nang.md](../release/bang-kiem-tro-nang.md), [release/bang-kiem-dien-thoai.md](../release/bang-kiem-dien-thoai.md)
