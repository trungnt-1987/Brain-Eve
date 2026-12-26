# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""v0.0.3 A5: one-click cloud backup (device sign-in, recovery key, rclone runs, schedule) and
restoring from the browser."""

from __future__ import annotations

import asyncio
import base64
import configparser
import contextlib
import errno
import json
import os
import shutil
import signal
import subprocess
import threading
import time
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.auth.models import User
from eve.auth.setup_code import OwnerSetup
from eve.backup import cloud as cloud_mod
from eve.backup import cloud_routes, restore, setup_restore
from eve.backup.cloud import CloudBackup, CloudError, normalize_code, obscure, reveal, show_code
from eve.core.config import Settings
from eve.security.models import AuditEvent
from eve.state import AppState
from tests.conftest import PASSWORD, current_code, login


# ------------------------------------------------------------------------------- fakes
class FakeHttp:
    def __init__(self) -> None:
        self.polls = 0
        self.calls: list[tuple[str, str, dict[str, Any] | None]] = []
        self.created = 0
        #: What the token endpoint answers a refresh_token request (the push preflight).
        self.refresh_reply: tuple[int, dict[str, Any]] = (200, {"access_token": "at-9"})
        self.refreshes: list[dict[str, str]] = []

    def post(self, url: str, data: dict[str, str]) -> tuple[int, dict[str, Any]]:
        if url.endswith("/device/code") or url.endswith("/devicecode"):
            return 200, {
                "device_code": "dev-123",
                "user_code": "ABCD-EFGH",
                "verification_url": "https://www.google.com/device",
                "verification_uri": "https://microsoft.com/devicelogin",
                "expires_in": 600,
                "interval": 0.01,
            }
        if data["grant_type"] == "refresh_token":
            self.refreshes.append(data)
            return self.refresh_reply
        assert data["grant_type"] == cloud_mod.DEVICE_GRANT
        self.polls += 1
        if self.polls == 1:
            return 400, {"error": "authorization_pending"}
        payload = base64.urlsafe_b64encode(json.dumps({"email": "me@example.com"}).encode())
        return 200, {
            "access_token": "at-1",
            "refresh_token": "rt-1",
            "expires_in": 3600,
            "id_token": f"x.{payload.decode().rstrip('=')}.y",
        }

    def call(
        self, method: str, url: str, token: str, body: dict[str, Any] | None = None
    ) -> tuple[int, dict[str, Any]]:
        self.calls.append((method, url, body))
        if "orderBy=" in url:
            return 200, {"files": [{"id": "FOLDER9", "name": "Eve Brain Backup"}]}
        if "approot" in url:
            return 200, {
                "id": "APPROOT1",
                "name": "Eve Brain",
                "webUrl": "https://onedrive.live.com/?id=APPROOT1",
                "parentReference": {"driveId": "DRIVE1", "driveType": "personal"},
            }
        if method == "POST":
            self.created += 1
            return 200, {"id": f"FOLDER{self.created}"}
        return 200, {"id": "FOLDER1", "trashed": False}


class FakeRclone:
    """Answers the rclone commands Eve runs and remembers them."""

    def __init__(self) -> None:
        self.commands: list[list[str]] = []
        self.configs: list[str] = []
        self.fail: str = ""
        self.refresh = False
        #: ``copyto`` copies this file (a restore download).
        self.source: Path | None = None

    def __call__(self, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        argv = list(args)
        self.commands.append(argv)
        config = Path(argv[argv.index("--config") + 1])
        self.configs.append(config.read_text(encoding="utf-8"))
        verb = argv[3]
        out, code, err = "", 0, ""
        if verb == "listremotes":
            parser = configparser.ConfigParser(interpolation=None)
            parser.read(config)
            out = "".join(f"{s}: {parser[s]['type']}\n" for s in parser.sections())
        elif verb == "copyto" and self.source is not None:
            shutil.copyfile(self.source, argv[-3])
        elif verb == "copy" and self.fail:
            code, err = 1, self.fail
        elif verb == "lsjson":
            out = json.dumps(
                [
                    {"Name": "eve-backup-20261201T010000Z.tar.gz", "Size": 10, "ModTime": "x"},
                    {"Name": "../../etc/passwd", "Size": 1},
                ]
            )
        if self.refresh and verb == "copy":
            parser = configparser.ConfigParser(interpolation=None)
            parser.read(config)
            parser["eve-gdrive"]["token"] = '{"access_token": "at-2", "refresh_token": "rt-1"}'
            with config.open("w") as handle:
                parser.write(handle)
        return subprocess.CompletedProcess(argv, code, out, err)


@pytest.fixture
def cloud_settings(settings: Settings) -> Settings:
    return settings.model_copy(
        update={
            "cloud_google_client_id": "gid.apps.googleusercontent.com",
            "cloud_google_client_secret": "gsecret",
            "cloud_microsoft_client_id": "00000000-0000-0000-0000-000000000000",
        }
    )


@pytest.fixture
def service(state: AppState, cloud_settings: Settings) -> tuple[CloudBackup, FakeHttp, FakeRclone]:
    http, runner = FakeHttp(), FakeRclone()
    core = state.core
    svc = CloudBackup(cloud_settings, core.secrets, core.audit, http=http, runner=runner)
    return svc, http, runner


def connect(svc: CloudBackup, provider: str, folder: str = "") -> cloud_mod.Flow:
    async def run() -> cloud_mod.Flow:
        flow = await svc.start(provider, folder=folder, actor="t")
        assert flow.task is not None
        await flow.task
        return flow

    return asyncio.run(run())


def ready_key(svc: CloudBackup) -> None:
    svc.confirm_code(svc.show(), actor="t")


# ------------------------------------------------------------------------------- helpers
def test_obscure_matches_rclone() -> None:
    # Vectors from rclone fs/config/obscure/obscure_test.go.
    assert obscure("potato", b"aaaaaaaaaaaaaaaa") == "YWFhYWFhYWFhYWFhYWFhYXMaGgIlEQ"
    assert obscure("potato", b"bbbbbbbbbbbbbbbb") == "YmJiYmJiYmJiYmJiYmJiYp3gcEWbAw"
    assert obscure("", b"aaaaaaaaaaaaaaaa") == "YWFhYWFhYWFhYWFhYWFhYQ"
    assert reveal(obscure("bí mật")) == "bí mật"


def test_recovery_code_shape() -> None:
    code = cloud_mod.new_code()
    assert len(code) == 30
    assert not set(code) & set("IO01")
    shown = show_code(code)
    assert shown.count("-") == 4
    assert normalize_code(shown.lower().replace("-", " ")) == code
    assert normalize_code("abc") == ""
    assert cloud_mod.salt_of(code) != code


# ------------------------------------------------------------------------------- sign-in
def test_connect_needs_the_recovery_key_first(
    service: tuple[CloudBackup, FakeHttp, FakeRclone],
) -> None:
    svc, _, _ = service
    with pytest.raises(CloudError, match="Tệp khoá"):
        connect(svc, "google")
    with pytest.raises(CloudError, match="chưa khớp"):
        svc.confirm_code("AAAAAA-AAAAAA-AAAAAA-AAAAAA-AAAAAA", actor="t")
    ready_key(svc)
    flow = connect(svc, "google", "Sao lưu nhà")
    assert flow.status == "done"
    assert flow.account == "me@example.com"
    target = svc.state()["targets"]["google"]
    assert target["folder"] == "Sao lưu nhà"
    assert target["link"] == "https://drive.google.com/drive/folders/FOLDER1"
    status = svc.status([])
    google = next(t for t in status["targets"] if t["provider"] == "google")
    assert google["connected"] is True
    assert "at-1" not in json.dumps(status)


def test_reconnecting_keeps_the_same_folder(
    service: tuple[CloudBackup, FakeHttp, FakeRclone],
) -> None:
    svc, http, _ = service
    ready_key(svc)
    connect(svc, "google")
    http.polls = 0
    connect(svc, "google")
    assert http.created == 1
    assert svc.state()["targets"]["google"]["folder"] == "Eve Brain Backup"


def test_onedrive_uses_the_app_folder(service: tuple[CloudBackup, FakeHttp, FakeRclone]) -> None:
    svc, _, _ = service
    ready_key(svc)
    connect(svc, "microsoft")
    target = svc.state()["targets"]["microsoft"]
    assert target["folder"] == "Apps/Eve Brain"
    assert target["drive_id"] == "DRIVE1"
    assert target["folder_id"] == "APPROOT1"


def test_no_app_for_a_cloud_says_so(state: AppState) -> None:
    core = state.core
    svc = CloudBackup(core.settings, core.secrets, core.audit, http=FakeHttp())
    assert all(not t["available"] for t in svc.status([])["targets"])
    with pytest.raises(CloudError, match="Chưa có ứng dụng"):
        connect(svc, "google")


def test_recovery_file_holds_code_and_keys(
    service: tuple[CloudBackup, FakeHttp, FakeRclone], state: AppState
) -> None:
    svc, _, _ = service
    brain = state.core.brains.infos()[0].id
    name, content = svc.recovery_file(actor="t", brain_ids=[brain])
    assert name.startswith("eve-tep-khoa-khoi-phuc-")
    data = json.loads(content)
    assert normalize_code(data["code"]) == svc.code()
    assert data["master_key"].strip()
    assert brain in data["brain_keys"]
    parsed = restore.read_recovery(content)
    assert parsed.code == svc.code()
    assert svc.status([brain, "zzzz9999"])["key"]["stale_brains"] == 1
    with pytest.raises(restore.RestoreError):
        restore.read_recovery(b'{"format": "eve-recovery/1", "code": "x"}')
    with pytest.raises(restore.RestoreError):  # nested past any reading (R3S-05)
        restore.read_recovery(b"[" * 60_000)


# ------------------------------------------------------------------------------- rclone runs
def test_push_encrypts_checks_and_stores_a_refreshed_token(
    service: tuple[CloudBackup, FakeHttp, FakeRclone], tmp_path: Path
) -> None:
    svc, _, runner = service
    ready_key(svc)
    connect(svc, "google")
    runner.refresh = True
    results = svc.push(tmp_path, keep_days=90, actor="t")
    assert [r.ok for r in results] == [True]
    assert results[0].remote == "cloud:google"
    verbs = [c[3] for c in runner.commands]
    assert verbs == ["listremotes", "copy", "cryptcheck", "delete"]
    copy = next(c for c in runner.commands if c[3] == "copy")
    assert copy[5] == "eve-gdrive-crypt:"
    config = configparser.ConfigParser(interpolation=None)
    config.read_string(runner.configs[0])
    assert config["eve-gdrive"]["root_folder_id"] == "FOLDER1"
    assert config["eve-gdrive"]["scope"] == "drive.file"
    assert reveal(config["eve-gdrive-crypt"]["password"]) == svc.code()
    assert json.loads(svc.secrets.get("sync.cloud.google.token"))["access_token"] == "at-2"
    # The private config is gone after the run.
    assert not any(Path(c[c.index("--config") + 1]).exists() for c in runner.commands)


def test_a_push_that_breaks_keeps_the_refreshed_token(
    service: tuple[CloudBackup, FakeHttp, FakeRclone], tmp_path: Path
) -> None:
    """DEV5-07: rclone had the new token, Eve kept the spent one and the next run failed."""
    svc, _, runner = service
    ready_key(svc)
    connect(svc, "google")
    runner.refresh = True

    def slow(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        done = runner(args)
        if args[3] == "copy":
            raise subprocess.TimeoutExpired(args, 6 * 3600)
        return done

    svc.runner = slow
    with pytest.raises(subprocess.TimeoutExpired):
        svc.push(tmp_path, keep_days=90, actor="t")
    assert json.loads(svc.secrets.get("sync.cloud.google.token"))["access_token"] == "at-2"
    assert not any(Path(c[c.index("--config") + 1]).exists() for c in runner.commands)


def test_plain_push_after_encryption_is_switched_off(
    service: tuple[CloudBackup, FakeHttp, FakeRclone], tmp_path: Path
) -> None:
    svc, _, runner = service
    with pytest.raises(CloudError, match="rủi ro"):
        svc.set_encrypt(False, actor="t")
    svc.set_encrypt(False, actor="t", accept_risk=True)
    connect(svc, "microsoft")  # no recovery key needed without encryption
    results = svc.push(tmp_path, keep_days=90, actor="t")
    assert results[0].ok
    verbs = [c[3] for c in runner.commands]
    assert "check" in verbs
    assert "cryptcheck" not in verbs
    assert next(c for c in runner.commands if c[3] == "copy")[5] == "eve-onedrive:"


def test_an_expired_sign_in_asks_to_log_in_again(
    service: tuple[CloudBackup, FakeHttp, FakeRclone], tmp_path: Path
) -> None:
    svc, _, runner = service
    ready_key(svc)
    connect(svc, "google")
    runner.fail = 'couldn\'t fetch token: oauth2: "invalid_grant" "Token has been expired"'
    [result] = svc.push(tmp_path, keep_days=90, actor="t")
    assert not result.ok
    assert result.message == "cần đăng nhập lại"
    assert svc.status([])["targets"][0]["needs_login"] is True


def test_cloud_archives_are_listed_by_name_only(
    service: tuple[CloudBackup, FakeHttp, FakeRclone],
) -> None:
    svc, _, _ = service
    ready_key(svc)
    connect(svc, "google")
    items = svc.list_archives("google")
    assert [i["name"] for i in items] == ["eve-backup-20261201T010000Z.tar.gz"]


# ------------------------------------------------------------------------------- schedule
def test_schedule_runs_once_per_slot_and_catches_up(
    service: tuple[CloudBackup, FakeHttp, FakeRclone],
) -> None:
    svc, _, _ = service
    now = datetime(2026, 12, 6, 20, 0, tzinfo=UTC)  # 03:00 the next day in Asia/Ho_Chi_Minh
    assert svc.due(now, None) is None  # off by default
    svc.set_schedule(enabled=True, at="02:30", actor="t")
    slot = svc.due(now, None)
    assert slot is not None
    assert slot.startswith("2026-12-07T02:30")
    assert svc.due(now, now) is None  # a backup after the slot already counts
    svc.mark_slot(slot)
    assert svc.due(now + timedelta(hours=5), None) is None
    # Off over two nights: one catch-up run, not two.
    later = now + timedelta(days=2)
    assert svc.due(later, now - timedelta(days=1)) == "2026-12-09T02:30:00+07:00"
    with pytest.raises(CloudError):
        svc.set_schedule(enabled=True, at="25:00", actor="t")


def test_core_starts_the_scheduled_backup(state: AppState, monkeypatch: pytest.MonkeyPatch) -> None:
    core = state.core
    started: list[str] = []
    monkeypatch.setattr(core.backup, "start", lambda kind, actor: started.append(actor))
    looks: list[tuple[str, ...]] = []

    def latest(actions: tuple[str, ...]) -> list[AuditEvent]:
        looks.append(actions)
        return []

    monkeypatch.setattr(core.audit, "latest", latest)
    assert asyncio.run(core.scheduled_backup()) is False
    assert looks == []  # off: the log is not read every minute (DEV1-07)
    core.cloud.set_schedule(enabled=True, at="02:30", actor="t")
    assert asyncio.run(core.scheduled_backup()) is True
    assert asyncio.run(core.scheduled_backup()) is False
    assert started == ["lich-sao-luu"]
    assert len(looks) == 1  # done for today: neither


# ------------------------------------------------------------------------------- restore
def test_stage_apply_and_take_back(state: AppState) -> None:
    core = state.core
    settings = core.settings
    brain = core.brains.infos()[0]
    vault = core.brains.paths(brain).vault_dir
    (vault / "notes" / "truoc.md").write_text("trước\n", encoding="utf-8")
    profile = settings.data_dir / "user_profile.md"  # 5F table F1: carried by backups
    profile.write_text("Hồ sơ trước\n", encoding="utf-8")
    # 5H version files: one server folder like ma_nguon-mau, carried as core/improvement/
    blob = settings.data_dir / "improvement" / ("a" * 64) / (("b" * 64) + ".enc")
    blob.parent.mkdir(parents=True)
    blob.write_text("enc:truoc", encoding="ascii")
    backup, _ = core.backup.service.create(actor="t")
    (vault / "notes" / "sau.md").write_text("sau\n", encoding="utf-8")
    profile.write_text("Hồ sơ sau\n", encoding="utf-8")
    blob.write_text("enc:sau", encoding="ascii")

    info = restore.stage(settings, backup.path, None, actor="t", source="local")
    assert restore.pending(settings) == info
    with pytest.raises(restore.RestoreError, match="đang chờ"):
        restore.stage(settings, backup.path, None, actor="t", source="local")
    core.brains.close()
    core.db.dispose()
    master = settings.resolved_master_key_file.read_text(encoding="utf-8")

    assert restore.apply_pending(settings) == backup.path.name
    assert restore.pending(settings) is None
    restored = settings.brains_dir / brain.id / "vault" / "notes"
    assert (restored / "truoc.md").exists()
    assert not (restored / "sau.md").exists()
    assert profile.read_text(encoding="utf-8") == "Hồ sơ trước\n"
    assert blob.read_text(encoding="ascii") == "enc:truoc"
    assert settings.resolved_master_key_file.read_text(encoding="utf-8") == master
    assert (settings.brain_keys_dir / f"{brain.id}.key").exists()
    done = restore.done(settings)
    assert done is not None
    assert (
        settings.data_dir / done["old_data"] / "brains" / brain.id / "vault" / "notes" / "sau.md"
    ).exists()

    restore.ask_undo(settings, actor="t")
    assert restore.apply_pending(settings) == "undo"
    assert (restored / "sau.md").exists()
    assert profile.read_text(encoding="utf-8") == "Hồ sơ sau\n"
    assert blob.read_text(encoding="ascii") == "enc:sau"
    assert settings.resolved_master_key_file.read_text(encoding="utf-8") == master
    assert restore.done(settings) is None


@pytest.mark.parametrize("keys", [False, True])
@pytest.mark.parametrize("undo", [False, True])
def test_a_restore_that_was_cut_off_goes_on_where_it_stopped(
    state: AppState, monkeypatch: pytest.MonkeyPatch, keys: bool, undo: bool
) -> None:
    """The power goes, or a virus scanner holds a file, at every single step."""
    core, settings = state.core, state.core.settings
    brain = core.brains.infos()[0]
    note = settings.brains_dir / brain.id / "vault" / "notes" / "sau.md"
    backup, _ = core.backup.service.create(actor="t")
    note.write_text("sau\n", encoding="utf-8")
    master, brain_key = (
        settings.resolved_master_key_file,
        settings.brain_keys_dir / f"{brain.id}.key",
    )
    kept = {path: path.read_text(encoding="utf-8") for path in (master, brain_key)}
    recovery = restore.RecoveryFile("x", kept[master], {brain.id: kept[brain_key]})
    core.brains.close()
    core.db.dispose()
    monkeypatch.setattr(restore, "HELD_TRIES", 1)
    really, cut, steps = os.replace, 0, 0

    def replace(src: Path, dst: Path) -> None:
        nonlocal steps
        if Path(dst).suffix != ".json":
            steps += 1
            if steps == cut:
                raise PermissionError(32, "held by another program")
        really(src, dst)

    monkeypatch.setattr(os, "replace", replace)
    for cut in range(1, 12):
        steps = -99
        restore.stage(settings, backup.path, recovery if keys else None, actor="t", source="local")
        if undo:
            restore.apply_pending(settings)
            restore.ask_undo(settings, actor="t")
        steps = 0
        with contextlib.suppress(PermissionError):
            restore.apply_pending(settings)
        done_at_once = steps < cut
        assert restore.swapping(settings) != done_at_once
        restore.unstage(settings)  # cannot be forgotten half way
        restore.apply_pending(settings)
        assert not restore.swapping(settings)
        assert (settings.data_dir / "core.db").is_file()
        assert note.exists() == undo
        assert {path: path.read_text(encoding="utf-8") for path in kept} == kept
        if done_at_once:
            break  # every step had its turn
        if not undo:
            steps = -99
            restore.ask_undo(settings, actor="t")
            assert restore.apply_pending(settings) == "undo"
            assert note.exists()
    else:
        raise AssertionError("more steps than this test cuts")


def test_a_cut_off_restore_without_its_files_goes_back(state: AppState) -> None:
    core, settings = state.core, state.core.settings
    brain = core.brains.infos()[0]
    note = settings.brains_dir / brain.id / "vault" / "notes" / "sau.md"
    backup, _ = core.backup.service.create(actor="t")
    note.write_text("sau\n", encoding="utf-8")
    core.brains.close()
    core.db.dispose()
    info = restore.stage(settings, backup.path, None, actor="t", source="local")
    aside = settings.data_dir / f"{restore.BEFORE}{info['stamp']}"
    aside.mkdir()
    (settings.data_dir / "brains").rename(aside / "brains")
    (settings.data_dir / "core.db").rename(aside / "core.db")
    marker = settings.resolved_backup_dir / restore.PENDING
    marker.write_text(json.dumps({**info, "phase": "out", "aside": info["stamp"]}), "utf-8")
    shutil.rmtree(settings.resolved_backup_dir / restore.STAGING)
    assert restore.apply_pending(settings) is None
    assert note.exists()
    assert (settings.data_dir / "core.db").is_file()
    assert restore.pending(settings) is None


def test_going_back_can_be_cut_off_too(state: AppState, monkeypatch: pytest.MonkeyPatch) -> None:
    core, settings = state.core, state.core.settings
    brain = core.brains.infos()[0]
    note = settings.brains_dir / brain.id / "vault" / "notes" / "sau.md"
    note.write_text("sau\n", encoding="utf-8")
    core.brains.close()
    core.db.dispose()
    stamp = "20261224T000000Z"
    aside = settings.data_dir / f"{restore.BEFORE}{stamp}"
    aside.mkdir()
    for name in ("brains", "core.db"):
        (settings.data_dir / name).rename(aside / name)
    marker = settings.resolved_backup_dir / restore.PENDING
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({"stamp": stamp, "phase": "in", "aside": stamp}), "utf-8")
    really = os.replace

    def replace(src: Path, dst: Path) -> None:
        if Path(dst).name == "brains":
            raise PermissionError(32, "held by another program")
        really(src, dst)

    monkeypatch.setattr(restore, "HELD_TRIES", 1)
    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(PermissionError):
        restore.apply_pending(settings)
    assert (settings.data_dir / "core.db").is_file()  # the old one: not the restored one
    monkeypatch.setattr(os, "replace", really)
    assert restore.apply_pending(settings) is None
    assert note.exists()
    assert restore.done(settings) is None


def test_a_full_disk_leaves_nothing_behind(
    state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    core, settings = state.core, state.core.settings
    backup, _ = core.backup.service.create(actor="t")
    left = settings.resolved_backup_dir / restore.STAGING

    def full(archive: Path, target: Path) -> None:
        target.mkdir(parents=True)
        (target / "half").write_bytes(b"x" * 100)
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(restore, "extract_backup", full)
    with pytest.raises(OSError, match="No space"):
        restore.stage(settings, backup.path, None, actor="t", source="local")
    assert not left.exists()
    left.mkdir()
    restore.apply_pending(settings)  # and what an earlier version left goes at the next start
    assert not left.exists()


@pytest.mark.parametrize("name", ["x/../../../OUT", "..", ""])
def test_a_request_eve_did_not_write_moves_nothing(state: AppState, name: str) -> None:
    settings = state.core.settings
    marker = settings.resolved_backup_dir / restore.PENDING
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({"stamp": "x", "phase": "out", "aside": name}), "utf-8")
    assert restore.apply_pending(settings) is None
    assert (settings.data_dir / "core.db").is_file()
    assert not marker.exists()


@pytest.mark.skipif(os.name == "nt", reason="the entrypoint of the Docker image")
def test_the_container_finishes_a_restore_before_it_asks_for_the_key(tmp_path: Path) -> None:
    """The key is away while a restore with a recovery file is half way: asking first would tell
    the owner to make a new one."""
    entrypoint = Path(__file__).parents[2] / "deploy/docker/server-entrypoint.sh"
    key, said = tmp_path / "master.key", tmp_path / "said"
    eve = tmp_path / "eve"
    eve.write_text(
        f'#!/bin/sh\necho "$@" >> {said}\n[ "$2" != apply-restore ] || : > {key}\n', "utf-8"
    )
    eve.chmod(0o700)
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "EVE_MASTER_KEY_FILE": str(key)}
    subprocess.run(["/bin/sh", str(entrypoint), "eve", "serve"], env=env, check=True)  # noqa: S603
    assert said.read_text("utf-8").splitlines() == ["backup apply-restore", "db upgrade", "serve"]


def test_a_restore_from_another_machine_needs_its_keys(state: AppState, tmp_path: Path) -> None:
    core = state.core
    backup, _ = core.backup.service.create(actor="t")
    for key in core.settings.brain_keys_dir.glob("*.key"):
        key.rename(tmp_path / key.name)
    with pytest.raises(restore.RestoreError, match="Thiếu khoá"):
        restore.stage(core.settings, backup.path, None, actor="t", source="local")
    assert restore.pending(core.settings) is None


# ------------------------------------------------------------------------------- HTTP
def fresh(state: AppState, secret: str) -> str:
    with state.core.db.session() as session:
        for user in session.query(User):
            user.totp_last_step = None
    return current_code(secret)


def test_routes_ask_for_totp_and_password(
    client: TestClient, owner_secret: str, state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    body = client.get("/api/backup/cloud").json()
    assert body["encrypt"] is True
    assert body["schedule"] == {"enabled": False, "time": "02:30"}
    assert client.post("/api/backup/cloud/key/file", json={}).status_code in (400, 403, 422)
    no_totp = client.post("/api/backup/cloud/key/file", json={"secret": PASSWORD})
    assert no_totp.json()["error"]["code"] == "totp_required"
    ok = client.post(
        "/api/backup/cloud/key/file",
        json={"secret": PASSWORD, "totp": fresh(state, owner_secret)},
    )
    assert ok.status_code == 200, ok.text
    data = json.loads(base64.b64decode(ok.json()["content"]))
    code = data["code"]
    assert client.post("/api/backup/cloud/key/confirm", json={"code": code}).status_code == 200
    assert client.post("/api/backup/cloud/google/connect", json={}).json()["error"]["code"] == (
        "totp_required"
    )
    sched = client.put("/api/backup/cloud/schedule", json={"enabled": True, "time": "03:15"})
    assert sched.json()["schedule"] == {"enabled": True, "time": "03:15"}
    assert sched.json()["next_run"]

    restarted: list[bool] = []
    monkeypatch.setitem(cloud_routes.RESTART, "fn", lambda: restarted.append(True))
    backup, _ = state.core.backup.service.create(actor="t")
    started = client.post(
        "/api/backup/restore",
        json={"source": "local", "name": backup.path.name, "totp": fresh(state, owner_secret)},
    )
    assert started.status_code == 202, started.text
    assert restarted == [True]
    assert client.get("/api/backup/cloud").json()["restore_pending"]["archive"] == backup.path.name


def _fake_done(state: AppState) -> None:
    """As after a finished restore: the data from before is kept and can be gone back to."""
    settings = state.core.settings
    (settings.data_dir / f"{restore.BEFORE}20260101T000000Z").mkdir()
    done = {"archive": "eve-backup-x.tar.gz", "old_data": f"{restore.BEFORE}20260101T000000Z"}
    settings.resolved_backup_dir.mkdir(parents=True, exist_ok=True)
    (settings.resolved_backup_dir / restore.DONE).write_text(json.dumps(done), encoding="utf-8")


def test_undo_restore_really_asks_for_the_restart(
    client: TestClient, state: AppState, owner_secret: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """QA1-002: the route is a plain ``def`` (worker thread, no event loop); the real
    ``restart_server`` must still stop the server, not answer 500 with the undo left staged."""
    killed = threading.Event()
    calls: list[tuple[int, int]] = []

    def fake_kill(pid: int, sig: int) -> None:
        calls.append((pid, sig))
        killed.set()

    monkeypatch.setattr(os, "kill", fake_kill)
    monkeypatch.setattr(cloud_routes, "RESTART_DELAY", 0.01)
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    _fake_done(state)
    answer = client.post("/api/backup/restore/undo", json={"totp": fresh(state, owner_secret)})
    assert answer.status_code == 202, answer.text
    assert answer.json() == {"restarting": True}
    assert killed.wait(5)
    assert calls == [(os.getpid(), signal.SIGTERM)]
    assert (state.core.settings.resolved_backup_dir / restore.UNDO).is_file()


def test_a_restart_that_cannot_be_asked_leaves_nothing_staged(
    client: TestClient, state: AppState, owner_secret: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """QA1-002: an error answer must mean that nothing happens at a later start either."""

    def broken() -> None:
        raise RuntimeError("no restart today")

    monkeypatch.setitem(cloud_routes.RESTART, "fn", broken)
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    settings = state.core.settings
    _fake_done(state)
    undo = client.post("/api/backup/restore/undo", json={"totp": fresh(state, owner_secret)})
    assert undo.status_code == 422, undo.text
    assert undo.json()["error"]["code"] == "restore_error"
    assert "no restart today" not in undo.text
    assert not (settings.resolved_backup_dir / restore.UNDO).exists()
    assert restore.done(settings) is not None  # the undo can be asked again

    backup, _ = state.core.backup.service.create(actor="t")
    started = client.post(
        "/api/backup/restore",
        json={"source": "local", "name": backup.path.name, "totp": fresh(state, owner_secret)},
    )
    assert started.status_code == 422, started.text
    assert restore.pending(settings) is None
    assert not (settings.resolved_backup_dir / restore.STAGING).exists()
    failed = [
        e
        for e in state.core.audit.recent(20)
        if e.outcome == "failure" and e.action in {"backup.restore", "backup.restore_undo"}
    ]
    assert len(failed) == 2


def test_an_undo_request_left_by_an_older_version_is_not_applied(state: AppState) -> None:
    """QA1-002: v0.1.27 answered HTTP 500 and left ``restore-undo.json`` behind. The first start
    of the fixed version (the update itself) must not swap data the owner was told is untouched."""
    settings = state.core.settings
    _fake_done(state)
    old = settings.data_dir / f"{restore.BEFORE}20260101T000000Z"
    (old / "core.db").write_bytes(b"old")
    stale = {**(restore.done(settings) or {}), "undo_actor": "t"}
    (settings.resolved_backup_dir / restore.UNDO).write_text(json.dumps(stale), encoding="utf-8")
    live = (settings.data_dir / "core.db").read_bytes()
    assert restore.apply_pending(settings) is None
    assert (settings.data_dir / "core.db").read_bytes() == live
    assert not (settings.resolved_backup_dir / restore.UNDO).exists()
    assert (old / "core.db").read_bytes() == b"old"
    assert restore.done(settings) is not None  # going back can still be asked, and now works


def test_restore_from_a_cloud_that_is_not_connected_is_a_clean_error(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    """QA1-003: no HTTP 500 with raw rclone stderr."""
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    answer = client.post(
        "/api/backup/restore",
        json={
            "source": "google",
            "name": "eve-backup-20260101T010000Z.tar.gz",
            "totp": fresh(state, owner_secret),
        },
    )
    assert answer.status_code == 422, answer.text
    assert answer.json()["error"]["code"] == "cloud_backup_error"
    assert "rclone" not in answer.text
    assert "stderr" not in answer.text


# ------------------------------------------------------------------------------- fresh install
def _recovery_b64(state: AppState) -> str:
    core = state.core
    _, raw = core.cloud.recovery_file(actor="t", brain_ids=[b.id for b in core.brains.infos()])
    return base64.b64encode(raw).decode("ascii")


def test_fresh_install_restores_from_the_cloud(
    client: TestClient,
    state: AppState,
    service: tuple[CloudBackup, FakeHttp, FakeRclone],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    svc, _, runner = service
    core = state.core
    monkeypatch.setattr(core, "cloud", svc)
    monkeypatch.setitem(cloud_routes.RESTART, "fn", lambda: restarted.append(True))
    restarted: list[bool] = []
    setup_restore.forget_all()
    code, _ = OwnerSetup(core.settings.data_dir).issue()
    backup, _ = core.backup.service.create(actor="t")
    runner.source = backup.path
    recovery = _recovery_b64(state)

    wrong = client.post(
        "/api/auth/setup/restore/begin",
        json={"code": "AAAAA-BBBBB-CCCCC-DDDDD", "source": "google", "recovery": recovery},
    )
    assert wrong.json()["error"]["code"] == "wrong_setup_code"
    begun = client.post(
        "/api/auth/setup/restore/begin",
        json={"code": code, "source": "google", "recovery": recovery},
    )
    assert begun.status_code == 200, begun.text
    session = begun.json()["session"]
    assert begun.json()["signin"]["user_code"] == "ABCD-EFGH"
    assert "token" not in json.dumps(begun.json())
    for _ in range(200):
        view = client.get(f"/api/auth/setup/restore/{session}").json()
        if view["signin"]["status"] != "pending":
            break
        time.sleep(0.02)
    assert view["signin"]["status"] == "done", view
    assert view["signin"]["locations"] == [{"id": "FOLDER9", "name": "Eve Brain Backup"}]

    listed = client.get(f"/api/auth/setup/restore/{session}/archives?location=FOLDER9").json()
    name = listed["archives"][0]["name"]
    assert [a["name"] for a in listed["archives"]] == [name]  # "../../etc/passwd" dropped
    config = runner.configs[-1]
    assert "root_folder_id = FOLDER9" in config
    assert "type = crypt" in config  # the code from the recovery file

    unknown = client.post(
        f"/api/auth/setup/restore/{session}/start",
        json={"code": code, "name": "eve-backup-20260101T010000Z.tar.gz", "location": "FOLDER9"},
    )
    assert unknown.status_code == 404
    started = client.post(
        f"/api/auth/setup/restore/{session}/start",
        json={"code": code, "name": name, "location": "FOLDER9"},
    )
    assert started.status_code == 202, started.text
    assert restarted == [True]
    pending = restore.pending(core.settings)
    assert pending is not None
    assert pending["keys"] is True
    assert pending["source"] == "google"
    assert client.get(f"/api/auth/setup/restore/{session}").status_code == 404


def test_fresh_install_restore_is_closed_once_an_owner_exists(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    setup_restore.forget_all()
    code, _ = OwnerSetup(state.core.settings.data_dir).issue()
    answer = client.post(
        "/api/auth/setup/restore/begin",
        json={"code": code, "source": "local", "recovery": _recovery_b64(state)},
    )
    assert answer.status_code == 409


def test_fresh_install_restore_from_a_local_archive(
    client: TestClient, state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    setup_restore.forget_all()
    restarted: list[bool] = []
    monkeypatch.setitem(cloud_routes.RESTART, "fn", lambda: restarted.append(True))
    core = state.core
    code, _ = OwnerSetup(core.settings.data_dir).issue()
    backup, _ = core.backup.service.create(actor="t")
    bad = client.post(
        "/api/auth/setup/restore/begin",
        json={"code": code, "source": "local", "recovery": base64.b64encode(b"{}").decode()},
    )
    assert bad.status_code == 422
    begun = client.post(
        "/api/auth/setup/restore/begin",
        json={"code": code, "source": "local", "recovery": _recovery_b64(state)},
    ).json()
    assert [a["name"] for a in begun["archives"]] == [backup.path.name]
    started = client.post(
        f"/api/auth/setup/restore/{begun['session']}/start",
        json={"code": code, "name": backup.path.name},
    )
    assert started.status_code == 202, started.text
    assert restarted == [True]


def test_restore_signs_everyone_out_and_never_mixes_with_an_undo(
    client: TestClient, owner_secret: str, state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Security review 2E, findings 3, 4, 6."""
    import sqlite3

    core = state.core
    settings = core.settings
    login(client, owner_secret)
    backup, _ = core.backup.service.create(actor="t")
    restore.stage(settings, backup.path, None, actor="t", source="local")
    with pytest.raises(restore.RestoreError, match="khôi phục"):
        restore.ask_undo(settings, actor="t")
    core.brains.close()
    core.db.dispose()
    assert restore.apply_pending(settings) == backup.path.name
    with sqlite3.connect(settings.data_dir / "core.db") as conn:
        assert conn.execute("SELECT count(*) FROM auth_sessions").fetchone() == (0,)
    restore.ask_undo(settings, actor="t")
    with pytest.raises(restore.RestoreError, match="quay lại"):
        restore.stage(settings, backup.path, None, actor="t", source="local")


def test_no_restore_while_a_backup_or_sync_runs(
    client: TestClient, owner_secret: str, state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    monkeypatch.setattr(state.core.github_sync, "running", True)
    answer = client.post(
        "/api/backup/restore",
        json={"source": "local", "name": "eve-backup-20261201T010000Z.tar.gz", "totp": "000000"},
    )
    assert answer.status_code == 409
    assert restore.pending(state.core.settings) is None


# -------------------------------------------------------------------------- v0.1.0: fast errors
def test_a_wrong_client_secret_is_told_at_once_and_rclone_does_not_run(
    service: tuple[CloudBackup, FakeHttp, FakeRclone], tmp_path: Path
) -> None:
    svc, http, runner = service
    ready_key(svc)
    connect(svc, "google")
    runner.commands.clear()
    http.refresh_reply = (401, {"error": "invalid_client"})
    [result] = svc.push(tmp_path, keep_days=90, actor="t")
    assert not result.ok
    assert result.message.startswith("Client secret Google không đúng")
    assert not [c for c in runner.commands if c[3] == "copy"]  # no minutes of rclone retries
    google = svc.status([])["targets"][0]
    assert google["client_bad"] is True
    assert google["needs_login"] is False
    assert http.refreshes[-1]["client_id"] == "gid.apps.googleusercontent.com"
    # The secret is fixed: the next push runs and the flag clears.
    http.refresh_reply = (200, {"access_token": "at-9"})
    [again] = svc.push(tmp_path, keep_days=90, actor="t")
    assert again.ok
    assert svc.status([])["targets"][0]["client_bad"] is False


def test_a_revoked_sign_in_is_found_before_rclone_runs(
    service: tuple[CloudBackup, FakeHttp, FakeRclone], tmp_path: Path
) -> None:
    svc, http, runner = service
    ready_key(svc)
    connect(svc, "google")
    runner.commands.clear()
    http.refresh_reply = (400, {"error": "invalid_grant"})
    [result] = svc.push(tmp_path, keep_days=90, actor="t")
    assert result.message == "cần đăng nhập lại"
    assert not [c for c in runner.commands if c[3] == "copy"]
    assert svc.status([])["targets"][0]["needs_login"] is True


def test_a_wrong_client_secret_while_signing_in_is_named(
    service: tuple[CloudBackup, FakeHttp, FakeRclone],
) -> None:
    svc, http, _ = service
    ready_key(svc)
    original = http.post

    def post(url: str, data: dict[str, str]) -> tuple[int, dict[str, Any]]:
        if data.get("grant_type") == cloud_mod.DEVICE_GRANT:
            return 401, {"error": "invalid_client"}
        return original(url, data)

    http.post = post  # type: ignore[method-assign]
    flow = connect(svc, "google")
    assert flow.status == "error"
    assert flow.message.startswith("Client secret Google không đúng")


# ------------------------------------------------------------------------------- own Google app
GID = "123-abc.apps.googleusercontent.com"


def test_the_owner_enters_the_google_app_and_it_wins_over_env(
    service: tuple[CloudBackup, FakeHttp, FakeRclone],
) -> None:
    svc, _, _ = service
    assert svc.client_source("google") == "env"
    svc.set_client("google", f" {GID} ", " GOCSPX-abc ", actor="t")
    assert svc.client_id("google") == GID
    assert svc.client_secret("google") == "GOCSPX-abc"
    assert svc.client_source("google") == "ui"
    google = next(t for t in svc.status([])["targets"] if t["provider"] == "google")
    assert google["client_source"] == "ui"
    assert google["client_id"] == GID
    assert "GOCSPX-abc" not in json.dumps(svc.status([]))  # write-only
    svc.clear_client("google", actor="t")
    assert svc.client_source("google") == "env"
    assert svc.client_secret("google") == "gsecret"


def test_a_stored_client_id_never_pairs_with_the_env_secret(state: AppState) -> None:
    core = state.core
    svc = CloudBackup(core.settings, core.secrets, core.audit, http=FakeHttp())
    assert svc.client_source("google") == ""
    svc.set_client("google", GID, "s3cret", actor="t")
    assert svc.client_secret("google") == "s3cret"
    assert svc.status([])["targets"][0]["available"] is True


@pytest.mark.parametrize(
    ("client_id", "client_secret", "message"),
    [
        ("12345", "s", "phải kết thúc bằng"),
        (GID, "", "không hợp lệ"),
        (GID, "two words", "không hợp lệ"),
        (GID, "x" * 201, "không hợp lệ"),
    ],
)
def test_a_bad_google_app_is_refused(
    service: tuple[CloudBackup, FakeHttp, FakeRclone],
    client_id: str,
    client_secret: str,
    message: str,
) -> None:
    svc, _, _ = service
    with pytest.raises(CloudError, match=message):
        svc.set_client("google", client_id, client_secret, actor="t")
    assert svc.client_source("google") == "env"


def test_the_google_app_cannot_change_while_connected(
    service: tuple[CloudBackup, FakeHttp, FakeRclone],
) -> None:
    svc, _, _ = service
    ready_key(svc)
    connect(svc, "google", "Eve")
    with pytest.raises(CloudError, match="Ngắt kết nối"):
        svc.set_client("google", GID, "s", actor="t")
    with pytest.raises(CloudError, match="Ngắt kết nối"):
        svc.clear_client("google", actor="t")
    with pytest.raises(CloudError, match="Chỉ Google"):
        svc.set_client("microsoft", GID, "s", actor="t")


def test_client_routes_need_the_password_and_never_return_it(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    body = {"client_id": GID, "client_secret": "GOCSPX-zzz"}
    assert client.put("/api/backup/cloud/google/client", json=body).json()["error"]["code"] == (
        "secret_required"
    )
    wrong = client.put("/api/backup/cloud/google/client", json={**body, "secret": "nope-nope"})
    assert wrong.json()["error"]["code"] == "wrong_secret"
    ok = client.put("/api/backup/cloud/google/client", json={**body, "secret": PASSWORD})
    assert ok.status_code == 200, ok.text
    assert "GOCSPX-zzz" not in ok.text
    google = next(t for t in ok.json()["targets"] if t["provider"] == "google")
    assert google["available"] is True
    assert google["client_source"] == "ui"
    assert google["client_id"] == GID
    assert (
        client.put("/api/backup/cloud/nope/client", json={**body, "secret": PASSWORD}).status_code
        == 404
    )
    gone = client.request("DELETE", "/api/backup/cloud/google/client", json={"secret": PASSWORD})
    assert gone.status_code == 200
    assert (
        next(t for t in gone.json()["targets"] if t["provider"] == "google")["client_source"] == ""
    )
    audit = [e.action for e in state.audit.recent()]
    assert "cloud.client_set" in audit
    assert "cloud.client_cleared" in audit


def test_a_cut_off_archive_is_refused_with_the_reason(state: AppState) -> None:
    """RB-N01: a copy that did not finish made gzip raise EOFError (HTTP 500 at restore)."""
    core = state.core
    backup, _ = core.backup.service.create(actor="t")
    cut = backup.path.with_name("eve-backup-20261223T000000Z.tar.gz")
    cut.write_bytes(backup.path.read_bytes()[:3000])
    with pytest.raises(restore.RestoreError, match="Không đọc được bản sao lưu"):
        restore.stage(core.settings, cut, None, actor="t", source="local")
    assert restore.pending(core.settings) is None
