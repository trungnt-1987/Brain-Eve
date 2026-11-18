# Zalo personal sidecar

Node.js 20 process that talks to Eve over MCP stdio. Built in EVE-051 (milestone M7).

- Disabled by default. Uses an unofficial client library, so the Zalo account can
  be locked. Use a secondary account only, never bulk messaging.
- Login data is stored encrypted by Eve, never as plain JSON.
- Its third-party dependencies and licenses are recorded in `THIRD_PARTY_NOTICES.md`.

Status (2026-11-18): not built yet. Eve already has the channel interface
(`server/eve/channels/zalo_personal.py`); the channel is listed as "not available" and cannot
be enabled until decision N5 is answered.
