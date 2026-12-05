# ADR 0016: Cài cho người thử bằng deploy key riêng của từng máy

- Trạng thái: Chấp nhận (05/12/2026, chủ dự án chọn trên thẻ D1: "Mỗi máy một khoá, dán tay")
- Thay thế một phần bởi ADR 0017 (05/12/2026): kho công khai, bộ cài mặc định lấy mã qua https; deploy key
  chỉ còn dùng khi cài từ kho riêng
- Căn cứ: v0.0.3 Đợt 1, A11 (bộ cài một lệnh), A12 và P1 (mở thử nghiệm, kho vẫn Private, chủ dự án
  tự cài cho từng người thử); ADR 0013 (trình cập nhật, tag ký SSH); ISO/IEC 27001:2022 A.5.15,
  A.5.18 (cấp và thu hồi quyền truy cập), A.8.32 (quản lý thay đổi)

## Bối cảnh

Kho mã Private. Trình cập nhật (ADR 0013) lấy bản mới bằng `git fetch origin` rồi kiểm chữ ký SSH
của tag trước khi cài. Máy người thử cần một cách đọc kho để cài lần đầu và để cập nhật về sau.

Các cách đã cân nhắc ngày 05/12/2026:

| Cách | Ưu | Nhược |
|---|---|---|
| Mỗi máy một deploy key chỉ đọc (chọn) | Khoá bí mật không rời máy; thu hồi từng máy | Thêm khoá trên GitHub mỗi máy (khoảng 1 phút) |
| Một deploy key dùng chung | Không phải vào GitHub mỗi máy | Phải chép khoá bí mật; thu hồi một máy là đổi khoá mọi máy |
| Một lệnh từ PC, thêm khoá bằng `gh` | Gọn nhất | Thêm công cụ và tệp trên PC của chủ dự án |
| Tệp `.run` kèm git bundle, không GitHub | Máy không cần GitHub | Mỗi bản mới phải chép gói tới từng máy; tệp chạy bằng root cần kiểm SHA-256 |

## Quyết định

1. Chủ dự án chép `deploy/eve-cai-dat.sh` lấy từ tag đã ký (bản clone của mình) lên máy, chạy bằng
   `sudo`.
2. Bộ cài tạo khoá `ed25519` ngay trên máy, trong `~/.ssh` của tài khoản sở hữu mã, quyền 600, rồi
   in khoá công khai. Chủ dự án thêm khoá vào kho (Settings > Deploy keys), đặt tên theo máy,
   **không** cho quyền ghi. Bộ cài thử đọc kho rồi mới làm tiếp.
3. Khoá máy chủ github.com được ghim theo dấu vân tay GitHub công bố. Kho đặt `core.sshCommand` dùng
   khoá này, nên trình cập nhật lấy bản mới bằng chính khoá đó.
4. Khoá ký bản phát hành được ghim lần đầu từ chữ ký của tag mới nhất, sau khi người cài so dấu vân
   tay và gõ `co` (K4). Chỉ nhận một khoá `ssh-ed25519`, và khoá phải ký hợp lệ một tag trước khi được
   ghim.
5. Ngừng thử nghiệm với một máy: xoá khoá của máy đó trên GitHub. Máy đó không lấy được bản mới; các
   máy khác không ảnh hưởng.

## Hệ quả

- Không có khoá bí mật nào đi qua mạng hay qua PC của chủ dự án.
- Ai có `sudo` trên máy thử đọc được khoá, nên đọc được toàn bộ mã và lịch sử (kể cả `docs/isms`, D5)
  cho tới khi khoá bị xoá. Chỉ cài cho người thử đã chọn.
- Danh sách Deploy keys trên GitHub là danh sách máy đang được cấp quyền; rà định kỳ và xoá khoá của
  máy không còn dùng.
- Cách "một lệnh từ PC" có thể làm sau mà không đổi bộ cài.
