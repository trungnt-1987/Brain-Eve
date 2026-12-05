#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Dry run of the one-command installer (v0.0.3 A11) in a clean Ubuntu container, with docker,
# systemctl and the health check faked: makes a signed test release, packs eve-vX.Y.Z.run with
# deploy/tao-goi-cai-dat.sh, installs from it (port 8080 busy), loads a newer .run, fetches as the
# updater does, and uninstalls. Real builds and systemd are tested on a VM.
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
ssh-keygen -q -t ed25519 -N "" -C test-release -f /root/rel
printf 'release@eve namespaces="git" %s\n' "$(cat /root/rel.pub)" > /root/allowed
git config gpg.format ssh; git config user.signingkey /root/rel.pub; git config gpg.ssh.allowedSignersFile /root/allowed
git tag -s eve-v0.0.9 -m "test release" eve
FP=$(ssh-keygen -lf /root/rel.pub | awk '{print $2}')
mkdir -p /out && bash deploy/tao-goi-cai-dat.sh eve-v0.0.9 /out
cp /out/eve-v0.0.9.run /tmp/ && chmod 644 /tmp/eve-v0.0.9.run
echo "== signing key checks refuse before anything is pinned"
ssh-keygen -q -t ed25519 -N "" -C other -f /root/other
{ cat /root/rel.pub; cat /root/other.pub; } > /root/two.pub
WRONG="SHA256:$(printf 'A%.0s' $(seq 43))"
for args in "--khoa-ky /root/two.pub" "--khoa-ky /root/other.pub" "--van-tay $WRONG" "--van-tay SHA256:short"; do
  # shellcheck disable=SC2086 # split on purpose
  if SUDO_USER=tester bash /tmp/eve-v0.0.9.run --tu-dong --mang lan $args >/tmp/neg.out 2>&1; then fail "installer accepted $args"; fi
  [ ! -e /etc/eve-updater/allowed_signers ] || fail "key pinned with $args"
  echo "refused: $args -> $(grep -a '✗\|phải' /tmp/neg.out | tail -1)"
done
echo "== first install from .run (no GitHub), port 8080 busy"
(python3 -m http.server 8080 >/dev/null 2>&1 &) ; sleep 1
SUDO_USER=tester bash /tmp/eve-v0.0.9.run --tu-dong --van-tay "$FP" --mang lan || { tail -25 /var/log/eve/eve-cai-dat.log; exit 1; }
echo "== state"
stat -c '%a %U %n' /opt/brain-eve /opt/brain-eve/deploy/volumes /opt/brain-eve/deploy/volumes/* /opt/brain-eve/deploy/volumes/updater/* /opt/brain-eve/deploy/.env /etc/eve-updater/allowed_signers /var/log/eve/eve-cai-dat.log /var/lib/eve-goi/eve.bundle
grep -E '^EVE_(WEB_BIND|WEB_PORT|ALLOWED_HOSTS|ALLOWED_ORIGINS)=' /opt/brain-eve/deploy/.env
runuser -u tester -- git -C /opt/brain-eve describe --tags; runuser -u tester -- git -C /opt/brain-eve remote get-url origin
! grep -q "K7M2Q" /var/log/eve/eve-cai-dat.log || fail "setup code in the log"
grep -qx 'EVE_WEB_PORT=8081' /opt/brain-eve/deploy/.env || fail "busy port 8080 not replaced"
[ "$(stat -c %a /opt/brain-eve/deploy/volumes)" = 711 ] || fail "volumes mode"
[ "$(stat -c '%a %U' /etc/eve-updater/allowed_signers)" = "644 root" ] || fail "signers"
[ "$(runuser -u tester -- git -C /opt/brain-eve describe --tags)" = eve-v0.0.9 ] || fail "not on the signed tag"
grep "^User=\|--repo" /etc/systemd/system/eve-updater-check.service
echo "== new release eve-v0.0.10, .run on installed machine"
cd /srv/work && echo x >> README.md && git commit -qam "next" && git tag -s eve-v0.0.10 -m r eve && bash deploy/tao-goi-cai-dat.sh eve-v0.0.10 /out >/dev/null && cp /out/eve-v0.0.10.run /tmp/
bash /tmp/eve-v0.0.10.run --tu-dong 2>&1 | tail -5
echo "== updater-style fetch as owner from the bundle"
runuser -u tester -- env HOME=/home/tester git -C /opt/brain-eve fetch --no-tags --prune origin "+refs/heads/eve:refs/remotes/origin/eve" "refs/tags/eve-v*:refs/tags/eve-v*" && runuser -u tester -- git -C /opt/brain-eve tag -l 'eve-v0.0.1*'
echo "== uninstall"
bash /tmp/eve-v0.0.10.run --go --tu-dong | tail -3
[ "$(grep -c "systemctl start eve-updater-check.service" /tmp/fake-calls.log)" = 2 ] || fail "check not started after loading the new bundle"
[ ! -e /etc/systemd/system/eve-compose.service ] || fail "uninstall left eve-compose.service"
echo "ALL OK"
