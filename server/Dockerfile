# syntax=docker/dockerfile:1
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Eve server image. Build context: repository root (see deploy/docker-compose.yml).

FROM python:3.12-slim-bookworm AS build
# Optional extras, e.g. --build-arg EVE_EXTRAS=claude-code (adds ~360 MB for Claude Code).
ARG EVE_EXTRAS=""
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /src
COPY LICENSE ./LICENSE
COPY server/ ./server/
RUN python -m venv /opt/eve \
 && /opt/eve/bin/pip install --upgrade pip \
 && /opt/eve/bin/pip install "./server${EVE_EXTRAS:+[$EVE_EXTRAS]}" \
 && chmod -R go=rX /opt/eve
# File modes are set with RUN here and carried over by COPY --from, not with COPY --chmod: the
# classic builder (Docker without buildx, e.g. Ubuntu's docker.io) refuses or skips --chmod, and a checkout
# made with umask 077 or a default ACL other::--- has 0600/0700 files (VPS, 04/12/2026, B4).
COPY deploy/docker/server-entrypoint.sh /src/eve-entrypoint
RUN chown root:root /src/eve-entrypoint && chmod 0755 /src/eve-entrypoint

# OpenAI's Codex for the ChatGPT card (v0.0.3 Đợt 5, 5C): the pinned version, checked by
# SHA-256 (package and program) in fetch-codex.py; only the program is kept. TARGETARCH is set
# by buildx; the classic builder leaves it empty and the machine's own architecture is used.
FROM python:3.12-slim-bookworm AS codex
ARG TARGETARCH
COPY deploy/docker/fetch-codex.py /tmp/fetch-codex.py
COPY licenses/openai-codex-Apache-2.0.txt /tmp/codex-LICENSE
COPY licenses/openai-codex-NOTICE.txt /tmp/codex-NOTICE
RUN arch="${TARGETARCH:-$(dpkg --print-architecture)}" \
 && python /tmp/fetch-codex.py "$arch" /usr/local/bin/codex \
 && chown root:root /usr/local/bin/codex && chmod 0755 /usr/local/bin/codex \
 && install -D -o root -g root -m 0644 /tmp/codex-LICENSE /usr/local/share/doc/codex/LICENSE \
 && install -D -o root -g root -m 0644 /tmp/codex-NOTICE /usr/local/share/doc/codex/NOTICE

FROM python:3.12-slim-bookworm
LABEL org.opencontainers.image.title="Eve One server" \
      org.opencontainers.image.licenses="MIT"
ENV PATH=/opt/eve/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    EVE_DATA_DIR=/var/lib/eve/data \
    EVE_MASTER_KEY_FILE=/var/lib/eve/keys/master.key \
    EVE_BACKUP_DIR=/var/lib/eve/backups \
    EVE_HOST=0.0.0.0 \
    EVE_PORT=8000
# git: vault history (BRN-02). rclone: encrypted off-site backup (EVE-035).
RUN apt-get update \
 && apt-get install -y --no-install-recommends git rclone ca-certificates \
 && rm -rf /var/lib/apt/lists/*
RUN groupadd --system --gid 10001 eve \
 && useradd --system --uid 10001 --gid eve --home-dir /var/lib/eve --shell /usr/sbin/nologin eve \
 && mkdir -p /var/lib/eve/data /var/lib/eve/keys /var/lib/eve/backups \
    /var/lib/eve/updater/state /var/lib/eve/updater/requests \
 && chown -R eve:eve /var/lib/eve \
 && chmod 700 /var/lib/eve/keys
COPY --from=build /opt/eve /opt/eve
# Codex: owned by root, run by the eve user with Eve's locked-down settings (codex_setup.py).
COPY --from=codex /usr/local/bin/codex /usr/local/bin/codex
COPY --from=codex /usr/local/share/doc/codex /usr/local/share/doc/codex
# Build stamp for Cài đặt > Giới thiệu (M9 PR9): when this layer was built, and the commit the
# operator passes (docs/ops/van-hanh.md 5.2: EVE_COMMIT=$(git rev-parse --short HEAD)).
ARG EVE_COMMIT=""
RUN date -u +%Y-%m-%dT%H:%M:%SZ > /opt/eve/BUILD_DATE \
 && printf '%s' "$EVE_COMMIT" > /opt/eve/BUILD_COMMIT
# Runnable and readable by the eve user whatever the host umask or ACL was at checkout (mode set in
# the build stage); owned by root so the eve user cannot change it.
COPY --from=build /src/eve-entrypoint /usr/local/bin/eve-entrypoint
USER eve
WORKDIR /var/lib/eve
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"]
ENTRYPOINT ["eve-entrypoint"]
CMD ["eve", "serve"]
