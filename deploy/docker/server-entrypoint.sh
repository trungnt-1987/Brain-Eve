#!/bin/sh
# Apply database migrations before starting, unless EVE_AUTO_MIGRATE=false.
set -eu
if [ ! -f "${EVE_MASTER_KEY_FILE}" ] && [ "${1:-}" = "eve" ] && [ "${2:-}" = "serve" ]; then
  echo "Master key not found at ${EVE_MASTER_KEY_FILE}." >&2
  echo "Run once: docker compose run --rm eve-server eve keys init" >&2
  exit 78
fi
if [ "${EVE_AUTO_MIGRATE:-true}" = "true" ] && [ "${1:-}" = "eve" ] && [ "${2:-}" = "serve" ]; then
  eve db upgrade
fi
exec "$@"
