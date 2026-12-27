# Đặc tả MCP Hub, plugin và công cụ (EVE-025..030)

Bổ sung cho mục 3 và 4 của `dac-ta-hanh-vi.md`; trả lời hai câu cần xác minh MCP-09 và PLG-05
bằng quyết định của Eve (không phụ thuộc bản mẫu). Lý do: ADR 0010.

## 1. Mức quyền và chế độ

| Chế độ lượt chat | Công cụ được đưa cho model | Cần xác nhận |
|---|---|---|
| `off` | Không có | - |
| `readonly` | `readonly` | Không |
| `safe` | `readonly`, `safe` | Không |
| `full` (mặc định từ v0.1.13, `EVE_TOOLS_DEFAULT_MODE`) | Tất cả | Trò chuyện web của chủ (v0.1.2): không hỏi, kể cả sau khi đọc nội dung bên ngoài; nhật ký ghi `approved: full_mode`. Nơi khác (chatbot, Team, việc chạy nền) giữ cơ chế duyệt riêng; `EVE_TOOL_GRANT_MAX_MINUTES` chỉ còn tác dụng cho công cụ `full` gọi ngoài chế độ này |

Hub kiểm lại mức quyền khi chạy, kể cả khi model gọi một công cụ không được đưa ra.

Công tắc chung `EVE_CHAT_TOOLS_ENABLED` (mặc định `true` từ v0.0.3; `false` từ 26/11 đến hết
v0.0.2) đứng trên bảng này: khi tắt, mọi lượt chat (web, kênh, dự án) và việc nền chạy như chế độ
`off`, kể cả công cụ ghi bộ nhớ dự án.

**Biên nhận và hoàn tác (v0.0.3 B3).** Công cụ thay đổi dữ liệu trả về một biên nhận
(`Receipt`: `label`, `undo` = `{kind: commit|card|reminder, sha|id}`, `untrusted`). Máy chủ lưu
biên nhận vào `meta.receipts` của câu trả lời và gửi sự kiện `receipt` qua WebSocket. Trang gọi
`POST /api/chat/conversations/{cid}/messages/{mid}/receipts/{index}/undo`: máy chủ chỉ hoàn tác
đúng biên nhận đã lưu (không nhận mã từ trang), 409 nếu đã hoàn tác hoặc ghi chú đã đổi sau đó.
Biên nhận có `untrusted` (nội dung `sources/`) đánh dấu cuộc trò chuyện là không tin cậy như
`web_fetch`.

**Phạm vi dự án (v0.1.29, H5).** Công cụ đọc ghi chú hoặc tệp của bộ não (`brain_search`,
`brain_read`, `files_list`, `files_read`, `zalo_send_file`, ảnh và video của `fb__photo`,
`fb__album`, `fb__video`) hỏi `eve/projects/scope.py` người gọi được thấy dự án nào. Máy chủ quyết
theo dòng dữ liệu của cuộc trò chuyện, không theo điều Model nói:

| Nơi gọi | Thấy được trong `projects/` |
|---|---|
| Hội thoại trong dự án (Eve, Trợ lý, kênh nhắn tin) | Chỉ thư mục của dự án đó |
| Hội thoại ngoài dự án | Mọi dự án |
| Việc theo lịch, việc trên thẻ | Dự án của việc hoặc của thẻ; không gắn dự án thì mọi dự án |
| Việc của Team | Dự án của nơi giao lúc giao (`origin.project`), chuyển hội thoại đó sang dự án khác cũng không đổi; chủ giao trên trang Team thì mọi dự án |
| Việc lặp, quy trình | Mọi dự án |
| Chatbot trả lời khách, nơi gọi không xác định được | Không dự án nào |

"Mọi dự án" không gồm dự án trong Thùng rác (từ v0.1.31): ghi chú của dự án đó chỉ hội thoại nằm
trong chính nó còn đọc được, khôi phục dự án thì đọc lại được như cũ. Phần không nằm trong thư mục
của dự án vẫn đọc được từ ngoài dự án: các nhật ký nêu ở dưới (hội thoại theo ngày, lần chạy của trợ lý, việc lặp),
tên cùng kết quả việc Team đã làm cho dự án.

Phần bị ẩn trả lời đúng câu của ghi chú hoặc tệp không tồn tại. Nơi gọi bị giới hạn cũng không đọc
được các nhật ký Eve tự ghi vì chúng chép việc của mọi dự án: `memory/conversations/`,
`memory/agents/<trợ lý>/runs/`, `loops/log/`. `eve_improve` không sửa các nhật ký này ở bất cứ đâu.
Nhật ký cũng không phải ghi nhớ: `eve_memory` không liệt kê, đọc, sửa hay xoá; bảng ghi nhớ nạp vào
mỗi hội thoại không có chúng. Tài liệu ghim cho Trợ lý mà nằm trong dự án khác thì không nạp vào hội
thoại của dự án này, kể cả tên.

Việc chạy nền giữ dự án của nơi giao, kết quả không đi vòng sang dự án khác:

| Phần | Cách giữ trong dự án |
|---|---|
| Team | Bước làm của một việc chỉ đọc tin, tên việc, góp ý của các việc cùng dự án. Tài liệu, thư mục làm việc gắn cho Team mà nằm trong dự án khác và quyết định ghim từ tin thuộc việc của dự án khác (kể cả tin trả lời một tin như vậy) thì bước đó không thấy; quyết định chủ tự ghi hay ghim từ việc giao ngoài dự án thì việc nào cũng đọc. Góp ý cho tin thuộc việc của dự án khác bị bỏ. Dự án của nơi giao không còn thì bài học bị bỏ, không vào phạm vi chung của Team. `eve_team op=job` trả lời "không tìm thấy" với việc của dự án khác |
| Mục tiêu, mốc tự kiểm lại | Cột `project_id` (migration 0043) lấy từ hội thoại lúc giao. Trợ lý làm, ghi báo cáo trong hội thoại thuộc dự án đó; tiêu chí và điều kiện bảo vệ trỏ tới ghi chú dự án khác coi như ghi chú không có; danh sách trong hội thoại của dự án chỉ có việc của dự án |
| Bài học của trợ lý | Phạm vi `project:<id>`: rút ra ở dự án nào thì chỉ nạp ở dự án đó, kể cả luật chủ dặn trong hội thoại của dự án |
| Tự học | Kết quả việc theo lịch của dự án vào Ghi nhớ của dự án, mỗi mẻ một dự án. Ghi nhớ mà Model không nói rõ là chuyện chung thì ở lại dự án. Dự án bật "Chỉ dùng ghi nhớ của dự án" thì không ghi gì vào wiki chung. Việc soạn kỹ năng, trợ lý từ mẻ đó gắn với dự án |
| Việc, nhắc việc tạo khi trò chuyện | Gắn với dự án của hội thoại |
| `eve_memory` trong hội thoại của dự án | Ghi mới hay sửa ghi nhớ chung chỉ nhận chuyện về người dùng và cách làm việc; dữ liệu riêng dùng `project_memory_save`. `eve_improve` với tệp trong `memory/` theo cùng quy tắc. `eve_improve op=status` và `op=history` chỉ cho hội thoại của dự án xem lý do của thay đổi làm trong chính dự án đó (mã, giờ, tệp vẫn hiện để hoàn tác) |
| `eve_notify` trong hội thoại của dự án | Bộ lọc thông báo dùng chung cho cả máy chủ. Hội thoại của dự án chỉ xem và gỡ theo tên được luật đặt trong chính dự án đó; luật khác hiện nhóm, kiểu và mã để hoàn tác, tiêu đề được ẩn. Đặt luật cho một loại tin đã có luật ở nơi khác thì thay luật đó; câu trả lời hay danh sách luật cho biết luật đó đã có. Dự án kia khi ấy không gỡ được theo tên nữa, chỉ hoàn tác hoặc gỡ trong Cài đặt |

Giới hạn: hội thoại ngoài dự án và trang Team đọc được mọi dự án nên điều rút ra ở đó (ghi nhớ, bài
học, ghi chú) là phần chung. Hội thoại của dự án cũng ghi được vào phần chung: ghi chú tạo ở `notes/`, trang `wiki/` cùng `sources/`,
kỹ năng, trợ lý (`agents/`), quy trình (`workflows/`), việc lặp (`loops/`). Nội dung ghi vào đó thì dự án khác đọc được; dữ liệu riêng để
trong thư mục của dự án hoặc Ghi nhớ của dự án. Bộ chấm của Team đọc cả hội thoại của Team, kể cả phần thuộc dự án khác. Báo cáo trong `exports/security-audit/` cũng là phần chung. Kết quả công cụ đã nằm trong một hội thoại thì đi theo khi chuyển hội thoại sang dự án
khác. Ghi nhớ, bài học, mục tiêu có từ trước v0.1.29 giữ nguyên chỗ cũ; việc Team do việc theo lịch, việc lặp, quy trình giao từ trước bản này không ghi nơi giao nên vẫn đọc mọi dự án như lúc được giao. Plugin và máy chủ MCP ngoài
tự mở thư mục bộ não thì nằm ngoài phạm vi này: chỉ cài thứ đáng tin và giới hạn thư mục của nó.

**Việc nền (v0.0.3 B4).** Việc chạy theo lịch dùng `BackgroundTools`: chỉ công cụ `readonly`,
tối đa 6 vòng; lời gọi cao hơn bị từ chối và báo vào hộp thư/chuông "Cần thêm quyền".

**Claude Code (v0.0.3 B2).** Công cụ của Hub được đưa cho Claude Code qua một máy chủ MCP SDK
trong tiến trình (`mcp__eve__<tên>`); công cụ riêng của Claude Code (Bash, Edit, Read...) tắt.
Mọi lời gọi vẫn qua Hub, cùng mức quyền, hộp hỏi và biên nhận.

## 2. Mức mặc định (MCP-09)

| Nguồn | Mức mặc định |
|---|---|
| Công cụ có sẵn: `web_fetch`, `web_search`, `files_list`, `files_read`, `tool_result_get` | `readonly` |
| Second Brain (v0.0.3): `brain_search`, `brain_read`, `eve_wiki`, `eve_use_skill` | `readonly` |
| Second Brain (v0.0.3): `note_create`, `wiki_write`, `task_create`, `reminder_create`, `skill_create` | `safe` (chỉ tạo mới) |
| Second Brain (v0.0.3): `note_update`, `note_delete` | `full` |
| Plugin | Giá trị `level` trong `plugin.yaml`; không ghi thì `full` |
| Máy chủ MCP ngoài | `default_level` của máy chủ (mặc định `full`); nếu bật `trust_annotations`: `readOnlyHint` → `readonly`, `destructiveHint=false` → `safe`, còn lại `full` |
| Ghi đè của chủ | Bảng `tool_settings` (đổi mức hoặc tắt từng công cụ) |

Tên công cụ: plugin `p__<id>__<tool>`, MCP ngoài `m__<server>__<tool>`, tối đa 64 ký tự
`[a-zA-Z0-9_-]` (mọi nhà cung cấp AI đều chấp nhận).

## 3. Secret guard (MCP-08, MCP-09)

Bị chặn khi tên tệp khớp: `.env`, `.env.*`, `*.env`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.jks`,
`*.keystore`, `*.kdbx`, `*.ppk`, `*.gpg`, `*.asc`, `id_rsa*`, `id_dsa*`, `id_ecdsa*`, `id_ed25519*`,
`.netrc`, `_netrc`, `.pgpass`, `.git-credentials`, `.npmrc`, `.pypirc`, `.htpasswd`, `credentials`,
`credentials.json`, `credentials.db`, `secrets.json/yaml/yml`, `service-account*.json`, `token.json`,
`rclone.conf`, `master.key*`, `eve.db*`, `shadow`, `gshadow`, `sam`, `ntds.dit`.

Bị chặn khi nằm trong thư mục: `.ssh`, `.gnupg`, `.aws`, `.azure`, `.kube`, `.docker`,
`.password-store`, `.config/gcloud`, `~/.config/rclone`, `/etc/ssl/private`, `/proc`, `/sys`,
`/root`, thư mục dữ liệu (`EVE_DATA_DIR`) và thư mục khoá chủ của Eve.

Đối tượng kiểm: tham số khai báo là đường dẫn (`path_args`) và mọi chuỗi trông như đường dẫn
(có `/` hoặc `\`, bắt đầu bằng `~`, `./`, `file:`, ổ đĩa Windows, hoặc trùng tên tệp bí mật).
Kiểm cả đường dẫn gốc và sau khi giải symlink.

## 4. `plugin.yaml` (PLG-05)

| Khoá | Bắt buộc | Ràng buộc |
|---|---|---|
| `id` | Có | `^[a-z][a-z0-9-]{0,23}$`, trùng tên thư mục |
| `name` | Có | 1..100 ký tự |
| `version` | Có | 1..32 ký tự |
| `description`, `author`, `license` | Không | Văn bản |
| `timeout_seconds` | Không | 0 < x ≤ 300, không vượt `EVE_PLUGIN_TIMEOUT_SECONDS` |
| `tools[]` | Có | 1..50 phần tử |
| `tools[].name` | Có | `^[a-z][a-z0-9_]{0,39}$`, trùng tên hàm trong `plugin.py` |
| `tools[].description` | Có | 1..1000 ký tự |
| `tools[].level` | Không | `readonly`/`safe`/`full`, mặc định `full` |
| `tools[].parameters` | Không | JSON Schema đối tượng |
| `tools[].path_args` | Không | Tên tham số là đường dẫn (secret guard luôn kiểm) |

Khoá lạ bị từ chối. Hàm nhận `dict`, trả `str`, hoặc giá trị JSON (dict/list/số), có thể là
`async`. In ra stdout không làm hỏng kết quả. Trạng thái: `off`, `on`, `changed` (mã đổi sau khi
duyệt), `invalid` (thiếu tệp hoặc manifest sai). Ví dụ: `docs/tools/vi-du-plugin/hello/`.

## 5. Kết quả lớn (MCP-06)

Quá `EVE_TOOL_RESULT_MAX_CHARS` thì model nhận phần đầu và một ghi chú có `ref`. Bản đầy đủ
mã hoá trong `tool_results`, hết hạn sau `EVE_TOOL_RESULT_TTL_HOURS` (24), bị xoá ở lần lưu kế.
`tool_result_get(ref, offset, length≤20000)` chỉ đọc được trong cùng cuộc trò chuyện.

## 6. Audit (MCP-04)

Mỗi lần gọi: `tool.call` với kết quả `success`, `failure`, `denied`, `timeout`; chi tiết gồm cuộc
trò chuyện, mức, nguồn, thời gian chạy, lý do khi không thành công. Không ghi tham số và kết quả.
Thêm: `tool.configure`, `plugin.enable`, `plugin.disable`, `mcp.server_add/update/delete/refresh`,
`mcp.oauth`.

## 7. API

| Phương thức | Đường dẫn | Ghi chú |
|---|---|---|
| GET | `/api/mcp/tools` | Danh sách công cụ, mức gốc và mức hiệu lực |
| PATCH | `/api/mcp/tools/{name}` | `{"level": "safe" \| null, "enabled": bool}` |
| GET/POST | `/api/mcp/servers` | Thêm máy chủ; trả về không có giá trị env/header |
| GET | `/api/mcp/servers/{id}/config` | Cho form sửa; giá trị env/header để trống |
| PUT/DELETE | `/api/mcp/servers/{id}` | Giá trị env/header để trống thì giữ giá trị cũ |
| POST | `/api/mcp/servers/{id}/refresh` | Kết nối, đọc danh sách công cụ |
| POST | `/api/mcp/servers/{id}/oauth/start` | Trả `authorization_url` |
| GET | `/api/mcp/oauth/callback` | Nhà cung cấp OAuth chuyển về; khớp bằng `state` |
| GET | `/api/plugins` | Danh sách plugin |
| POST | `/api/plugins/rescan` | Quét lại thư mục |
| POST | `/api/plugins/{id}/enable` | `{"acknowledge_code": true}` bắt buộc |
| POST | `/api/plugins/{id}/disable` | |

Mọi thao tác thay đổi cần phiên chủ và CSRF token.
