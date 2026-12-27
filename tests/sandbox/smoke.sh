#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Smoke test of the eve-sandbox image (v0.0.3 2F): start it with the same limits as
# deploy/docker-compose.yml, then run smoke.py from the eve-server image through the socket.
# Usage: tests/sandbox/smoke.sh [image tag, default local]
set -eu
tag="${1:-local}"
here="$(cd "$(dirname "$0")" && pwd)"
name="eve-sandbox-smoke-$$"
vol="eve-sandbox-smoke-sock-$$"
cleanup() {
  docker logs "$name" 2>&1 | tail -20 || true
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker volume rm "$vol" >/dev/null 2>&1 || true
}
trap cleanup EXIT
docker volume create "$vol" >/dev/null
docker run -d --name "$name" --network none --read-only \
  --cap-drop ALL --cap-add CHOWN --cap-add SETUID --cap-add SETGID --cap-add KILL \
  --security-opt no-new-privileges:true \
  --tmpfs /scratch:size=256m,mode=0711 \
  -v "$vol:/run/eve-sandbox" --memory 1g --cpus 1 --pids-limit 1152 --sysctl kernel.shmmax=67108864 --sysctl kernel.shmall=16384 --sysctl kernel.shmmni=64 --sysctl kernel.msgmni=64 --sysctl kernel.msgmnb=65536 --sysctl fs.mqueue.queues_max=32 \
  "eve-sandbox:$tag" >/dev/null
i=0
until docker exec "$name" python3 -I /opt/eve-sandbox/agent.py status >/dev/null 2>&1; do
  i=$((i + 1))
  if [ "$i" -gt 30 ]; then
    echo "the sandbox did not start" >&2
    exit 1
  fi
  sleep 1
done
# The script goes in on stdin: a 0700 checkout (images-strict-modes) is unreadable to uid 10001.
docker run --rm -i --network none -v "$vol:/run/eve-sandbox:ro" \
  --entrypoint python "eve-server:$tag" - /run/eve-sandbox/agent.sock <"$here/smoke.py"
