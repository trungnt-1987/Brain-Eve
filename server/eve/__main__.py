# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Command line entry point: ``eve`` / ``python -m eve``.

Commands that touch accounts or keys run on the server itself (SSH or ``docker compose
exec``), never over the web, so a fresh install cannot be taken over from the network.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Sequence
from typing import TYPE_CHECKING

from eve import __version__

if TYPE_CHECKING:
    from eve.auth.service import OwnerEnrollment
    from eve.backup.service import BackupService
    from eve.core.config import Settings
    from eve.state import AppState


def _settings() -> Settings:
    from eve.core.config import get_settings

    return get_settings()


def _services() -> AppState:
    from eve.core.db import Database
    from eve.security.vault import Vault
    from eve.state import AppState

    settings = _settings()
    db = Database(settings.resolved_database_url)
    return AppState.build(settings, db, Vault.from_file(settings.resolved_master_key_file))


def _read_password(prompt: str) -> str:
    first = getpass.getpass(prompt)
    if first != getpass.getpass("Repeat: "):
        raise SystemExit("passwords do not match")
    return first


def _print_enrollment(enrollment: OwnerEnrollment) -> None:
    print(f"User: {enrollment.username}")
    print("Add this account to your authenticator app (shown once, not stored in logs):")
    print(f"  Secret: {enrollment.totp_secret}")
    print(f"  URI:    {enrollment.provisioning_uri}")


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    settings = _settings()
    uvicorn.run(
        "eve.app:create_app",
        factory=True,
        host=args.host or settings.host,
        port=args.port or settings.port,
        proxy_headers=False,
        server_header=False,
        log_config=None,
    )
    return 0


def cmd_db(args: argparse.Namespace) -> int:
    from eve.core import migrate

    url = _settings().resolved_database_url
    if args.action == "current":
        print(migrate.current(url) or "(empty database)")
        return 0
    if args.action == "upgrade":
        migrate.upgrade(url, args.revision or "head")
    else:
        if not args.revision:
            raise SystemExit("downgrade needs a revision, e.g. 'eve db downgrade -1'")
        migrate.downgrade(url, args.revision)
    print(f"database {args.action} done")
    return 0


def cmd_keys(args: argparse.Namespace) -> int:
    from eve.security import vault

    path = _settings().resolved_master_key_file
    if args.action == "init":
        vault.init_master_key(path)
        print(f"master key written to {path}")
        print("Back this file up separately from the data folder; see docs/security.")
        return 0
    count = vault.add_rotation_key(path)
    state = _services()
    try:
        secrets_done = state.secrets.reencrypt_all(actor="cli")
        totp_done = state.auth.reencrypt_totp()
    finally:
        state.db.dispose()
    vault.drop_old_keys(path)
    print(f"rotated: {count} keys -> 1, re-encrypted {secrets_done} secrets, {totp_done} TOTP")
    return 0


def cmd_owner(args: argparse.Namespace) -> int:
    state = _services()
    try:
        _owner_action(state, args)
    finally:
        state.db.dispose()
    return 0


def _owner_action(state: AppState, args: argparse.Namespace) -> None:
    if args.action == "create":
        username = args.username or input("Username: ")
        enrollment = state.auth.create_owner(username, _read_password("Password (12+ chars): "))
        _print_enrollment(enrollment)
    elif args.action == "reset-password":
        state.auth.reset_password(args.username, _read_password("New password: "))
        print("password changed; all sessions ended")
    elif args.action == "reset-totp":
        _print_enrollment(state.auth.reset_totp(args.username))
    elif args.action == "unlock":
        state.auth.unlock(args.username)
        print("account unlocked")


def cmd_secret(args: argparse.Namespace) -> int:
    """Manage encrypted secrets such as engine API keys. Values are typed, never echoed."""
    state = _services()
    try:
        if args.action == "list":
            for name in state.secrets.names():
                print(name)
        elif args.action == "set":
            value = getpass.getpass(f"Value for {args.name} (hidden): ").strip()
            state.secrets.set(args.name, value, actor="cli")
            print(f"secret {args.name} saved")
        else:
            state.secrets.delete(args.name, actor="cli")
            print(f"secret {args.name} deleted")
    finally:
        state.db.dispose()
    return 0


def cmd_channel(args: argparse.Namespace) -> int:
    """Messaging channels: status, switch, pairing, webhook registration."""
    import asyncio

    state = _services()
    try:
        channels = state.channels
        if args.action == "list":
            for view in channels.all():
                status = "on" if view.enabled else "off"
                if not view.available:
                    status = "off (config)"
                owner = view.owner_label or ("bound" if view.owner_bound else "-")
                print(f"{view.id:<14} {status:<14} owner={owner}")
                if view.missing_secrets:
                    print(f"{'':<14} missing: {', '.join(view.missing_secrets)}")
            return 0
        name = args.channel
        if args.action in {"enable", "disable"}:
            view = channels.set_enabled(
                name, args.action == "enable", actor="cli", accept_risk=args.accept_risk
            )
            if view.id == "zalo_personal" and view.enabled:
                print("WARNING: unofficial Zalo API. Use a secondary account; it can be locked.")
            print(f"{view.id}: {'on' if view.enabled else 'off'}")
        elif args.action == "pair":
            code = channels.start_pairing(name, actor="cli")
            print(f"Send this to the {name} bot within 10 minutes:  /pair {code.code}")
        elif args.action == "unpair":
            channels.unpair(name, actor="cli")
            print(f"{name}: owner account forgotten")
        elif args.action == "rotate-path":
            view = channels.rotate_path(name, actor="cli")
            print(f"{name}: new webhook path {view.webhook_path} (register the webhook again)")
        elif args.action in {"login", "logout"}:
            call = channels.login if args.action == "login" else channels.logout
            asyncio.run(call(name, actor="cli"))
            if args.action == "login":
                print(f"{name}: login started; scan the QR code in the web UI (Kênh)")
            else:
                print(f"{name}: logged out, stored login data deleted")
        elif args.action == "webhook":
            view = asyncio.run(channels.register_webhook(name, actor="cli"))
            print(f"{name}: webhook registered at {view.webhook_url}")
        else:  # url
            view = channels.get(name)
            print(view.webhook_url or view.webhook_path)
    finally:
        state.db.dispose()
    return 0


def cmd_brain(args: argparse.Namespace) -> int:
    from eve.brain.store import BrainStore

    store = BrainStore(_settings().resolved_brain_dir)
    if args.action == "init":
        changed = store.init()
        print(f"vault {'initialised' if changed else 'already set up'} at {store.root}")
    else:
        for commit in store.history(limit=args.limit):
            print(f"{commit.sha[:10]}  {commit.date}  {commit.message}")
    return 0


def _backup_service() -> BackupService:
    from eve.backup.service import BackupService
    from eve.core.db import Database
    from eve.security.audit import AuditLog

    settings = _settings()
    return BackupService(settings, AuditLog(Database(settings.resolved_database_url)))


def cmd_backup(args: argparse.Namespace) -> int:
    from pathlib import Path

    from eve.backup import archive

    settings = _settings()
    if args.action == "create":
        service = _backup_service()
        backup, removed = service.create()
        print(f"created {backup.path} ({backup.size} bytes); pruned {len(removed)} old archive(s)")
        if args.push:
            return _print_push(service)
        return 0
    if args.action == "push":
        return _print_push(_backup_service())
    if args.action == "list":
        for item in archive.list_backups(settings.resolved_backup_dir):
            print(f"{item.path.name}  {item.size:>12}  {item.created.isoformat()}")
        return 0
    if args.action == "verify":
        report = archive.verify_backup(Path(args.file))
        print(f"{'OK' if report.ok else 'FAILED'}: {report.files} files checked")
        for error in report.errors:
            print(f"  - {error}")
        return 0 if report.ok else 2
    if args.action == "restore-test":
        result = _backup_service().restore_test(Path(args.file) if args.file else None)
        print(f"{'OK' if result.ok else 'FAILED'}: {result.archive}")
        for line in result.checks:
            print(f"  + {line}")
        for line in result.errors:
            print(f"  - {line}")
        return 0 if result.ok else 2
    # restore: extract only; swapping folders is a manual, documented step
    if not args.file or not args.target:
        raise SystemExit("usage: eve backup restore FILE TARGET_DIR")
    archive.extract_backup(Path(args.file), Path(args.target))
    print(f"extracted to {args.target}; follow docs/ops/sao-luu-khoi-phuc.md to switch over")
    return 0


def _print_push(service: BackupService) -> int:
    results = service.push()
    for result in results:
        print(f"{'OK' if result.ok else 'FAILED'} {result.remote}: {result.message}")
        for detail in result.details:
            print(f"  {detail.strip()}")
    return 0 if all(r.ok for r in results) else 2


def cmd_learn(args: argparse.Namespace) -> int:
    """Self-learning maintenance: status, one sweep now, evidence retention."""
    import asyncio
    import json

    state = _services()
    try:
        if args.action == "status":
            print(json.dumps(state.learning.status(), indent=2, ensure_ascii=False))
        elif args.action == "sweep":
            for result in asyncio.run(state.learning.sweep()):
                print(f"{result.conversation_id}  {result.status}  wrote {len(result.written)}")
        else:
            print(f"pruned {state.learning.evidence.prune()} evidence row(s)")
    finally:
        state.db.dispose()
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Argument parser for all commands."""
    parser = argparse.ArgumentParser(prog="eve", description="Eve One")
    parser.add_argument("--version", action="version", version=f"eve {__version__}")
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="run the web server")
    serve.add_argument("--host")
    serve.add_argument("--port", type=int)
    serve.set_defaults(func=cmd_serve)

    db = sub.add_parser("db", help="database migrations")
    db.add_argument("action", choices=["current", "upgrade", "downgrade"])
    db.add_argument("revision", nargs="?")
    db.set_defaults(func=cmd_db)

    keys = sub.add_parser("keys", help="master key management")
    keys.add_argument("action", choices=["init", "rotate"])
    keys.set_defaults(func=cmd_keys)

    owner = sub.add_parser("owner", help="owner account management")
    owner.add_argument("action", choices=["create", "reset-password", "reset-totp", "unlock"])
    owner.add_argument("username", nargs="?")
    owner.set_defaults(func=cmd_owner)

    secret = sub.add_parser("secret", help="encrypted secrets (engine API keys, tokens)")
    secret.add_argument("action", choices=["list", "set", "delete"])
    secret.add_argument("name", nargs="?")
    secret.set_defaults(func=cmd_secret)

    channel = sub.add_parser("channel", help="messaging channels (Telegram, Zalo, Messenger)")
    channel.add_argument(
        "action",
        choices=[
            "list",
            "enable",
            "disable",
            "pair",
            "unpair",
            "webhook",
            "url",
            "rotate-path",
            "login",
            "logout",
        ],
    )
    channel.add_argument("channel", nargs="?")
    channel.add_argument(
        "--accept-risk",
        action="store_true",
        help="Zalo personal: I understand the account can be locked",
    )
    channel.set_defaults(func=cmd_channel)
    brain = sub.add_parser("brain", help="Second Brain vault")
    brain.add_argument("action", choices=["init", "history"])
    brain.add_argument("--limit", type=int, default=20)
    brain.set_defaults(func=cmd_brain)

    backup = sub.add_parser("backup", help="backup, push to remotes, restore test")
    backup.add_argument(
        "action", choices=["create", "push", "list", "verify", "restore-test", "restore"]
    )
    backup.add_argument("file", nargs="?")
    backup.add_argument("target", nargs="?")
    backup.add_argument("--push", action="store_true", help="push to remotes after create")
    backup.set_defaults(func=cmd_backup)

    learn = sub.add_parser("learn", help="self-learning: status, sweep now, prune evidence")
    learn.add_argument("action", choices=["status", "sweep", "prune"])
    learn.set_defaults(func=cmd_learn)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments and run the requested command."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    if args.command == "owner" and args.action != "create" and not args.username:
        parser.error("username is required")
    if args.command == "secret" and args.action != "list" and not args.name:
        parser.error("secret name is required")
    if args.command == "backup" and args.action == "verify" and not args.file:
        parser.error("verify needs an archive file")
    if args.command == "channel" and args.action != "list" and not args.channel:
        from eve.channels.service import CHANNELS

        parser.error("channel id is required (" + ", ".join(c.id for c in CHANNELS) + ")")
    from eve.core.errors import EveError

    try:
        result: int = args.func(args)
    except EveError as exc:
        print(f"error: {exc.message}", file=sys.stderr)
        return 1
    return result


if __name__ == "__main__":
    sys.exit(main())
