# Rà soát license cuối cho v0.0.0 (EVE-057)

| Thuộc tính | Giá trị |
|---|---|
| Ngày | 19/11/2026 |
| Phạm vi | Mã Eve, mã vendor, phụ thuộc chạy (Python, web, sidecar), image Docker |
| Kiểm soát | ISO/IEC 27001:2022 A.5.32 Quyền sở hữu trí tuệ; rủi ro R03, R04 |
| Người rà | Claude (phiên M8); chủ dự án duyệt qua PR |
| Kết luận | **Đạt.** Không có thành phần copyleft mạnh trong mã hoặc phụ thuộc chạy; 2 điểm D1, D2 anh đã chốt ngày 20/11/2026 (mục 5) |

## 1. Mã của Eve

| Kiểm tra | Kết quả | Bằng chứng |
|---|---|---|
| Giấy phép dự án | Apache-2.0 (`LICENSE`, `NOTICE`), chốt N1 19/11/2026 | PR #1 |
| Header SPDX trên mọi tệp Python | Đạt | `server/tests/test_license_headers.py` |
| Header SPDX trên TS/TSX/CSS, JS sidecar, E2E, script, Dockerfile, YAML CI, Compose, nginx | Đạt (thêm ở M8 cho 14 tệp cấu hình còn thiếu) | `server/tests/test_license_headers_repo.py` (79 tệp) |
| Mã chép/chuyển thể từ bản mẫu | Không có. `REUSED-CODE.md` bảng 1 trống; ADR 0003 + câu N11 (viết mới toàn bộ) | `REUSED-CODE.md` |
| Thương hiệu bản mẫu trong giao diện | Không có (test `never mention any brand other than Eve`) | `web/src/i18n/i18n.test.ts` |

## 2. Mã vendor

| Thành phần | Giấy phép | Kiểm tra | Kết quả |
|---|---|---|---|
| `third_party/harness2` (Google LLC, commit `1cfe254e`) | Apache-2.0 | Giữ `LICENSE`; SHA-256 từng tệp trong `EVE-VENDOR.md`; không sửa; semgrep bỏ qua | Đạt |

## 3. Phụ thuộc chạy

| Nhóm | Số gói | Giấy phép | Ghi chú |
|---|---|---|---|
| Python (server) | 52 | MIT, BSD-3-Clause, Apache-2.0, MIT-0, PSF-2.0, MPL-2.0 | `certifi` là MPL-2.0 (copyleft yếu theo tệp): dùng nguyên bản, không sửa, nên không phát sinh nghĩa vụ công bố mã của Eve |
| Web (đóng gói vào bundle) | 12 | MIT (11), Apache-2.0 (`typescript`, chỉ kiểu, không vào bundle) | React, i18next |
| Sidecar Zalo cá nhân | 31 | MIT (27), ISC, BSD-3-Clause, MIT AND Zlib, WTFPL OR MIT | `zca-js` 2.3.0 MIT; dùng nhánh MIT của `spark-md5` |
| Chặn trong CI | | `pip-licenses --fail-on "GPL;AGPL;SSPL;PolyForm;Commons Clause;Business Source"`; `license-checker --failOn "GPL;AGPL;LGPL;SSPL;BUSL;PolyForm"` | Chạy mỗi PR |

## 4. Image Docker

| Image | Thành phần hệ thống đáng chú ý | Nghĩa vụ |
|---|---|---|
| `eve-server` (python:3.12-slim-bookworm) | `git` (GPL-2.0), `rclone` (MIT), thư viện Debian | Eve gọi `git` như chương trình riêng (không liên kết), nên Apache-2.0 của Eve không bị ảnh hưởng. **Nếu phát hành image công khai** phải kèm cách lấy mã nguồn các gói GPL (Debian source) |
| `eve-web` (nginx-unprivileged 1.28-alpine) | nginx (BSD-2-Clause), Alpine | Không có nghĩa vụ đặc biệt |
| `zalo-personal` (node:22-alpine) | Node.js (MIT), gói npm mục 3 | Giữ tệp license trong `node_modules/` |

## 5. Quyết định của chủ dự án (20/11/2026)

| # | Vấn đề | Quyết định | Thực hiện |
|---|---|---|---|
| D1 | `THIRD_PARTY_NOTICES.md` dòng 1 và `licenses/javis-os-MIT.txt` ghi bản mẫu dù không chép mã nào | **A. Giữ làm ghi nhận**, ghi rõ Eve chỉ tham khảo hành vi, không sao chép hay sử dụng lại mã nguồn, Eve viết mới hoàn toàn | Câu tuyên bố "Original work" trong `NOTICE`; dòng 1 và ghi chú MIT trong `THIRD_PARTY_NOTICES.md`; mục Giấy phép trong `README.md`; `REUSED-CODE.md` mục 3 đóng |
| D2 | Phát hành image Docker công khai (Docker Hub/GHCR) | **A. Chưa phát hành ở v0.0.0** (chỉ chủ dự án dùng và kiểm thử); người dùng tự build bằng `docker compose build` | Khi công khai: ưu tiên bộ cài thuận tiện nhất (image dựng sẵn + một lệnh cài), kèm `docs/licenses/image-sources.md` cho nghĩa vụ GPL của `git` (mục 4) và quét image |

## 6. Việc đã làm trong M8

- Thêm SPDX vào 14 tệp cấu hình/CSS/Dockerfile còn thiếu; thêm test toàn repo.
- Cập nhật `THIRD_PARTY_NOTICES.md`: trạng thái dòng 1, ghi chú phụ thuộc trong image.
- Sau quyết định D1/D2 (20/11): thêm tuyên bố mã gốc vào `NOTICE`, `README.md`; đóng `REUSED-CODE.md` mục 3.

## Phụ lục 20/11/2026: đổi giấy phép dự án về MIT (ADR 0011)

Chủ dự án quyết định giữ **MIT** thay cho Apache-2.0 (N1), trước khi phát hành v0.0.0, và đổi tên
hiển thị thành **Eve One**. Dòng "Giấy phép dự án Apache-2.0" ở mục 1 được thay thế như sau:

| Kiểm tra | Kết quả | Bằng chứng |
|---|---|---|
| Giấy phép dự án | MIT (`LICENSE`, `NOTICE`), `Copyright (c) 2026 Ngô Thành Trung and Eve One contributors` | ADR 0011 |
| Header SPDX | 233 tệp đổi thành `SPDX-License-Identifier: MIT`; test header Python và test header toàn repo kiểm tra MIT | `server/tests/test_license_headers.py`, `server/tests/test_license_headers_repo.py` |
| Metadata gói và image | `pyproject.toml`, 3 `package.json` (và gói gốc trong lockfile), 3 nhãn `org.opencontainers.image.licenses` đổi thành `MIT` | PR đổi giấy phép |
| harness2 | Giữ Apache-2.0, `LICENSE` nguyên văn, nêu tên trong `NOTICE`. Kèm thành phần Apache-2.0 trong dự án MIT là hợp lệ khi giữ giấy phép và thông tin bản quyền của nó | `licenses/harness2-Apache-2.0.txt` |
| Phụ thuộc chạy | Không đổi; mọi giấy phép ở mục 3 tương thích với dự án MIT | Mục 3 |

Kết luận của báo cáo không đổi: **Đạt.**

