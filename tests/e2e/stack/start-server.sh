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
# Hệ thống > Cập nhật (M9 PR11a): what the host updater would have written a moment ago, with
# one newer release, and an empty request folder (no updater runs here; 13-update plays it).
# {{RUNNING}} is the code's own __version__ and {{NEXT}} the next patch release, so the fixture
# keeps working after each release bump (v0.0.1).
mkdir -p "$here/.e2e/updater/state" "$here/.e2e/updater/requests"
"$py" -c 'import json, sys, datetime as d, eve; run = eve.__version__; a, b, c = run.split("."); text = open(sys.argv[1], encoding="utf-8").read().replace("{{RUNNING}}", run).replace("{{NEXT}}", f"{a}.{b}.{int(c) + 1}"); s = json.loads(text); s["checked_at"] = d.datetime.now(d.UTC).isoformat(timespec="seconds"); json.dump(s, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False)' \
  "$here/stack/updater-status.json" "$here/.e2e/updater/state/status.json"
export EVE_UPDATER_STATE_DIR="$here/.e2e/updater/state"
export EVE_UPDATER_REQUESTS_DIR="$here/.e2e/updater/requests"
exec "$py" -m eve serve --host 127.0.0.1 --port 8000
