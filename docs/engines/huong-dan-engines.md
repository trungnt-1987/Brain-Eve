# Hướng dẫn cấu hình engine AI (M2)

Áp dụng cho Eve chạy bằng Docker Compose trên VM thử nghiệm (Ubuntu 26.04). Mọi lệnh chạy
trong thư mục `deploy/` trên máy chủ Eve.

## 1. Đặt khoá API (lưu mã hoá, không nằm trong `.env`)

| Engine | Tên bí mật | Lấy khoá ở đâu |
|---|---|---|
| Anthropic API | `engine.anthropic.api_key` | Claude Console → API Keys |
| Claude Code | `engine.claude_code.oauth_token` (hoặc dùng khoá Anthropic ở trên) | `claude setup-token` trên máy có Claude Code |
| OpenAI | `engine.openai.api_key` | platform.openai.com → API keys |
| OpenRouter | `engine.openrouter.api_key` | openrouter.ai → Keys |
| Google Gemini | `engine.gemini.api_key` | Google AI Studio → Get API key |

```bash
docker compose exec eve-server eve secret set engine.anthropic.api_key   # dán khoá, không hiện ra màn hình
docker compose exec eve-server eve secret list                           # chỉ liệt kê tên
docker compose exec eve-server eve secret delete engine.openai.api_key   # thu hồi
```

Kiểm tra: mở web Eve → ô **Engine**: engine đã có khoá không còn chữ "chưa cấu hình".
Khoá đổi có hiệu lực ngay, không cần khởi động lại.

**Lưu ý điều khoản [Nhận định]:** token `claude setup-token` gắn với thuê bao Claude cá nhân.
Chỉ dùng cho chính anh. Bản thương mại cho khách phải để mỗi khách dùng khoá API riêng (rủi ro R13).

## 2. Claude Code engine

Ảnh Docker mặc định không kèm Claude Code (nặng khoảng 360 MB). Muốn dùng thì thêm dòng sau vào
`deploy/.env` rồi build lại. Đặt trong `.env` để các lần `docker compose build` sau vẫn giữ Claude Code:

```bash
echo 'EVE_EXTRAS=claude-code' >> .env
docker compose build eve-server && docker compose up -d
```

Đăng nhập bằng tài khoản Claude (Pro/Max): trên máy có Claude Code, chạy `claude setup-token`,
đăng nhập trên trình duyệt, rồi đặt token in ra vào Eve (dán vào lệnh, không hiện ra màn hình):

```bash
docker compose exec eve-server eve secret set engine.claude_code.oauth_token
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
4. `docker compose up -d` rồi kiểm tra: `GET /api/engines/ollama/models` (đăng nhập web trước)
   trả danh sách model đã pull.

Gợi ý cấu hình: `GET /api/engines/ollama/recommendation?gpu_vram_gb=12` trả mức phần cứng và
model phù hợp (tối thiểu: 3–4B chạy CPU; khuyến nghị: GPU 12–16 GB → 8–14B; cao: 24 GB → ~30B).

## 4. Biến môi trường liên quan

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `EVE_ENGINE_DEFAULT` | `anthropic` | Engine cho cuộc trò chuyện mới |
| `EVE_ANTHROPIC_MODEL` | `claude-opus-5-5` | Model Anthropic API |
| `EVE_CLAUDE_CODE_MODEL` | `claude-opus-5-5` | Model Claude Code |
| `EVE_OPENAI_MODEL` | `gpt-5` | Model OpenAI (kiểm tra tên còn hiệu lực) |
| `EVE_OPENROUTER_MODEL` | `openrouter/auto` | Model OpenRouter |
| `EVE_GEMINI_MODEL` | `gemini-2.5-flash` | Model Gemini (kiểm tra tên còn hiệu lực) |
| `EVE_ENGINE_TIMEOUT_SECONDS` | `300` | Thời gian tối đa một câu trả lời |
| `EVE_CHAT_CONTEXT_BUDGET_TOKENS` | `100000` | Trần token lịch sử gửi mỗi lượt (giới hạn chi phí) |
| `EVE_CHAT_COMPACTION_RATIO` | `0.75` | Nén lịch sử khi vượt tỉ lệ này của ngân sách |
| `EVE_CHAT_SENDS_PER_MINUTE` | `20` | Giới hạn tin gửi mỗi phút |

## 5. Rollback

Bản M2 thêm migration `0002_chat`. Quay về M1: `docker compose exec eve-server eve db downgrade 0001`
(xoá bảng chat và lịch sử chat; sao lưu `volumes/data` trước), rồi chạy ảnh của M1.
