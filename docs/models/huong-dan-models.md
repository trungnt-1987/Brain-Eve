# Hướng dẫn cấu hình Models (M2, đổi tên 29/11/2026)

Áp dụng cho Eve chạy bằng Docker Compose trên VM thử nghiệm (Ubuntu 26.04). Mọi lệnh chạy
trong thư mục `deploy/` trên máy chủ Eve.

Từ 29/11/2026 "Engine" đổi thành "Models" (ADR 0014): khoá `engine.*` thành `models.*`, biến
`EVE_ENGINE_*` thành `EVE_MODELS_*`, đường API `/api/engines` thành `/api/models`. Khoá đã lưu được
đổi tên tự động khi nâng cấp. Tên biến cũ trong `.env` **không còn được đọc** (anh Trung chọn ngày
29/11): đổi tên trong `.env` trước khi cập nhật; máy chủ chỉ ghi cảnh báo nếu còn thấy tên cũ.

Từ EVE-100 trang **Models** (mục Hệ thống) là nơi chính để thêm khoá, xếp thứ tự dùng (MAIN và
dự phòng) và chọn model nền. `.env` chỉ cho giá trị mặc định ban đầu; `eve secret set` bên dưới vẫn
dùng được để cứu hộ: khoá đặt bằng lệnh hiện thành tài khoản đầu tiên của thẻ.

## 1. Đặt khoá API (lưu mã hoá, không nằm trong `.env`)

| Nhà cung cấp | Tên bí mật (tài khoản đầu tiên) | Lấy khoá ở đâu |
|---|---|---|
| Anthropic API | `models.anthropic.api_key` | Claude Console → API Keys |
| Claude Code | `models.claude_code.oauth_token` (từ EVE-100 không còn mượn khoá Anthropic) | `claude setup-token` trên máy có Claude Code |
| OpenAI | `models.openai.api_key` | platform.openai.com → API keys |
| OpenRouter | `models.openrouter.api_key` | openrouter.ai → Keys |
| Google Gemini | `models.gemini.api_key` | Google AI Studio → Get API key |
| Groq | `models.groq.api_key` | console.groq.com → API Keys |
| DeepSeek | `models.deepseek.api_key` (dữ liệu xử lý tại Trung Quốc) | platform.deepseek.com → API keys |

Tài khoản thứ hai trở đi do trang Models đặt tên `models.<thẻ>.key.<mã>` (Claude Code:
`models.claude_code.token.<mã>`); không đặt các tên này bằng tay.

```bash
docker compose exec eve-server eve secret set models.anthropic.api_key   # dán khoá, không hiện ra màn hình
docker compose exec eve-server eve secret list                           # chỉ liệt kê tên
docker compose exec eve-server eve secret delete models.openai.api_key   # thu hồi
```

Kiểm tra: mở web Eve → nút chọn **Model** dưới ô chat: nhà cung cấp đã có khoá hiện trong danh sách.
Khoá đổi có hiệu lực ngay, không cần khởi động lại.

**Lưu ý điều khoản [Nhận định]:** token `claude setup-token` gắn với thuê bao Claude cá nhân.
Chỉ dùng cho chính anh. Bản thương mại cho khách phải để mỗi khách dùng khoá API riêng (rủi ro R13).

## 2. Claude Code

Từ v0.1.0, ảnh Docker của Eve luôn kèm Claude Code (khoảng 430 MB), giống bản mẫu: cài xong hoặc
cập nhật xong là dùng được ngay, không cần đặt gì trong `.env`. Dòng `EVE_EXTRAS=claude-code` của
các bản trước để lại cũng được, không còn tác dụng.

Máy còn ở v0.0.3 trở về trước mà cần Claude Code ngay (chưa cập nhật được): thêm dòng sau vào
`deploy/.env` rồi build lại.

```bash
echo 'EVE_EXTRAS=claude-code' >> .env
docker compose build eve-server && docker compose up -d
```

### Kết nối Claude trên trang Models: 2 bước (M12 D2-17, như bản mẫu mới nhất)

Cách chính, không cần terminal. **Bước 1** đăng nhập đầy đủ claude.ai (phiên đăng nhập, Eve dùng
trước). **Bước 2** lấy token dài hạn làm dự phòng (dùng khi phiên claude.ai hết hạn hoặc bị từ
chối). Một lần đăng nhập không cho được cả hai, vì token của `claude setup-token` chỉ có quyền gọi
model.

1. Trang **Models** → thẻ **Claude Code** → cách **Đăng nhập tài khoản** → **Đăng nhập claude.ai**.
   Thêm tài khoản thứ hai: **Thêm tài khoản**.
2. Eve chạy `claude auth login --claudeai` trên máy chủ và hiện nút **Mở trang đăng nhập
   claude.ai**. Đăng nhập tài khoản Claude (Pro/Max) rồi bấm **Authorize**; trang hiện một mã.
   Chép mã vào ô **Dán mã trang claude.ai đưa**, bấm **Đăng nhập**. Eve hỏi lại
   `claude auth status`, chạy thử một câu ngắn rồi mới lưu tài khoản; thẻ hiện email và gói.
3. Bước 2 tự mở ngay: Eve chạy `claude setup-token`, claude.ai đã đăng nhập sẵn nên anh chỉ bấm
   **Authorize**, chép mã, bấm **Lấy token**. Token lưu mã hoá, dùng 1 năm; trang không bao giờ
   hiện token. Bấm **Để sau** thì bước 1 vẫn dùng được; dòng tài khoản báo "Chưa có token dự
   phòng" và menu **⋯** có **Lấy token dự phòng**.

Bước 1 không được (ví dụ máy chủ không lưu được phiên): bấm **Dùng token thay** để kết nối chỉ
bằng token như trước. Menu **⋯** của tài khoản: **Đổi tài khoản claude.ai** (đăng nhập lại bước
1; phiên cũ chỉ bị thay khi phiên mới đã lưu xong), **Lấy token mới** (thay token).

Phiên claude.ai nằm ở `data/claude-sessions/<mã tài khoản>/` trong volume dữ liệu (quyền 700,
chỉ tiến trình Eve đọc được), là tệp của chính Claude Code, **Eve không mã hoá** (anh chấp nhận
ngày 03/12/2026). Bản sao lưu của Eve không chứa thư mục này. Xoá tài khoản hoặc **Ngắt kết nối**
thẻ thì thư mục bị xoá. Khi Claude từ chối phiên, Eve chạy lại câu đó bằng token dự phòng và dùng
token cho các lần sau tới khi anh đăng nhập lại; dòng tài khoản báo việc này.

Link dùng được 15 phút. Claude không nhận mã (mã sai hoặc đã hết hạn) thì phiên dừng: bấm lại
nút để lấy link mới. Mỗi bước chỉ một phiên đăng nhập một lúc: bấm ở chỗ khác thì phiên cũ dừng
và hộp cũ báo "Phiên đăng nhập đã kết thúc".

Nhắc hạn: từ 7 ngày trước khi token hết hạn, chuông của Brain mặc định báo mỗi ngày một lần cho
từng tài khoản (ghi tên tài khoản và ngày hết hạn); bấm vào thông báo thì mở trang Models.

Điều kiện: ảnh có Claude Code (sẵn từ v0.1.0, xem trên), máy chủ Linux (Docker), và máy
chủ ra được Internet tới claude.ai. `claude setup-token` chạy với thư mục cấu hình Claude tạm (xoá
khi xong), `claude auth login` với thư mục riêng của tài khoản; cả hai không nhận biến `EVE_*` hay
khoá nào của Eve (rủi ro R95, R96). Máy chủ chưa có Claude Code thì nút
báo "chưa cài Claude Code"; khi đó dùng cách dưới.

### Nhập token key làm ở máy khác (cứu hộ)

Trên máy có Claude Code, chạy `claude setup-token`, đăng nhập trên trình duyệt, rồi dán token in
ra vào **Hoặc dán token làm ở máy khác** trên thẻ Claude Code, hoặc đặt bằng lệnh (dán vào lệnh,
không hiện ra màn hình):

```bash
docker compose exec eve-server eve secret set models.claude_code.oauth_token
```

Không dán token vào khung chat.

Ở M2, Claude Code chỉ trò chuyện: mọi công cụ (Bash, đọc/ghi tệp, web) bị tắt. Công cụ sẽ bật
qua MCP Hub ở M3, có bước xác nhận.

## 3. Ollama (Local), Ollama Cloud và Muse

- **Ollama Cloud:** thẻ nhập khoá API tạo tại ollama.com (Settings > Keys). Eve gọi `https://ollama.com/v1`;
  danh sách Model lấy từ `/v1/models`, nếu trống thì dùng `/api/tags`. Chat gửi lên máy chủ Ollama.
- **Muse:** thẻ nhập khoá API chính thức của Meta tạo tại dev.meta.ai. Eve gọi `https://api.meta.ai/v1`,
  Model gợi ý `muse-spark-1.3`. Dữ liệu chat gửi tới Meta. Cách dùng cookie tài khoản (cổng chưa chính thức)
  chưa được hỗ trợ vì có nguy cơ bị khoá tài khoản.
- Mỗi thẻ có hướng dẫn từng bước ngay trong khung kết nối của thẻ đó.

### Ollama (Local), chạy offline

VMware Workstation không chuyển GPU vào VM, nên khuyến nghị chạy Ollama trên máy host có GPU.

1. Trên máy host: cài Ollama, đặt biến môi trường `OLLAMA_HOST=<IP LAN của host>:11434`
   (không dùng `0.0.0.0` nếu máy có nhiều mạng), khởi động lại Ollama, `ollama pull qwen3:8b`.
2. Firewall máy host: chỉ cho phép IP của VM Eve vào cổng TCP 11434 (Ollama không có xác thực).
3. Trong `deploy/.env` của Eve:
   ```
   EVE_OLLAMA_BASE_URL=http://<IP host>:11434
   EVE_OLLAMA_MODEL=qwen3:8b
   ```
4. `docker compose up -d` rồi kiểm tra: `GET /api/models/ollama/models` (đăng nhập web trước)
   trả danh sách model đã pull.

Gợi ý cấu hình: `GET /api/models/ollama/recommendation?gpu_vram_gb=12` trả mức phần cứng và
model phù hợp (tối thiểu: 3–4B chạy CPU; khuyến nghị: GPU 12–16 GB → 8–14B; cao: 24 GB → ~30B).

Trên tab **Ollama** của trang Models, ô địa chỉ được điền sẵn địa chỉ Eve dò được (trong Docker là
cổng mặc định của mạng Docker, ngoài Docker là `localhost`), cổng 11434; anh chỉ cần bấm Kết nối
hoặc sửa nếu Ollama chạy ở máy khác.

Cuộc trò chuyện đã chọn Ollama không tự chuyển ra đám mây (bảng (a) câu B2, 29/11). Khi Ollama
không trả lời, ô chat hỏi "Chuyển cuộc trò chuyện này sang Model chính hoặc thẻ dự phòng trên đám
mây?". Chọn **Không** thì cuộc đó vẫn ở Ollama; chọn **Có** thì chọn một thẻ đám mây (MAIN hoặc dự
phòng) và câu hỏi vừa lỗi được hỏi lại ở thẻ đó. Eve thử lại Ollama mỗi 2 phút; khi Ollama trả lời
được 5 lần liền, Eve báo trong chuông và trong cuộc chat, kèm nút **Chuyển về Ollama**.

## 3b. ChatGPT (đăng nhập gói, chạy qua Codex từ v0.0.3)

Đăng nhập ở thẻ **ChatGPT** trên trang Models (mã thiết bị hoặc trình duyệt). Từ v0.0.3 Đợt 5,
câu trả lời của thẻ này chạy qua chương trình Codex chính thức của OpenAI có sẵn trong image máy chủ,
nên dùng được công cụ của Eve (theo mức quyền của cuộc chat), ghi nhớ dự án, Trợ lý, Team. Codex
chỉ làm "bộ não": không tự chạy lệnh, không sửa tệp, không tìm web riêng (ADR 0021). Chatbot dùng
ChatGPT thì gọi công cụ kiểu hàm, không qua Codex. Máy chủ đặt `EVE_CODEX_MODE=off` thì thẻ chỉ trả
lời bằng chữ. Các biến khác: [ops/van-hanh.md](../ops/van-hanh.md) mục 4.6.

## 4. Biến môi trường liên quan

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `EVE_MODELS_DEFAULT` | `anthropic` | Nhà cung cấp cho cuộc trò chuyện mới |
| `EVE_ANTHROPIC_MODEL` | `claude-opus-5-5` | Model Anthropic API |
| `EVE_CLAUDE_CODE_MODEL` | `claude-opus-5-5` | Model Claude Code |
| `EVE_OPENAI_MODEL` | `gpt-5` | Model OpenAI (kiểm tra tên còn hiệu lực) |
| `EVE_OPENROUTER_MODEL` | `openrouter/auto` | Model OpenRouter |
| `EVE_GEMINI_MODEL` | `gemini-3.5-flash-lite` | Model Gemini (kiểm tra tên còn hiệu lực) |
| `EVE_MODELS_TIMEOUT_SECONDS` | `300` | Số giây chờ tối đa khi Model im lặng, lúc chưa trả lời cũng như giữa chừng. Câu trả lời đang viết đều thì không bị cắt, tối đa 1 giờ |
| `EVE_CHAT_CONTEXT_BUDGET_TOKENS` | `100000` | Trần token lịch sử gửi mỗi lượt (giới hạn chi phí) |
| `EVE_CHAT_COMPACTION_RATIO` | `0.75` | Nén lịch sử khi vượt tỉ lệ này của ngân sách |
| `EVE_CHAT_SENDS_PER_MINUTE` | `20` | Giới hạn tin gửi mỗi phút |

## 5. Rollback

Bản M2 thêm migration `0002_chat`. Quay về M1: `docker compose exec eve-server eve db downgrade 0001`
(xoá bảng chat và lịch sử chat; sao lưu `volumes/data` trước), rồi chạy ảnh của M1.
