#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
#
# eve-cai-dat.sh: cài Eve (Docker) và trình cập nhật trên một máy Ubuntu 24.04 hoặc 26.04 bằng một
# lệnh (v0.0.3 Đợt 1, A11). Chép tệp này lên máy rồi chạy
#
#     sudo bash eve-cai-dat.sh
#
# Mã lấy từ kho GitHub công khai qua https, không cần khoá (ADR 0017, 05/12/2026); trình cập nhật
# lấy bản mới cùng đường đó, người dùng bấm "Cập nhật ngay". --repo trỏ vào một kho riêng qua SSH
# (git@github.com:…) thì bộ cài dùng deploy key chỉ đọc của riêng máy này (ADR 0016): tạo khoá ngay
# trên máy, in khoá công khai để người cài thêm vào kho (Settings > Deploy keys), rồi làm tiếp.
# Bộ cài kiểm tra máy (K5), cài các gói còn thiếu từ kho apt chính thức (K7), lấy bản phát hành đã
# ký mới nhất (ghim khoá ký sau khi người cài so dấu vân tay, K4), tạo .env, thư mục dữ liệu, build, khoá chủ, CSDL, tự chạy khi khởi động, cài trình cập nhật
# rồi tạo tài khoản chủ: "cài để tự dùng" hỏi tên đăng nhập và mật khẩu ngay (Enter = tự tạo mật
# khẩu, in một lần; v0.0.3 Đợt 5, 5B, ADR 0020), "cài cho người khác" (--cho-nguoi-khac) in một mã
# thiết lập dùng một lần để người dùng tự tạo tài khoản trên trình duyệt (D2). Xác thực 2 lớp
# không bắt buộc: người dùng tự bật sau trong Cài đặt.
# Chạy lại không hỏng gì: bước nào đã xong thì bỏ qua. `--go` gỡ Eve khỏi máy, giữ dữ liệu.
# Nhật ký: /var/log/eve/eve-cai-dat.log (K6), không chứa mật khẩu, khoá bí mật hay mã thiết lập.
# Hướng dẫn: docs/deploy/cai-dat-mot-lenh.md.
# Máy Linux cá nhân có giao diện (v0.1.26): thêm --may-ca-nhan. Eve chỉ mở trên máy này, thư mục làm
# việc là ~/Eve, có biểu tượng "Eve Brain" trong menu ứng dụng và trên Desktop (mở thành cửa sổ
# riêng), tài khoản chủ tạo ngay. Hướng dẫn: docs/deploy/cai-dat-may-ca-nhan-linux.md.
set -Eeuo pipefail
umask 022

# ------------------------------------------------------------------------------- mặc định
REPO_URL="https://github.com/trungnt-1987/Brain-Eve.git"
DIR="/opt/brain-eve"
BRANCH="eve"
# Cổng web mặc định trên máy chủ. Bận thì bộ cài tự tìm cổng trống gần nhất và hỏi lại (K5, chốt 05/12/2026).
DEFAULT_PORT=8080
MIN_RAM_MB=1900   # "2 GB": máy 2 GB thường báo khoảng 1.9 GB
MIN_DISK_GB=10
LOG_DIR=/var/log/eve
LOG="$LOG_DIR/eve-cai-dat.log"
SIGNERS=/etc/eve-updater/allowed_signers
# Khoá máy chủ SSH của github.com (https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints).
GITHUB_ED25519_FP="SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU"
# Khoá ký kho apt của Docker (https://docs.docker.com/engine/install/ubuntu/).
DOCKER_GPG_FP="9DC858229FC7DD38854AE2D88D81803C0EBFCD88"
# Khoá công khai ký bản phát hành (v0.1.0): ghim sẵn trong bộ cài, không phải so dấu vân tay bằng
# tay nữa. Dấu vân tay công bố trong README.md; khoá vẫn phải ký hợp lệ một tag thì mới được ghim.
RELEASE_SIGNER="ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIJl5Emfe68zHjynXuoQwP5e7f45r0ZO4eVchcKL4kmL8"
RELEASE_FP="SHA256:2TeGoxCUc/TDbjhe2X28+6yBW/FeHVHs6C87bvzbX+U"

OWNER=""
PORT=""
NET=""
SIGNER_FILE=""
EXPECT_FP=""
AUTO=0
ACTION=install
FOR_OTHER=0
UPGRADE=0
PREVIEW=0
DIR_GIVEN=0
DESKTOP=0
DESKTOP_DONE=0
# Nơi bộ cài đặt biểu tượng ứng dụng (chủ root, như trình cập nhật: một bản phát hành không thay được).
DESKTOP_LIB=/usr/local/lib/eve-desktop
DESKTOP_FILE=/usr/share/applications/eve-brain.desktop
DESKTOP_ICON=/usr/share/icons/hicolor/512x512/apps/eve-brain.png

usage() {
  cat <<'EOF'
Cách dùng: sudo bash eve-cai-dat.sh [tuỳ chọn]

  --thu-muc DIR        Nơi đặt mã Eve (mặc định /opt/brain-eve)
  --tai-khoan TÊN      Tài khoản thường sở hữu mã Eve (mặc định: người gọi sudo; không có thì tạo "evehost")
  --repo URL           Kho mã (mặc định https://github.com/trungnt-1987/Brain-Eve.git). Kho riêng
                       qua SSH (git@github.com:…) thì dùng deploy key chỉ đọc của máy này
  --cong SỐ            Cổng web trên máy này (mặc định 8080)
  --mang lan|may-nay   Mở Eve cho mạng LAN, hay chỉ máy này (127.0.0.1, dùng kèm Cloudflare Tunnel)
  --khoa-ky TỆP        Khoá công khai ký bản phát hành (.pub), thay vì lấy từ chữ ký của tag
  --van-tay SHA256:…   Dấu vân tay khoá ký phải khớp (bắt buộc với --tu-dong)
  --tu-dong            Không hỏi gì; dùng mặc định cho mọi câu hỏi (tài khoản "admin", mật khẩu tự tạo)
  --cho-nguoi-khac     Cài cho người khác: không tạo tài khoản, in mã thiết lập dùng một lần để
                       người dùng tự tạo tài khoản của họ trên trình duyệt
  --may-ca-nhan        Máy Linux cá nhân có giao diện: chỉ mở Eve trên máy này, thư mục làm việc ~/Eve,
                       biểu tượng "Eve Brain" trong menu ứng dụng và trên Desktop, tạo tài khoản chủ ngay.
                       Chạy lại lệnh này trên máy đã cài Eve để thêm biểu tượng
  --chi-cap-nhat       Máy đã cài Eve từ trước (không qua bộ cài): chỉ cài hoặc nâng trình cập nhật lên
                       bản phát hành đã ký mới nhất, KHÔNG build, KHÔNG khởi động lại Eve, không đụng .env và dữ liệu
  --xem-truoc          Dùng kèm --chi-cap-nhat: chỉ cho biết tệp nào sẽ đổi, không ghi gì
  --go                 Gỡ Eve khỏi máy (dừng, bỏ tự chạy, gỡ trình cập nhật); GIỮ dữ liệu và mã
  -h, --help           In hướng dẫn này
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --thu-muc) DIR="${2:?}"; DIR_GIVEN=1; shift 2 ;;
    --tai-khoan) OWNER="${2:?}"; shift 2 ;;
    --repo) REPO_URL="${2:?}"; shift 2 ;;
    --cong) PORT="${2:?}"; shift 2 ;;
    --mang) NET="${2:?}"; shift 2 ;;
    --khoa-ky) SIGNER_FILE="${2:?}"; shift 2 ;;
    --van-tay) EXPECT_FP="${2:?}"; shift 2 ;;
    --tu-dong) AUTO=1; shift ;;
    --cho-nguoi-khac) FOR_OTHER=1; shift ;;
    --may-ca-nhan) DESKTOP=1; shift ;;
    --go) ACTION=uninstall; shift ;;
    --chi-cap-nhat) UPGRADE=1; shift ;;
    --xem-truoc) PREVIEW=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Không hiểu tuỳ chọn: $1" >&2; usage >&2; exit 2 ;;
  esac
done

# ------------------------------------------------------------------------------- in và nhật ký
if [ -t 1 ]; then B=$'\e[1m'; G=$'\e[32m'; Y=$'\e[33m'; R=$'\e[31m'; N=$'\e[0m'; else B=""; G=""; Y=""; R=""; N=""; fi

log() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" >>"$LOG"; }
say() { printf '%s\n' "$*"; log "$*"; }
step() { printf '\n%s==> %s%s\n' "$B" "$*" "$N"; log "==> $*"; }
ok() { printf '%s  ✓ %s%s\n' "$G" "$*" "$N"; log "OK $*"; }
warn() { printf '%s  ! %s%s\n' "$Y" "$*" "$N"; log "WARN $*"; }
die() { printf '%s  ✗ %s%s\n' "$R" "$*" "$N" >&2; log "FAIL $*"; exit 1; }
# Chỉ in ra màn hình, không ghi nhật ký (mã thiết lập, K6).
secret() { printf '%s\n' "$*"; }
# Chạy một lệnh, đầu ra vào nhật ký. Không đưa lệnh có bí mật trong tham số vào đây.
run() { log "\$ $*"; "$@" >>"$LOG" 2>&1; }
# shellcheck disable=SC2329 # called by the ERR trap below
on_error() { die "Bước trên bị lỗi (dòng $1). Xem nhật ký: $LOG. Sửa xong thì chạy lại lệnh cài: các bước đã xong sẽ được bỏ qua."; }
trap 'on_error $LINENO' ERR

ask() {  # ask "câu hỏi" "mặc định" -> REPLY
  local q="$1" def="$2"
  if [ "$AUTO" = 1 ] || [ ! -r /dev/tty ]; then REPLY="$def"; log "ASK $q -> $def (tự động)"; return; fi
  printf '%s [%s]: ' "$q" "$def" >/dev/tty
  read -r REPLY </dev/tty || REPLY=""
  REPLY="${REPLY:-$def}"
  log "ASK $q -> $REPLY"
}

as_owner() { runuser -u "$OWNER" -- env HOME="$OWNER_HOME" GIT_TERMINAL_PROMPT=0 "$@"; }
compose() { (cd "$DIR/deploy" && docker compose "$@"); }

# ------------------------------------------------------------------------------- 0. quyền root
[ "$(id -u)" = 0 ] || { echo "Cần chạy bằng sudo: sudo bash $0" >&2; exit 1; }
# /var/log cho nhóm syslog ghi được: không theo liên kết nào đã đặt sẵn ở đó (rà soát L5).
if [ -L "$LOG_DIR" ] || { [ -e "$LOG_DIR" ] && [ ! -d "$LOG_DIR" ]; }; then echo "$LOG_DIR không phải thư mục thường." >&2; exit 1; fi
install -d -o root -g root -m 700 "$LOG_DIR"
chown root:root "$LOG_DIR"; chmod 700 "$LOG_DIR"
if [ -L "$LOG" ] || { [ -e "$LOG" ] && [ ! -f "$LOG" ]; }; then echo "$LOG không phải tệp thường." >&2; exit 1; fi
(umask 077 && touch "$LOG")
chown root:root "$LOG"; chmod 600 "$LOG"
case "$NET" in ""|lan|may-nay) ;; *) echo "--mang chỉ nhận lan hoặc may-nay" >&2; exit 2 ;; esac
valid_port() { [[ "$1" =~ ^[0-9]{4,5}$ ]] && [ "$1" -ge 1024 ] && [ "$1" -le 65535 ]; }
[ -z "$PORT" ] || valid_port "$PORT" || { echo "--cong phải là số từ 1024 đến 65535." >&2; exit 2; }
[ -z "$EXPECT_FP" ] || [[ "$EXPECT_FP" =~ ^SHA256:[A-Za-z0-9+/]{43}$ ]] || { echo "--van-tay phải có dạng SHA256:… (43 ký tự)." >&2; exit 2; }
[ "$UPGRADE" = 0 ] || [ "$ACTION" = install ] || { echo "--chi-cap-nhat không dùng chung với --go." >&2; exit 2; }
[ "$PREVIEW" = 0 ] || [ "$UPGRADE" = 1 ] || { echo "--xem-truoc chỉ dùng kèm --chi-cap-nhat." >&2; exit 2; }
if [ "$DESKTOP" = 1 ] && [ "$ACTION" = install ]; then
  [ "$UPGRADE" = 0 ] || { echo "--may-ca-nhan không dùng chung với --chi-cap-nhat." >&2; exit 2; }
  [ "$FOR_OTHER" = 0 ] || { echo "--may-ca-nhan không dùng chung với --cho-nguoi-khac: máy cá nhân tạo tài khoản chủ ngay." >&2; exit 2; }
  # Máy cá nhân: chỉ mở trên máy này (127.0.0.1). Muốn mở cho máy khác thì dùng --mang lan.
  [ -n "$NET" ] || NET=may-nay
  # Từ chối sớm, trước khi cài gói hay Docker, nếu không có tài khoản thường của người dùng máy.
  early_owner="${OWNER:-${SUDO_USER:-}}"
  if [ -z "$early_owner" ] && [ -d "$DIR/.git" ]; then early_owner="$(stat -c %U "$DIR/.git" 2>/dev/null || true)"; fi
  if [ -z "$early_owner" ] || [ "$early_owner" = root ]; then
    echo "--may-ca-nhan cần chạy từ tài khoản thường của người dùng máy này: đăng nhập bằng tài khoản đó rồi chạy lại bằng sudo (không đăng nhập root)." >&2
    exit 2
  fi
  if id "$early_owner" >/dev/null 2>&1 && [ "$(id -u "$early_owner")" -lt 1000 ]; then
    echo "--may-ca-nhan cần tài khoản của người dùng máy (uid từ 1000), không phải tài khoản hệ thống $early_owner." >&2
    exit 2
  fi
fi
if [ "$UPGRADE" = 1 ] && [ "$DIR_GIVEN" = 0 ]; then
  # Máy cài từ trước: tìm kho mã từ unit đã cài (--repo của trình cập nhật, hoặc thư mục của eve-compose).
  for u in eve-updater-apply.service eve-updater-check.service; do
    found="$(sed -n 's/.*--repo \([^ ]*\).*/\1/p' "/etc/systemd/system/$u" 2>/dev/null | head -1 || true)"
    [ -z "$found" ] || { DIR="$found"; break; }
  done
  if [ ! -d "$DIR/.git" ]; then
    found="$(sed -n 's|^WorkingDirectory=\(.*\)/deploy$|\1|p' /etc/systemd/system/eve-compose.service 2>/dev/null | head -1 || true)"
    [ -z "$found" ] || DIR="$found"
  fi
fi
log "---- eve-cai-dat.sh $ACTION, thư mục $DIR"

# ------------------------------------------------------------------------------- biểu tượng ứng dụng (--may-ca-nhan)
# Cho menu ứng dụng và bộ nhớ biểu tượng thấy thay đổi ngay (nếu máy có các công cụ này).
refresh_desktop_caches() {
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database /usr/share/applications >>"$LOG" 2>&1 || true
  fi
  if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor >>"$LOG" 2>&1 || true
  fi
}

# Gỡ biểu tượng đã cài: mục menu, biểu tượng, bộ mở và các lối tắt Desktop ghi trong shortcuts.txt.
# Không đụng ~/Eve (tệp của người dùng) và dữ liệu Eve.
remove_desktop() {
  local list="$DESKTOP_LIB/shortcuts.txt" f found=0
  if [ -f "$list" ]; then
    while IFS= read -r f; do
      # Chỉ xoá đúng tệp lối tắt do bộ cài tạo: tệp thường, tên eve-brain.desktop hoặc "Eve Brain.desktop".
      case "$f" in */"Eve Brain.desktop") ;; *) continue ;; esac
      if [ -f "$f" ] && [ ! -L "$f" ]; then rm -f "$f"; found=1; fi
    done <"$list"
  fi
  for f in "$DESKTOP_FILE" "$DESKTOP_ICON"; do
    if [ -e "$f" ]; then rm -f "$f"; found=1; fi
  done
  if [ -d "$DESKTOP_LIB" ]; then rm -rf "$DESKTOP_LIB"; found=1; fi
  if [ "$found" = 1 ]; then
    refresh_desktop_caches
    ok "Đã gỡ biểu tượng Eve Brain (giữ nguyên thư mục ~/Eve)"
  fi
}

# Cài biểu tượng "Eve Brain": mục trong menu ứng dụng, biểu tượng, bộ mở (eve-mo) và lối tắt
# trên Desktop của tài khoản chủ. Bộ mở và biểu tượng lấy từ mã Eve ở $DIR (tệp do chính tài khoản chủ quản lý, như mọi tệp trong thư mục cài).
install_desktop() {
  local src="$DIR/deploy/desktop" ddir shortcut="" real home_real list="$DESKTOP_LIB/shortcuts.txt"
  DESKTOP_DONE=0
  if [ ! -f "$src/eve-mo.sh" ] || [ ! -f "$src/eve-brain.desktop" ] || [ ! -f "$DIR/web/public/app-icons/icon-512.png" ]; then
    warn "Bản Eve đang cài ở $DIR chưa có tệp biểu tượng (bản trước v0.1.26): bấm Cập nhật ngay trong Eve rồi chạy lại lệnh cài này để có biểu tượng. Eve vẫn mở được ở http://localhost:$PORT."
    return 0
  fi
  case "$DIR" in
    ""|*[!A-Za-z0-9/_.-]*) warn "Thư mục cài ($DIR) có ký tự lạ: bỏ qua biểu tượng ứng dụng (Eve vẫn mở được ở http://localhost:$PORT)."; return 0 ;;
  esac
  install -d -o root -g root -m 755 "$DESKTOP_LIB"
  sed "s|^EVE_DIR=.*|EVE_DIR=\"$DIR\"|" "$src/eve-mo.sh" >"$DESKTOP_LIB/eve-mo"
  grep -qx "EVE_DIR=\"$DIR\"" "$DESKTOP_LIB/eve-mo" || die "Không ghi được đường dẫn cài vào bộ mở $DESKTOP_LIB/eve-mo."
  chown root:root "$DESKTOP_LIB/eve-mo"; chmod 755 "$DESKTOP_LIB/eve-mo"
  install -D -o root -g root -m 644 "$DIR/web/public/app-icons/icon-512.png" "$DESKTOP_ICON"
  install -D -o root -g root -m 644 "$src/eve-brain.desktop" "$DESKTOP_FILE"
  [ -f "$list" ] || install -o root -g root -m 644 /dev/null "$list"
  # Desktop của tài khoản chủ (thư mục theo ngôn ngữ nếu hỏi được). Mọi thao tác trong thư mục của
  # người dùng chạy bằng chính tài khoản đó, không bằng root: đường dẫn do người dùng đặt được
  # (user-dirs.dirs, liên kết) không dẫn root ghi ra ngoài thư mục nhà. Đường dẫn phải nằm trong
  # thư mục nhà sau khi đã giải liên kết và bỏ "..".
  ddir="$(as_owner xdg-user-dir DESKTOP 2>/dev/null || true)"
  [ -n "$ddir" ] || ddir="$OWNER_HOME/Desktop"
  home_real="$(as_owner realpath -e -- "$OWNER_HOME" 2>/dev/null || true)"
  [ -n "$home_real" ] || home_real="$OWNER_HOME"
  real="$(as_owner realpath -e -- "$ddir" 2>/dev/null || true)"
  case "$real" in "$home_real"/*) ;; *) real="$(as_owner realpath -e -- "$OWNER_HOME/Desktop" 2>/dev/null || true)" ;; esac
  case "$real" in
    "$home_real"/*)
      shortcut="$real/Eve Brain.desktop"
      if { [ ! -e "$shortcut" ] || [ -f "$shortcut" ]; } && [ ! -L "$shortcut" ] \
         && as_owner install -m 755 "$src/eve-brain.desktop" "$shortcut" >>"$LOG" 2>&1; then
        grep -qxF "$shortcut" "$list" || printf '%s\n' "$shortcut" >>"$list"
        # GNOME chỉ cho chạy lối tắt trên Desktop khi nó được đánh dấu tin cậy; cần phiên đồ hoạ nên
        # có thể không làm được từ đây: khi đó bấm chuột phải > Allow Launching (Cho phép chạy).
        as_owner gio set "$shortcut" metadata::trusted true >>"$LOG" 2>&1 || true
      else
        warn "Không tạo được lối tắt trên Desktop ($real): dùng biểu tượng trong menu ứng dụng."
        shortcut=""
      fi
      ;;
    *) warn "Không thấy thư mục Desktop trong thư mục nhà: chỉ có biểu tượng trong menu ứng dụng." ;;
  esac
  refresh_desktop_caches
  DESKTOP_DONE=1
  ok "Đã cài biểu tượng Eve Brain (menu ứng dụng${shortcut:+ và Desktop})"
}

# ------------------------------------------------------------------------------- gỡ cài (--go)
uninstall() {
  step "Gỡ Eve khỏi máy này (giữ dữ liệu)"
  say "Sẽ dừng Eve, bỏ tự chạy khi khởi động và gỡ trình cập nhật."
  say "GIỮ LẠI: $DIR (mã và dữ liệu trong deploy/volumes), $SIGNERS, /var/backups/eve-updater, deploy key."
  ask "Gõ go để gỡ" "$( [ "$AUTO" = 1 ] && echo go )"
  [ "$REPLY" = "go" ] || die "Không gỡ gì."
  for u in eve-updater-apply.path eve-updater-apply.service eve-updater-install.service eve-updater-check.path eve-updater-check.timer eve-updater-check.service eve-compose.service; do
    if [ -e "/etc/systemd/system/$u" ]; then
      run systemctl disable --now "$u" || true
      rm -f "/etc/systemd/system/$u"
      ok "Đã gỡ $u"
    fi
  done
  run systemctl daemon-reload
  if [ -f "$DIR/deploy/docker-compose.yml" ] && command -v docker >/dev/null; then
    run compose down || true
    ok "Đã dừng các container của Eve"
  fi
  rm -rf /usr/local/lib/eve-updater
  ok "Đã gỡ trình cập nhật"
  remove_desktop
  say ""
  say "Muốn xoá hẳn: sudo rm -rf $DIR /var/lib/eve-updater /var/backups/eve-updater /etc/eve-updater"
  say "(mất toàn bộ dữ liệu Eve trên máy)."
  if compgen -G "/home/*/.ssh/eve-deploy-key" >/dev/null || [ -f /var/lib/evehost/.ssh/eve-deploy-key ]; then
    say "Máy này có deploy key GitHub: xoá khoá đó trên GitHub (Settings > Deploy keys)."
  fi
}
if [ "$ACTION" = uninstall ]; then uninstall; exit 0; fi

# ------------------------------------------------------------------------------- 1. kiểm tra máy (K5)
step "1/9 Kiểm tra máy"
# shellcheck source=/dev/null
. /etc/os-release
[ "${ID:-}" = ubuntu ] || die "Chỉ hỗ trợ Ubuntu (máy này: ${PRETTY_NAME:-không rõ})."
case "${VERSION_ID:-}" in 24.04|26.04) ok "Ubuntu $VERSION_ID" ;; *) die "Chỉ hỗ trợ Ubuntu 24.04 hoặc 26.04 (máy này: $VERSION_ID)." ;; esac
ARCH="$(dpkg --print-architecture)"
case "$ARCH" in amd64|arm64) ok "Kiến trúc $ARCH" ;; *) die "Chỉ hỗ trợ amd64 hoặc arm64 (máy này: $ARCH)." ;; esac
if [ "$UPGRADE" = 1 ]; then
  [ -d "$DIR/.git" ] || die "Không thấy Eve ở $DIR (--chi-cap-nhat chỉ cho máy đã cài Eve). Chỉ rõ thư mục bằng --thu-muc."
  command -v docker >/dev/null || die "Không thấy Docker trên máy này."
  ok "Máy đã cài Eve ở $DIR: chỉ nâng trình cập nhật, giữ nguyên Eve đang chạy"
else
RAM_MB=$(( $(awk '/^MemTotal:/ {print $2}' /proc/meminfo) / 1024 ))
[ "$RAM_MB" -ge "$MIN_RAM_MB" ] || die "Cần ít nhất 2 GB RAM (máy này: $RAM_MB MB)."
ok "RAM $RAM_MB MB"
probe="$DIR"; while [ ! -d "$probe" ]; do probe="$(dirname "$probe")"; done
FREE_GB=$(( $(df -Pk "$probe" | awk 'NR==2 {print $4}') / 1024 / 1024 ))
if [ -d "$DIR/.git" ]; then ok "Đĩa trống $FREE_GB GB (đã cài trước đó)";
else [ "$FREE_GB" -ge "$MIN_DISK_GB" ] || die "Cần ít nhất $MIN_DISK_GB GB trống ở $probe (còn $FREE_GB GB)."; ok "Đĩa trống $FREE_GB GB"; fi
fi
getent hosts github.com >/dev/null || die "Không phân giải được github.com: kiểm tra mạng và DNS."
ok "Có mạng tới github.com"

# ------------------------------------------------------------------------------- 2. gói còn thiếu (K7)
step "2/9 Cài các gói còn thiếu (kho apt chính thức)"
export DEBIAN_FRONTEND=noninteractive
APT_UPDATED=0
apt_update() { [ "$APT_UPDATED" = 1 ] || { run apt-get update; APT_UPDATED=1; }; }
need_pkgs=()
for pair in git:git ssh:openssh-client ssh-keygen:openssh-client curl:curl gpg:gnupg python3:python3 setfacl:acl ss:iproute2 runuser:util-linux; do
  cmd="${pair%%:*}"; pkg="${pair#*:}"
  command -v "$cmd" >/dev/null || need_pkgs+=("$pkg")
done
dpkg -s ca-certificates >/dev/null 2>&1 || need_pkgs+=(ca-certificates)
if [ "${#need_pkgs[@]}" -gt 0 ]; then
  apt_update
  # shellcheck disable=SC2046
  run apt-get install -y --no-install-recommends $(printf '%s\n' "${need_pkgs[@]}" | sort -u)
  ok "Đã cài: $(printf '%s ' "${need_pkgs[@]}" | tr ' ' '\n' | sort -u | tr '\n' ' ')"
else
  ok "Đủ git, ssh, curl, gpg, python3, acl"
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || die "Trình cập nhật cần Python 3.11 trở lên."

docker_ce_repo() {
  install -d -m 755 /etc/apt/keyrings
  local tmp pubs fp
  tmp="$(mktemp)"
  run curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o "$tmp"
  # Đúng MỘT khoá chính, và đúng dấu vân tay đã biết; kiểm xong mới đặt vào keyrings (rà soát L4).
  pubs="$(gpg --show-keys --with-colons "$tmp" 2>/dev/null | grep -c '^pub:' || true)"
  fp="$(gpg --show-keys --with-colons "$tmp" 2>/dev/null | awk -F: '/^pub:/ {p = 1; next} p && /^fpr:/ {print $10; exit}')"
  if [ "$pubs" != 1 ] || [ "$fp" != "$DOCKER_GPG_FP" ]; then
    rm -f "$tmp"; die "Khoá apt của Docker không khớp dấu vân tay đã biết ($pubs khoá, $fp)."
  fi
  install -o root -g root -m 644 "$tmp" /etc/apt/keyrings/docker.asc; rm -f "$tmp"
  printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu %s stable\n' \
    "$ARCH" "$VERSION_CODENAME" >/etc/apt/sources.list.d/docker.list
  APT_UPDATED=0
}

if ! command -v docker >/dev/null; then
  say "  Chưa có Docker: cài Docker Engine từ kho apt chính thức của Docker."
  docker_ce_repo
  apt_update
  if run apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin; then
    ok "Đã cài Docker CE (kèm buildx, compose)"
  else
    # Kho của Docker có thể chưa có gói cho bản Ubuntu mới: dùng gói của chính Ubuntu.
    warn "Kho Docker chưa có gói cho Ubuntu $VERSION_ID: dùng docker.io của Ubuntu."
    rm -f /etc/apt/sources.list.d/docker.list; APT_UPDATED=0; apt_update
    run apt-get install -y docker.io docker-compose-v2 docker-buildx
    ok "Đã cài docker.io, docker-compose-v2, docker-buildx"
  fi
fi
run systemctl enable --now docker
if dpkg -s docker-ce >/dev/null 2>&1; then COMPOSE_PKG=docker-compose-plugin; BUILDX_PKG=docker-buildx-plugin; else COMPOSE_PKG=docker-compose-v2; BUILDX_PKG=docker-buildx; fi
docker compose version >/dev/null 2>&1 || { apt_update; run apt-get install -y "$COMPOSE_PKG"; }
docker compose version >/dev/null 2>&1 || die "Không có Docker Compose v2."
docker buildx version >/dev/null 2>&1 || { apt_update; run apt-get install -y "$BUILDX_PKG" || true; }
if docker buildx version >/dev/null 2>&1; then ok "Docker $(docker version -f '{{.Server.Version}}' 2>/dev/null), compose, buildx"
else warn "Không cài được buildx: Eve vẫn build bằng trình build cũ, chậm hơn (trang Cập nhật sẽ nhắc)."; fi

# ------------------------------------------------------------------------------- 3. tài khoản sở hữu mã
step "3/9 Tài khoản sở hữu mã Eve"
if [ -d "$DIR/.git" ] && [ -z "$OWNER" ]; then OWNER="$(stat -c %U "$DIR/.git")"; fi
[ -n "$OWNER" ] || OWNER="${SUDO_USER:-}"
if [ "$DESKTOP" = 1 ] && { [ -z "$OWNER" ] || [ "$OWNER" = root ]; }; then
  # Máy cá nhân: biểu tượng, thư mục ~/Eve và tài khoản chủ đều thuộc người đang dùng máy.
  die "--may-ca-nhan cần chạy từ tài khoản thường của người dùng máy này: đăng nhập bằng tài khoản đó rồi chạy lại bằng sudo (không đăng nhập root)."
fi
if [ -z "$OWNER" ] || [ "$OWNER" = root ]; then
  OWNER=evehost
  if ! id evehost >/dev/null 2>&1; then
    run useradd --system --create-home --home-dir /var/lib/evehost --shell /usr/sbin/nologin evehost
    ok "Đã tạo tài khoản hệ thống evehost (không đăng nhập được)"
  fi
fi
id "$OWNER" >/dev/null 2>&1 || die "Không có tài khoản $OWNER."
[ "$(id -u "$OWNER")" != 0 ] || die "Mã Eve không được thuộc root (trình cập nhật không chạy git bằng root)."
if [ "$DESKTOP" = 1 ] && [ "$(id -u "$OWNER")" -lt 1000 ]; then
  die "--may-ca-nhan cần tài khoản của người dùng máy (uid từ 1000), không phải tài khoản hệ thống $OWNER. Chạy lại bằng sudo từ tài khoản của bạn, hoặc thêm --tai-khoan TÊN."
fi
OWNER_HOME="$(getent passwd "$OWNER" | cut -d: -f6)"
OWNER_GROUP="$(id -gn "$OWNER")"
ok "Tài khoản $OWNER"
members="$(getent group 10001 | cut -d: -f4 || true)"
[ -z "$members" ] || warn "Nhóm 10001 có thành viên ($members): họ cũng bấm được \"Kiểm tra lại\" thay Eve."

# ------------------------------------------------------------------------------- 4. đọc kho mã
step "4/9 Quyền đọc kho mã"
case "$REPO_URL" in
  git@github.com:*|ssh://git@github.com/*) USE_KEY=1 ;;
  *) USE_KEY=0 ;;
esac
# Máy cài từ trước: dùng đúng cách kho đang đọc (origin, core.sshCommand), không tạo khoá mới.
[ "$UPGRADE" = 0 ] || USE_KEY=0
SSH_DIR="$OWNER_HOME/.ssh"
KEY="$SSH_DIR/eve-deploy-key"
KNOWN="$SSH_DIR/eve-known-hosts"
SSH_CMD="ssh -i $KEY -o IdentitiesOnly=yes -o UserKnownHostsFile=$KNOWN -o StrictHostKeyChecking=yes"
if [ "$USE_KEY" = 1 ]; then
  # Mọi thao tác trong ~/.ssh của tài khoản sở hữu chạy bằng chính tài khoản đó: root không đi
  # theo liên kết mà tài khoản ấy đặt sẵn ở đây (rà soát, mục Info).
  [ ! -L "$SSH_DIR" ] || die "$SSH_DIR là liên kết: không dùng."
  # shellcheck disable=SC2016 # $1 expands in the inner sh
  as_owner sh -c 'umask 077 && mkdir -p "$1" && chmod 700 "$1"' sh "$SSH_DIR"
  if ! as_owner test -s "$KNOWN"; then
    tmp="$(mktemp)"
    ssh-keyscan -t ed25519 github.com 2>>"$LOG" >"$tmp"
    fp="$(ssh-keygen -lf "$tmp" | awk '{print $2}')"
    [ "$fp" = "$GITHUB_ED25519_FP" ] || { rm -f "$tmp"; die "Khoá máy chủ github.com không khớp ($fp): có thể mạng đang bị chặn hoặc giả mạo."; }
    # shellcheck disable=SC2016 # $1 expands in the inner sh
    as_owner sh -c 'umask 022 && cat >"$1"' sh "$KNOWN" <"$tmp"; rm -f "$tmp"
  fi
  if ! as_owner test -f "$KEY"; then
    run as_owner ssh-keygen -q -t ed25519 -N "" -C "eve-deploy@$(hostname)" -f "$KEY"
    ok "Đã tạo deploy key $KEY"
  fi
  as_owner chmod 600 "$KEY"
  tries=0
  until as_owner env GIT_SSH_COMMAND="$SSH_CMD" git ls-remote --heads "$REPO_URL" "$BRANCH" >>"$LOG" 2>&1; do
    tries=$((tries + 1))
    [ "$AUTO" = 0 ] || die "Kho mã chưa nhận deploy key của máy này. Thêm khoá trong $KEY.pub rồi chạy lại."
    [ "$tries" -le 5 ] || die "Vẫn chưa đọc được kho mã. Kiểm tra lại deploy key rồi chạy lại bộ cài."
    say ""
    say "  Thêm khoá dưới đây vào kho mã trên GitHub: Settings > Deploy keys > Add deploy key."
    say "  Title: $(hostname). KHÔNG đánh dấu \"Allow write access\" (chỉ đọc)."
    say ""
    printf '%s\n' "$(as_owner cat "$KEY.pub")"
    say ""
    ask "Thêm xong thì bấm Enter" ""
  done
  ok "Đọc được kho mã bằng deploy key"
elif [ "$UPGRADE" = 1 ]; then
  ok "Dùng kho $(as_owner git -C "$DIR" remote get-url origin 2>/dev/null || echo origin) như máy đang dùng"
else
  as_owner env GIT_TERMINAL_PROMPT=0 git ls-remote --heads "$REPO_URL" "$BRANCH" >>"$LOG" 2>&1 \
    || die "Không đọc được kho $REPO_URL (kho riêng thì dùng --repo git@github.com:… để dùng deploy key)."
  ok "Đọc được kho mã $REPO_URL (không cần khoá)"
fi

# ------------------------------------------------------------------------------- 5. mã nguồn và khoá ký (K4)
step "5/9 Lấy bản phát hành đã ký mới nhất"
if [ ! -d "$DIR/.git" ]; then
  install -d -m 755 -o "$OWNER" -g "$OWNER_GROUP" "$DIR"
  # Không để ACL mặc định của thư mục cha làm tệp thành 0600/0700 (lỗi B4 trên VPS 04/12/2026).
  setfacl -b -k "$DIR" 2>/dev/null || true
  # shellcheck disable=SC2016 # $1..$3 expand in the inner sh, on purpose
  if [ "$USE_KEY" = 1 ]; then
    run runuser -u "$OWNER" -- env HOME="$OWNER_HOME" GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND="$SSH_CMD" \
      sh -c 'umask 022 && exec git clone --branch "$1" "$2" "$3"' sh "$BRANCH" "$REPO_URL" "$DIR"
    as_owner git -C "$DIR" config core.sshCommand "$SSH_CMD"
  else
    # shellcheck disable=SC2016
    run runuser -u "$OWNER" -- env HOME="$OWNER_HOME" GIT_TERMINAL_PROMPT=0 \
      sh -c 'umask 022 && exec git clone --branch "$1" "$2" "$3"' sh "$BRANCH" "$REPO_URL" "$DIR"
  fi
  ok "Đã lấy mã về $DIR"
elif [ "$UPGRADE" = 1 ]; then
  # Chỉ lấy tag (không đổi nhánh, không đụng cây làm việc): bản cài hiện tại giữ nguyên.
  run as_owner git -C "$DIR" fetch --prune origin "refs/tags/eve-v*:refs/tags/eve-v*" \
    || die "Không lấy được tag mới từ kho mã của máy này (kiểm tra mạng, hoặc quyền đọc kho nếu là kho riêng)."
  ok "Đã lấy tag mới (giữ nguyên bản đang cài)"
else
  run as_owner git -C "$DIR" fetch --prune origin "+refs/heads/$BRANCH:refs/remotes/origin/$BRANCH" "refs/tags/eve-v*:refs/tags/eve-v*"
  ok "Đã có mã ở $DIR, đã lấy tag mới"
fi
[ "$(stat -c %U "$DIR/.git")" = "$OWNER" ] || die "$DIR/.git không thuộc $OWNER."

# Khoá công khai ký bản phát hành: từ --khoa-ky, từ máy này (cài lại), hoặc lấy từ chữ ký của tag
# mới nhất. Lần đầu là lúc ghim khoá, nên người cài so dấu vân tay với dấu vân tay mình giữ.
# Kiểm tag giống trình cập nhật (eve_updater.tag_signed): tag có chú thích, tự ghi đúng tên mình,
# trỏ vào một commit, đúng MỘT chữ ký SSH, không chữ ký loại khác; các chương trình ký khác bị
# tắt để cấu hình git của máy không chen vào được (rà soát L3).
tag_ok() {  # tag_ok TAG TỆP_KHOÁ
  local t="$1" signers="$2" raw
  [ "$(as_owner git -C "$DIR" for-each-ref --format='%(objecttype) %(tag) %(*objecttype)' "refs/tags/$t")" = "tag $t commit" ] || return 1
  raw="$(as_owner git -C "$DIR" cat-file tag "refs/tags/$t")" || return 1
  [ "$(grep -c -- '-----BEGIN SSH SIGNATURE-----' <<<"$raw")" = 1 ] || return 1
  ! grep -qE -- '-----BEGIN (PGP|SIGNED MESSAGE-----|CERTIFICATE)' <<<"$raw" || return 1
  as_owner git -C "$DIR" -c gpg.format=ssh -c gpg.ssh.program=ssh-keygen -c gpg.ssh.allowedSignersFile="$signers" \
    -c gpg.program=/bin/false -c gpg.openpgp.program=/bin/false -c gpg.x509.program=/bin/false \
    verify-tag "refs/tags/$t" >>"$LOG" 2>&1
}
# Khoá ký là ssh-ed25519 (docs/ops/ky-tag-phat-hanh.md). Kiểm mọi trường để một chữ ký có dữ liệu
# lạ không thêm được dòng thứ hai vào allowed_signers (rà soát M1).
signer_check='
import base64, binascii, re, struct, sys
def fail(): sys.exit(1)
def field(b, i):
    if len(b) < i + 4: fail()
    n = struct.unpack(">I", b[i:i + 4])[0]
    if len(b) < i + 4 + n: fail()
    return b[i + 4:i + 4 + n], i + 4 + n
def ed25519(blob):
    kt, i = field(blob, 0)
    pk, i = field(blob, i)
    if kt != b"ssh-ed25519" or len(pk) != 32 or i != len(blob): fail()
    return "ssh-ed25519 " + base64.b64encode(blob).decode()
text = sys.stdin.read()
if sys.argv[1] == "tag":
    start, end = "-----BEGIN SSH SIGNATURE-----", "-----END SSH SIGNATURE-----"
    if text.count(start) != 1: fail()
    try: sig = base64.b64decode("".join(text.split(start, 1)[1].split(end, 1)[0].split()), validate=True)
    except (binascii.Error, ValueError): fail()
    if sig[:6] != b"SSHSIG" or sig[6:10] != b"\0\0\0\1": fail()
    key, _ = field(sig, 10)
    print(ed25519(key))
else:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) != 1: fail()
    parts = lines[0].split()
    if len(parts) < 2 or parts[0] != "ssh-ed25519" or not re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", parts[1]): fail()
    print(ed25519(base64.b64decode(parts[1])))
'
signer_from_tag() { as_owner git -C "$DIR" cat-file tag "refs/tags/$1" | python3 -I -c "$signer_check" tag; }
mapfile -t TAGS < <(as_owner git -C "$DIR" tag -l 'eve-v*' --sort=-v:refname)
[ "${#TAGS[@]}" -gt 0 ] || die "Kho mã chưa có tag phát hành eve-v*."
NEW_SIGNERS="$(mktemp)"
if [ -s "$SIGNERS" ]; then
  cp "$SIGNERS" "$NEW_SIGNERS"; SIGNER_SRC="đã ghim trên máy này"
elif [ -n "$SIGNER_FILE" ]; then
  line="$(python3 -I -c "$signer_check" pub <"$SIGNER_FILE")" || die "$SIGNER_FILE phải có đúng một khoá ssh-ed25519."
  printf 'release@eve namespaces="git" %s\n' "$line" >"$NEW_SIGNERS"; SIGNER_SRC="tệp $SIGNER_FILE"
else
  # Khoá ghim sẵn (v0.1.0) trước; chỉ khi nó không ký tag nào (đổi khoá) mới lấy từ chữ ký của tag.
  printf 'release@eve namespaces="git" %s\n' "$RELEASE_SIGNER" >"$NEW_SIGNERS"; SIGNER_SRC="khoá ghim sẵn trong bộ cài"
  embedded=""; for t in "${TAGS[@]}"; do tag_ok "$t" "$NEW_SIGNERS" && { embedded="$t"; break; }; done
  if [ -z "$embedded" ]; then
    line=""
    for t in "${TAGS[@]}"; do line="$(signer_from_tag "$t" 2>/dev/null)" && break; line=""; done
    [ -n "$line" ] || die "Không tag nào có chữ ký SSH bằng khoá ssh-ed25519. Dùng --khoa-ky để đưa khoá công khai vào."
    printf 'release@eve namespaces="git" %s\n' "$line" >"$NEW_SIGNERS"; SIGNER_SRC="chữ ký của tag $t"
  fi
fi
chmod 644 "$NEW_SIGNERS"
if [ ! -s "$SIGNERS" ]; then
  [ "$(wc -l <"$NEW_SIGNERS")" = 1 ] || die "Tệp khoá ký phải có đúng một dòng."
  # Khoá phải ký hợp lệ ít nhất một tag trước khi được ghim.
  signed=""; for t in "${TAGS[@]}"; do tag_ok "$t" "$NEW_SIGNERS" && { signed="$t"; break; }; done
  [ -n "$signed" ] || die "Khoá ký này không ký hợp lệ tag nào: không ghim."
  FP="$(read -r _ _ kt kb _ <"$NEW_SIGNERS"; printf '%s %s\n' "$kt" "$kb" | ssh-keygen -lf - | awk '{print $2}')"
  say ""
  say "  Khoá ký bản phát hành (lấy từ $SIGNER_SRC, đã ký hợp lệ $signed):"
  say "    $FP"
  if [ -n "$EXPECT_FP" ] && [ "$FP" != "$EXPECT_FP" ]; then
    die "Dấu vân tay khoá ký không khớp $EXPECT_FP."
  elif [ "$SIGNER_SRC" = "khoá ghim sẵn trong bộ cài" ] && [ "$FP" = "$RELEASE_FP" ]; then
    say "  Khớp dấu vân tay công bố trong README.md: ghim, không cần hỏi."
  elif [ "$AUTO" = 1 ]; then
    [ -n "$EXPECT_FP" ] || die "Với --tu-dong cần --van-tay SHA256:… của khoá ký."
    [ "$FP" = "$EXPECT_FP" ] || die "Dấu vân tay khoá ký không khớp $EXPECT_FP."
  else
    say "  So dấu vân tay trên với dấu vân tay công bố trong README.md của kho Eve"
    say "  (người phát hành tự kiểm bằng: ssh-keygen -lf eve_release_signing.pub)."
    ask "Khớp thì gõ co" ""
    [ "$REPLY" = "co" ] || die "Không ghim khoá ký. Dừng cài đặt."
  fi
  install -d -o root -g root -m 755 /etc/eve-updater
  install -o root -g root -m 644 "$NEW_SIGNERS" "$SIGNERS"
  ok "Đã ghim khoá ký vào $SIGNERS"
fi
rm -f "$NEW_SIGNERS"

TAG=""
for t in "${TAGS[@]}"; do
  if tag_ok "$t" "$SIGNERS"; then TAG="$t"; break; fi
done
[ -n "$TAG" ] || die "Không tag nào có chữ ký hợp lệ bằng khoá đã ghim."
HEAD_NOW="$(as_owner git -C "$DIR" rev-parse HEAD)"
TAG_COMMIT="$(as_owner git -C "$DIR" rev-parse "$TAG^{commit}")"
if [ "$HEAD_NOW" != "$TAG_COMMIT" ]; then
  if [ -f "$DIR/deploy/volumes/keys/master.key" ] || [ "$UPGRADE" = 1 ]; then
    ok "Eve đang chạy bản $(as_owner git -C "$DIR" describe --tags --always "$HEAD_NOW" 2>/dev/null || echo "$HEAD_NOW"): bộ cài giữ nguyên, lên bản bằng nút Cập nhật ngay trong Eve"
  else
    run as_owner git -C "$DIR" -c advice.detachedHead=false checkout --quiet --detach "$TAG_COMMIT"
  fi
fi
ok "Bản $TAG (chữ ký hợp lệ)"

# ------------------------------------------------------------------------------- 6. .env, cổng, mạng (D3, K5)
step "6/9 Cấu hình (.env)"
ENV="$DIR/deploy/.env"
port_busy() { grep -q . < <(ss -ltnH "sport = :$1" 2>/dev/null); }
port_owner() { ss -ltnpH "sport = :$1" 2>/dev/null | sed -n 's/.*users:(("\([^"]*\)".*/\1/p' | head -1; }
if [ -f "$ENV" ]; then
  PORT="$(sed -n 's/^EVE_WEB_PORT=//p' "$ENV" | tail -1)"; PORT="${PORT:-8080}"
  case "$(sed -n 's/^EVE_WEB_BIND=//p' "$ENV" | tail -1)" in 127.0.0.1|"") NET=may-nay ;; *) NET=lan ;; esac
  ok "Giữ .env đã có (cổng $PORT)"
  if [ "$DESKTOP" = 1 ]; then
    if [ "$NET" = lan ]; then
      warn "Eve đang mở cho mạng LAN theo .env đã có: --may-ca-nhan không đổi. Muốn chỉ mở trên máy này thì đặt EVE_WEB_BIND=127.0.0.1 trong $ENV rồi khởi động lại Eve."
    fi
    if ! grep -q '^EVE_WORK_PATH=' "$ENV"; then
      case "$OWNER_HOME" in
        ""|*[!A-Za-z0-9/_.-]*) warn "Đường dẫn thư mục nhà ($OWNER_HOME) có ký tự lạ: giữ thư mục làm việc mặc định." ;;
        *) printf '\nEVE_WORK_PATH=%s\n' "$OWNER_HOME/Eve" >>"$ENV"; ok "Thêm EVE_WORK_PATH=$OWNER_HOME/Eve vào .env (thư mục làm việc trong thư mục nhà)" ;;
      esac
    fi
  fi
elif [ "$UPGRADE" = 1 ]; then
  die "Không thấy $ENV: máy này chưa chạy Eve ở $DIR. Bỏ --chi-cap-nhat để cài mới."
else
  PORT="${PORT:-$DEFAULT_PORT}"
  if port_busy "$PORT"; then
    who="$(port_owner "$PORT")"
    free=""; for p in $(seq $((PORT + 1)) $((PORT + 50))); do port_busy "$p" || { free="$p"; break; }; done
    [ -n "$free" ] || die "Cổng $PORT và 50 cổng sau đều bận. Chọn cổng khác bằng --cong."
    warn "Cổng $PORT đang được dùng${who:+ bởi $who}."
    ask "Dùng cổng $free cho Eve? Enter để đồng ý, hoặc gõ cổng khác" "$free"
    PORT="$REPLY"
    valid_port "$PORT" || die "Cổng không hợp lệ: $PORT"
    ! port_busy "$PORT" || die "Cổng $PORT cũng đang bận."
  fi
  if [ -z "$NET" ]; then
    say "  Mở Eve thế nào?"
    say "    1) Mạng LAN (mặc định): máy khác trong mạng mở được http://<IP máy này>:$PORT. Eve luôn đòi đăng nhập"
    say "    2) Chỉ máy này (127.0.0.1): dùng kèm Cloudflare Tunnel hoặc đường hầm SSH"
    ask "Chọn 1 hoặc 2" "1"
    case "$REPLY" in 2) NET=may-nay ;; *) NET=lan ;; esac
  fi
  install -m 600 -o "$OWNER" -g "$OWNER_GROUP" "$DIR/deploy/.env.example" "$ENV"
  setenv() {  # setenv KEY VALUE: thay dòng KEY=, hoặc thêm cuối tệp
    if grep -q "^$1=" "$ENV"; then sed -i "s|^$1=.*|$1=$2|" "$ENV"; else printf '%s=%s\n' "$1" "$2" >>"$ENV"; fi
  }
  if [ "$NET" = lan ]; then
    IP="$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "src") print $(i + 1)}' | head -1)"
    [ -n "$IP" ] || die "Không tìm được địa chỉ IP LAN của máy này."
    # Không ghi EVE_ALLOWED_HOSTS, EVE_ALLOWED_ORIGINS, EVE_COOKIE_SECURE: từ v0.1.0 Eve tự nhận địa chỉ
    # IP, tên một từ và tên .local, và cookie theo http/https của trang. Đổi IP không phải sửa gì.
    setenv EVE_WEB_BIND 0.0.0.0
  else
    setenv EVE_WEB_BIND 127.0.0.1
  fi
  setenv EVE_WEB_PORT "$PORT"
  if [ "$DESKTOP" = 1 ]; then
    # Thư mục làm việc chung ("Ghim thư mục làm việc") nằm trong thư mục nhà để người dùng thấy ngay.
    case "$OWNER_HOME" in
      ""|*[!A-Za-z0-9/_.-]*) warn "Đường dẫn thư mục nhà ($OWNER_HOME) có ký tự lạ: giữ thư mục làm việc mặc định trong $DIR/deploy/volumes/work." ;;
      *) setenv EVE_WORK_PATH "$OWNER_HOME/Eve" ;;
    esac
  fi
  # Máy ít RAM (khoảng 4 GB, hay chạy chung dịch vụ khác): hộp cát nhỏ hơn và một việc mỗi lần.
  # Máy đủ RAM giữ mặc định. Tiến trình Codex giữ sẵn tự co theo RAM trống (không cần đặt).
  if [ "$RAM_MB" -lt 5000 ]; then
    setenv EVE_SANDBOX_MEMORY 512m
    setenv EVE_SANDBOX_DISK 256m
    setenv EVE_SANDBOX_SLOTS 1
    ok "Máy ít RAM ($RAM_MB MB): hộp cát giới hạn 512 MB, một việc mỗi lần (đổi trong .env: EVE_SANDBOX_*)"
  fi
  TZ_NOW="$(timedatectl show -p Timezone --value 2>/dev/null || true)"
  [ -z "$TZ_NOW" ] || setenv EVE_TIMEZONE "$TZ_NOW"
  ok "Đã tạo .env: cổng $PORT, $( [ "$NET" = lan ] && echo "mạng LAN" || echo "chỉ máy này")"
fi
if [ "$NET" = lan ]; then
  URL="$(sed -n 's/^EVE_ALLOWED_ORIGINS=\([^,]*\).*/\1/p' "$ENV" | tail -1)"
  if [ -z "$URL" ]; then
    IP="${IP:-$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "src") print $(i + 1)}' | head -1)}"
    URL="http://${IP:-localhost}:$PORT"
  fi
else
  URL="http://localhost:$PORT"
fi

# Thư mục dữ liệu (container chạy bằng uid 10001) và thư mục trình cập nhật.
V="$DIR/deploy/volumes"
if [ "$UPGRADE" = 1 ]; then
  # Máy đã chạy: không đổi quyền thư mục dữ liệu; chỉ tạo thư mục của trình cập nhật nếu còn thiếu
  # (có sẵn thì giữ nguyên chủ và quyền đã đặt).
  [ "$PREVIEW" = 1 ] || {
    [ -d "$V/updater" ] || install -d -m 755 -o "$OWNER" -g "$OWNER_GROUP" "$V/updater"
    [ -d "$V/updater/state" ] || install -d -m 755 -o "$OWNER" -g "$OWNER_GROUP" "$V/updater/state"
    [ -d "$V/updater/requests" ] || install -d -m 2770 -o "$OWNER" -g 10001 "$V/updater/requests"
    # Thư mục làm việc chung (v0.1.0, "Ghim thư mục làm việc"): chủ máy bỏ tệp vào được, Eve (uid 10001) ghi được.
    [ -d "$V/work" ] || install -d -m 2770 -o "$OWNER" -g 10001 "$V/work"
  }
  ok "Thư mục trình cập nhật có đủ (dữ liệu giữ nguyên quyền)"
else
install -d -m 711 -o 10001 -g 10001 "$V"
for d in data keys backups; do install -d -m 700 -o 10001 -g 10001 "$V/$d"; done
install -d -m 755 -o "$OWNER" -g "$OWNER_GROUP" "$V/updater" "$V/updater/state"
install -d -m 2770 -o "$OWNER" -g 10001 "$V/updater/requests"
install -d -m 2770 -o "$OWNER" -g 10001 "$V/work"
ok "Thư mục dữ liệu, thư mục làm việc và trình cập nhật đúng quyền"
if [ "$DESKTOP" = 1 ]; then
  WORK_HOST="$(sed -n 's/^EVE_WORK_PATH=//p' "$ENV" | tail -1)"
  if [ "$WORK_HOST" = "$OWNER_HOME/Eve" ]; then
    [ ! -L "$WORK_HOST" ] || die "$WORK_HOST là liên kết: không dùng. Đổi tên rồi chạy lại bộ cài."
    as_owner mkdir -p "$WORK_HOST"
    # Container chạy bằng uid 10001, người dùng máy là chủ thư mục: cấp quyền đọc ghi cho cả hai bằng
    # ACL (mặc định cho tệp mới), để người dùng mở và sửa được tệp do Eve tạo mà không phải đổi nhóm
    # hay mở quyền cho người khác. Hệ tệp không hỗ trợ ACL thì chỉ tắt phần ghi của tính năng.
    if setfacl -P -R -m "u:10001:rwX,u:$OWNER:rwX,o::---,d:u:10001:rwX,d:u:$OWNER:rwX,d:o::---" "$WORK_HOST" >>"$LOG" 2>&1; then
      ok "Thư mục làm việc $WORK_HOST (Eve và bạn đều đọc, ghi được)"
    else
      warn "Không đặt được quyền cho $WORK_HOST (hệ tệp không hỗ trợ ACL?): \"Ghim thư mục làm việc\" có thể không ghi được ở đó."
    fi
  fi
fi
fi

# ------------------------------------------------------------------------------- 7. build, khoá chủ, CSDL, chạy
if [ "$UPGRADE" = 0 ]; then
step "7/9 Build và chạy Eve (lần đầu mất khoảng 5–15 phút)"
run compose build
ok "Đã build"
if [ ! -f "$V/keys/master.key" ]; then
  run compose run --rm -T eve-server eve keys init
  ok "Đã tạo khoá chủ $V/keys/master.key"
  NEW_KEY=1
fi
run compose run --rm -T eve-server eve db upgrade
ok "CSDL đã lên bản mới nhất"
sed "s|/opt/brain-eve|$DIR|g" "$DIR/deploy/systemd/eve-compose.service" >/etc/systemd/system/eve-compose.service
run systemctl daemon-reload
run systemctl enable eve-compose.service
run systemctl restart eve-compose.service
for _ in $(seq 1 60); do
  if curl -fsS -o /dev/null "http://127.0.0.1:$PORT/api/health"; then break; fi
  sleep 3
done
curl -fsS -o /dev/null "http://127.0.0.1:$PORT/api/health" || die "Eve chưa trả lời ở cổng $PORT sau 3 phút. Xem: cd $DIR/deploy && sudo docker compose logs"
ok "Eve đang chạy, tự chạy lại khi máy khởi động"

fi
# ------------------------------------------------------------------------------- 8. trình cập nhật
step "8/9 Cài trình cập nhật"
UPDATER_UNITS=(eve-updater-check.service eve-updater-check.timer eve-updater-check.path eve-updater-apply.service eve-updater-apply.path eve-updater-install.service)
CHANGED=()
if [ "$UPGRADE" = 1 ]; then
  # Máy cài từ trước (v0.1.0): tệp lấy từ TAG đã kiểm chữ ký bằng git show, không lấy từ cây làm
  # việc (bản Eve đang chạy có thể cũ hơn). Kiểm thử bản mới trước khi thay; bản cũ giữ là *.prev.
  # Cùng việc với docs/ops/trinh-cap-nhat.md mục 7.6, nhưng làm một lệnh và tính theo máy (đường
  # dẫn, tài khoản trong User=).
  UP="$(mktemp -d)"
  trap 'rm -rf "$UP"' EXIT
  for p in deploy/updater/eve_updater.py "${UPDATER_UNITS[@]/#/deploy/systemd/}"; do
    as_owner git -C "$DIR" show "refs/tags/$TAG:$p" >"$UP/$(basename "$p")" 2>>"$LOG" \
      || die "Bản $TAG chưa có $p: bản phát hành mới nhất phải từ v0.1.0 trở lên để nâng trình cập nhật."
  done
  python3 -I "$UP/eve_updater.py" selftest >>"$LOG" 2>&1 || die "Trình cập nhật của $TAG không qua bước tự kiểm: không cài gì."
  UNIT_USER="$(sed -n 's/^User=\([a-z_][a-z0-9_-]*\)$/\1/p' /etc/systemd/system/eve-updater-check.service 2>/dev/null | head -1 || true)"
  { [ -n "$UNIT_USER" ] && [ "$UNIT_USER" != CHANGE_ME ]; } || UNIT_USER="$OWNER"
  place() {  # place NGUỒN ĐÍCH unit|file: ghi nếu khác, giữ bản cũ là *.prev
    local rendered
    rendered="$UP/render.$(basename "$2")"
    if [ "$3" = unit ]; then
      sed -e "s|/opt/brain-eve|$DIR|g" -e "s/^User=CHANGE_ME$/User=$UNIT_USER/" "$1" >"$rendered"
    else
      cp "$1" "$rendered"
    fi
    if [ -f "$2" ] && cmp -s "$rendered" "$2"; then return 0; fi
    CHANGED+=("$2")
    if [ "$PREVIEW" = 1 ]; then
      if [ -f "$2" ]; then say "  sẽ thay: $2"; else say "  sẽ thêm: $2"; fi
      return 0
    fi
    if [ -f "$2" ]; then cp -p "$2" "$2.prev"; fi
    install -o root -g root -m 644 "$rendered" "$2"
  }
  [ "$PREVIEW" = 1 ] || install -d -o root -g root -m 755 /usr/local/lib/eve-updater
  place "$UP/eve_updater.py" /usr/local/lib/eve-updater/eve_updater.py file
  for u in "${UPDATER_UNITS[@]}"; do place "$UP/$u" "/etc/systemd/system/$u" unit; done
  if [ "$PREVIEW" = 1 ]; then
    [ "${#CHANGED[@]}" -gt 0 ] || say "  Trình cập nhật đã đúng bản $TAG: không có gì để đổi."
    say ""; say "Chỉ xem trước: chưa ghi gì. Bỏ --xem-truoc để cài."
    exit 0
  fi
  [ "${#CHANGED[@]}" -eq 0 ] || ok "Đã ghi ${#CHANGED[@]} tệp từ $TAG (bản cũ giữ là *.prev)"
  install -d -o root -g root -m 700 /var/backups/eve-updater
else
install -d -o root -g root -m 755 /usr/local/lib/eve-updater
install -o root -g root -m 644 "$DIR/deploy/updater/eve_updater.py" /usr/local/lib/eve-updater/
install -d -o root -g root -m 700 /var/backups/eve-updater
for u in "${UPDATER_UNITS[@]}"; do
  sed -e "s|/opt/brain-eve|$DIR|g" -e "s/^User=CHANGE_ME$/User=$OWNER/" "$DIR/deploy/systemd/$u" >"/etc/systemd/system/$u"
done
fi
run systemctl daemon-reload
run systemd-analyze verify /etc/systemd/system/eve-updater-{check,apply,install}.service || warn "systemd-analyze có cảnh báo (xem nhật ký)."
run systemctl start eve-updater-check.service || warn "Lần kiểm tra đầu chưa thành công (xem: journalctl -u eve-updater-check)."
run systemctl enable --now eve-updater-check.timer eve-updater-check.path
run systemctl start eve-updater-apply.service || warn "Bước cập nhật chưa sẵn sàng (xem: journalctl -u eve-updater-apply)."
run systemctl enable eve-updater-apply.service
run systemctl enable --now eve-updater-apply.path
ok "Trình cập nhật: kiểm tra mỗi ngày 03:00, nút Cập nhật ngay dùng được"

if [ "$DESKTOP" = 1 ]; then
  step "Biểu tượng ứng dụng Eve Brain"
  install_desktop
fi

if [ "$UPGRADE" = 1 ]; then
  say ""
  say "${B}Đã nâng trình cập nhật lên bản của $TAG.${N} Eve không bị build hay khởi động lại, .env và dữ liệu giữ nguyên."
  say "  Từ nay trình cập nhật tự cập nhật chính nó sau mỗi lần \"Cập nhật ngay\": không phải làm lại bước này."
  if [ "$HEAD_NOW" = "$TAG_COMMIT" ]; then
    say "  Eve đã ở bản mới nhất ($TAG): không cần bấm Cập nhật ngay."
  else
    say "  Eve đang ở bản $(as_owner git -C "$DIR" describe --tags --always 2>/dev/null || echo không rõ); bấm Cập nhật ngay trong Eve để lên $TAG."
  fi
  [ "${#CHANGED[@]}" -eq 0 ] || say "  Bản cũ của tệp đã đổi nằm cạnh tệp mới (đuôi .prev): muốn quay lại thì chép đè rồi chạy systemctl daemon-reload."
  say "  Nhật ký: $LOG."
  exit 0
fi

# ------------------------------------------------------------------------------- 9. tài khoản chủ
# Cài để tự dùng (mặc định, v0.0.3 Đợt 5, 5B): hỏi tên đăng nhập và mật khẩu ngay; Enter hoặc
# không có bàn phím (--tu-dong) thì tự tạo mật khẩu và in ra MỘT lần. Mật khẩu đi vào máy chủ
# qua stdin (không nằm trong tham số lệnh, .env hay nhật ký), lưu dạng Argon2. Không hỏi mã 2 lớp:
# người dùng tự bật sau trong Cài đặt > Tài khoản và bảo mật.
# Cài cho người khác (--cho-nguoi-khac): in mã thiết lập dùng một lần như trước (D2).
step "9/9 Tài khoản chủ"
HAS_CODE=0
NEW_OWNER=""
NEW_PASS=""
GENERATED=0
gen_password() { python3 -I -c 'import secrets,string; a=string.ascii_letters+string.digits; print("".join(secrets.choice(a) for _ in range(20)))'; }
owner_exists() { compose exec -T eve-server eve owner exists >>"$LOG" 2>&1; }
read_secret() {  # read_secret "câu hỏi" -> REPLY, không hiện ra màn hình, không ghi nhật ký
  printf '%s' "$1" >/dev/tty
  IFS= read -rs REPLY </dev/tty || REPLY=""
  printf '\n' >/dev/tty
}
if owner_exists; then
  ok "Eve đã có tài khoản chủ"
elif [ "$FOR_OTHER" = 0 ] && [ "$AUTO" = 0 ] && [ "$DESKTOP" = 0 ] && [ -r /dev/tty ]; then
  ask "Cài Eve để tự dùng (1) hay cài cho người khác (2)?" "1"
  [ "$REPLY" = 2 ] && FOR_OTHER=1
fi
CREATED=0
if ! owner_exists && [ "$FOR_OTHER" = 0 ]; then
  for _try in 1 2 3; do
    NEW_OWNER=""
    ask "Tên đăng nhập (3-64 ký tự a-z, 0-9, dấu chấm, gạch dưới)" "admin"
    NEW_OWNER="$(printf '%s' "$REPLY" | tr '[:upper:]' '[:lower:]')"
    if ! [[ "$NEW_OWNER" =~ ^[a-z0-9._]{3,64}$ ]]; then warn "Tên đăng nhập chưa hợp lệ."; continue; fi
    GENERATED=0
    if [ "$AUTO" = 0 ] && [ -r /dev/tty ]; then
      read_secret "Mật khẩu (ít nhất 12 ký tự; Enter để Eve tự tạo): "
      NEW_PASS="$REPLY"
      if [ -n "$NEW_PASS" ]; then
        read_secret "Nhập lại mật khẩu: "
        if [ "$REPLY" != "$NEW_PASS" ]; then warn "Hai lần nhập không khớp."; NEW_PASS=""; continue; fi
      fi
    else
      NEW_PASS=""
    fi
    if [ -z "$NEW_PASS" ]; then NEW_PASS="$(gen_password)"; GENERATED=1; fi
    flags=(--password-stdin)
    [ "$GENERATED" = 1 ] && flags+=(--generated)
    if OUT="$(printf '%s\n' "$NEW_PASS" | compose exec -T eve-server eve owner create "$NEW_OWNER" "${flags[@]}" 2>&1)"; then
      log "đã tạo tài khoản chủ $NEW_OWNER (mật khẩu không ghi vào nhật ký)"
      CREATED=1
      break
    fi
    log "owner create: $OUT"
    warn "Chưa tạo được tài khoản: $(sed -n 's/^error: //p' <<<"$OUT" | head -1)"
    NEW_PASS=""
    NEW_OWNER=""
    [ "$AUTO" = 1 ] && break
  done
  [ "$CREATED" = 1 ] || die "Không tạo được tài khoản chủ. Chạy lại lệnh cài, hoặc dùng --cho-nguoi-khac."
  ok "Đã tạo tài khoản chủ $NEW_OWNER"
fi
if [ "$CREATED" = 0 ] && [ "$FOR_OTHER" = 1 ]; then
  CODE_OUT=""
  if CODE_OUT="$(compose exec -T eve-server eve owner setup-code 2>&1)"; then
    log "đã tạo mã thiết lập (không ghi mã vào nhật ký)"
    HAS_CODE=1
  elif grep -q "already exists" <<<"$CODE_OUT"; then
    ok "Eve đã có tài khoản chủ"
  else
    # shellcheck disable=SC2001
    log "setup-code: $(sed 's/[A-Z2-9]\{5\}-[A-Z2-9]\{5\}-[A-Z2-9]\{5\}-[A-Z2-9]\{5\}/*****/g' <<<"$CODE_OUT")"
    die "Không tạo được mã thiết lập. Xem nhật ký."
  fi
fi

say ""
say "${B}Cài xong Eve ($TAG).${N}"
say "  Mở: $URL"
if [ "$DESKTOP" = 1 ]; then
  if [ "$DESKTOP_DONE" = 1 ]; then
    say "  Hoặc bấm biểu tượng Eve Brain trong menu ứng dụng (Desktop: chuột phải > Allow Launching nếu lối tắt chưa chạy)."
  fi
  if [ "$(sed -n 's/^EVE_WORK_PATH=//p' "$ENV" | tail -1)" = "$OWNER_HOME/Eve" ]; then
    say "  Thư mục làm việc của Eve: $OWNER_HOME/Eve"
  fi
fi
[ "$NET" = lan ] || [ "$DESKTOP" = 1 ] || say "  (Chỉ mở được trên máy này. Từ máy khác: ssh -L $PORT:127.0.0.1:$PORT <tài khoản>@<máy này>, rồi mở http://localhost:$PORT)"
if [ "$CREATED" = 1 ]; then
  say ""
  say "  Tên đăng nhập: $NEW_OWNER"
  if [ "$GENERATED" = 1 ] && [ "$AUTO" = 1 ]; then
    # Không có người ngồi trước màn hình: đầu ra thường bị script gọi ghi lại, nên mật khẩu vào một
    # tệp chỉ root đọc được thay vì in ra (rà soát 5B, L3).
    PASS_FILE=/root/eve-mat-khau-chu.txt
    (umask 077 && printf '%s
%s
' "$NEW_OWNER" "$NEW_PASS" >"$PASS_FILE")
    chmod 600 "$PASS_FILE"
    say "  Mật khẩu do Eve tự tạo nằm trong $PASS_FILE (chỉ root đọc được). Đăng nhập, đổi mật khẩu rồi xoá tệp này."
  elif [ "$GENERATED" = 1 ]; then
    say "  Mật khẩu do Eve tự tạo (chỉ hiện ở đây, không ghi vào nhật ký; nên đổi sau khi đăng nhập):"
    secret "    $NEW_PASS"
  fi
  say "  Xác thực 2 lớp chưa bật. Nên bật trong Cài đặt > Tài khoản và bảo mật."
  NEW_PASS=""
fi
if [ "${HAS_CODE:-0}" = 1 ]; then
  say ""
  say "  Mã thiết lập (dùng một lần, hết hạn sau 24 giờ; chỉ hiện ở đây, không ghi vào nhật ký):"
  secret "    $(sed -n 's/^Setup code: //p' <<<"$CODE_OUT")"
  say "  Người dùng mở Eve, nhập mã, tự đặt tên đăng nhập và mật khẩu (xác thực 2 lớp bật ngay hoặc sau)."
  say "  Cần mã mới: cd $DIR/deploy && sudo docker compose exec eve-server eve owner setup-code"
fi
if [ "${NEW_KEY:-0}" = 1 ]; then
  say ""
  warn "Sao lưu NGAY khoá chủ $V/keys/master.key ra chỗ an toàn ngoài máy. Mất tệp này là mất mọi bí mật."
fi
say ""
say "  Nhật ký cài đặt: $LOG. Gỡ: sudo bash $0 --go (giữ dữ liệu)."
exit 0
