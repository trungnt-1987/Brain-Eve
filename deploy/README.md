# Deployment

| Path | Purpose | Task |
|---|---|---|
| `docker-compose.yml` | Eve stack: `eve-server` (internal only) + `eve-web` (nginx, port 8080) | EVE-016 |
| `.env.example` | Settings template; copy to `.env` (never commit `.env`) | EVE-016 |
| `docker/` | Server entrypoint and nginx config | EVE-016 |
| `systemd/` | `eve-compose.service` (Compose at boot), `eve-server.service` (venv, no Docker) | EVE-016 |
| `systemd/eve-backup.*` | Daily backup + push to rclone crypt remotes (host timer) | EVE-034/035 |
| `systemd/eve-restore-test.*` | Monthly restore test of the newest archive | EVE-036 |
| `systemd/eve-updater-check.*`, `updater/` | Host updater, check step: daily 03:00 and on "Kiểm tra lại" (ADR 0013, [docs/ops/trinh-cap-nhat.md](../docs/ops/trinh-cap-nhat.md)) | M9 PR11a |
| `systemd/eve-updater-apply.*` | Host updater, apply step (root): "Cập nhật ngay" and "Quay lại bản trước", backups, health check, automatic revert (ADR 0013 section 9, docs/ops/trinh-cap-nhat.md section 7). Both steps run the root-owned copy in `/usr/local/lib/eve-updater` | M9 PR11b |
| `rclone/rclone.conf.example` | Crypt remotes for Synology (SFTP/WebDAV), Google Drive, OneDrive, Dropbox | EVE-035 |
| cloudflared samples | Added in EVE-052 (M7) | |

Step-by-step guide (Vietnamese): [docs/deploy/huong-dan-trien-khai.md](../docs/deploy/huong-dan-trien-khai.md).
Runtime data goes to `deploy/volumes/` (git-ignored): `data/`, `keys/` and `backups/` are separate so that
the master key can be backed up apart from the database.
