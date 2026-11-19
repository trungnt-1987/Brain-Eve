# Zalo personal sidecar (EVE-051)

Node.js 22 process that logs in to a **secondary** Zalo personal account with the unofficial
`zca-js` client and bridges private text messages to Eve. Disabled by default; the account can
be locked by Zalo (risk R02). Operator guide (Vietnamese): `docs/channels/zalo-ca-nhan.md`.

| File | Role |
|---|---|
| `src/bridge.js` | Login (saved credentials or QR), forwards private text, safeguards |
| `src/server.js` | Control API for Eve: `POST /send`, `/login`, `/logout`, `/status`; `GET /health` |
| `src/eve-client.js` | Signed events to Eve's channel webhook |
| `src/signing.js` | HMAC scheme shared with Eve (`X-Eve-Timestamp`, `X-Eve-Signature: v1=...`) |
| `src/store.js` | Login data encrypted with AES-256-GCM (HKDF key from the sidecar secret) |
| `src/limiter.js` | Outgoing pacing: min interval + jitter, hourly cap |

Safeguards: only 1:1 text is read; replies only to accounts that wrote in the last 24 hours;
at least 3 s between messages and at most 60 per hour; login data never stored in plain text;
no published port.

```bash
npm ci
npm test
```

Written from scratch for Eve; no code was copied from other Zalo bridges (ADR 0003).
