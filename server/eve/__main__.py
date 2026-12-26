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
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from datetime import date, datetime
from typing import TYPE_CHECKING

from eve import __version__

if TYPE_CHECKING:
    from eve.auth.service import OwnerEnrollment
    from eve.backup.rclone import PushResult
    from eve.backup.service import BackupService
    from eve.core.config import Settings
    from eve.state import AppState, CoreState


def _settings() -> Settings:
    from eve.core.config import get_settings

    return get_settings()


def _core() -> CoreState:
    """Shared services with every Brain open (``eve db upgrade`` must have run)."""
    from eve.brains.manager import check_layout
    from eve.core.db import Database
    from eve.security.vault import Vault
    from eve.state import CoreState

    settings = _settings()
    check_layout(settings)
    db = Database(settings.resolved_database_url)
    core = CoreState.build(settings, db, Vault.from_file(settings.resolved_master_key_file))
    try:
        core.brains.open_all()
    except BaseException:
        core.brains.close()
        db.dispose()
        raise
    return core


@contextmanager
def _brain(brain_id: str | None = None) -> Iterator[AppState]:
    """One Brain's services: ``--brain ID``, else the default Brain. Closed afterwards."""
    core = _core()
    try:
        yield core.brains.get(brain_id) if brain_id else core.brains.default()
    finally:
        core.brains.close()
        core.db.dispose()


def _ask_line(prompt: str) -> str:
    """Ask for one visible line; without a terminal this ends with one clear line (RB-N03)."""
    try:
        return input(prompt)
    except EOFError:
        raise SystemExit("no terminal to type the answer on: give it on the command line") from None


def _ask_hidden(prompt: str, *, instead: str = "--password-stdin") -> str:
    """Ask on the terminal without echo. Without a terminal (``docker compose exec -T``, a
    pipe) this ends with one clear line instead of a traceback or a silent wait (QA1-006)."""
    import warnings

    try:
        with warnings.catch_warnings():
            # getpass warns right before it would read from a pipe with the echo on.
            warnings.simplefilter("error", getpass.GetPassWarning)
            return getpass.getpass(prompt)
    except (EOFError, getpass.GetPassWarning):
        raise SystemExit(
            "no terminal to type the password on: run the command in a terminal, or pipe the "
            f"value in with {instead}"
        ) from None


def _read_password(prompt: str) -> str:
    first = _ask_hidden(prompt)
    if first != _ask_hidden("Repeat: "):
        raise SystemExit("passwords do not match")
    return first


def _read_password_stdin() -> str:
    """One line from standard input (the installer pipes it, so it never shows in ``ps``)."""
    line = sys.stdin.readline()
    if not line:
        raise SystemExit("no password on standard input")
    return line.rstrip("\r\n")


def _print_enrollment(enrollment: OwnerEnrollment) -> None:
    print(f"User: {enrollment.username}")
    if not enrollment.totp_secret:
        print("Two-factor sign-in: off (turn it on in Cài đặt > Tài khoản và bảo mật).")
        return
    print("Add this account to your authenticator app (shown once, not stored in logs):")
    print(f"  Secret: {enrollment.totp_secret}")
    print(f"  URI:    {enrollment.provisioning_uri}")
    if enrollment.recovery_codes:
        print("Recovery codes, each works once if the phone is lost (shown once):")
        for code in enrollment.recovery_codes:
            print(f"  {code}")


#: Seconds an open answer or a download may still take once the server was told to stop. The
#: clean-up after it fits in the container's ``stop_grace_period`` (deploy/docker-compose.yml).
STOP_SECONDS = 5


def cmd_serve(args: argparse.Namespace) -> int:
    import socket

    import uvicorn

    from eve.brains.manager import check_layout
    from eve.brains.split import split_on_start

    settings = _settings()
    # A restore staged from the browser swaps the data in before anything opens it (A5).
    from eve.backup.restore import apply_pending

    apply_pending(settings)
    split_on_start(settings)  # once, on the first start after v0.0.x (ADR 0012)
    check_layout(settings)
    from eve.app import build_app
    from eve.chat.routes import max_frame

    application, state = build_app(settings)
    core = state.core

    class Server(uvicorn.Server):
        """Tells Eve first that it stops: a page left open would hold the server otherwise."""

        async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
            core.brains.ending()
            await super().shutdown(sockets)

    server = Server(
        uvicorn.Config(
            application,
            host=args.host or settings.host,
            port=args.port or settings.port,
            proxy_headers=False,
            server_header=False,
            log_config=None,
            timeout_graceful_shutdown=STOP_SECONDS,
            ws_max_size=max_frame(settings) * 4,
        )
    )
    with suppress(KeyboardInterrupt):
        server.run()
    return 0 if server.started else 3  # as uvicorn.run: 3 = could not start


def cmd_desktop(args: argparse.Namespace) -> int:
    """Eve for Windows (ADR 0029)."""
    from eve.desktop.start import run

    return run(args)


def _sqlite_exists(url: str) -> bool:
    from eve.backup.archive import sqlite_path

    path = sqlite_path(url)
    return path is None or path.exists()


def cmd_db(args: argparse.Namespace) -> int:
    """Migrations of the core database and of every Brain database (ADR 0012)."""
    from eve.brains.manager import check_layout
    from eve.core import migrate
    from eve.core.db import Database
    from eve.security.vault import Vault
    from eve.state import CoreState

    settings = _settings()
    url = settings.resolved_database_url
    legacy = settings.legacy_database_path
    if args.action == "current":
        if legacy.exists():
            revision = migrate.current(f"sqlite:///{legacy.as_posix()}")
            print(f"eve.db (v0.0.x, not split yet): {revision or '(empty database)'}")
        if not _sqlite_exists(url):
            if not legacy.exists():
                print("(empty database)")
            return 0
        core_revision = migrate.current(url)
        print(f"core: {core_revision or '(empty database)'}")
        if core_revision is None:
            return 0
        for brain_id, label, brain_url in _brain_urls(url):
            revision = migrate.current(brain_url) if _sqlite_exists(brain_url) else None
            print(f"{brain_id} {label}: {revision or '(missing)'}")
        return 0
    if args.action == "upgrade":
        from eve.brains.split import split_on_start

        split_on_start(settings)  # the container runs this first (server-entrypoint.sh)
    check_layout(settings)
    if args.action == "downgrade" and not args.revision:
        raise SystemExit("downgrade needs a revision and --core or --brain ID")
    if args.revision and not (args.core or args.brain):
        raise SystemExit("a revision needs --core or --brain ID (the two trees differ)")
    revision = args.revision or "head"
    run = migrate.upgrade if args.action == "upgrade" else migrate.downgrade
    if args.core:
        run(url, revision, tree="core")
    elif args.brain:
        found = {b: u for b, _, u in _brain_urls(url)}
        if args.brain not in found:
            raise SystemExit(f"no Brain {args.brain}; 'eve db current' lists them")
        run(found[args.brain], revision)
    else:  # upgrade everything to head: the core first, then every Brain
        migrate.upgrade(url, tree="core")
        core = CoreState.build(
            settings, Database(url), Vault.from_file(settings.resolved_master_key_file)
        )
        try:
            for brain_id, current in core.brains.upgrade_all():
                print(f"{brain_id}: {current}")
        finally:
            core.db.dispose()
    print(f"database {args.action} done")
    return 0


def _brain_urls(core_url: str) -> list[tuple[str, str, str]]:
    """(id, label, database URL) of every Brain in the core database's list."""
    from eve.brains.layout import brain_paths
    from eve.brains.registry import BrainRegistry
    from eve.core.db import Database
    from eve.security.audit import AuditLog

    settings = _settings()
    db = Database(core_url)
    try:
        infos = BrainRegistry(db, AuditLog(db), max_brains=settings.max_brains).listing()
        return [(i.id, i.label, brain_paths(settings, i.id, i.vault_dir).db_url) for i in infos]
    finally:
        db.dispose()


def cmd_keys(args: argparse.Namespace) -> int:
    """Master key and per-Brain keys (ADR 0012): create, rotate and re-encrypt."""
    from eve.security import vault

    path = _settings().resolved_master_key_file
    if args.action == "init":
        vault.init_master_key(path)
        print(f"master key written to {path}")
        print("Back this file up separately from the data folder; see docs/security.")
        return 0
    core = _core()
    try:
        if args.brain or args.all:
            states = core.brains.all() if args.all else [core.brains.get(args.brain)]
            for state in states:
                print(f"{state.brain_id}: {_rotate_brain(state)}")
        if not args.brain:
            print(f"core: {_rotate_core(core)}")
    finally:
        core.brains.close()
        core.db.dispose()
    return 0


def _rotate_core(core: CoreState) -> str:
    """New master key; secrets and TOTP re-encrypted; old keys dropped once that succeeded."""
    from eve.improvement.blobs import rotate_all
    from eve.security import vault
    from eve.security.columns import CORE_ENCRYPTED, reencrypt

    path = core.settings.resolved_master_key_file
    count = vault.add_rotation_key(path)
    fresh = vault.Vault.from_file(path)
    done = reencrypt(core.db, CORE_ENCRYPTED, fresh.rotate)
    # Version files of "Cải tiến có kiểm chứng" (5H) use the master key, like ma_nguon-mau.
    done["improvement files"] = rotate_all(core.settings.data_dir / "improvement", fresh.rotate)
    core.audit.record("keys.rotate", "success", actor="cli", details=done)
    vault.drop_old_keys(path)
    return f"{count} keys -> 1, re-encrypted {_counts(done)}"


def _rotate_brain(state: AppState) -> str:
    """The same for one Brain's own key and its encrypted columns."""
    from eve.security import vault
    from eve.security.columns import BRAIN_ENCRYPTED, reencrypt

    path = state.paths.key_file
    count = vault.add_rotation_key(path)
    fresh = vault.Vault.from_file(path)
    done = reencrypt(state.db, BRAIN_ENCRYPTED, fresh.rotate)
    state.audit.record("keys.rotate", "success", actor="cli", details=done)
    vault.drop_old_keys(path)
    return f"{count} keys -> 1, re-encrypted {_counts(done)}"


def _counts(done: dict[str, int]) -> str:
    return ", ".join(f"{n} {name}" for name, n in done.items())


def cmd_owner(args: argparse.Namespace) -> int:
    with _brain() as state:  # the account is shared by every Brain
        _owner_action(state, args)
    return 0


def _owner_action(state: AppState, args: argparse.Namespace) -> None:
    if args.action == "create":
        username = args.username or _ask_line("Username: ")
        password = (
            _read_password_stdin()
            if args.password_stdin
            else _read_password("Password (12+ chars): ")
        )
        enrollment = state.auth.create_owner(
            username,
            password,
            two_factor=args.two_factor,
            generated=args.generated,
            actor="installer" if args.generated or args.password_stdin else "cli",
        )
        _print_enrollment(enrollment)
    elif args.action == "exists":
        # For the installer: exit 0 when an owner exists, 3 when not (nothing is changed).
        if not state.auth.has_owner():
            print("no owner account")
            raise SystemExit(3)
        print("owner account exists")
    elif args.action == "setup-code":
        from eve.auth.setup_code import OwnerSetup

        if state.auth.has_owner():
            raise SystemExit("an owner account already exists: no setup code is needed")
        code, expires = OwnerSetup(state.settings.data_dir).issue()
        print(f"Setup code: {code}")
        print(f"Valid until {expires:%Y-%m-%d %H:%M} UTC, once. Any earlier code no longer works.")
        print("Open Eve in a browser and choose 'Thiết lập lần đầu' (first setup).")
    elif args.action == "reset-password":
        password = (
            _read_password_stdin() if args.password_stdin else _read_password("New password: ")
        )
        state.auth.reset_password(args.username, password)
        print("password changed; all sessions ended")
    elif args.action == "reset-totp":
        if args.off:
            state.auth.remove_totp(args.username)
            print("two-factor sign-in is off; all sessions ended")
        else:
            _print_enrollment(state.auth.reset_totp(args.username))
    elif args.action == "unlock":
        state.auth.unlock(args.username)
        print("account unlocked")


def cmd_secret(args: argparse.Namespace) -> int:
    """Manage encrypted secrets such as provider API keys. Values are typed, never echoed.

    Server-wide secrets (provider keys, push, web search) go to the core store; the others to
    the Brain given with ``--brain`` (else the default Brain).
    """
    with _brain(args.brain) as state:
        if args.action == "list":
            for name in state.secrets.names():
                print(name)
        elif args.action == "set":
            if args.stdin:
                # For setup scripts (deploy/zalo-personal-setup.sh): the value comes on a pipe,
                # never on the command line where ``ps`` and shell history would see it.
                value = sys.stdin.readline().strip()
            else:
                value = _ask_hidden(f"Value for {args.name} (hidden): ", instead="--stdin").strip()
            if not value:
                print("empty value, nothing saved", file=sys.stderr)
                return 1
            # The same checks as the web: one bot serves one Brain and one job (v0.1.1 review).
            state.channels.check_secret(args.name, value)
            state.secrets.set(args.name, value, actor="cli")
            print(f"secret {args.name} saved")
        else:
            state.secrets.delete(args.name, actor="cli")
            print(f"secret {args.name} deleted")
    return 0


def cmd_channel(args: argparse.Namespace) -> int:
    """Messaging channels: status, switch, pairing, webhook registration."""
    import asyncio

    with _brain(args.brain) as state:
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
                print(
                    "WARNING: not yet official Zalo API. Use a secondary account; it can be locked."
                )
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
            if view.polling:
                print(f"{name}: fetches its messages itself (long polling), no webhook needed")
            else:
                print(f"{name}: webhook registered at {view.webhook_url}")
        else:  # url
            view = channels.get(name)
            print(view.webhook_url or view.webhook_path)
    return 0


def cmd_brain(args: argparse.Namespace) -> int:
    """One Brain's notes folder (``--brain ID``, else the default Brain)."""
    with _brain(args.brain) as state:
        return _vault_action(state, args)


def _vault_action(state: AppState, args: argparse.Namespace) -> int:
    store = state.brain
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
    if settings.legacy_database_path.exists():
        # Before the split there is no core audit trail yet (eve.db has the old audit table);
        # the split itself takes and records a backup (ADR 0012 section 7).
        return BackupService(settings)
    core_db = Database(settings.resolved_database_url)
    return BackupService(settings, AuditLog(core_db), core_db=core_db)


def cmd_backup(args: argparse.Namespace) -> int:
    import tarfile

    try:
        return _backup_action(args)
    except (EOFError, tarfile.TarError) as exc:
        # A cut-off or damaged archive: one line, like a missing file (RB-N01).
        print(f"FAILED: cannot read the backup archive ({exc})", file=sys.stderr)
        return 2


def _backup_action(args: argparse.Namespace) -> int:
    from pathlib import Path

    from eve.backup import archive

    settings = _settings()
    if args.action == "create":
        service = _backup_service()
        # Same lock as the Backup screen: one job at a time (round 6, E3).
        with service.lock():
            backup, removed = service.create()
            print(
                f"created {backup.path} ({backup.size} bytes); pruned {len(removed)} old archive(s)"
            )
            if args.push:
                return _print_push(service)
        return 0
    if args.action == "push":
        service = _backup_service()
        with service.lock():
            return _print_push(service)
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
        service = _backup_service()
        with service.lock():
            result = service.restore_test(Path(args.file) if args.file else None)
        print(f"{'OK' if result.ok else 'FAILED'}: {result.archive}")
        for line in result.checks:
            print(f"  + {line}")
        for line in result.errors:
            print(f"  - {line}")
        return 0 if result.ok else 2
    if args.action == "apply-restore":
        # The container entrypoint runs this before migrations (v0.0.3 A5).
        from eve.backup.restore import apply_pending

        applied = apply_pending(settings)
        if applied:
            print(f"restore applied: {applied}")
        return 0
    # restore: extract only; swapping folders is a manual, documented step
    if not args.file or not args.target:
        raise SystemExit("usage: eve backup restore FILE TARGET_DIR")
    archive.extract_backup(Path(args.file), Path(args.target))
    print(f"extracted to {args.target}; follow docs/ops/sao-luu-khoi-phuc.md to switch over")
    return 0


def _print_push(service: BackupService) -> int:
    """Push to the remotes set in ``.env`` and to the clouds connected on the Backup screen
    (v0.0.3 A5), so ``eve-backup.timer`` keeps working for both."""
    from eve.core.errors import ConfigurationError

    results = service.push() if service.settings.backup_targets else []
    clouds = _cloud_push(service)
    if not results and clouds is None:
        raise ConfigurationError(
            "no backup remote configured: set EVE_BACKUP_PRIMARY_REMOTE"
            " (and optionally EVE_BACKUP_STANDBY_REMOTE), or connect a cloud on the Backup screen"
        )
    results += clouds or []
    for result in results:
        role = f" ({result.role})" if result.role else ""
        print(f"{'OK' if result.ok else 'FAILED'} {result.remote}{role}: {result.message}")
        for detail in result.details:
            print(f"  {detail.strip()}")
    return 0 if all(r.ok for r in results) else 2


def _cloud_push(service: BackupService) -> list[PushResult] | None:
    """Results of the clouds connected on the Backup screen, ``None`` when there are none."""
    settings = service.settings
    if settings.legacy_database_path.exists():
        return None
    core = _core()
    try:
        if not core.cloud.connected():
            return None
        return core.cloud.push(
            service.backup_dir, keep_days=settings.backup_remote_keep_days, actor="cli"
        )
    finally:
        core.brains.close()
        core.db.dispose()


def _json_text(value: object) -> str:
    """Times as ISO 8601, anything else JSON does not know as its text."""
    return value.isoformat() if isinstance(value, datetime | date) else str(value)


def cmd_learn(args: argparse.Namespace) -> int:
    """Self-learning maintenance: status, one sweep now, evidence retention."""
    import asyncio
    import json

    with _brain(args.brain) as state:
        if args.action == "status":
            # The status holds times (``last_run_at`` once Eve has learned): written as text.
            status = state.learning.status()
            print(json.dumps(status, indent=2, ensure_ascii=False, default=_json_text))
        elif args.action == "sweep":
            for result in asyncio.run(state.learning.sweep()):
                print(f"{result.conversation_id}  {result.status}  wrote {len(result.written)}")
        else:
            print(f"pruned {state.learning.evidence.prune()} evidence row(s)")
    return 0


def cmd_brains(args: argparse.Namespace) -> int:
    """List the Brains (ADR 0012)."""
    with _brain() as state:
        for info in state.core.brains.infos():
            flags = [f for f, on in (("default", info.is_default), ("paused", info.paused)) if on]
            print(f"{info.id}  {info.label}{'  (' + ', '.join(flags) + ')' if flags else ''}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Argument parser for all commands."""
    parser = argparse.ArgumentParser(prog="eve", description="Eve")
    parser.add_argument("--version", action="version", version=f"eve {__version__}")
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="run the web server")
    serve.add_argument("--host")
    serve.add_argument("--port", type=int)
    serve.set_defaults(func=cmd_serve)

    desktop = sub.add_parser("desktop", help="Eve for Windows: started by its window only")
    desktop.add_argument("--home", required=True)
    desktop.add_argument("--app", required=True)
    desktop.add_argument("--port", type=int, required=True)
    desktop.add_argument("--restore-latest", action="store_true")
    desktop.set_defaults(func=cmd_desktop)

    db = sub.add_parser("db", help="database migrations")
    db.add_argument("action", choices=["current", "upgrade", "downgrade"])
    db.add_argument("revision", nargs="?")
    where = db.add_mutually_exclusive_group()
    where.add_argument("--core", action="store_true", help="only the core database")
    where.add_argument("--brain", metavar="ID", help="only this Brain's database")
    db.set_defaults(func=cmd_db)

    keys = sub.add_parser("keys", help="master key and per-Brain keys")
    keys.add_argument("action", choices=["init", "rotate"])
    which = keys.add_mutually_exclusive_group()
    which.add_argument("--brain", metavar="ID", help="rotate this Brain's key only")
    which.add_argument("--all", action="store_true", help="rotate the master key and every Brain")
    keys.set_defaults(func=cmd_keys)

    brains = sub.add_parser("brains", help="the list of Brains")
    brains.add_argument("action", choices=["list"])
    brains.set_defaults(func=cmd_brains)

    owner = sub.add_parser("owner", help="owner account management")
    owner.add_argument(
        "action",
        choices=["create", "exists", "setup-code", "reset-password", "reset-totp", "unlock"],
    )
    owner.add_argument("username", nargs="?")
    owner.add_argument(
        "--password-stdin",
        action="store_true",
        help="create, reset-password: read the password from one line of standard input",
    )
    owner.add_argument(
        "--2fa",
        dest="two_factor",
        action="store_true",
        help="create: also turn two-factor sign-in on (default off, can be turned on later)",
    )
    owner.add_argument(
        "--generated",
        action="store_true",
        help="create: the password was generated and shown once; suggest changing it",
    )
    owner.add_argument(
        "--off", action="store_true", help="reset-totp: turn two-factor sign-in off instead"
    )
    owner.set_defaults(func=cmd_owner)

    secret = sub.add_parser("secret", help="encrypted secrets (provider API keys, tokens)")
    secret.add_argument("action", choices=["list", "set", "delete"])
    secret.add_argument("name", nargs="?")
    secret.add_argument("--brain", metavar="ID", help="Brain for Brain secrets (default Brain)")
    secret.add_argument(
        "--stdin", action="store_true", help="set: read the value from the first line of stdin"
    )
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
    channel.add_argument("--brain", metavar="ID", help="the Brain the channel belongs to")
    channel.set_defaults(func=cmd_channel)
    brain = sub.add_parser("brain", help="Second Brain vault")
    brain.add_argument("action", choices=["init", "history"])
    brain.add_argument("--limit", type=int, default=20)
    brain.add_argument("--brain", metavar="ID", help="which Brain (default Brain)")
    brain.set_defaults(func=cmd_brain)

    backup = sub.add_parser("backup", help="backup, push to remotes, restore test")
    backup.add_argument(
        "action",
        choices=["create", "push", "list", "verify", "restore-test", "restore", "apply-restore"],
    )
    backup.add_argument("file", nargs="?")
    backup.add_argument("target", nargs="?")
    backup.add_argument("--push", action="store_true", help="push to remotes after create")
    backup.set_defaults(func=cmd_backup)

    learn = sub.add_parser("learn", help="self-learning: status, sweep now, prune evidence")
    learn.add_argument("action", choices=["status", "sweep", "prune"])
    learn.add_argument("--brain", metavar="ID", help="which Brain (default Brain)")
    learn.set_defaults(func=cmd_learn)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments and run the requested command."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    if (
        args.command == "owner"
        and args.action not in ("create", "exists", "setup-code")
        and not args.username
    ):
        parser.error("username is required")
    if args.command == "secret" and args.action != "list" and not args.name:
        parser.error("secret name is required")
    if args.command == "backup" and args.action == "verify" and not args.file:
        parser.error("verify needs an archive file")
    if args.command == "channel" and args.action != "list" and not args.channel:
        from eve.channels.service import CHANNELS

        parser.error("channel id is required (" + ", ".join(c.id for c in CHANNELS) + ")")
    from eve.brains.manager import LegacyLayoutError
    from eve.core.errors import EveError

    try:
        result: int = args.func(args)
    except LegacyLayoutError as exc:
        print(f"error: {exc.message}", file=sys.stderr)
        return 78  # EX_CONFIG, like a missing master key: the container stops with the hint
    except EveError as exc:
        print(f"error: {exc.message}", file=sys.stderr)
        return 1
    return result


if __name__ == "__main__":
    sys.exit(main())
