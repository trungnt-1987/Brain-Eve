# ADR 0011: Giấy phép MIT và tên hiển thị "Eve One"

- Trạng thái: Chấp nhận (20/11/2026). Thay thế quyết định N1 (Apache-2.0, 19/11/2026)
- Căn cứ: quyết định của chủ dự án ngày 20/11/2026, trước khi phát hành v0.0.0; ISO/IEC 27001:2022
  A.5.32 (quyền sở hữu trí tuệ), A.8.32 (quản lý thay đổi)

## Bối cảnh

Ngày 19/11/2026 (câu N1), nhánh `eve-dev` đổi giấy phép từ MIT (commit khởi tạo trên `eve`) sang
Apache-2.0, gắn header SPDX Apache-2.0 trên 233 tệp. Khi chuẩn bị PR "Release v0.0.0", chủ dự án
xem lại so sánh hai giấy phép và quyết định giữ MIT. Cùng lúc, chủ dự án đổi tên sản phẩm hiển
thị cho người dùng từ "Eve" (và "Brain Eve") thành "Eve One".

Chưa có bản nào phát hành dưới Apache-2.0: repo private, chủ dự án là chủ sở hữu bản quyền duy
nhất, nên có toàn quyền chọn lại giấy phép.

## Quyết định

1. **Giấy phép dự án: MIT.** `LICENSE` ghi `Copyright (c) 2026 Ngô Thành Trung and Eve One
   contributors` (không ghi email). Mọi tệp mã do dự án viết mở đầu bằng
   `SPDX-License-Identifier: MIT`. `NOTICE` được giữ, viết lại ngắn: dự án MIT, có kèm harness2.
2. **harness2 giữ Apache-2.0.** Đây là giấy phép của Google LLC, dự án không đổi được. Dự án MIT
   được phép kèm thành phần Apache-2.0 khi giữ nguyên `LICENSE` và thông tin bản quyền của nó
   (`licenses/harness2-Apache-2.0.txt`, `third_party/harness2/`, `NOTICE`).
3. **Tên hiển thị: "Eve One".** Áp dụng cho giao diện web (vi, en), tiêu đề trang, thông báo
   đẩy, tin nhắn trên kênh, prompt hệ thống (trợ lý tự xưng "Eve One"), nhà phát hành TOTP,
   User-Agent (`Eve-One`, vì token User-Agent không có dấu cách), nhãn image Docker, README,
   LICENSE, NOTICE.
4. **Giữ nguyên định danh kỹ thuật:** gói Python `eve`, lệnh `eve`, biến `EVE_*`, tên container
   và image `eve-server`/`eve-web`, đường dẫn `/var/lib/eve`, `eve.db`, cookie `eve_session`,
   header `X-Eve-*`, nhánh `eve`/`eve-dev`, tag `eve-vX.Y.Z`, repo `Brain-Eve`. Mã việc
   `EVE-xxx` không đổi.
5. Tài liệu lịch sử (biên bản trong `docs/isms/danh-gia/`, ADR đã chấp nhận) không sửa lại tên.
   Tài liệu vận hành dùng dần tên mới khi được cập nhật.

## Hệ quả

- Mất điều khoản cấp quyền bằng sáng chế và điều khoản nhãn hiệu của Apache-2.0. Muốn bảo vệ tên
  "Eve One" thì đăng ký nhãn hiệu riêng (nhóm 9, 42) trước khi public. Kiểm tra sơ bộ ngày
  20/11/2026 chưa thấy nhãn hiệu trùng đúng "EveOne"; có "EVE ONE" (Mỹ, nhóm 5, dược phẩm) đang
  chờ đăng ký. Chưa phải tra cứu chính thức.
- Người dùng đã đăng ký TOTP vẫn đăng nhập bình thường. Tên nhà phát hành chỉ là nhãn hiển thị
  trong ứng dụng xác thực; mã mới tạo sau bản này hiện "Eve One".
- VM đang chạy không cần đổi `.env`, `volumes/` hay lệnh vận hành.
- Thay thế: dòng "Giấy phép dự án Apache-2.0" trong báo cáo EVE-057
  (`docs/isms/danh-gia/2026-11-19-ra-soat-license-v0.0.0.md`, có phụ lục 20/11) và rủi ro R04 (ghi
  lại cho bối cảnh dự án MIT).
- Rollback: revert PR. Không có bước nào về dữ liệu.
