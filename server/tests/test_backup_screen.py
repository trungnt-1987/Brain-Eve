# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Backup screen (M11 EVE-106): primary/standby remotes, providers, jobs, download."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.__main__ import main
from eve.auth import totp
from eve.backup import screen as screen_module
from eve.backup.archive import verify_backup
from eve.backup.rclone import Rclone, provider_of, remote_providers
from eve.backup.service import BackupBusyError, BackupService
from eve.core.config import Settings
from eve.core.errors import NotFoundError
from eve.security.audit import AuditLog
from eve.state import AppState
from tests.conftest import login
from tests.test_backup import FakeRunner

CONF = """\
[gdrive]
type = drive
token = {"access_token":"never-read"}

[od]
type = onedrive
token = {"access_token":"never-read"}

[gdrive-crypt]
type = crypt
remote = gdrive:eve
password = never-read

[od-crypt]
type = crypt
remote = od:eve
password = never-read

[nas]
type = sftp

[nas-alias]
type = alias
remote = nas:volume1

[nas-crypt]
type = crypt
remote = nas-alias:eve
"""


class CryptRunner(FakeRunner):
    """``listremotes`` says every *-crypt remote is a crypt; od-crypt can be made to fail."""

    def __init__(self, fail_remote: str | None = None) -> None:
        super().__init__()
        self.fail_remote = fail_remote

    def __call__(self, args: Any) -> Any:
        from tests.test_backup import _completed

        self.calls.append(list(args))
        if args[3] == "listremotes":
            return _completed(out="gdrive-crypt: crypt\nod-crypt: crypt\nnas-crypt: crypt\n")
        if self.fail_remote and self.fail_remote in args and args[3] == "copy":
            return _completed(1, err="copy boom")
        return _completed()


def code(secret: str, step: int = 1) -> str:
    return totp.current_code(secret, time.time() + 30 * step)


@pytest.fixture
def api(client: TestClient, owner_secret: str) -> TestClient:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    return client


@pytest.fixture
def conf(settings: Settings) -> Path:
    path = settings.resolved_rclone_config
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(CONF)
    return path


def wait_idle(api: TestClient) -> dict[str, Any]:
    for _ in range(200):
        body: dict[str, Any] = api.get("/api/backup").json()
        if body["running"] is None:
            return body
        time.sleep(0.05)
    raise AssertionError("backup job did not finish")


def test_primary_and_standby_settings(tmp_path: Path) -> None:
    s = Settings(
        data_dir=tmp_path,
        backup_primary_remote="gdrive-crypt:eve",
        backup_standby_remote=" od-crypt:eve ",
        backup_remotes="gdrive-crypt:eve,nas-crypt:eve",
    )
    assert s.backup_targets == [
        ("primary", "gdrive-crypt:eve"),
        ("standby", "od-crypt:eve"),
        ("extra", "nas-crypt:eve"),
    ]
    assert Settings(data_dir=tmp_path, backup_primary_remote="").backup_targets == []
    with pytest.raises(ValueError, match="needs EVE_BACKUP_PRIMARY_REMOTE"):
        Settings(data_dir=tmp_path, backup_standby_remote="od-crypt:eve")
    with pytest.raises(ValueError, match="must differ"):
        Settings(data_dir=tmp_path, backup_primary_remote="a:x", backup_standby_remote="a:x")
    with pytest.raises(ValueError, match="backup remote"):
        Settings(data_dir=tmp_path, backup_primary_remote="a:../x")
    with pytest.raises(ValueError, match="pattern"):
        Settings(data_dir=tmp_path, backup_schedule="25:00")


def test_providers_read_only_type_and_remote(tmp_path: Path) -> None:
    path = tmp_path / "rclone.conf"
    path.write_text(CONF)
    providers = remote_providers(path)
    assert providers == {
        "gdrive-crypt": "google_drive",
        "od-crypt": "onedrive",
        "nas-crypt": "sftp",
    }
    assert "never-read" not in str(providers)
    assert provider_of(providers, "od-crypt:eve") == "onedrive"
    assert provider_of(providers, "other:eve") == "unknown"
    path.write_text("# Encrypted rclone configuration File\n\nRCLONE_ENCRYPT_V0:\nabc")
    assert provider_of(remote_providers(path), "gdrive-crypt:eve") == "unknown"
    assert remote_providers(tmp_path / "missing.conf") == {}


def test_push_goes_to_the_standby_when_the_primary_fails(
    settings: Settings, state: AppState, conf: Path
) -> None:
    settings.backup_primary_remote = "od-crypt:eve"
    settings.backup_standby_remote = "gdrive-crypt:eve"
    service = BackupService(
        settings, state.core.audit, Rclone("rclone", conf, CryptRunner("od-crypt:eve"))
    )
    service.create()
    results = service.push(actor="trung")
    assert [(r.role, r.remote, r.ok) for r in results] == [
        ("primary", "od-crypt:eve", False),
        ("standby", "gdrive-crypt:eve", True),
    ]
    pushes = [e for e in state.core.audit.recent() if e.action == "backup.push"]
    assert {(e.details or {}).get("role") for e in pushes} == {"primary", "standby"}
    assert {e.actor for e in pushes} == {"trung"}


def test_one_job_at_a_time_across_processes(settings: Settings, state: AppState) -> None:
    service = BackupService(settings, state.core.audit)
    with service.lock():
        with pytest.raises(BackupBusyError), BackupService(settings, state.core.audit).lock():
            pass
        # The CLI (its own process in production) refuses too.
        assert main(["backup", "create"]) == 1
    with service.lock():
        pass


def test_screen_status_jobs_and_limits(
    api: TestClient, state: AppState, settings: Settings, conf: Path
) -> None:
    settings.backup_primary_remote = "gdrive-crypt:eve"
    settings.backup_standby_remote = "od-crypt:eve"
    state.core.backup.service.rclone = Rclone("rclone", conf, CryptRunner())
    empty = api.get("/api/backup").json()
    assert empty["stale"] is True
    assert empty["timer_seen"] is False
    assert empty["archives"] == []
    assert empty["synology"] == "in_development"
    assert [(t["role"], t["provider"], t["last_push"]) for t in empty["targets"]] == [
        ("primary", "google_drive", None),
        ("standby", "onedrive", None),
    ]
    assert "never-read" not in str(empty)
    assert str(conf) not in str(empty)

    started = api.post("/api/backup/jobs/backup")
    assert started.status_code == 202
    body = wait_idle(api)
    assert body["last_jobs"]["backup"]["ok"] is True
    assert body["stale"] is False
    assert body["last_backup"]["actor"] == "trung"
    # A backup from the screen says nothing about a host timer.
    assert body["timer_seen"] is False
    name = body["archives"][0]["name"]
    assert body["archives"][0]["restore_test"] is None
    assert all(t["last_push"]["ok"] for t in body["targets"])
    assert 590 < body["wait_seconds"]["backup"] <= 600
    again = api.post("/api/backup/jobs/backup")
    assert again.status_code == 429

    assert api.post("/api/backup/jobs/restore_test").status_code == 202
    body = wait_idle(api)
    assert body["last_jobs"]["restore_test"]["ok"] is True
    assert body["archives"][0] == {**body["archives"][0], "name": name, "restore_test": True}
    assert body["last_restore_test"]["ok"] is True
    assert api.post("/api/backup/jobs/nope").status_code == 404


def test_busy_job_and_cli_lock_do_not_cost_the_wait(
    api: TestClient, state: AppState, settings: Settings
) -> None:
    state.core.backup._running = screen_module.JobView("backup", "x", started_at=datetime.now(UTC))
    assert api.post("/api/backup/jobs/restore_test").json()["error"]["code"] == "backup_busy"
    state.core.backup._running = None
    with BackupService(settings, state.core.audit).lock():
        assert api.post("/api/backup/jobs/backup").status_code == 202
        body = wait_idle(api)
    assert body["last_jobs"]["backup"]["ok"] is False
    assert "another backup job" in body["last_jobs"]["backup"]["summary"]
    assert body["wait_seconds"]["backup"] == 0


def test_push_without_rclone_config_keeps_the_archive(
    api: TestClient, state: AppState, settings: Settings
) -> None:
    settings.backup_primary_remote = "gdrive-crypt:eve"
    assert api.post("/api/backup/jobs/backup").status_code == 202
    body = wait_idle(api)
    assert body["last_jobs"]["backup"]["ok"] is False
    assert len(body["archives"]) == 1
    assert body["rclone_config"] is False
    assert body["targets"][0]["provider"] == "unknown"
    assert body["targets"][0]["last_push"]["ok"] is False
    # No server path reaches the screen (independent review 26/11).
    assert "rclone.conf) is missing" in body["last_jobs"]["backup"]["summary"]
    assert str(settings.resolved_rclone_config.parent) not in str(body)


def test_download_needs_no_code_and_gives_a_one_time_link(api: TestClient, state: AppState) -> None:
    """M12 (owner 03/12): no TOTP code; owner only, rate limited, the link works once."""
    backup, _ = state.core.backup.service.create()
    name = backup.path.name
    url = f"/api/backup/archives/{name}/download"
    assert api.post("/api/backup/archives/x.tar.gz/download", json={}).status_code == 404
    assert api.post("/api/backup/archives/..%2Fkeys/download", json={}).status_code == 404
    offer = api.post(url, json={})
    assert offer.status_code == 200, offer.text
    link = offer.json()["url"]
    got = api.get(link)
    assert got.status_code == 200
    assert got.content == backup.path.read_bytes()
    assert "attachment" in got.headers["content-disposition"]
    assert got.headers["cache-control"] == "no-store"
    assert api.get(link).status_code == 404  # used once
    events = [(e.action, e.outcome) for e in state.core.audit.recent()]
    assert ("backup.download_offer", "success") in events
    assert ("backup.download", "success") in events  # served
    assert ("backup.download", "failure") in events  # the second, refused use


def test_download_link_is_bound_to_the_owner_and_expires(state: AppState) -> None:
    backup, _ = state.core.backup.service.create()
    clock = [100.0]
    screen = screen_module.BackupScreen(
        state.settings, state.core.audit, state.core.backup.service, clock=lambda: clock[0]
    )
    token = screen.offer_download(backup.path.name, user_id=1)
    with pytest.raises(NotFoundError):
        screen.take_download(token, user_id=2)
    assert screen.take_download(token, user_id=1) == backup.path.resolve()  # not used up
    token = screen.offer_download(backup.path.name, user_id=1)
    clock[0] += 61
    with pytest.raises(NotFoundError):
        screen.take_download(token, user_id=1)


def test_next_run_and_staleness(state: AppState, settings: Settings) -> None:
    from datetime import timedelta

    settings.backup_schedule = "02:30"
    # 26/11 20:00 UTC is 27/11 03:00 in Ho Chi Minh City: the next run is 28/11 02:30.
    run = state.core.backup.next_run(datetime(2026, 11, 26, 20, 0, tzinfo=UTC))
    assert (run.day, run.hour, run.minute) == (28, 2, 30)
    state.core.backup.service.create()
    later = datetime.now(UTC) + timedelta(hours=27)
    assert state.core.backup.status(later).stale is True
    assert state.core.backup.status().stale is False
    # eve-backup.timer runs "eve backup create" (actor cli): the timer counts as set up for 7 days.
    assert state.core.backup.status().timer_seen is True
    assert state.core.backup.status(datetime.now(UTC) + timedelta(days=8)).timer_seen is False
    assert isinstance(state.core.audit, AuditLog)


def test_backup_is_server_wide_and_holds_every_brain(api: TestClient, state: AppState) -> None:
    # One archive for the core database and every Brain (ADR 0012): no URL under a Brain.
    assert api.get(f"/api/b/{state.brain_id}/backup").status_code == 404
    assert api.post(f"/api/b/{state.brain_id}/backup/jobs/backup").status_code == 404
    assert api.post("/api/backup/jobs/backup").status_code == 202
    body = wait_idle(api)
    assert body["last_jobs"]["backup"]["ok"] is True
    report = verify_backup(state.core.backup.service.backup_dir / body["archives"][0]["name"])
    assert report.ok
    assert report.manifest["format"] == 2
    assert report.manifest["brains"] == [state.brain_id]
    # Recorded once in the shared trail, not tagged with a Brain.
    created = state.core.audit.latest(("backup.create",))
    assert created
    assert created[0].brain_id is None


def test_list_skips_vanished_and_create_drops_partials(
    state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    from eve.backup import archive

    service = state.core.backup.service
    service.backup_dir.mkdir(parents=True, exist_ok=True)
    stale = service.backup_dir / ".eve-backup-20261101T000000Z.tar.gz.partial"
    stale.write_bytes(b"cut off")
    with service.lock():
        backup, _ = service.create()
    assert not stale.exists()
    # A file pruned between listing and stat() is skipped, not a 500.
    gone = service.backup_dir / "eve-backup-20261101T000000Z.tar.gz"
    gone.write_bytes(b"x")
    real_stat = Path.stat

    def flaky(self: Path, *args: Any, **kwargs: Any) -> Any:
        if self.name == gone.name and not kwargs and not args:
            raise FileNotFoundError(self)
        return real_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", flaky)
    names = [b.path.name for b in archive.list_backups(service.backup_dir)]
    assert names == [backup.path.name]


def test_status_never_says_idle_next_to_a_log_that_lacks_the_jobs_last_lines(
    state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A job that ends while the status is being put together (v0.1.28).

    The job writes its audit lines, then clears the running mark. A status that read the log
    first and the mark afterwards could answer "nothing runs" with a target that had no copy
    yet; the screen stops asking at that point and kept showing it.
    """
    state.settings.backup_primary_remote = "gdrive-crypt:eve"
    audit = state.core.audit
    screen = screen_module.BackupScreen(state.settings, audit, state.core.backup.service)
    job = screen_module.JobView(kind="backup", actor="trung", started_at=datetime.now(UTC))
    screen._running = job
    read_log = audit.latest

    def job_ends_right_after_the_log_is_read(*args: Any, **kwargs: Any) -> Any:
        events = read_log(*args, **kwargs)
        audit.record(
            "backup.push", "success", actor="trung", details={"remote": "gdrive-crypt:eve"}
        )
        job.ok, job.finished_at = True, datetime.now(UTC)
        screen._last["backup"], screen._running = job, None
        return events

    monkeypatch.setattr(audit, "latest", job_ends_right_after_the_log_is_read)
    first = screen.status()
    assert first.running is not None  # still "running": the screen asks again
    assert first.targets[0]["last_push"] is None
    monkeypatch.setattr(audit, "latest", read_log)
    second = screen.status()
    assert second.running is None
    assert second.targets[0]["last_push"]["ok"] is True
