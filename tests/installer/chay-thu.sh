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
echo "ALL OK"
