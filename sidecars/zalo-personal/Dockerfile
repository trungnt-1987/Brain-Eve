# syntax=docker/dockerfile:1
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Eve sidecar for a Zalo personal account (EVE-051). Always in the stack since v0.1.0; it
# idles until the owner switches Zalo cá nhân on in Eve (src/link.js).

FROM node:26-alpine
LABEL org.opencontainers.image.title="Eve One Zalo personal sidecar" \
      org.opencontainers.image.licenses="MIT"
ENV NODE_ENV=production
WORKDIR /app
COPY sidecars/zalo-personal/package.json sidecars/zalo-personal/package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund && npm cache clean --force
COPY sidecars/zalo-personal/src ./src
# Readable by the node user whatever the host umask was at checkout; still owned by root.
RUN chmod -R u=rwX,go=rX /app/src \
 && mkdir -p /data && chown node:node /data && chmod 700 /data
USER node
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:3000/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["node", "src/main.js"]
