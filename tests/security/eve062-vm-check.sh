#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
#
# EVE-062: re-run the M1 security checks against a live Docker Compose stack on the VM.
# ISO/IEC 27001:2022 A.8.29 (security testing). See docs/isms/danh-gia/.
#
# Usage (on the VM, from anywhere):   bash tests/security/eve062-vm-check.sh [--rotate]
#   --rotate   also test F4: back up volumes/, rotate the master key while the server runs,
#              then sign in again. Asks for confirmation. Back up the NEW key afterwards.
#
# Asks once for the owner password and later for a fresh TOTP code. They are never printed,
# never written to disk and never passed on a command line. The report is saved (mode 600)
# to ~/eve062-<timestamp>.log and contains no secrets.

set -uo pipefail
umask 077

ROTATE=0
[ "${1:-}" = "--rotate" ] && ROTATE=1

DEPLOY="$(cd "$(dirname "$0")/../../deploy" && pwd)"
cd "$DEPLOY" || exit 2
[ -f .env ] || { echo "Khong thay $DEPLOY/.env"; exit 2; }

env_get() { grep -E "^$1=" .env | tail -1 | cut -d= -f2-; }
BIND="$(env_get EVE_WEB_BIND)"; PORT="$(env_get EVE_WEB_PORT)"
PORT="${PORT:-8080}"
[ -z "$BIND" ] || [ "$BIND" = "0.0.0.0" ] && BIND=127.0.0.1
H="$BIND:$PORT"; B="http://$H"
OWNER="${EVE_OWNER:-trung}"

LOG="$HOME/eve062-$(date +%Y%m%d-%H%M%S).log"
exec > >(tee "$LOG") 2>&1

PASS=0; FAIL=0
ok()  { PASS=$((PASS + 1)); printf '  [DAT] %s\n' "$1"; }
bad() { FAIL=$((FAIL + 1)); printf '  [LOI] %s\n' "$1"; }
expect() { # name expected actual
    if [ "$2" = "$3" ]; then ok "$1 -> $3"; else bad "$1 -> $3 (mong doi $2)"; fi
}
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }

TMP="$(mktemp -d)"
cleanup() { find "$TMP" -type f -exec shred -u {} + 2>/dev/null; rm -rf "$TMP"; unset EVE_P EVE_T; }
trap cleanup EXIT

cid() { docker compose ps -q "$1"; }
health() { docker inspect -f '{{.State.Health.Status}}' "$(cid "$1")" 2>/dev/null; }
wait_healthy() {
    for _ in $(seq 1 45); do
        [ "$(health eve-server)" = healthy ] && [ "$(health eve-web)" = healthy ] && return 0
        sleep 2
    done
    return 1
}
db_query() { # python expression over sqlite connection "c"; prints the result
    docker compose exec -T eve-server python -c "import sqlite3,sys
from eve.core.config import Settings as S
c=sqlite3.connect(S().resolved_database_url.split('///',1)[1])
print($1)" "${@:2}"
}

echo "== EVE-062 kiem thu bao mat tren VM | $(date -Is) | $(hostname)"
echo "   Commit: $(git -C "$DEPLOY/.." log -1 --format='%h %ci %s')"
echo "   URL: $B | Log: $LOG"
sudo -v || exit 2
read -rsp "Mat khau cua $OWNER (khong hien, khong luu): " EVE_P; echo
export EVE_P

echo; echo "== 0. Khoi dong lai eve-server de xoa khoa IP trong RAM"
docker compose restart eve-server >/dev/null 2>&1
if wait_healthy; then ok "eve-server va eve-web healthy"; else bad "container khong healthy"; fi

echo; echo "== C1. Host la (DNS rebinding), gom F14"
expect "Host $H (doi chung)" 200 "$(code -H "Host: $H" "$B/api/health")"
for h in evil.example "localhost@evil.com" 127.0.0.1.nip.io "$H.evil.com" "$BIND:evil" "$BIND:"; do
    expect "Host $h" 400 "$(code -H "Host: $h" "$B/api/health")"
done

echo; echo "== C2. Origin la (CSRF)"
expect "Origin http://$H (doi chung, body rong)" 422 \
    "$(code -H "Origin: http://$H" -H 'Content-Type: application/json' -d '{}' "$B/api/auth/login")"
for o in http://evil.example null "http://localhost:5173.evil.com" "http://$H.evil.com"; do
    expect "Origin $o" 403 \
        "$(code -H "Origin: $o" -H 'Content-Type: application/json' -d '{}' "$B/api/auth/login")"
done
expect "Khong co Origin" 403 "$(code -H 'Content-Type: application/json' -d '{}' "$B/api/auth/login")"

echo; echo "== C3. CORS"
if curl -s -D - -o /dev/null -X OPTIONS -H 'Origin: http://evil.example' \
    -H 'Access-Control-Request-Method: POST' "$B/api/auth/session" | grep -qi '^access-control-allow'; then
    bad "OPTIONS tra header CORS cho origin la"
else ok "OPTIONS khong co header CORS"; fi
if curl -s -D - -o /dev/null -H 'Origin: http://evil.example' "$B/api/auth/session" \
    | grep -qi '^access-control-allow'; then
    bad "GET tra header CORS cho origin la"
else ok "GET khong co header CORS"; fi

echo; echo "== C4. Header bao mat cua trang web"
HDRS="$(curl -s -D - -o /dev/null "$B/")"
for pat in "content-security-policy:.*frame-ancestors 'none'" "x-frame-options: DENY" \
    "x-content-type-options: nosniff" "referrer-policy: no-referrer"; do
    if grep -qiE "^$pat" <<<"$HDRS"; then ok "co ${pat%%:*}"; else bad "thieu ${pat%%:*}"; fi
done
if grep -qiE '^server: nginx/[0-9]' <<<"$HDRS"; then bad "Server lo phien ban nginx"
else ok "Server khong lo phien ban"; fi

echo; echo "== C5. Gia mao X-Real-IP qua nginx (tao 1 lan dang nhap sai voi user khong ton tai)"
PROBE="eve062-probe-$RANDOM"
expect "Dang nhap sai voi X-Real-IP gia" 401 "$(code -H "Origin: http://$H" -H 'X-Real-IP: 6.6.6.6' \
    -H 'X-Forwarded-For: 6.6.6.6' -H 'Content-Type: application/json' \
    -d "{\"username\":\"$PROBE\",\"password\":\"wrong-password-123\",\"totp\":\"000000\"}" "$B/api/auth/login")"
sleep 1
LINE="$(docker compose logs --since 2m eve-server 2>/dev/null | grep -F "$PROBE" | tail -1)"
IP="$(sed -n 's/.*"client_ip": "\([^"]*\)".*/\1/p' <<<"$LINE")"
if [ -n "$IP" ] && [ "$IP" != "6.6.6.6" ]; then ok "client_ip trong log = $IP (khong phai 6.6.6.6)"
else bad "client_ip trong log = '${IP:-khong thay}'"; fi

echo; echo "== F5/F7. Quyen tep va cong mo"
for d in volumes volumes/data volumes/keys volumes/backups; do
    expect "$d" "700 10001" "$(sudo stat -c '%a %u' "$d" 2>/dev/null)"
done
# Since 2b-1 (ADR 0012): core.db for accounts and audit, one brain.db and one key per Brain.
expect "volumes/data/core.db" "600 10001" "$(sudo stat -c '%a %u' volumes/data/core.db 2>/dev/null)"
expect "volumes/keys/master.key" "600 10001" "$(sudo stat -c '%a %u' volumes/keys/master.key 2>/dev/null)"
BRAINS="$(sudo find volumes/data/brains -mindepth 1 -maxdepth 1 -type d -printf '%f\n' 2>/dev/null | grep -E '^[a-z0-9]{8}$' | sort)"
[ -n "$BRAINS" ] || bad "khong thay Brain nao trong volumes/data/brains"
for id in $BRAINS; do
    expect "volumes/data/brains/$id" "700 10001" "$(sudo stat -c '%a %u' "volumes/data/brains/$id" 2>/dev/null)"
    expect "volumes/data/brains/$id/brain.db" "600 10001" \
        "$(sudo stat -c '%a %u' "volumes/data/brains/$id/brain.db" 2>/dev/null)"
    expect "volumes/keys/brains/$id.key" "600 10001" \
        "$(sudo stat -c '%a %u' "volumes/keys/brains/$id.key" 2>/dev/null)"
done
expect ".env" "600" "$(stat -c '%a' .env)"
PUB="$(docker compose port eve-web 8080 2>/dev/null)"
case "$PUB" in 0.0.0.0:* | "[::]:"* | "") bad "eve-web mo cong tren '$PUB'" ;; *) ok "eve-web chi mo tren $PUB" ;; esac
if [ -z "$(docker inspect -f '{{json .NetworkSettings.Ports}}' "$(cid eve-server)" | grep -o 'HostPort')" ]; then
    ok "eve-server khong mo cong ra ngoai"
else bad "eve-server co cong mo ra host"; fi

if [ "$ROTATE" = 1 ]; then
    echo; echo "== F4. Xoay khoa chu khi server dang chay"
    read -rp "   Se sao luu volumes/ roi xoay khoa. Go YES de tiep tuc: " yn
    if [ "$yn" = YES ]; then
        BK="/root/eve-volumes-before-rotate-$(date +%Y%m%d-%H%M%S).tgz"
        if sudo tar czf "$BK" -C "$DEPLOY" volumes; then ok "Sao luu $BK"; else bad "Sao luu that bai"; ROTATE=0; fi
    else
        echo "   Bo qua F4."; ROTATE=0
    fi
fi
if [ "$ROTATE" = 1 ]; then
    STARTED="$(docker inspect -f '{{.State.StartedAt}}' "$(cid eve-server)")"
    OUT="$(docker compose run --rm -T eve-server eve keys rotate 2>&1 | tail -1)"
    case "$OUT" in rotated:*) ok "$OUT" ;; *) bad "eve keys rotate: $OUT" ;; esac
    expect "master.key sau khi xoay" "600 10001" "$(sudo stat -c '%a %u' volumes/keys/master.key)"
    if [ "$(docker inspect -f '{{.State.StartedAt}}' "$(cid eve-server)")" = "$STARTED" ] \
        && [ "$(health eve-server)" = healthy ]; then
        ok "eve-server van chay, khong restart"
    else bad "eve-server da restart hoac khong healthy"; fi
fi

echo; echo "== Dang nhap that, cookie, luu SHA-256, dang xuat$([ "$ROTATE" = 1 ] && echo ' (sau khi xoay khoa: F4)')"
read -rsp "   Cho ma TOTP vua doi (chua dung lan nao), nhap (khong hien): " EVE_T; echo; export EVE_T
LOGIN="$(OWNER="$OWNER" python3 -c 'import json,os;print(json.dumps({"username":os.environ["OWNER"],"password":os.environ["EVE_P"],"totp":os.environ["EVE_T"]}))' \
    | curl -s -c "$TMP/jar" -D "$TMP/hdr" -o "$TMP/body" -w '%{http_code}' -H "Origin: http://$H" \
        -H 'Content-Type: application/json' --data-binary @- "$B/api/auth/login")"
unset EVE_P EVE_T
expect "Dang nhap $OWNER" 200 "$LOGIN"
if [ "$LOGIN" = 200 ]; then
    SC="$(grep -i '^set-cookie: eve_session=' "$TMP/hdr" | tr -d '\r')"
    if grep -qi 'httponly' <<<"$SC"; then ok "Cookie HttpOnly"; else bad "Cookie thieu HttpOnly"; fi
    if grep -qi 'samesite=strict' <<<"$SC"; then ok "Cookie SameSite=Strict"; else bad "Cookie khong SameSite=Strict"; fi
    TOKEN_HASH="$(awk '$6=="eve_session"{print $7}' "$TMP/jar" | tr -d '\n' | sha256sum | cut -d' ' -f1)"
    N="$(db_query "c.execute('select count(*) from auth_sessions where id=? and revoked_at is null',(sys.argv[1],)).fetchone()[0]" "$TOKEN_HASH" | tr -d '\r')"
    expect "CSDL tim thay phien theo SHA-256 cua token" 1 "$N"
    CSRF="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["csrf_token"])' "$TMP/body")"
    expect "Dang xuat" 204 "$(code -b "$TMP/jar" -X POST -H "Origin: http://$H" -H "X-CSRF-Token: $CSRF" "$B/api/auth/logout")"
    expect "Dung lai cookie sau dang xuat" 401 "$(code -b "$TMP/jar" "$B/api/auth/session")"
fi

echo; echo "== KET QUA: $PASS dat, $FAIL loi | Log: $LOG"
if [ "$ROTATE" = 1 ]; then
    echo "!! Da xoay khoa chu: SAO LUU LAI volumes/keys/master.key vao trinh quan ly mat khau NGAY."
    echo "   Ban sao luu cu da het gia tri. Xem docs/security/khoa-chu-va-sao-luu.md muc 3."
fi
[ "$FAIL" = 0 ]
