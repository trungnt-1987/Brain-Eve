# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# eve-sandbox (v0.0.3 Đợt 2, PR 2F): runs untrusted commands for Eve with no network.
# Python from the python image, Node.js copied from the official node image of the same Debian
# release (one static-enough binary: libstdc++ and libgcc are already in the Python image, libatomic is copied too), the
# agent from sandbox/ (standard library only). No apt step, no npm.
# docker-compose.yml starts it with network_mode: none, a read-only root file system,
# cap_drop ALL + CHOWN/SETUID/SETGID/KILL and memory/CPU/process limits (see the file).
FROM node:26-bookworm-slim AS node
# The one library node needs that the Python image lacks (any CPU architecture).
RUN mkdir /opt/node-libs \
 && cp "$(ldconfig -p | awk '/libatomic\.so\.1 /{print $NF; exit}')" /opt/node-libs/libatomic.so.1

FROM python:3.12-slim-bookworm
LABEL org.opencontainers.image.title="Eve sandbox" \
      org.opencontainers.image.licenses="MIT"
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /opt/node-libs/ /usr/local/lib/
RUN chown root:root /usr/local/bin/node /usr/local/lib/libatomic.so.1 \
 && chmod 0755 /usr/local/bin/node && chmod 0644 /usr/local/lib/libatomic.so.1 \
 && ldconfig && node --version
# eve-server's group (gid 10001 in its image) may connect to the socket; job users have no
# home, no shell and no group but their own.
RUN groupadd --system --gid 10001 eve-client \
 && for i in 1 2 3 4 5 6 7 8; do \
      groupadd --gid $((20000 + i)) "sbx$i" \
      && useradd --uid $((20000 + i)) --gid $((20000 + i)) --no-create-home \
         --home-dir /nonexistent --shell /usr/sbin/nologin "sbx$i"; \
    done \
 && mkdir -p /opt/eve-sandbox /run/eve-sandbox /scratch \
 && chmod 0755 /run/eve-sandbox \
 && chmod 0711 /scratch
# Plain COPY then fix modes: works with the classic builder and with a 0700 checkout (no --chmod).
COPY sandbox/agent.py sandbox/limits.py sandbox/helpers.py /opt/eve-sandbox/
RUN chown -R root:root /opt/eve-sandbox \
 && chmod 0755 /opt/eve-sandbox \
 && chmod 0644 /opt/eve-sandbox/*.py
WORKDIR /
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python3", "-I", "/opt/eve-sandbox/agent.py", "status"]
# Root on purpose: the agent starts each job as its own user (SETUID/SETGID); it holds only
# CHOWN, SETUID, SETGID and KILL, no network, and refuses to run jobs unless it is root.
# nosemgrep
ENTRYPOINT ["python3", "-I", "/opt/eve-sandbox/agent.py"]
# nosemgrep
CMD ["serve"]
