# ADR 0022: Giọng nói: nói thành chữ bằng Models đã kết nối, đọc to bằng trình duyệt, FPT.AI hoặc Piper

- Trạng thái: Chấp nhận (07/12/2026)
- Sửa đổi: không
- Căn cứ: v0.0.3 Đợt 5, bảng câu hỏi 1 (G6, G7, K3, K4), bảng 2 (V2) và bảng 3 (V1), chủ dự án
  trả lời 05-06/12/2026; mã nguồn mẫu 0.692.0 (nghe qua ChatGPT, giọng Edge mặc định);
  ISO/IEC 27001:2022 A.5.12, A.5.23, A.5.34, A.8.10, A.8.12, A.8.28

## Bối cảnh

Chủ dự án muốn nói thay vì gõ trong ô chat và nghe Eve đọc câu trả lời, nhưng **giọng phải khác
hẳn mẫu**: mẫu đọc bằng Edge TTS (dịch vụ không chính thức của Microsoft) hoặc OpenAI TTS. Bảng 2
(V2) bỏ cả hai. Bảng 3 (V1): trước mắt ưu tiên miễn phí, chọn FPT.AI (gói miễn phí 100.000 ký tự
mỗi tháng, gói trả trước không thời hạn) và Piper (chạy ngay trong máy chủ). Nói thành chữ (G6) dùng
thứ tự ChatGPT đăng nhập, khoá OpenAI, khoá Groq, khoá Gemini; ghi âm tối đa 5 phút; có công tắc
"sửa câu". Bản ghi âm xoá ngay sau khi chuyển thành chữ (K4); nhật ký không ghi nội dung (K3).

## Quyết định

1. **Nói thành chữ** chỉ dùng tài khoản đã kết nối ở Models AI, theo thứ tự cố định ChatGPT
   (đăng nhập, cùng `backend-api` như ứng dụng ChatGPT và mẫu, không chính thức) → OpenAI
   (`gpt-4o-mini-transcribe`) → Groq (`whisper-large-v3-turbo`) → Gemini (`generateContent` kèm
   âm thanh). Chủ tắt được từng dịch vụ. Tài khoản đang nghỉ (hết lượt) bị bỏ qua. Dịch vụ đầu tiên
   trả lời được dùng; bản ghi âm chỉ gửi tới dịch vụ đó.
2. **Bản ghi âm** đi thẳng trong thân yêu cầu (`POST /api/voice/transcribe`, chỉ các kiểu âm thanh
   trình duyệt ghi ra, tối đa 25 MB), chỉ nằm trong bộ nhớ của một yêu cầu, không ghi đĩa, không ghi
   nhật ký, bỏ ngay khi có chữ. Chữ không tự gửi: nằm trong ô chat để chủ đọc, sửa rồi mới gửi.
3. **Lọc câu ảo**: dịch vụ đôi khi "nghe" ra câu quen thuộc khi chỉ có im lặng (lời chào kênh,
   phụ đề). Câu ngắn chỉ gồm những câu đó bị bỏ, ô chat để trống thay vì chèn câu lạ.
4. **Sửa câu** (tắt mặc định): Model chạy nền thêm dấu câu, sửa từ nghe nhầm rõ ràng. Chữ đưa vào
   trong khung `<voice>` được đánh dấu là dữ liệu; Model trả lời quá dài hoặc quá ngắn so với câu
   gốc thì giữ nguyên câu đã nghe.
5. **Đọc to**: mặc định giọng của trình duyệt (chạy trên thiết bị, không gửi chữ đi đâu). Hai lựa
   chọn trên máy chủ:
   - **FPT.AI** (API v5): khoá riêng trong kho bí mật (`voice.fpt.api_key`), chỉ hiện 4 ký tự cuối.
     Chỉ đoạn chữ cần đọc được gửi; tệp MP3 chỉ tải từ máy chủ HTTPS của `fpt.ai` (chống SSRF).
   - **Piper**: chương trình `piper-tts` 1.9.0 (GPL-3.0-or-later) trong môi trường riêng
     `/opt/piper` của image, chạy như **chương trình riêng** (Eve không import, không liên kết),
     mọi gói ghim SHA-256. Giọng `vi_VN-vais1000-medium` ghim theo bản sửa đổi và SHA-256; dữ liệu
     VAIS-1000 theo CC BY 4.0 (ghi công trong `licenses/piper-voice-vais1000.txt`). Hai giọng Việt
     khác của Piper bị loại: vivos chỉ cho phi thương mại, 25hours_single không rõ giấy phép dữ liệu.
     Đọc từng lượt một (mỗi lần 100-200 MB RAM), tệp tạm trong thư mục riêng xoá ngay.
   Không dùng Edge TTS, OpenAI TTS (V2).
6. **Giới hạn**: 20 lần nói thành chữ mỗi phút cho tài khoản (`EVE_VOICE_PER_MINUTE`, kiểm trước khi
   đọc bản ghi; nginx chuyển thẳng bản ghi, không đệm ra tệp), đọc to có ngân sách riêng gấp 4; tối đa
   2 bản ghi xử lý cùng lúc; mỗi lần đọc tối đa 2.000 ký tự (trình duyệt chia câu trả lời dài thành
   nhiều phần). Piper không nhận biến môi trường nào của Eve; bị huỷ thì tiến trình bị diệt.
7. **Nhật ký**: `voice.transcribe`, `voice.speak`, `voice.settings`, `voice.fpt_key` chỉ ghi dịch vụ
   hoặc giọng đã dùng, số ký tự, kết quả; không ghi chữ, không ghi âm thanh.
8. **Trang web**: micro chỉ chạy trên HTTPS hoặc localhost; nginx đổi `Permissions-Policy` thành
   `microphone=(self)` và thêm `media-src 'self' blob:` vào CSP để phát âm thanh đọc to.

## Hệ quả

- Image máy chủ lớn thêm khoảng 250 MB (Piper, onnxruntime, numpy và giọng 63 MB), như nhau trên
  VM và VPS.
- Máy chủ thử nghiệm qua `http://` (VM) không dùng được micro; đọc to vẫn chạy.
- Nói thành chữ qua ChatGPT phụ thuộc `backend-api` không chính thức; hỏng thì Eve chuyển sang khoá
  OpenAI, Groq hoặc Gemini nếu có.
- Văn bản gửi tới FPT.AI rời khỏi máy chủ; chủ chọn FPT.AI là đồng ý điều đó (ghi rõ trong Cài đặt).
