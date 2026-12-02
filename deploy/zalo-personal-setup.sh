#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
#
# Zalo personal in one command (M12, owner 02/12: "triển khai luôn"). Does steps 1-4 of
# docs/channels/zalo-ca-nhan.md: shared secret, flag in .env, sidecar settings, start.
# The owner still switches the channel on in the web UI (ticks "Tôi hiểu rủi ro") and scans
# the QR code from a SECONDARY Zalo account: the account can be locked (risk R02).
#
# Run from the deploy folder:   bash zalo-personal-setup.sh [--brain ID]
# Safe to run again: an existing secret and settings file are kept.
set -euo pipefail

BRAIN_ARGS=()
if [[ "${1:-}" == "--brain" && -n "${2:-}" ]]; then
  BRAIN_ARGS=(--brain "$2")
elif [[ -n "${1:-}" ]]; then
  echo "usage: bash zalo-personal-setup.sh [--brain ID]" >&2
  exit 2
fi

cd "$(dirname "$0")"
[[ -f docker-compose.yml && -f .env ]] || { echo "Run this in the deploy folder (needs docker-compose.yml and .env)." >&2; exit 1; }
command -v openssl >/dev/null || { echo "openssl is required." >&2; exit 1; }

compose() { docker compose "$@"; }
# A value from an env file without surrounding quotes (docker's env_file drops them too).
unquote() { local v="$1"; v="${v%\"}"; v="${v#\"}"; v="${v%\'}"; v="${v#\'}"; printf '%s' "$v"; }
eve() { compose exec -T eve-server eve "$@"; }

echo "WARNING: Zalo personal uses an unofficial API. Use a SECONDARY account; it can be locked."

# 1. Flag in .env (backed up first).
if ! grep -Eq '^EVE_ZALO_PERSONAL_ENABLED=true' .env; then
  cp -p .env ".env.bak-$(date +%Y%m%d-%H%M%S)"
  if grep -Eq '^#? *EVE_ZALO_PERSONAL_ENABLED=' .env; then
    sed -i --follow-symlinks -E 's/^#? *EVE_ZALO_PERSONAL_ENABLED=.*/EVE_ZALO_PERSONAL_ENABLED=true/' .env
  else
    printf '\nEVE_ZALO_PERSONAL_ENABLED=true\n' >> .env
  fi
  echo "[1/5] EVE_ZALO_PERSONAL_ENABLED=true written to .env (backup kept)."
  compose up -d eve-server
else
  echo "[1/5] EVE_ZALO_PERSONAL_ENABLED=true already set."
fi

# Wait for eve-server to answer before using its CLI.
for _ in $(seq 1 30); do
  if eve channel list >/dev/null 2>&1; then break; fi
  sleep 2
done

# 2. Shared secret: reuse the one in zalo-personal.env, else make a new one.
umask 077
secret=""
if [[ -f zalo-personal.env ]]; then
  secret="$(unquote "$(sed -n -E 's/^EVE_SIDECAR_SECRET=(.+)$/\1/p' zalo-personal.env | head -n1)")"
fi
if [[ ! "$secret" =~ ^[A-Za-z0-9_-]{32,}$ ]]; then
  [[ -z "$secret" ]] || echo "      The secret in zalo-personal.env is not usable; making a new one."
  secret="$(openssl rand -hex 32)"
fi
printf '%s\n' "$secret" | eve secret set channel.zalo_personal.sidecar_secret --stdin "${BRAIN_ARGS[@]}" >/dev/null
echo "[2/5] Sidecar secret stored in Eve (encrypted)."

# 3. Sidecar settings: secret and the channel's webhook path.
path="$(eve channel url zalo_personal "${BRAIN_ARGS[@]}" | tr -d '\r' | tail -n1)"
if [[ "$path" == *://* ]]; then path="/${path#*://*/}"; fi  # full URL when EVE_PUBLIC_URL is set
[[ "$path" == /webhooks/* ]] || { echo "Unexpected webhook path: $path" >&2; exit 1; }
if [[ -f zalo-personal.env ]]; then
  # One backup only (it holds the secret): overwritten each run, readable by the owner only.
  install -m 600 zalo-personal.env zalo-personal.env.bak
  grep -v -E '^(EVE_SIDECAR_SECRET|EVE_WEBHOOK_PATH)=' zalo-personal.env > zalo-personal.env.new || true
else
  grep -v -E '^(EVE_SIDECAR_SECRET|EVE_WEBHOOK_PATH)=' zalo-personal.env.example > zalo-personal.env.new
fi
printf 'EVE_SIDECAR_SECRET=%s\nEVE_WEBHOOK_PATH=%s\n' "$secret" "$path" >> zalo-personal.env.new
mv zalo-personal.env.new zalo-personal.env
chmod 600 zalo-personal.env
echo "[3/5] zalo-personal.env written (chmod 600)."

# 4. Data folder for the sidecar's encrypted login (uid 1000 in the image).
data="$(unquote "$(sed -n -E 's/^EVE_ZALO_DATA_PATH=(.+)$/\1/p' .env | tail -n1)")"
data="${data:-./volumes/zalo-personal}"
if [[ ! "$data" =~ ^[A-Za-z0-9_./-]+$ || "$data" == *..* || "$data" == / ]]; then
  echo "EVE_ZALO_DATA_PATH is not a plain folder path: $data" >&2
  exit 1
fi
# The parent (deploy/volumes) is often uid 10001 with mode 700, so the deploy user may not even
# see inside it: test, never mkdir, before choosing how to prepare the folder.
if [[ -d "$data" && "$(stat -c %u "$data" 2>/dev/null)" == "1000" ]]; then
  chmod 700 "$data" 2>/dev/null || sudo chmod 700 "$data"
elif sudo -n true 2>/dev/null || [[ -t 0 ]]; then
  sudo mkdir -p "$data" && sudo chown 1000:1000 "$data" && sudo chmod 700 "$data"
else
  # No terminal for a sudo password (run over a script or remote session): a throwaway
  # container of the sidecar image (no network) creates the folder and sets its owner.
  tag="$(unquote "$(sed -n -E 's/^EVE_IMAGE_TAG=(.+)$/\1/p' .env | tail -n1)")"
  compose --profile zalo-personal build zalo-personal
  docker run --rm --user 0 --network none -v "$(realpath -m "$data"):/d" --entrypoint sh \
    "eve-zalo-personal:${tag:-local}" -c 'chown 1000:1000 /d && chmod 700 /d'
fi
echo "[4/5] Data folder ready: $data"

# 5. Build and start the sidecar.
compose --profile zalo-personal up -d --build zalo-personal
sleep 3
compose logs --tail=5 zalo-personal || true
echo "[5/5] Sidecar started."
echo
echo "Next, in Eve: Kết nối > Kênh nhắn tin > Zalo cá nhân > Bật (tick the risk box),"
echo "then 'Đăng nhập bằng mã QR' and scan it with the SECONDARY Zalo account."
echo "Undo: set EVE_ZALO_PERSONAL_ENABLED=false in .env, then"
echo "      docker compose --profile zalo-personal stop zalo-personal && docker compose up -d eve-server"
