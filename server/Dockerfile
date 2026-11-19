# syntax=docker/dockerfile:1
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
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
 && /opt/eve/bin/pip install "./server${EVE_EXTRAS:+[$EVE_EXTRAS]}"

FROM python:3.12-slim-bookworm
LABEL org.opencontainers.image.title="Eve server" \
      org.opencontainers.image.licenses="Apache-2.0"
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
 && chown -R eve:eve /var/lib/eve \
 && chmod 700 /var/lib/eve/keys
COPY --from=build /opt/eve /opt/eve
COPY deploy/docker/server-entrypoint.sh /usr/local/bin/eve-entrypoint
USER eve
WORKDIR /var/lib/eve
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"]
ENTRYPOINT ["eve-entrypoint"]
CMD ["eve", "serve"]
