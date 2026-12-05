# ADR 0016: Gói cài đặt cho người thử, không qua GitHub

- Trạng thái: Đề xuất (05/12/2026), chờ chủ dự án chọn trên thẻ D1
- Căn cứ: v0.0.3 Đợt 1, A11 (bộ cài một lệnh), A12 và P1 (mở thử nghiệm, kho vẫn Private, chủ dự án
  tự cài cho từng người thử), yêu cầu của chủ dự án ngày 05/12/2026: cài cho người dùng dễ nhất mà
  không cần cài từ GitHub; ADR 0013 (trình cập nhật, tag ký SSH); ISO/IEC 27001:2022 A.8.32, A.5.14
  (chuyển giao thông tin)

## Bối cảnh

Kho mã Private. Cách cũ cho mỗi máy thử một deploy key chỉ đọc trên GitHub: chủ dự án phải thêm và
thu hồi khoá trên GitHub cho từng máy, và máy thử phải tới được GitHub qua SSH. Trình cập nhật
(ADR 0013) lấy bản mới bằng `git fetch origin` rồi kiểm chữ ký SSH của tag trước khi cài.

## Quyết định

1. Mỗi bản phát hành có một tệp `eve-vX.Y.Z.run` = `deploy/eve-cai-dat.sh` lấy từ chính tag đã ký +
   một git bundle gồm nhánh `eve` đến tag đó và mọi tag `eve-v*`. Tạo bằng
   `deploy/tao-goi-cai-dat.sh` trên máy ký tag; lệnh dừng nếu tag không có chữ ký hợp lệ.
2. Trên máy thử, gói nằm ở `/var/lib/eve-goi/eve.bundle` (root, 644) và là `origin` của bản clone.
   Trình cập nhật không đổi: `git fetch origin` đọc gói thay vì GitHub.
3. Chạy tệp `.run` của bản mới trên máy đã cài chỉ thay gói (sau `git bundle verify`) và chạy bước
   kiểm tra; người dùng bấm "Cập nhật ngay". Mọi kiểm tra của ADR 0013 giữ nguyên.
4. Khoá ký được ghim lần đầu từ chữ ký SSH của tag mới nhất trong gói, sau khi người cài so dấu vân
   tay và gõ `co` (K4). Chỉ nhận một khoá `ssh-ed25519`, và khoá phải ký hợp lệ một tag trong gói
   trước khi được ghim. Từ đó trình cập nhật từ chối tag ký bằng khoá khác.
5. Tệp `.run` chạy bằng root và bộ cài trong nó không tự kiểm được chính nó: chữ ký tag chỉ bảo vệ
   mã Eve và các bản cập nhật, không bảo vệ chính tệp `.run`. Người cài kiểm SHA-256 của tệp với mã
   do lệnh tạo tệp in ra, lấy qua kênh khác với kênh chép tệp, trước khi chạy.
6. Cách deploy key vẫn còn cho ai chạy `eve-cai-dat.sh` không kèm gói.

## Hệ quả

- Máy thử không cần GitHub; không có khoá nào trên GitHub phải quản lý theo máy.
- Mỗi bản mới, chủ dự án phải chép tệp `.run` tới từng máy (vài MB). Khi số máy tăng, có thể đặt gói
  ở một địa chỉ HTTPS để máy tự lấy (phương án 3 trên thẻ D1), không phải cài lại.
- Ai có tệp `.run` đọc được toàn bộ mã và lịch sử (kể cả `docs/isms`, D5). Tệp chỉ gửi cho người thử
  đã chọn, qua kênh riêng.
