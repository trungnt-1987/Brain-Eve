# syntax=docker/dockerfile:1
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Eve's Remote access container (v0.1.0): cloudflared plus a small supervisor that follows the
# setting Eve writes (sidecars/tunnel/supervisor.py). It idles until the owner turns Remote
# access on in Settings. cloudflared comes from Cloudflare's own image (same pinned tag as the
# old "tunnel" profile), so nothing is downloaded at build time.

ARG CLOUDFLARED_TAG=2026.12.2
FROM cloudflare/cloudflared:${CLOUDFLARED_TAG} AS cloudflared

FROM python:3.12-alpine
LABEL org.opencontainers.image.title="Eve One remote access (Cloudflare Tunnel)" \
      org.opencontainers.image.licenses="MIT"
COPY --from=cloudflared /usr/local/bin/cloudflared /usr/local/bin/cloudflared
COPY sidecars/tunnel/supervisor.py /app/supervisor.py
# Its own user; reads Eve's config.json (mode 640) through group 10001 (group_add in compose).
RUN addgroup -S -g 10002 tunnel \
 && adduser -S -D -H -u 10002 -G tunnel tunnel \
 && chmod 755 /app && chmod 644 /app/supervisor.py \
 && /usr/local/bin/cloudflared --version
USER tunnel
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import json,sys;json.load(open('/tunnel/status.json'));sys.exit(0)"
CMD ["python", "-I", "/app/supervisor.py"]
