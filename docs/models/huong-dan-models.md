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

Ảnh Docker mặc định không kèm Claude Code (nặng khoảng 360 MB). Muốn dùng thì thêm dòng sau vào
`deploy/.env` rồi build lại. Đặt trong `.env` để các lần `docker compose build` sau vẫn giữ Claude Code:

```bash
echo 'EVE_EXTRAS=claude-code' >> .env
docker compose build eve-server && docker compose up -d
```

Đăng nhập bằng tài khoản Claude (Pro/Max): trên máy có Claude Code, chạy `claude setup-token`,
đăng nhập trên trình duyệt, rồi đặt token in ra vào Eve (dán vào lệnh, không hiện ra màn hình):

```bash
docker compose exec eve-server eve secret set models.claude_code.oauth_token
```

Ở M2, Claude Code chỉ trò chuyện: mọi công cụ (Bash, đọc/ghi tệp, web) bị tắt. Công cụ sẽ bật
qua MCP Hub ở M3, có bước xác nhận.

## 3. Ollama (offline)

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
phòng) và câu hỏi vừa lỗi được hỏi lại ở thẻ đó. Eve thử lại Ollama mỗi phút; khi Ollama trả lời
được 2 lần liền, Eve báo trong chuông và trong cuộc chat, kèm nút **Chuyển về Ollama**.

## 4. Biến môi trường liên quan

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `EVE_MODELS_DEFAULT` | `anthropic` | Nhà cung cấp cho cuộc trò chuyện mới |
| `EVE_ANTHROPIC_MODEL` | `claude-opus-5-5` | Model Anthropic API |
| `EVE_CLAUDE_CODE_MODEL` | `claude-opus-5-5` | Model Claude Code |
| `EVE_OPENAI_MODEL` | `gpt-5` | Model OpenAI (kiểm tra tên còn hiệu lực) |
| `EVE_OPENROUTER_MODEL` | `openrouter/auto` | Model OpenRouter |
| `EVE_GEMINI_MODEL` | `gemini-2.5-flash` | Model Gemini (kiểm tra tên còn hiệu lực) |
| `EVE_MODELS_TIMEOUT_SECONDS` | `300` | Thời gian tối đa một câu trả lời |
| `EVE_CHAT_CONTEXT_BUDGET_TOKENS` | `100000` | Trần token lịch sử gửi mỗi lượt (giới hạn chi phí) |
| `EVE_CHAT_COMPACTION_RATIO` | `0.75` | Nén lịch sử khi vượt tỉ lệ này của ngân sách |
| `EVE_CHAT_SENDS_PER_MINUTE` | `20` | Giới hạn tin gửi mỗi phút |

## 5. Rollback

Bản M2 thêm migration `0002_chat`. Quay về M1: `docker compose exec eve-server eve db downgrade 0001`
(xoá bảng chat và lịch sử chat; sao lưu `volumes/data` trước), rồi chạy ảnh của M1.
