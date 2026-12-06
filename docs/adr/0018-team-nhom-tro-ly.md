# ADR 0018: Team, nhóm trợ lý trò chuyện và cùng làm việc

- Trạng thái: Chấp nhận (06/12/2026, chủ dự án trả lời bảng câu hỏi Đợt 4 ngày 05/12 và cho làm
  phần 4A ngày 06/12)
- Liên quan: ADR 0003 (viết mới, không chép mã mẫu), ADR 0010 (MCP Hub và mức quyền công cụ)
- Căn cứ: v0.0.3 A4; ISO/IEC 27001:2022 A.5.15, A.8.2, A.8.16, A.8.25, A.8.28

## Bối cảnh

Mã nguồn mẫu (0.692.0) có Team: nhóm chat của các trợ lý trong một bộ não, việc chạy qua các bước
lập kế hoạch, làm, hỗ trợ, tổng hợp; quyền của trưởng nhóm theo 3 mức; cổng duyệt giữ hành động ra
ngoài. Eve đã có Cộng sự (Đợt 2) nhưng chưa có nhóm.

## Quyết định

1. Mỗi bộ não có bảng riêng: `teams`, `team_members`, `team_messages`, `team_turns` (sổ lượt),
   `team_jobs`, `team_steps`, `team_approvals`, `team_decisions` (migration `0023_teams`). Trợ lý
   vẫn là ghi chú của Cộng sự; team chỉ trỏ tới mã trợ lý, và trợ lý trong team không xoá được.
2. Tên vai theo chủ dự án (R1): người dùng là **Trưởng nhóm**, trợ lý dẫn dắt là **Điều phối**.
3. **Cài đặt Team** trong mỗi team (R2-R4, V1): 4 chế độ duyệt (chỉ hành động ra ngoài là mặc
   định; thêm kế hoạch; mọi bước; tự làm không hỏi, bật phải xác nhận), 3 mức tự chủ của Điều phối
   (team mới mức 1; mức 3 bật phải xác nhận), giới hạn mặc định **không giới hạn**.
4. Lượt trò chuyện chỉ chữ; lượt Làm và Hỗ trợ có công cụ của Eve, mọi lời gọi đi qua cổng của
   team: công cụ chỉ đọc và mức An toàn chạy tự do, `note_update` trong phạm vi chat được ghi cũng
   vậy; công cụ mức Toàn quyền khác, công cụ hỏi từng lần, công cụ gửi ra ngoài khi team đã đọc nội
   dung bên ngoài thì bị giữ lại **trước** khi chạy và thành thẻ duyệt ghi đúng lời gọi.
5. Thẻ duyệt quyết một lần: so sánh và đặt trạng thái trong cùng giao dịch (`pending` → quyết định,
   gắn với bản yêu cầu của việc) và khoá của từng cú bấm (`decision_key`). Lời gọi được duyệt do Eve
   tự chạy đúng một lần (đánh dấu `consumed` trước khi chạy), kết quả đưa lại cho bước làm tiếp.
   Khác mẫu: mẫu để trợ lý gọi lại đúng lời gọi đã duyệt; Eve chạy hộ để không phụ thuộc Model gọi
   lại y hệt (ghi vào bảng giữ/bỏ của Đợt 4).
6. Phần 4A giữ thẻ duyệt trong bảng của Team và hiện ở tab **Chờ duyệt**; phần 4B đưa chúng vào
   hàng chờ duyệt chung (nút **Phê duyệt** cạnh chuông) của Đợt 3.
7. Khởi động lại (V4): lượt chưa gọi Model thì trả lại và chạy lại; phần đã gọi Model thì tự chạy
   tiếp tối đa 2 lần, lần sau nữa dừng việc chờ **Thử lại**; lời gọi ra ngoài đã chạy được ghi lại
   theo dấu vân tay và không chạy lần hai.
8. Model không dùng được công cụ (V3): phần cần công cụ dừng, báo đổi Model trong Cộng sự.
9. Chạy song song (V2): mỗi team một chuỗi trả lời và một việc tại một lúc; nhiều team chạy cùng
   lúc; mỗi Model tối đa 3 lượt cùng lúc với gói thuê bao, 6 với khoá API; một trợ lý một lượt mỗi
   team. Từ team thứ 5 trang tạo team báo nguy cơ quá tải.

## Hệ quả

- API mới `/api/teams*`, chỉ phiên của chủ và có CSRF; nhật ký kiểm toán `team.*`.
- Không giới hạn mặc định nên một việc có thể tốn nhiều lượt Model (rủi ro R123).
- Phần 4B-4E còn lại: hàng chờ duyệt chung, giao việc từ chat chính và kênh nhắn tin, quản lý team
  bằng lời, tài liệu và ảnh của team, `/skill`, việc tự mở, tự lên tiếng và emoji, nhiệm vụ phòng
  ban, nghiệm thu kể cả lệnh trong hộp cát.
