#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
#
# Mở Eve như một ứng dụng trên máy Linux cá nhân (v0.1.26). Biểu tượng "Eve Brain" trong menu
# ứng dụng và trên Desktop chạy tệp này. Eve đã chạy thì chỉ mở cửa sổ. Eve chưa chạy (ví dụ
# người dùng đã dừng dịch vụ) thì bật dịch vụ rồi chờ, hệ thống hỏi mật khẩu quản trị một lần.
#
# Cửa sổ riêng, không thanh địa chỉ: dùng chế độ --app của Chrome, Chromium, Edge hoặc Brave nếu
# máy có. Không có thì mở trình duyệt mặc định (Firefox không có chế độ này).
#
# Bộ cài chép tệp này vào /usr/local/lib/eve-desktop/ (chủ root) và thay đường dẫn bên dưới bằng
# thư mục cài thật. Cổng đọc lại từ .env mỗi lần mở nên đổi cổng không phải cài lại.
set -u

EVE_DIR="/opt/brain-eve"
ENV_FILE="$EVE_DIR/deploy/.env"
SERVICE="eve-compose.service"

PORT="$(sed -n 's/^EVE_WEB_PORT=//p' "$ENV_FILE" 2>/dev/null | tail -n 1 | tr -d '"'"'"' \r')"
case "$PORT" in
  ''|*[!0-9]*) PORT=8080 ;;
esac
URL="http://localhost:$PORT"
HEALTH="http://127.0.0.1:$PORT/api/health"

tell() {  # tell "nội dung": hiện cho người dùng thấy, vì bấm biểu tượng thì không có cửa sổ lệnh
  printf '%s\n' "$1" >&2
  if command -v zenity >/dev/null 2>&1; then
    zenity --error --no-markup --title="Eve Brain" --text="$1" 2>/dev/null || true
  elif command -v notify-send >/dev/null 2>&1; then
    notify-send "Eve Brain" "$1" 2>/dev/null || true
  fi
}

if ! command -v curl >/dev/null 2>&1; then
  tell "Thiếu chương trình curl nên không kiểm tra được Eve. Cài bằng: sudo apt install curl"
  exit 1
fi

is_up() { curl -fsS -m 2 -o /dev/null "$HEALTH" 2>/dev/null; }

# Chờ Eve trả lời tối đa $1 lần, mỗi lần cách 2 giây.
wait_up() {
  n=0
  while [ "$n" -lt "$1" ]; do
    is_up && return 0
    sleep 2
    n=$((n + 1))
  done
  is_up
}

if ! is_up; then
  verb=start
  if systemctl is-active --quiet "$SERVICE" 2>/dev/null; then
    # Dịch vụ báo đang chạy: có thể Eve vừa khởi động (chờ một lúc, không hỏi mật khẩu) hoặc
    # người dùng đã dừng tay các container (khi đó phải khởi động lại dịch vụ).
    wait_up 20 && verb=""
    [ -z "$verb" ] || verb=restart
  fi
  if [ -n "$verb" ]; then
    if command -v pkexec >/dev/null 2>&1; then
      pkexec systemctl "$verb" "$SERVICE"
    else
      systemctl "$verb" "$SERVICE"
    fi
    rc=$?
    if [ "$rc" -ne 0 ]; then
      tell "Chưa bật được Eve (cần quyền quản trị). Mở cửa sổ lệnh và chạy: sudo systemctl $verb $SERVICE"
      exit 1
    fi
  fi
  if ! wait_up 60; then
    tell "Eve chưa chạy được sau 2 phút. Mở cửa sổ lệnh và xem: sudo systemctl status $SERVICE"
    exit 1
  fi
fi

for browser in google-chrome google-chrome-stable chromium chromium-browser microsoft-edge microsoft-edge-stable brave-browser; do
  if command -v "$browser" >/dev/null 2>&1; then
    exec "$browser" "--app=$URL"
  fi
done
exec xdg-open "$URL"
