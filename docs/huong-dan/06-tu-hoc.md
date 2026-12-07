# Tự học

Eve tự rút ra điều đáng nhớ từ các cuộc trò chuyện (sở thích, hồ sơ, dự án, dữ kiện) và lưu thành
ghi chú trong Second Brain, mỗi ký ức là một lần sửa git nên hoàn tác được. Chỉ dẫn lâu dài cho
Eve thì luôn chờ duyệt.

## Trên màn hình có gì

| Thẻ | Nội dung |
|---|---|
| **Chờ duyệt** | Đề xuất ghi hoặc sửa ghi chú; mỗi đề xuất có nội dung mới, lý do và kết quả kiểm tra tự động |
| **Eve đã nhớ** | Ký ức Eve đã lưu, theo nhóm Sở thích, Hồ sơ, Dự án, Dữ kiện, Chỉ dẫn; sửa hoặc bỏ từng ký ức |
| **Hoạt động** | Những lần Eve đọc hội thoại và học, kèm kết quả |

Công tắc Tự học bật/tắt việc tự học. Tắt thì Eve ngừng tự đọc và ghi nhớ; nút **Học thêm** trong
trò chuyện vẫn dùng được.

Thẻ **Vòng tự học** ở tab Hoạt động chọn cách Eve ghi: **Tự ghi** (ghi ngay, hoàn tác được),
**Đề xuất** (mọi điều học được chờ duyệt) hoặc **Chạy thử** (chỉ ghi nhật ký). Bên dưới có công
tắc Ghi nhớ và Wiki, nút **Dừng** và **Hoàn tác lần học gần nhất**, các con số và nhật ký theo
ngày.

## Dặn Eve ngay trong chat

- "Nhớ giúp: văn phòng dùng FortiGate 60F" → Eve ghi nhớ ngay, dưới câu trả lời có nút Hoàn tác.
- "Sửa lại: giờ dùng FortiGate 100F", "Quên điều đó đi" → Eve sửa hoặc bỏ ghi nhớ.
- "Eve học sai rồi" → Eve bỏ ghi nhớ đó, lần học sau dùng Model mạnh hơn.
- "Sửa kỹ năng sao lưu: thêm bước kiểm tra" → Eve sửa kỹ năng, báo mã `#N` để hoàn tác.
- **Cài đặt > Tài khoản > Hồ sơ người dùng**: vài dòng về bản thân để Eve luôn biết.

## Duyệt một đề xuất

1. Thẻ **Chờ duyệt** > mở đề xuất.
2. Xem các dòng kiểm tra: **Ghi chú gốc chưa bị sửa**, **Đọc được frontmatter**, **Không chứa bí mật**,
   **Không có câu lệnh chèn**, **Không làm hỏng ca đánh giá**.
3. Đọc nội dung mới và lý do, rồi duyệt hoặc từ chối. Duyệt xong, ghi chú được sửa bằng một lần
   commit; hoàn tác được ở Lịch sử ghi chú.

## Lưu ý

- Đề xuất có dòng kiểm tra không đạt (nhất là "Không chứa bí mật", "Không có câu lệnh chèn") thì
  nên từ chối.
- Vận hành và giới hạn của tự học: [ops/tu-hoc.md](../ops/tu-hoc.md).
