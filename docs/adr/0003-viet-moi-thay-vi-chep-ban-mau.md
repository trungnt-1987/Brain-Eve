# ADR 0003: Viết mới thay vì chép bản mẫu

- Trạng thái: Chấp nhận (18/11/2026)
- Căn cứ: A1 (hỗn hợp), H1 (chốt bản 0.593.0 `fe6c74c5`), ISO 27001 A.5.32

## Bối cảnh

Kế hoạch ban đầu (ke-hoach-eve-v0.0.0.md) định nhập bản chụp mã mẫu rồi cắt bớt. Kế hoạch dự
án v1.0 đổi sang cách hỗn hợp: lõi viết mới, chỉ vài module nhỏ được chép có ghi chú MIT.

## Quyết định

1. Bản mẫu chỉ dùng để **đọc hành vi**. Đặc tả hành vi nằm ở `docs/spec/`, viết bằng lời của Eve.
2. Mã Eve viết mới; không dán mã mẫu vào repo. Ngoại lệ phải được chủ dự án duyệt từng module
   (câu N11) và ghi vào `REUSED-CODE.md`.
3. harness2 (Apache-2.0) vendor nguyên văn ở `third_party/harness2/` (EVE-041).
4. Lịch sử git của Eve không chứa tên, liên kết, logo của tác giả bản mẫu ngoài `licenses/`
   và `THIRD_PARTY_NOTICES.md`.

## Hệ quả

- Không cần bước "nhập rồi cắt" của kế hoạch cũ; không có rủi ro lẫn branding vào lịch sử git.
- Tốn công viết hơn, đổi lại mã gọn, có test và chuỗi giấy phép sạch.
