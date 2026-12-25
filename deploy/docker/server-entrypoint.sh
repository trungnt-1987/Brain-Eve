#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Apply database migrations before starting, unless EVE_AUTO_MIGRATE=false.
set -eu
# Files Eve creates (database, backups, vault) are readable by the eve user only.
umask 077
# A restore chosen on the Backup screen swaps the data in before migrations (v0.0.3 A5).
# First of all: while one that was cut off half way waits to be finished, the key is not in place.
if [ "${1:-}" = "eve" ] && [ "${2:-}" = "serve" ]; then
  eve backup apply-restore
fi
if [ ! -f "${EVE_MASTER_KEY_FILE}" ] && [ "${1:-}" = "eve" ] && [ "${2:-}" = "serve" ]; then
  echo "Master key not found at ${EVE_MASTER_KEY_FILE}." >&2
  echo "Run once: docker compose run --rm eve-server eve keys init" >&2
  exit 78
fi
if [ "${EVE_AUTO_MIGRATE:-true}" = "true" ] && [ "${1:-}" = "eve" ] && [ "${2:-}" = "serve" ]; then
  eve db upgrade
fi
exec "$@"
