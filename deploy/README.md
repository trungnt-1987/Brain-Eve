# Deployment

| Path | Purpose | Task |
|---|---|---|
| `docker-compose.yml` | Eve stack: `eve-server` (internal only) + `eve-web` (nginx, port 8080) | EVE-016 |
| `.env.example` | Settings template; copy to `.env` (never commit `.env`) | EVE-016 |
| `docker/` | Server entrypoint and nginx config | EVE-016 |
| `systemd/` | `eve-compose.service` (Compose at boot), `eve-server.service` (venv, no Docker) | EVE-016 |
| cloudflared, rclone samples | Added in EVE-034/035 (M4) and EVE-052 (M7) | |

Step-by-step guide (Vietnamese): [docs/deploy/huong-dan-trien-khai.md](../docs/deploy/huong-dan-trien-khai.md).
Runtime data goes to `deploy/volumes/` (git-ignored): `data/` and `keys/` are separate so that
the master key can be backed up apart from the database.
