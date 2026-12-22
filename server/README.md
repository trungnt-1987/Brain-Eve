# Eve server

Python 3.12+ package `eve` (FastAPI modular monolith from milestone M1).

```bash
cd server
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
ruff check . && ruff format --check . && mypy && pytest
```

Module layout: see `docs/adr/0001-modular-monolith-va-cau-truc-repo.md`.

## Run locally

```bash
export EVE_DATA_DIR=./data          # core.db and one folder per Brain go here
eve keys init                       # writes ./keys/master.key (mode 600); back it up separately
eve db upgrade                      # Alembic migrations: core.db, then every Brain
eve owner create trung              # prints the TOTP secret once
eve serve                           # http://127.0.0.1:8000 (API docs at /api/docs with EVE_API_DOCS=true)
```

## Settings (`EVE_*` environment variables or `.env`)

| Variable | Default | Notes |
|---|---|---|
| `EVE_ENV` | `dev` | `dev`, `test`, `prod`. `prod` forces Secure cookies, forbids `*` hosts |
| `EVE_API_DOCS` | `false` | `true` serves the API reference (`/api/docs`) and the OpenAPI schema (`/api/openapi.json`) |
| `EVE_DATA_DIR` | `./data` | Holds `core.db` (account, sessions, audit, Brain list) and `brains/<id>/` (each Brain's `brain.db`, notes, logs), ADR 0012 |
| `EVE_DATABASE_URL` | `core.db` in data dir | URL of the shared core database (PostgreSQL planned for v0.3) |
| `EVE_MAX_BRAINS` | `10` | How many Brains the owner may have (1-100) |
| `EVE_BRAIN_MIN_FREE_MB` | `1024` | Free space the data disk keeps; creating a Brain or the one-time split of `eve.db` refuses below it |
| `EVE_BRAIN_IMPORT_MAX_MB` | `2048` | Largest Brain file "Nhập Brain" accepts; the unpacked notes may be at most 4 times this |
| `EVE_BRAIN_OPEN_ROOTS` | (empty) | Server folders whose subfolders "Mở thư mục" may open in place as a Brain's notes, comma separated. Empty = off |
| `EVE_MASTER_KEY_FILE` | `<data_dir>/../keys/master.key` | Fernet key file, mode 600 |
| `EVE_HOST`, `EVE_PORT` | `127.0.0.1`, `8000` | Bind address |
| `EVE_LOG_LEVEL`, `EVE_LOG_FORMAT` | `INFO`, `json` | `text` for local reading; secrets are redacted either way |
| `EVE_ALLOWED_HOSTS` | `localhost,127.0.0.1,::1` | Host allow-list (DNS rebinding). `*.example.com` wildcards allowed |
| `EVE_ALLOWED_ORIGINS` | Vite dev origins | Origins allowed to POST/PUT/DELETE and open WebSockets |
| `EVE_TRUSTED_PROXY_HEADER` | unset | e.g. `X-Real-IP`; only when Eve is reachable solely via that proxy |
| `EVE_COOKIE_SECURE` | true in prod | Must be true behind HTTPS |
| `EVE_SESSION_IDLE_MINUTES`, `EVE_SESSION_LOCK_MINUTES_DEFAULT` | `60`, `15` | Idle time before a session locks (owner picks 5-60 in Account; the first caps it) |
| `EVE_SESSION_QUICK_UNLOCK_DAYS`, `EVE_SESSION_ABSOLUTE_HOURS` | `7`, `12` | Session lifetime is the larger of the two; the PIN works for the days after a full sign-in (0 = PIN off) |
| `EVE_SESSION_MAX_PER_USER` | `5` | Devices signed in at once (locked ones count); one more sign-in ends the session signed in longest ago |
| `EVE_PIN_MAX_FAILURES`, `EVE_PIN_ACCOUNT_MAX_FAILURES` | `5`, `10` | Wrong PINs before the session ends / before the PIN is switched off |
| `EVE_LOGIN_MAX_FAILURES`, `EVE_LOGIN_ACCOUNT_MAX_FAILURES`, `EVE_LOGIN_LOCKOUT_MINUTES` | `5`, `50`, `15` | Per-IP lock, then whole-account lock; doubles each time, up to ×32 |
| `EVE_RATE_LIMIT_PER_MINUTE`, `EVE_LOGIN_RATE_LIMIT_PER_MINUTE` | `600`, `10` | Per client IP |

## Code map (M1)

| Module | Contents |
|---|---|
| `eve.core` | `config` (settings), `log` (JSON + redaction), `errors` (error envelope), `db` (SQLAlchemy), `migrate` |
| `eve.auth` | `passwords` (Argon2id), `totp` (RFC 6238), `throttle` (per-IP lockout), `service` (login, account lockout, sessions), `routes` (`/api/auth/*`) |
| `eve.security` | `vault` (Fernet master key), `secrets` (encrypted store), `audit`, `web` (Host/Origin/headers/rate limit) |
| `eve.migrations` | Alembic environment and versions |

Design decisions: [ADR 0004](../docs/adr/0004-xac-thuc-phien-va-bao-ve-web.md).
