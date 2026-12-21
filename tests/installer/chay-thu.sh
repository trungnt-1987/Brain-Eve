#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Dry run of the one-command installer (v0.0.3 A11) in a clean Ubuntu container, with docker,
# systemctl and the health check faked: makes a signed test release, refuses bad signing keys,
# installs it (port 8080 busy), fetches a newer release as the updater does, runs the installer
# again, and uninstalls. Real builds, systemd and the GitHub deploy key are tested on a VM.
# Run from the repository root: docker run --rm -v "$PWD:/src:ro" ubuntu:24.04 bash /src/tests/installer/chay-thu.sh
set -eu
fail() { echo "FAIL: $*" >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive
apt-get update >/dev/null && apt-get install -y --no-install-recommends git openssh-client ca-certificates curl python3 iproute2 >/dev/null 2>&1
mkdir -p /opt/fake && cp /src/tests/installer/fakebin/* /opt/fake/
cat > /opt/fake/curl <<'X'
#!/bin/bash
for a in "$@"; do case "$a" in http://127.0.0.1:*) exit 0 ;; esac; done
exec /usr/bin/curl "$@"
X
chmod +x /opt/fake/curl
export PATH=/opt/fake:$PATH
useradd -m tester
git config --global user.email t@example.invalid; git config --global user.name t
git config --global --add safe.directory '*'
git clone -q /src /srv/work && cd /srv/work && git checkout -q -B eve
# The working tree as it is now (uncommitted changes too), not only the last commit.
(cd /src && git ls-files -co --exclude-standard -z | tar --null -T - -cf -) | tar -xf - -C /srv/work
git add -A && git commit -qm "working tree" --allow-empty
# Only the test releases below: a real tag (eve-v0.1.0 ...) sorts above them and is signed
# with the real key, which this test does not pin.
git tag -l 'eve-v*' | xargs -r git tag -d >/dev/null
ssh-keygen -q -t ed25519 -N "" -C test-release -f /root/rel
printf 'release@eve namespaces="git" %s\n' "$(cat /root/rel.pub)" > /root/allowed
git config gpg.format ssh; git config user.signingkey /root/rel.pub; git config gpg.ssh.allowedSignersFile /root/allowed
git tag -s eve-v0.0.9 -m "test release" eve
FP=$(ssh-keygen -lf /root/rel.pub | awk '{print $2}')
# The machine gets the installer of the signed tag; the code comes from --repo (here a local
# path, so no deploy key; the GitHub deploy key path is tested on a VM).
git show eve-v0.0.9:deploy/eve-cai-dat.sh > /tmp/eve-cai-dat.sh
git config --system --add safe.directory '*'
INST=(bash /tmp/eve-cai-dat.sh --repo /srv/work)
echo "== signing key checks refuse before anything is pinned"
ssh-keygen -q -t ed25519 -N "" -C other -f /root/other
{ cat /root/rel.pub; cat /root/other.pub; } > /root/two.pub
WRONG="SHA256:$(printf 'A%.0s' $(seq 43))"
for args in "--khoa-ky /root/two.pub" "--khoa-ky /root/other.pub" "--van-tay $WRONG" "--van-tay SHA256:short"; do
  # shellcheck disable=SC2086 # split on purpose
  if SUDO_USER=tester "${INST[@]}" --tu-dong --mang lan $args >/tmp/neg.out 2>&1; then fail "installer accepted $args"; fi
  [ ! -e /etc/eve-updater/allowed_signers ] || fail "key pinned with $args"
  echo "refused: $args -> $(grep -a '✗\|phải' /tmp/neg.out | tail -1)"
done
echo "== first install, port 8080 busy"
(python3 -m http.server 8080 >/dev/null 2>&1 &) ; sleep 1
SUDO_USER=tester "${INST[@]}" --tu-dong --van-tay "$FP" --mang lan || { tail -25 /var/log/eve/eve-cai-dat.log; exit 1; }
echo "== state"
stat -c '%a %U %n' /opt/brain-eve /opt/brain-eve/deploy/volumes /opt/brain-eve/deploy/volumes/* /opt/brain-eve/deploy/volumes/updater/* /opt/brain-eve/deploy/.env /etc/eve-updater/allowed_signers /var/log/eve /var/log/eve/eve-cai-dat.log
grep -E '^EVE_(WEB_BIND|WEB_PORT)=' /opt/brain-eve/deploy/.env
! grep -qE '^(EVE_ALLOWED_HOSTS|EVE_ALLOWED_ORIGINS|EVE_COOKIE_SECURE)=' /opt/brain-eve/deploy/.env || fail "installer wrote hosts, origins or cookie setting"
grep -qx 'EVE_WEB_BIND=0.0.0.0' /opt/brain-eve/deploy/.env || fail "--mang lan did not open the network"
runuser -u tester -- git -C /opt/brain-eve describe --tags; runuser -u tester -- git -C /opt/brain-eve remote get-url origin
! grep -q "K7M2Q" /var/log/eve/eve-cai-dat.log || fail "setup code in the log"
grep -qx 'EVE_WEB_PORT=8081' /opt/brain-eve/deploy/.env || fail "busy port 8080 not replaced"
[ "$(stat -c %a /opt/brain-eve/deploy/volumes)" = 711 ] || fail "volumes mode"
[ "$(stat -c '%a %U' /etc/eve-updater/allowed_signers)" = "644 root" ] || fail "signers"
[ "$(stat -c '%a %U' /var/log/eve)" = "700 root" ] || fail "log folder"
[ "$(runuser -u tester -- git -C /opt/brain-eve describe --tags)" = eve-v0.0.9 ] || fail "not on the signed tag"
grep "^User=\|--repo" /etc/systemd/system/eve-updater-check.service
[ ! -e /usr/local/lib/eve-desktop ] || fail "the server install left the launcher folder"
[ ! -e /usr/share/applications/eve-brain.desktop ] || fail "the server install left the desktop entry"
[ ! -e /home/tester/Eve ] || fail "the server install made a home work folder"
echo "== new release eve-v0.0.10: updater-style fetch as owner, then run the installer again"
cd /srv/work && echo x >> README.md && git commit -qam "next" && git tag -s eve-v0.0.10 -m r eve
runuser -u tester -- env HOME=/home/tester git -C /opt/brain-eve fetch --no-tags --prune origin "+refs/heads/eve:refs/remotes/origin/eve" "refs/tags/eve-v*:refs/tags/eve-v*" && runuser -u tester -- git -C /opt/brain-eve tag -l 'eve-v0.0.1*'
SUDO_USER=tester "${INST[@]}" --tu-dong 2>&1 | tail -4
[ "$(runuser -u tester -- git -C /opt/brain-eve describe --tags)" = eve-v0.0.9 ] || fail "installer moved an installed Eve (updates go through the updater)"
echo "== a machine installed before the installer: --chi-cap-nhat brings the updater up and touches nothing else"
rm -f /etc/systemd/system/eve-updater-install.service
echo "# old" >> /usr/local/lib/eve-updater/eve_updater.py
sed -i '/^OnSuccess=/d' /etc/systemd/system/eve-updater-apply.service
cp /opt/brain-eve/deploy/.env /tmp/env.before
BUILDS=$(grep -c "docker compose build" /tmp/fake-calls.log || true)
NEWINST=/srv/work/deploy/eve-cai-dat.sh
bash "$NEWINST" --chi-cap-nhat --xem-truoc | tail -6
[ ! -e /etc/systemd/system/eve-updater-install.service ] || fail "--xem-truoc wrote a unit"
grep -q "^# old" /usr/local/lib/eve-updater/eve_updater.py || fail "--xem-truoc replaced the script"
bash "$NEWINST" --chi-cap-nhat --tu-dong | tee /tmp/up.out | tail -6
grep -q "bấm Cập nhật ngay trong Eve để lên eve-v0.0.10" /tmp/up.out || fail "upgrade does not say which release the button installs"
! grep -q "đã ở bản mới nhất" /tmp/up.out || fail "upgrade says up to date while Eve is on an older release"
[ -f /etc/systemd/system/eve-updater-install.service ] || fail "install unit not added"
grep -q "^OnSuccess=eve-updater-install.service" /etc/systemd/system/eve-updater-apply.service || fail "apply unit has no OnSuccess"
! grep -q "^# old" /usr/local/lib/eve-updater/eve_updater.py || fail "script not replaced"
grep -q "^# old" /usr/local/lib/eve-updater/eve_updater.py.prev || fail "old script not kept as .prev"
grep -q "^User=tester$" /etc/systemd/system/eve-updater-check.service || fail "owner not in User="
grep -q -- "--repo /opt/brain-eve" /etc/systemd/system/eve-updater-install.service || fail "path not rendered"
cmp /opt/brain-eve/deploy/.env /tmp/env.before || fail ".env changed"
[ "$(grep -c "docker compose build" /tmp/fake-calls.log || true)" = "$BUILDS" ] || fail "upgrade built the images"
[ "$(runuser -u tester -- git -C /opt/brain-eve describe --tags)" = eve-v0.0.9 ] || fail "upgrade moved the installed Eve"
bash "$NEWINST" --chi-cap-nhat --xem-truoc | grep -q "không có gì để đổi" || fail "second run is not a no-op"
mkdir -p /srv/elsewhere
bash "$NEWINST" --chi-cap-nhat --thu-muc /srv/elsewhere >/tmp/neg.out 2>&1 && fail "upgrade accepted a folder without Eve"
grep -q "Không thấy Eve" /tmp/neg.out || fail "no clear message for a folder without Eve"
echo "== uninstall"
bash /tmp/eve-cai-dat.sh --go --tu-dong | tail -3
[ "$(grep -c "systemctl start eve-updater-check.service" /tmp/fake-calls.log)" = 3 ] || fail "check not started on each run"
[ ! -e /etc/systemd/system/eve-compose.service ] || fail "uninstall left eve-compose.service"
echo "== personal Linux desktop (--may-ca-nhan, v0.1.26)"
apt-get install -y --no-install-recommends acl >/dev/null 2>&1 || true
mkdir -p /home/tester/Desktop && chown tester: /home/tester/Desktop
DESK=/opt/eve-desk
# Without a normal login account (plain root, no sudo user) the installer refuses and writes nothing.
rm -f /etc/apt/sources.list.d/docker.list  # left by the earlier server installs
: > /tmp/fake-calls.log
if env -u SUDO_USER bash "$NEWINST" --repo /srv/work --thu-muc /opt/eve-none --tu-dong --may-ca-nhan >/tmp/neg.out 2>&1; then fail "--may-ca-nhan accepted root"; fi
[ ! -s /tmp/fake-calls.log ] || fail "the refusal came after docker or systemd were touched: $(cat /tmp/fake-calls.log)"
[ ! -e /etc/apt/sources.list.d/docker.list ] || fail "the refusal came after the Docker apt source was added"
grep -q "tài khoản thường" /tmp/neg.out || fail "no clear message for --may-ca-nhan as root"
[ ! -e /opt/eve-none ] || fail "refused run left /opt/eve-none"
[ ! -e /usr/local/lib/eve-desktop ] || fail "refused run left eve-desktop"
if SUDO_USER=root bash "$NEWINST" --repo /srv/work --thu-muc /opt/eve-none --tu-dong --may-ca-nhan >/tmp/neg.out 2>&1; then fail "--may-ca-nhan accepted SUDO_USER=root"; fi
id evesys >/dev/null 2>&1 || useradd -r -M -s /usr/sbin/nologin evesys
if SUDO_USER=evesys bash "$NEWINST" --repo /srv/work --thu-muc /opt/eve-none --tu-dong --may-ca-nhan >/tmp/neg.out 2>&1; then fail "--may-ca-nhan accepted a system account"; fi
grep -q "tài khoản hệ thống" /tmp/neg.out || fail "no clear message for a system account"
[ ! -s /tmp/fake-calls.log ] || fail "the system-account refusal came after docker or systemd were touched"
[ ! -e /etc/apt/sources.list.d/docker.list ] || fail "the system-account refusal came after the Docker apt source was added"
[ ! -e /opt/eve-none ] || fail "refused run left /opt/eve-none (system account)"
for bad in "--cho-nguoi-khac" "--chi-cap-nhat"; do
  # shellcheck disable=SC2086 # one flag, on purpose
  if SUDO_USER=tester bash "$NEWINST" --repo /srv/work --thu-muc /opt/eve-none --tu-dong --may-ca-nhan $bad >/tmp/neg.out 2>&1; then fail "--may-ca-nhan accepted $bad"; fi
done
SUDO_USER=tester bash "$NEWINST" --repo /srv/work --thu-muc "$DESK" --tu-dong --may-ca-nhan || { tail -25 /var/log/eve/eve-cai-dat.log; exit 1; }
grep -qx 'EVE_WEB_BIND=127.0.0.1' "$DESK/deploy/.env" || fail "desktop install is not local-only"
grep -qx 'EVE_WORK_PATH=/home/tester/Eve' "$DESK/deploy/.env" || fail "work folder not set in .env"
[ "$(stat -c '%U' /home/tester/Eve)" = tester ] || fail "the work folder is not owned by the user"
getfacl -p /home/tester/Eve | grep -q '^user:10001:rwx' || fail "uid 10001 has no ACL on the work folder"
getfacl -p /home/tester/Eve | grep -q '^default:user:10001:rwx' || fail "no default ACL for uid 10001"
getfacl -p /home/tester/Eve | grep -q '^default:user:tester:rwx' || fail "no default ACL for the user"
# What Eve writes into the folder (uid 10001, umask 077) must stay readable by the user. The container
# only sees the mounted folder, so the host path above it is irrelevant there: open the test home to
# traverse (711) so this check can act as uid 10001 on the host path.
chmod 755 /home/tester
useradd -m other
(umask 077; setpriv --reuid 10001 --regid 10001 --clear-groups sh -c 'echo hi > /home/tester/Eve/from-eve.txt; mkdir /home/tester/Eve/sub; echo x > /home/tester/Eve/sub/f.txt')
runuser -u tester -- cat /home/tester/Eve/from-eve.txt /home/tester/Eve/sub/f.txt >/dev/null || fail "the user cannot read what Eve wrote in the work folder"
# Another user of the machine gets nothing, even with a world-readable home (755).
if runuser -u other -- ls /home/tester/Eve >/dev/null 2>&1; then fail "another user can list the work folder"; fi
if runuser -u other -- cat /home/tester/Eve/from-eve.txt >/dev/null 2>&1; then fail "another user can read what Eve wrote"; fi
if runuser -u other -- cat /home/tester/Eve/sub/f.txt >/dev/null 2>&1; then fail "another user can read a file in a subfolder"; fi
runuser -u tester -- sh -c 'echo mine > /home/tester/Eve/mine.txt'
setpriv --reuid 10001 --regid 10001 --clear-groups cat /home/tester/Eve/mine.txt >/dev/null || fail "Eve cannot read what the user put in the work folder"
for f in /usr/share/applications/eve-brain.desktop /usr/share/icons/hicolor/512x512/apps/eve-brain.png /usr/local/lib/eve-desktop/eve-mo "/home/tester/Desktop/Eve Brain.desktop"; do
  [ -f "$f" ] || fail "missing $f"
done
[ "$(stat -c '%a %U' /usr/local/lib/eve-desktop/eve-mo)" = "755 root" ] || fail "eve-mo is not root-owned 755"
[ "$(stat -c '%a %U' /usr/local/lib/eve-desktop)" = "755 root" ] || fail "eve-desktop folder not root-owned"
grep -qx "EVE_DIR=\"$DESK\"" /usr/local/lib/eve-desktop/eve-mo || fail "eve-mo does not point to the install folder"
grep -q "^Exec=/usr/local/lib/eve-desktop/eve-mo$" /usr/share/applications/eve-brain.desktop || fail "menu entry Exec"
grep -qx "/home/tester/Desktop/Eve Brain.desktop" /usr/local/lib/eve-desktop/shortcuts.txt || fail "shortcut not recorded"
echo "== the launcher: Eve running opens the window and starts nothing"
PORT_NOW="$(sed -n 's/^EVE_WEB_PORT=//p' "$DESK/deploy/.env")"
# A PATH with only what the launcher needs, so a browser installed on the test machine is not found.
mkdir -p /opt/minpath /opt/fakebr
for t in sed tail sleep tr; do ln -sf "$(command -v $t)" /opt/minpath/$t; done
cp /opt/fake/curl /opt/minpath/curl
printf '#!/bin/bash\necho "xdg-open $*" >> /tmp/launcher.log\n' > /opt/minpath/xdg-open
printf '#!/bin/bash\necho "google-chrome $*" >> /tmp/launcher.log\n' > /opt/fakebr/google-chrome
chmod +x /opt/minpath/xdg-open /opt/fakebr/google-chrome
: > /tmp/launcher.log; : > /tmp/fake-calls.log
chmod 666 /tmp/launcher.log
runuser -u tester -- env PATH=/opt/minpath /bin/sh /usr/local/lib/eve-desktop/eve-mo
grep -qx "xdg-open http://localhost:$PORT_NOW" /tmp/launcher.log || fail "no browser fallback: $(cat /tmp/launcher.log)"
: > /tmp/launcher.log
runuser -u tester -- env PATH=/opt/fakebr:/opt/minpath /bin/sh /usr/local/lib/eve-desktop/eve-mo
grep -qx "google-chrome --app=http://localhost:$PORT_NOW" /tmp/launcher.log || fail "no --app window: $(cat /tmp/launcher.log)"
! grep -q "systemctl start" /tmp/fake-calls.log || fail "launcher started the service although Eve was up"
echo "== the launcher when Eve is not running"
mkdir -p /opt/downpath
for t in sed tail sleep tr; do ln -sf "$(command -v $t)" /opt/downpath/$t; done
printf '#!/bin/bash\nexit 22\n' > /opt/downpath/curl
# shellcheck disable=SC2016 # literal $1 for the fake script
printf '#!/bin/bash\n[ "$1" = is-active ] && exit 3\necho "systemctl $*" >> /tmp/launcher.log\nexit 0\n' > /opt/downpath/systemctl
printf '#!/bin/bash\necho "pkexec $*" >> /tmp/launcher.log\nexit 126\n' > /opt/downpath/pkexec
chmod +x /opt/downpath/curl /opt/downpath/systemctl /opt/downpath/pkexec
: > /tmp/launcher.log
SECONDS=0
if runuser -u tester -- env PATH=/opt/downpath /bin/sh /usr/local/lib/eve-desktop/eve-mo >/tmp/mo.out 2>&1; then fail "the launcher reported success with Eve down"; fi
[ "$SECONDS" -lt 20 ] || fail "the launcher waited ${SECONDS}s after the password prompt was cancelled"
grep -qx "pkexec systemctl start eve-compose.service" /tmp/launcher.log || fail "the launcher did not ask to start the service: $(cat /tmp/launcher.log)"
grep -q "systemctl start eve-compose.service" /tmp/mo.out || fail "no message for a cancelled prompt: $(cat /tmp/mo.out)"
# No curl at all: a clear message at once, no password prompt.
mkdir -p /opt/nocurl; for t in sed tail sleep tr; do ln -sf "$(command -v $t)" /opt/nocurl/$t; done
: > /tmp/launcher.log
if runuser -u tester -- env PATH=/opt/nocurl /bin/sh /usr/local/lib/eve-desktop/eve-mo >/tmp/mo.out 2>&1; then fail "the launcher ran without curl"; fi
grep -q "curl" /tmp/mo.out || fail "no message about the missing curl"
[ ! -s /tmp/launcher.log ] || fail "the launcher asked for a password without curl"
# The port in .env may be quoted or end with a carriage return.
mkdir -p /tmp/envtest/deploy
printf 'EVE_WEB_PORT="8099"\r\n' > /tmp/envtest/deploy/.env
sed 's|^EVE_DIR=.*|EVE_DIR="/tmp/envtest"|' /usr/local/lib/eve-desktop/eve-mo > /tmp/envtest/eve-mo
: > /tmp/launcher.log; chmod 666 /tmp/launcher.log
chmod -R a+rX /tmp/envtest
runuser -u tester -- env PATH=/opt/minpath /bin/sh /tmp/envtest/eve-mo
grep -qx "xdg-open http://localhost:8099" /tmp/launcher.log || fail "quoted port not read: $(cat /tmp/launcher.log)"
echo "== a machine installed as a server first, then --may-ca-nhan (old code without icons, then with)"
PLAIN=/opt/eve-plain
# Start from a machine with no desktop files (the earlier scenarios installed them).
rm -rf /usr/local/lib/eve-desktop /usr/share/applications/eve-brain.desktop /usr/share/icons/hicolor/512x512/apps/eve-brain.png
SUDO_USER=tester bash "$NEWINST" --repo /srv/work --thu-muc "$PLAIN" --tu-dong --mang lan >/dev/null || fail "plain install failed"
[ ! -e /usr/local/lib/eve-desktop ] || fail "plain install left desktop files"
grep -qx 'EVE_WEB_BIND=0.0.0.0' "$PLAIN/deploy/.env" || fail "plain install is not on the LAN"
mv "$PLAIN/deploy/desktop" /tmp/desktop-moved
SUDO_USER=tester bash "$NEWINST" --repo /srv/work --thu-muc "$PLAIN" --tu-dong --may-ca-nhan >/tmp/rerun.out 2>&1 || fail "--may-ca-nhan failed on a machine without the icon files"
grep -q "bản trước v0.1.26" /tmp/rerun.out || fail "no hint to update first"
! grep -q "bấm biểu tượng Eve Brain" /tmp/rerun.out || fail "the summary promises an icon that was not installed"
[ ! -e /usr/local/lib/eve-desktop ] || fail "icon files installed from code that has none"
grep -q "mạng LAN theo .env đã có" /tmp/rerun.out || fail "no warning that the old .env keeps the LAN open"
grep -qx 'EVE_WEB_BIND=0.0.0.0' "$PLAIN/deploy/.env" || fail "--may-ca-nhan changed an existing .env bind"
grep -qx 'EVE_WORK_PATH=/home/tester/Eve' "$PLAIN/deploy/.env" || fail "EVE_WORK_PATH not added to the existing .env"
mv /tmp/desktop-moved "$PLAIN/deploy/desktop"
SUDO_USER=tester bash "$NEWINST" --repo /srv/work --thu-muc "$PLAIN" --tu-dong --may-ca-nhan >/tmp/rerun.out 2>&1 || fail "--may-ca-nhan failed on a machine with the icon files"
[ -x /usr/local/lib/eve-desktop/eve-mo ] || fail "icon not installed on the second run"
grep -q "bấm biểu tượng Eve Brain" /tmp/rerun.out || fail "summary lacks the icon line"
grep -qx "EVE_DIR=\"$PLAIN\"" /usr/local/lib/eve-desktop/eve-mo || fail "launcher does not point to the plain install"
# A Desktop folder that points outside the home (user-dirs.dirs with ..) is not followed by root.
mkdir -p /tmp/outside /home/tester/.config
# shellcheck disable=SC2016 # literal $HOME, expanded by the installer
printf 'XDG_DESKTOP_DIR="$HOME/../../tmp/outside"\n' > /home/tester/.config/user-dirs.dirs
chown -R tester: /home/tester/.config
bash "$NEWINST" --go --tu-dong --thu-muc "$PLAIN" >/dev/null || fail "--go failed (plain)"
SUDO_USER=tester bash "$NEWINST" --repo /srv/work --thu-muc "$PLAIN" --tu-dong --may-ca-nhan >/dev/null || fail "--may-ca-nhan failed with a Desktop outside the home"
[ ! -e "/tmp/outside/Eve Brain.desktop" ] || fail "a shortcut was written outside the home"
[ -f "/home/tester/Desktop/Eve Brain.desktop" ] || fail "no fallback to ~/Desktop"
rm -f /home/tester/.config/user-dirs.dirs
echo "== run again on an installed machine: nothing breaks, the icon stays"
SUDO_USER=tester bash "$NEWINST" --repo /srv/work --thu-muc "$DESK" --tu-dong --may-ca-nhan >/dev/null || fail "second --may-ca-nhan run failed"
[ "$(grep -c . /usr/local/lib/eve-desktop/shortcuts.txt)" = 1 ] || fail "shortcut recorded twice"
echo "== uninstall removes the icon and keeps ~/Eve"
bash "$NEWINST" --go --tu-dong --thu-muc "$DESK" >/dev/null || fail "--go failed"
for f in /usr/share/applications/eve-brain.desktop /usr/share/icons/hicolor/512x512/apps/eve-brain.png /usr/local/lib/eve-desktop "/home/tester/Desktop/Eve Brain.desktop"; do
  [ ! -e "$f" ] || fail "uninstall left $f"
done
[ -f /home/tester/Eve/from-eve.txt ] || fail "uninstall touched the Eve work folder"
echo "ALL OK"
