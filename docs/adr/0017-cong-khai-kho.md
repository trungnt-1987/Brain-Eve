# ADR 0017: Công khai kho Brain-Eve trong giai đoạn thử nghiệm

- Trạng thái: Chấp nhận (05/12/2026, chủ dự án chốt và trả lời bảng câu hỏi chuẩn bị công khai C1–C11)
- Thay thế một phần: ADR 0016 (cách cài mặc định); bổ sung ADR 0002 (các lớp bảo mật "khi public")
- Căn cứ: hết 3.000 phút GitHub Actions của tháng 12/2026 khi kho còn Private; giai đoạn thử nghiệm
  v0.0.3 cần sửa nhiều; giấy phép MIT (ADR 0011); ISO/IEC 27001:2022 A.5.14, A.5.15, A.8.4, A.8.8,
  A.8.25, A.8.32

## Bối cảnh

Kho Private dùng phút Actions theo gói của chủ dự án; tháng 12/2026 đã dùng hết. Kho công khai được
chạy Actions miễn phí trên máy chuẩn của GitHub, được bảo vệ nhánh ở gói Free, và có thêm quét bí
mật, CodeQL miễn phí. Người thử cũng cài được mà không cần deploy key. Đổi lại, toàn bộ mã và lịch sử
(kể cả `docs/isms`) ai cũng đọc được, và bản đã có người tải về hay fork thì không thu hồi được kể cả
khi chuyển lại Private.

Quét bí mật toàn bộ lịch sử ngày 05/12/2026 (B3): không có bí mật thật; một cảnh báo sai đã ghi vào
`.gitleaksignore`. `docs/isms` chỉ chứa IP LAN của máy thử và vài tên đường dẫn trên máy chủ.

## Quyết định

Theo lựa chọn của chủ dự án (C1–C11, đều theo đề xuất):

1. Giữ nguyên `docs/isms` trong kho công khai (C1); không viết lại lịch sử.
2. Bộ cài mặc định lấy mã qua `https://github.com/trungnt-1987/Brain-Eve.git`, không khoá; `--repo`
   trỏ vào kho riêng qua SSH thì vẫn dùng deploy key của ADR 0016 (C2). VM và VPS đổi địa chỉ kho
   sang https rồi xoá deploy key trên GitHub (C3).
3. PR của mọi người ngoài chỉ chạy Actions sau khi chủ dự án duyệt (C4). Bật quét bí mật + chặn đẩy
   bí mật, CodeQL, Dependabot alerts và báo lỗ hổng riêng tư (C5).
4. Ruleset cho `eve` và `eve-dev`: chặn xoá, chặn force-push, bắt buộc PR, bắt buộc CI xanh, không
   bắt buộc người duyệt (C6, đóng R14).
5. Người thử báo lỗi bằng Issues theo mẫu; lỗ hổng báo kín theo `SECURITY.md` (C7). README ghi rõ
   đang thử nghiệm (C8).
6. Một workflow hằng ngày lưu số lượt clone và lượt xem (GitHub chỉ giữ 14 ngày) vào
   `thong-ke/luot-tai.csv` trên nhánh `thong-ke`, bằng token fine-grained chỉ đọc
   (Administration: Read, chỉ kho này, hết hạn 1 năm) lưu ở secret `EVE_TRAFFIC_TOKEN` (C9).
7. Xoá các nhánh `claude/*`, `dependabot/*` đã merge hoặc đã đóng trước khi công khai (C10). Công
   khai sau khi PR chuẩn bị này đã merge (C11).

## Hệ quả

- CI không còn bị giới hạn phút; gói Pro của chủ dự án hạ về Free từ 26/12/2026.
- Ai cũng đọc được mã, lịch sử và hồ sơ ISMS; R15 được rà lại. Muốn quay lại Private: đổi trong
  Settings, máy cài theo https cần deploy key (mục 7 của `docs/deploy/cai-dat-mot-lenh.md`).
- Thêm một bí mật phải giữ và gia hạn hằng năm (TS57, R99) và rủi ro PR người ngoài (R98).
