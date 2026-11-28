# Rà soát bảo mật độc lập M9 PR10c: ảnh chụp tự động và bảng kiểm trên điện thoại (28/11/2026)

- Phạm vi: M9 PR10c (câu hỏi vòng 12 P6–P7), commit `f459d1e` so với PR10b đã rà soát:
  - `tests/e2e/specs/screens.ts`, `12-screens.spec.ts`, `mobile-screens.spec.ts`, `helpers.ts`
    (mở ứng dụng bằng tiếng Việt), `playwright.config.ts`, `tests/e2e/.gitignore`;
  - `.github/workflows/ci.yml` (bước tải ảnh lên khi chạy CI bằng tay);
  - `docs/release/bang-kiem-dien-thoai.md` và trang bảng kiểm tương tác cùng nội dung dành cho chủ
    dự án (riêng tư, không nằm trong kho mã).
- Căn cứ: ISO/IEC 27001:2022 A.8.25 (vòng đời phát triển an toàn), A.8.28 (lập trình an toàn),
  A.8.29 (kiểm thử bảo mật trong phát triển và chấp nhận), A.8.31 (tách môi trường), A.8.32 (quản
  lý thay đổi), A.8.33 (thông tin dùng để kiểm thử).
- Cách làm: một tác tử riêng, chỉ đọc mã và tài liệu, không chạy máy chủ. Các hướng rà:
  - ảnh chụp và artifact CI có thể lộ bí mật (mã 2 lớp, token, khoá HMAC, cookie) hay dữ liệu thật
    không;
  - bài chụp ảnh có làm yếu sự tách biệt giữa các bài kiểm thử hay che lỗi không;
  - cách mở máy chủ thử từ điện thoại khi chưa có HTTPS: rủi ro, cảnh báo, các bước quay lại, những
    gì còn lại trên điện thoại và máy chủ;
  - trang bảng kiểm: giá trị từ nơi lưu chung có lọt vào HTML không.

## Kết quả

Không có phát hiện mức cao. Có 2 mức trung bình, 4 mức thấp và vài ghi chú. Đã sửa cả 6 điểm trong
PR này.

| Mã | Mức | Nhận xét | Xử lý |
|---|---|---|---|
| M1 | Trung bình | Bật thông báo đẩy (mục A5) lưu một đăng ký trên máy chủ. Đăng ký không gắn với phiên nên kết thúc phiên (T6) hay gỡ ứng dụng không xoá nó; sau T6 điện thoại đã đăng xuất, không tự tắt được. Thông báo đi qua dịch vụ đẩy của Google, không cần cáp, nên điện thoại vẫn nhận tiêu đề tin trên màn hình khoá. Tài liệu lại ghi "máy chủ không thay đổi gì" | Thêm mục A8 "Tắt thông báo đẩy sau khi thử (làm trước T6)": nút "Tắt thông báo trên trình duyệt này" xoá đăng ký trên máy chủ rồi huỷ đăng ký trên trình duyệt. Phần quay lại liệt kê theo thứ tự và ghi rõ những gì còn trên máy chủ: nhật ký phiên, nhật ký bảo mật (giữ làm hồ sơ), khoá VAPID |
| M2 | Trung bình | Cách 2 (Wi-Fi qua NAT) không có bước quay lại; phần rủi ro thiếu cookie phiên, cũng đi dạng chữ thường khi `EVE_COOKIE_SECURE=false`, nên ai nghe lén cùng mạng chiếm được cả phiên. Cổng 8080 có thể bị mở mãi | Ghi rủi ro cookie phiên. Thêm điều kiện (chỉ Wi-Fi tin cậy, rule tường lửa chỉ cho IP điện thoại, hồ sơ Private) và các bước quay lại: xoá port forwarding và rule, bỏ địa chỉ khỏi `EVE_ALLOWED_HOSTS`/`EVE_ALLOWED_ORIGINS`, khởi động lại Eve, kết thúc phiên, xoá dữ liệu trang |
| L1 | Thấp | Gỡ ứng dụng không xoá dữ liệu trang trong Chrome của điện thoại cho `localhost:8080`: service worker, khung trang đã lưu, quyền thông báo, vị trí nút đồ thị (có đường dẫn ghi chú). Ứng dụng hay máy chủ khác dùng cổng đó sau này cùng nguồn gốc nên đọc được | Thêm mục D2: Chrome > Cài đặt trang web > Tất cả trang web > `localhost:8080` > Xoá và đặt lại; thêm vào phần quay lại |
| L2 | Thấp | Tài liệu cho lưu kết quả vào `docs/release/` và gợi ý chụp ảnh lỗi; nếu thử trên máy chủ thật, ảnh và dữ liệu thật có thể vào kho mã. Các mục M3, M4, M5, A6 tạo dữ liệu | Ghi rõ: chỉ thử trên máy chủ thử nghiệm hoặc một Brain chỉ có dữ liệu thử; ảnh chụp lỗi phải cắt hoặc che và không đưa vào kho mã |
| L3 | Thấp | `screens.ts`: nếu bước trả tài khoản về tiếng Anh trong `finally` lỗi thì nó thay mất lỗi gốc; trang đăng nhập (ngữ cảnh trình duyệt riêng) không được kiểm lỗi JavaScript và không đóng khi kiểm thử thất bại | Bước trả về tiếng Anh thành cố gắng tốt nhất (`catch`), các bài sau tự đặt ngôn ngữ. Trang đăng nhập kiểm lỗi script (bỏ qua dòng 401 của lần hỏi phiên khi chưa đăng nhập) và ngữ cảnh luôn đóng trong `finally` |
| L4 | Thấp | Trang bảng kiểm: không giá trị nào từ nơi lưu chung vào HTML (chỉ `textContent`, `setAttribute`, `.value`), nhưng một tài liệu tên `__proto__`, trạng thái lạ hay ghi chú không phải chữ làm hỏng phần tổng cho mọi người xem | Dùng `Object.create(null)`, chỉ nhận mã mục đã biết và `meta`, trạng thái phải là Đạt/Lỗi/Bỏ qua, mọi giá trị đổi sang chữ. Đã thử với dữ liệu xấu trong bộ nhớ trình duyệt: trang vẫn chạy, không lỗi |

## Phần đã kiểm và đạt

- CI: bước tải ảnh ghim theo SHA, quyền `contents: read`, chỉ chạy khi chạy tay
  (`workflow_dispatch`). Bước tải bỏ qua tệp ẩn nên `.e2e/` (tệp mã 2 lớp của tài khoản thử) không
  lọt vào; `screenshots/` có trong `.gitignore`.
- Nội dung ảnh: chỉ dữ liệu dùng một lần (tài khoản `owner`, IP 127.0.0.1, HeadlessChrome, mã
  commit, phiên bản gói). Không màn nào hiện khoá bí mật mã 2 lớp hay mã QR; khoá webhook chỉ hiện
  một lần và E2E không tạo; token kênh và MCP chỉ ghi, chỉ hiện tên khoá.
- Tách biệt kiểm thử: ngữ cảnh trang đăng nhập không có phiên; mọi bài sau đặt lại ngôn ngữ; nếu bài
  chụp thất bại thì các nhóm `mobile`, `logout` phụ thuộc không chạy.
- Cách 1 (cáp USB và chuyển cổng của Chrome): cảnh báo đúng (không chọn "Luôn cho phép", thu hồi
  quyền, ứng dụng khác trên điện thoại gọi được cổng). Kiểm Host và Origin qua: nginx chuyển
  `$http_host`, cổng bị bỏ khi so, `localhost` và `http://localhost:8080` có sẵn trong
  `deploy/.env.example`. Chỉ chạy với `EVE_ENV=test` (bản `prod` từ chối nguồn gốc HTTP): đã ghi
  vào bước 0. Mức "thấp" chỉ đúng khi máy chủ thử chạy ngay trên máy tính quản trị: đã ghi vào bảng.
- Trang bảng kiểm tương tác là trang riêng tư của chủ dự án; tên máy tính và IP máy thử chỉ có ở
  đó, không có trong kho mã.

## Kiểm thử sau khi sửa

- E2E đầy đủ trước khi sửa: 39/39 đạt (5,5 phút, gồm hai bài chụp ảnh mới).
- Sau khi sửa `screens.ts`: chạy lại riêng hai bài chụp ảnh (và bước đăng nhập), 3/3 đạt.
- `test_license_headers.py` đạt. Không đổi mã máy chủ hay mã web, nên không chạy lại pytest và
  vitest.
