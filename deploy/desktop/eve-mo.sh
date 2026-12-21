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

PORT="$(sed -n 's/^EVE_WEB_PORT=//p' "$ENV_FILE" 2>/dev/null | tail -n 1)"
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

is_up() { curl -fsS -m 3 -o /dev/null "$HEALTH" 2>/dev/null; }

if ! is_up; then
  if command -v pkexec >/dev/null 2>&1; then
    pkexec systemctl start "$SERVICE" || true
  else
    systemctl start "$SERVICE" 2>/dev/null || true
  fi
  waited=0
  while [ "$waited" -lt 120 ]; do
    is_up && break
    sleep 2
    waited=$((waited + 2))
  done
  if ! is_up; then
    tell "Eve chưa chạy được. Mở cửa sổ lệnh và xem: sudo systemctl status $SERVICE"
    exit 1
  fi
fi

for browser in google-chrome google-chrome-stable chromium chromium-browser microsoft-edge microsoft-edge-stable brave-browser; do
  if command -v "$browser" >/dev/null 2>&1; then
    exec "$browser" "--app=$URL"
  fi
done
exec xdg-open "$URL"
