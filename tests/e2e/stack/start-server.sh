#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
#
# Start a throw-away Eve server for the Playwright run (EVE-054). Wipes and recreates
# tests/e2e/.e2e on every start; never point EVE_DATA_DIR at real data.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
py="${EVE_PYTHON:-python3}"
export EVE_DATA_DIR="$here/.e2e/data"
export EVE_ENV="${EVE_ENV:-test}"
export EVE_LOG_LEVEL="${EVE_LOG_LEVEL:-WARNING}"
export EVE_MODELS_DEFAULT=ollama
export EVE_OLLAMA_BASE_URL="http://127.0.0.1:${FAKE_OLLAMA_PORT:-11434}"
export EVE_ALLOWED_ORIGINS="${EVE_ALLOWED_ORIGINS:-http://127.0.0.1:5173}"
# The suite replays a day of clicks in about a minute from one IP. Raise the general API
# limit only; login limits and lockouts keep their production defaults.
export EVE_RATE_LIMIT_PER_MINUTE=2000
rm -rf "$here/.e2e"
"$py" "$here/stack/bootstrap.py"
# "Mở thư mục" (PR 2b-2): one server folder with a note the suite opens as a Brain.
mkdir -p "$here/.e2e/open/vault-ngoai"
printf '# Ghi chú ngoài\n\nViết bằng Obsidian.\n' > "$here/.e2e/open/vault-ngoai/ghi-chu-ngoai.md"
export EVE_BRAIN_OPEN_ROOTS="$here/.e2e/open"
exec "$py" -m eve serve --host 127.0.0.1 --port 8000
