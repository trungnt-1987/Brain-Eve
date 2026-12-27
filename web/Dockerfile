# syntax=docker/dockerfile:1
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Eve web: static React build served by unprivileged nginx, which also proxies /api.

FROM node:26-alpine AS build
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
# Same file modes whatever the host umask was at checkout (VPS/VM clones made with umask 077
# gave 0600 files and nginx answered 403): directories 755, files 644, owned by root.
# The .gz files next to the originals are what nginx sends (gzip_static in nginx.conf).
RUN npm run build \
 && find dist -type f \( -name '*.js' -o -name '*.css' -o -name '*.html' -o -name '*.webmanifest' -o -name '*.svg' \) \
      -size +1k -exec gzip -9 -k {} + \
 && chmod -R u=rwX,go=rX dist
# nginx.conf gets its mode here and keeps it through COPY --from: the classic builder refuses or skips
# COPY --chmod (B4, VPS 04/12/2026).
COPY deploy/docker/nginx.conf /web/nginx.conf
RUN chown root:root /web/nginx.conf && chmod 0644 /web/nginx.conf

FROM nginxinc/nginx-unprivileged:1.30-alpine
LABEL org.opencontainers.image.title="Eve One web" \
      org.opencontainers.image.licenses="MIT"
COPY --from=build /web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
