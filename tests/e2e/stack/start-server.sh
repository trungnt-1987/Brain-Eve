#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
#
# Start a throw-away Eve server for the Playwright run (EVE-054). Wipes and recreates
# tests/e2e/.e2e on every start; never point EVE_DATA_DIR at real data.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
py="${EVE_PYTHON:-python3}"
export EVE_DATA_DIR="$here/.e2e/data"
export EVE_ENV="${EVE_ENV:-test}"
export EVE_LOG_LEVEL="${EVE_LOG_LEVEL:-WARNING}"
export EVE_ENGINE_DEFAULT=ollama
export EVE_OLLAMA_BASE_URL="http://127.0.0.1:${FAKE_OLLAMA_PORT:-11434}"
export EVE_ALLOWED_ORIGINS="${EVE_ALLOWED_ORIGINS:-http://127.0.0.1:5173}"
# The suite replays a day of clicks in about a minute from one IP. Raise the general API
# limit only; login limits and lockouts keep their production defaults.
export EVE_RATE_LIMIT_PER_MINUTE=2000
rm -rf "$here/.e2e"
"$py" "$here/stack/bootstrap.py"
exec "$py" -m eve serve --host 127.0.0.1 --port 8000
