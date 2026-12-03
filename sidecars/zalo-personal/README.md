# Zalo personal sidecar (EVE-051)

Node.js 26 process that logs in to any number of **secondary** Zalo personal accounts with the
unofficial `zca-js` client. One of them (the *chat* account) bridges private text messages to Eve's
Zalo channel; every logged-in account also serves Eve's Zalo tools (M12a). Disabled by default; the account can
be locked by Zalo (risk R02). Operator guide (Vietnamese): `docs/channels/zalo-ca-nhan.md`.

| File | Role |
|---|---|
| `src/accounts.js` | The accounts: registry `accounts.json` (nickname, Zalo name, chat flag), one encrypted login each, duplicate check |
| `src/bridge.js` | One account: login (saved credentials or QR), forwards private text, recent messages for the tools, safeguards |
| `src/server.js` | Control API for Eve: `POST /accounts`, `/accounts/{add,status,login,cancel,rename,chat,remove,threads,messages,send}`; the chat account's `/send`, `/login`, `/logout`, `/status`; `GET /health` |
| `src/eve-client.js` | Signed events to Eve's channel webhook |
| `src/signing.js` | HMAC scheme shared with Eve (`X-Eve-Timestamp`, `X-Eve-Signature: v1=...`) |
| `src/history.js` | Message history for the tools: one file per day, one AES-256-GCM record per line bound to account and day, 30 days (`ZALO_HISTORY_DAYS`), at most 16 MB a day |
| `src/store.js` | Login data encrypted with AES-256-GCM (HKDF key from the sidecar secret) |
| `src/limiter.js` | Outgoing pacing: min interval + jitter, hourly cap |

Safeguards: the channel reads only 1:1 text and replies only to accounts that wrote in the last
24 hours; the tools read an encrypted 30-day history and can send only to friends of the account
or chats that wrote in the last 24 hours, at most 20 tool messages an hour per account; at least
3 s between messages and at most 60 per hour; login data never stored in plain text; no published
port.

```bash
npm ci
npm test
```

Written from scratch for Eve; no code was copied from other Zalo bridges (ADR 0003).
