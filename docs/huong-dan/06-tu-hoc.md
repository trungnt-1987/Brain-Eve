# Tự học

Eve tự rút ra điều đáng nhớ từ các cuộc trò chuyện (sở thích, hồ sơ, dự án, dữ kiện) và lưu thành
ghi chú trong Second Brain, mỗi ký ức là một lần sửa git nên hoàn tác được. Chỉ dẫn lâu dài cho
Eve thì luôn chờ duyệt.

## Trên màn hình có gì

| Thẻ | Nội dung |
|---|---|
| **Chờ duyệt** | Đề xuất ghi hoặc sửa ghi chú; mỗi đề xuất có nội dung mới, lý do và kết quả kiểm tra tự động |
| **Eve đã nhớ** | Ký ức Eve đã lưu, theo nhóm Sở thích, Hồ sơ, Dự án, Dữ kiện, Chỉ dẫn; sửa hoặc bỏ từng ký ức |
| **Bài học** | Bài học các Cộng sự đang dùng (tự rút ra, chủ dặn, đồng đội góp ý), ở chat riêng, trong Team hay với khách; lọc theo Cộng sự và nơi dùng, **Thu hồi** từng bài học |
| **Hoạt động** | Những lần Eve đọc hội thoại và học, kèm kết quả |

Công tắc Tự học bật/tắt việc tự học. Tắt thì Eve ngừng tự đọc và ghi nhớ; nút **Học thêm** trong
trò chuyện vẫn dùng được.

Thẻ **Vòng tự học** ở tab Hoạt động chọn cách Eve ghi: **Tự ghi** (ghi ngay, hoàn tác được),
**Đề xuất** (mọi điều học được chờ duyệt) hoặc **Chạy thử** (chỉ ghi nhật ký). Bên dưới có công
tắc theo loại, nút **Dừng** và **Hoàn tác lần học gần nhất**, các con số và nhật ký theo ngày.

| Loại | Mặc định | Eve làm gì |
|---|---|---|
| **Ghi nhớ** | Bật | Ghi vào bộ nhớ theo chế độ ở trên |
| **Wiki** | Bật | Ghi vào trang Wiki: gộp vào trang có sẵn cùng chủ đề, ghi nguồn `[[conversations/<ngày>]]`, điều trái với trang vào mục **Mâu thuẫn**, điều chưa chắc vào `wiki/_open-questions.md`; trang mới có trong `wiki/index.md` |
| **Kỹ năng**, **Cộng sự**, **Quy trình** | Tắt | Chỉ **đề xuất**: Eve chạy thử trên bản sao rồi đưa vào **Chờ duyệt**; không bao giờ ghi đè, không đụng kỹ năng hệ thống hay kỹ năng bạn đã tắt; Cộng sự chỉ được thêm luật |
| **Việc** | Tắt | Thẻ ở cột **Chưa làm** (nhãn "tự học", tối đa 3 mỗi lần học) và một mục ở nút **Phê duyệt** cạnh chuông: **Duyệt** là Eve làm việc đó ngay, **Từ chối** là thẻ bị xoá |

Nút **Học thêm** trong trò chuyện cũng học các loại đang bật: kỹ năng, Cộng sự, quy trình vào
**Chờ duyệt**, việc vào **Phê duyệt**; hộp chọn từng điều chỉ liệt kê ghi nhớ và trang Wiki.

**Nhật ký hội thoại**: mỗi lượt trò chuyện được ghi thêm vào `memory/conversations/<ngày>.md`
(đã che bí mật) để trang Wiki dẫn nguồn. Tệp này không vào git, không lên GitHub, có trong bản
sao lưu, không hiện trong danh sách ghi chú; xoá ở **Tệp tin** nếu không muốn giữ.

Muốn Eve không bao giờ sửa một kỹ năng, Cộng sự hay quy trình: thêm `learn_lock: true` vào
frontmatter của tệp đó.

Cũng ở tab Hoạt động:

| Thẻ | Dùng để |
|---|---|
| **Hướng dẫn cho Eve khi học** | Tối đa 12 dòng, mỗi dòng một điều Eve nên học hoặc bỏ qua (vd "Không cần nhớ giờ họp hằng ngày") > **Lưu**. Câu có dạng ra lệnh cho máy bị từ chối |
| **Curator (dọn dẹp định kỳ)** | Mặc định tắt. Bật **Tự chạy mỗi 24 giờ** để Eve sắp lại mục lục bộ nhớ và soát wiki (trang trùng, trang lẻ, liên kết hỏng, mâu thuẫn còn mở); tối đa 8 gợi ý hiện ngay trong thẻ và ở chuông. Curator không tự sửa gì. **Chạy ngay** chạy một lần cả khi đang tắt |
| **Học từ lỗi** | Mặc định tắt. Bật cùng loại **Kỹ năng**, **Cộng sự** hoặc **Quy trình** ở trên: sau mỗi lượt có dùng loại đó, Model nền chấm "đúng / sai" dựa vào tin kế tiếp của bạn (tối đa 40 lần mỗi ngày). Sai đủ 3 lần thì Eve chạy thử bản sửa trên ca kiểm thử kín (tối đa 1 lần mỗi ngày); bản tốt hơn vào **Chờ duyệt**, không tự áp dụng. Ở chế độ **Chạy thử** Eve chỉ chấm |

Tab **Cải tiến** (Cải tiến có kiểm chứng):

| Mục | Dùng để |
|---|---|
| **Cải tiến có kiểm chứng** | **Bật** (gợi ý, mọi thay đổi chờ duyệt) hoặc **Tắt**. Tự chạy thử và tự kích hoạt luôn tắt |
| **Đang áp dụng** | Mọi bản kỹ năng, mô tả, quy trình, gói đang dùng; **Tạm dừng tất cả** dừng hết và thu hồi mọi quyền tự mở thử |
| **Nên cải tiến trước** | Xếp hạng từ thử nghiệm đang mở và lỗi lặp lại ở từ 2 việc riêng trở lên (Học từ lỗi) |
| **Xuất gói quy trình** / **Nhập gói** | Chọn quy trình để tải tệp JSON; gói không mang kết quả thử, số điện thoại, email, khoá bí mật. Nhập vào là bản nháp "chưa thử" ở Cộng sự cùng mã |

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
- Curator, Học từ lỗi và Cải tiến kỹ năng tốn thêm lượt của Model nền; cả ba mặc định tắt.
- Cải tiến một kỹ năng bằng ví dụ có đáp án: [09-ky-nang.md](09-ky-nang.md#cải-tiến-một-kỹ-năng).
- Vận hành và giới hạn của tự học: [ops/tu-hoc.md](../ops/tu-hoc.md).
