# Rà soát bảo mật độc lập M11: màn hình Kết nối MCP (26/11/2026)

- Phạm vi: EVE-104 trên nhánh `claude/project-thread-rey8bk`, so với `eve-dev` tại `ee12c4d`:
  `eve.mcp.catalog` (mới), `eve.mcp.routes` (`/api/mcp/catalog`,
  `/api/mcp/servers/from-catalog`, `server_needs_totp`, sửa máy chủ), `eve.mcp.external`
  (`update(moved=)`, `_forget_tool_settings`, `SERVER_ID`), giao diện
  `web/src/features/mcp/ConnectionsPage.tsx`.
- Căn cứ: ISO/IEC 27001:2022 A.5.14 (chuyển giao thông tin), A.5.15, A.8.2, A.8.5, A.8.24 (mật
  mã: bí mật chỉ ghi, mã hoá), A.8.25, A.8.28.
- Cách làm: một tác tử riêng, chỉ đọc, rà các đường tấn công của người chỉ có phiên đăng nhập
  (có CSRF, không có TOTP): vượt cổng TOTP bằng nhiều bước (đổi kiểu kết nối, mức, tin khai báo,
  bật/tắt), dùng mục danh mục để trỏ token sang máy khác, chèn header qua giá trị dán vào, mang
  bí mật đã lưu sang URL/lệnh mới (cổng, dấu chấm cuối, cách viết IP, mã hoá %, userinfo),
  token OAuth còn lại sau khi đổi chỗ, thiết lập công cụ bị máy chủ khác thừa hưởng, lộ bí mật
  trong phản hồi/audit, XSS.

## Kết quả

Không có phát hiện mức cao hoặc trung bình (ngưỡng tin cậy 8/10). Các nhận xét dưới ngưỡng đều
đã xử lý trong cùng thay đổi:

| Mã | Nhận xét (không chặn) | Xử lý |
|---|---|---|
| G1 | Xoá thiết lập theo tiền tố `m__<id>__` cũng xoá của máy chủ có mã bắt đầu giống (`gh` và `gh__x`, `gh_`) | `SERVER_ID` chỉ nhận các từ nối bằng một `_`, không có `__` hay `_` cuối, nên tiền tố của máy chủ này không bao giờ là đầu tên công cụ của máy chủ khác |
| G2 | Máy chủ đã ở mức full/tin khai báo có thể đổi sang máy khác mà không cần TOTP | Đổi chỗ một máy chủ full hoặc tin khai báo cần TOTP |
| G3 | Máy chủ stdio chỉ so `command`; đổi tham số (gói khác) vẫn giữ biến bí mật | So cả `command`, `args`, `cwd`; đổi bất kỳ phần nào phải nhập lại bí mật |
| G4 | Bật lại máy chủ full đang tắt không cần TOTP (khác quy tắc bật công cụ full) | Bật lại máy chủ full hoặc tin khai báo cần TOTP |
| G5 | Thiết lập công cụ còn sót từ máy chủ đã xoá trước bản này có thể được máy chủ mới trùng mã thừa hưởng | Thêm máy chủ cũng xoá thiết lập cũ của mã đó |
| G6 | Cổng không hợp lệ làm `urlsplit().port` lỗi (500) | Coi là "chỗ khác", không bao giờ là cùng chỗ |
| G7 | Đổi đường dẫn cùng origin vẫn giữ header và token OAuth | Giữ nguyên: chỉ là rủi ro với máy chủ chia khách theo đường dẫn; các mục danh mục không như vậy |

Đã xác nhận giữ được: cổng TOTP với stdio (thêm, sửa, tắt, đổi từ http sang stdio); so sánh nới
quyền dựa trên bản ghi đã lưu, không dựa vào yêu cầu; mục danh mục lấy URL/header/mức từ máy
chủ, từ chối trường lạ và ký tự CR/LF/NUL; đổi chỗ xoá token OAuth sau khi đã huỷ luồng đăng nhập
đang chờ; phản hồi và audit không chứa giá trị bí mật; giao diện không dùng HTML thô.

Hai điểm F2, F3 của rà soát EVE-103 đã đóng: máy chủ mới ở mức full cần TOTP; thiết lập công cụ
bị xoá cùng máy chủ và không truyền sang máy chủ mới trùng mã.

## Kiểm thử

- `pytest`: 892 đạt (2 lỗi chỉ do tệp trong `server/.venv` cục bộ, không có trong git/CI); thêm
  `tests/test_mcp_servers_totp.py` (18 ca: danh mục, mục chỉ đọc không cần mã, mục có token cần
  mã và từ chối chèn header, thiếu mã không khoá tài khoản, máy chủ tự thêm, sửa nới quyền, sửa
  stdio, đổi chỗ phải nhập lại bí mật và mất OAuth/thiết lập, đổi chỗ/bật lại máy chủ full cần
  mã, tham số stdio mới, mã máy chủ không làm tiền tố của nhau, máy chủ mới không thừa hưởng,
  cổng không hợp lệ).
- `vitest`: 90/90 (thêm `ConnectionsPage.test.tsx`, 7 ca); Playwright E2E 21/21 (kịch bản
  `05-panels` thêm/xoá Microsoft Learn từ danh mục); ruff, mypy, eslint, tsc sạch.

## Bổ sung sau thử nghiệm trên VM (26/11)

Anh Trung góp ý sau khi thử GitHub MCP trên VM, tham khảo ma_nguon-mau (nút "Tắt tạm", "Kết nối
lại (đăng nhập / đổi key)"):

| Thay đổi | Kiểm soát |
|---|---|
| `POST /api/mcp/servers/{id}/disconnect`: tắt máy chủ, đóng kết nối, xoá token OAuth, giữ header/biến bí mật | Chỉ thu hẹp quyền nên không cần TOTP; cần phiên đăng nhập và CSRF như các route khác; audit `mcp.server_disconnect` |
| `POST /api/mcp/servers/{id}/connect` `{code?}`: bật lại và đọc công cụ | Cùng quy tắc C3: máy chủ stdio, Toàn quyền hoặc tin nhãn của máy chủ cần mã TOTP mới; tra 404 trước khi dùng mã; mã sai đi qua `confirm_totp` (đếm khoá, chống dùng lại); audit `mcp.server_connect` |
| "Đăng nhập lại" máy chủ dùng token | Dùng lại `PUT` sẵn có: ô trống giữ giá trị cũ chỉ khi cùng origin/lệnh; stdio luôn cần TOTP; ô nhập kiểu password, không hiện lại giá trị |
| "Đăng nhập lại" máy chủ OAuth | Dùng lại `oauth/start` (đã xoá token cũ trước khi mở luồng mới) |
| Thẻ bỏ địa chỉ HTTP và số công cụ | Chỉ là hiển thị; lệnh stdio vẫn hiện vì nó chạy trên máy chủ Eve |

Rà soát độc lập phần bổ sung (26/11):

| ID | Mức | Phát hiện | Xử lý |
|---|---|---|---|
| F1 | Trung bình | `connect` quyết định TOTP trên bản đọc trước, rồi mới bật ở giao dịch khác: một lần sửa (vẫn tắt, nâng lên Toàn quyền, không cần mã) chen vào giữa thì máy chủ được bật mà không có mã | Đã sửa: quyết định dựa trên `snapshot` có `updated_at`; `connect` chỉ bật khi `updated_at` chưa đổi, nếu đổi trả 409 và giao diện tải lại để anh quyết định lại |
| F2 | Thấp | `POST /refresh` vẫn mở lại kết nối tới máy chủ đã ngắt | Đã sửa: `refresh` và `_request` từ chối máy chủ đang tắt (409 `server_disabled`) |
| F3 | Ghi chú | Ngắt kết nối không thu hồi quyền tạm "cho phép N phút" của công cụ | Đã sửa: `hub.revoke_tool_grants("m__<id>__")` khi ngắt |
| F4 | Ghi chú | Thiếu test: stdio/tin nhãn cần mã khi kết nối lại, race, đăng nhập lại stdio cần mã | Đã thêm test |

Kiểm thử thêm: `test_mcp_servers_totp.py` thêm 3 ca (ngắt giữ token và xoá OAuth; bật lại máy
chủ full cần mã, đã bật thì không hỏi; mã sai giữ trạng thái tắt); `ConnectionsPage.test.tsx`
thêm 4 ca (ngắt có xác nhận rồi kết nối lại, kết nối lại cần mã, đăng nhập lại bằng token mới,
đăng nhập lại OAuth). Sau rà soát: thêm 4 ca server (race F1, stdio và tin nhãn cần mã, máy
chủ đã ngắt không mở lại, thu hồi quyền tạm) và 1 ca web (đăng nhập lại stdio cần mã).
