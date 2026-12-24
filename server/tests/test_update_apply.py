# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Hệ thống > Cập nhật, "Cập nhật ngay" and "Quay lại bản trước" (M9 PR11b; ADR 0013 section 9):
reading ``apply.json`` as untrusted input, the checks before the TOTP code of a rollback ("Cập
nhật ngay" asks none since 28/11/2026), the requests left for the host's apply step, and the one
bell notice per finished run."""

from __future__ import annotations

import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from eve import __version__
from eve.auth import totp
from eve.jobs.inbox import InboxKind
from eve.security.models import AuditEvent
from eve.state import AppState
from eve.system import updates
from eve.system.apply import ApplyStatus, read_apply
from tests.conftest import login

NEWER = "9.0.0"
COMMIT = "9" * 40
NOW = datetime.now(UTC).replace(microsecond=0)


def code(secret: str, step: int = 1) -> str:
    return totp.current_code(secret, time.time() + 30 * step)


def _iso(when: datetime) -> str:
    return when.isoformat(timespec="seconds")


def _status(*, signed: bool = True) -> dict[str, Any]:
    return {
        "schema": 1,
        "updater": "3",
        "checked_at": _iso(NOW),
        "check": {"ok": True, "error": None},
        "host_commit": "1" * 40,
        "releases": [
            {
                "tag": f"eve-v{NEWER}",
                "version": NEWER,
                "commit": COMMIT,
                "date": "2026-12-01",
                "sections": [],
                "migrations": 1,
                "signed": signed,
            }
        ],
    }


def _entry(**extra: Any) -> dict[str, Any]:
    base = {
        "id": "20261201T080000Z-0123abcd",
        "action": "update",
        "by": "trung",
        "requested_at": _iso(NOW - timedelta(hours=1)),
        "started_at": _iso(NOW - timedelta(hours=1)),
        "finished_at": _iso(NOW - timedelta(minutes=50)),
        "result": "success",
        "error": None,
        "from": {"version": __version__, "tag": None, "commit": "1" * 40},
        "to": {"version": NEWER, "tag": f"eve-v{NEWER}", "commit": COMMIT},
        "migrations": 0,
        "data_restored": False,
        "count": 1,
    }
    base.update(extra)
    return base


def _apply(**extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "schema": 1,
        "updater": "3",
        "written_at": _iso(NOW),
        "ready": True,
        "problem": None,
        "cooldown_until": None,
        "run": None,
        "history": [],
        "rollback": None,
    }
    base.update(extra)
    return base


@pytest.fixture
def folders(state: AppState, tmp_path: Path) -> tuple[Path, Path]:
    state_dir = tmp_path / "updater" / "state"
    requests = tmp_path / "updater" / "requests"
    state_dir.mkdir(parents=True)
    requests.mkdir(parents=True)
    state.core.updates = updates.UpdateService(state_dir, requests)
    return state_dir, requests


def _write(folder: Path, name: str, body: dict[str, Any] | str) -> None:
    text = body if isinstance(body, str) else json.dumps(body)
    path = folder / name
    path.write_text(text, encoding="utf-8")
    # A new mtime for the cache even within the same clock tick.
    os.utime(path, ns=(time.time_ns(), time.time_ns() + len(text)))


def _ready(folders: tuple[Path, Path], **apply: Any) -> None:
    state_dir, _ = folders
    _write(state_dir, "status.json", _status(signed=apply.pop("signed", True)))
    _write(state_dir, "apply.json", _apply(**apply))


def _apply_view(client: TestClient) -> dict[str, Any]:
    response = client.get("/api/system/update")
    assert response.status_code == 200, response.text
    out: dict[str, Any] = response.json()["apply"]
    return out


def _err(response: Any) -> tuple[str, str | None]:
    error = response.json()["error"]
    return str(error["code"]), (error.get("details") or {}).get("reason")


# ---- reading apply.json ------------------------------------------------------------------


def test_apply_missing_blocks_update(
    client: TestClient, folders: tuple[Path, Path], owner_secret: str
) -> None:
    login(client, owner_secret)
    _write(folders[0], "status.json", _status())
    view = _apply_view(client)
    assert view["installed"] is False
    assert view["update_blocked"] == "apply_missing"


def test_ready_and_signed_offers_update(
    client: TestClient, folders: tuple[Path, Path], owner_secret: str
) -> None:
    login(client, owner_secret)
    _ready(folders)
    view = _apply_view(client)
    assert view["installed"] is True
    assert view["ready"] is True
    assert view["update_blocked"] is None
    assert client.get("/api/system/update").json()["latest"]["signed"] is True


def test_buildx_warning_is_passed_on_and_never_blocks(
    client: TestClient, folders: tuple[Path, Path], owner_secret: str
) -> None:
    """K8: a host without docker buildx still updates; the page only says so. Unknown warnings
    from the file are dropped, never shown raw."""
    login(client, owner_secret)
    _ready(folders, warnings=["made-up", "no_buildx", "no_buildx"])
    view = _apply_view(client)
    assert view["warnings"] == ["no_buildx"]
    assert view["update_blocked"] is None
    _ready(folders, warnings="no_buildx")
    assert _apply_view(client)["warnings"] == []


@pytest.mark.parametrize(
    ("apply", "blocked"),
    [
        ({"signed": False}, "not_signed"),
        ({"ready": False, "problem": "no_signers"}, "no_signers"),
        ({"ready": False, "problem": "needs_attention"}, "needs_attention"),
        ({"ready": False, "problem": "made-up"}, "internal"),
        # NOW is taken at import and the whole suite runs for minutes: leave a wide margin.
        ({"cooldown_until": _iso(NOW + timedelta(hours=1))}, "cooldown"),
    ],
)
def test_blocked_reasons(
    client: TestClient,
    folders: tuple[Path, Path],
    owner_secret: str,
    apply: dict[str, Any],
    blocked: str,
) -> None:
    login(client, owner_secret)
    _ready(folders, **apply)
    assert _apply_view(client)["update_blocked"] == blocked


def test_running_run_blocks_and_stale_run_does_not(
    client: TestClient, folders: tuple[Path, Path], owner_secret: str
) -> None:
    login(client, owner_secret)
    run = {
        "id": "20261201T090000Z-0123abcd",
        "action": "update",
        "state": "running",
        "result": None,
        "error": None,
        "started_at": _iso(NOW - timedelta(minutes=2)),
        "updated_at": _iso(NOW - timedelta(minutes=1)),
        "finished_at": None,
        "from": {"version": __version__, "tag": None, "commit": "1" * 40},
        "to": {"version": NEWER, "tag": f"eve-v{NEWER}", "commit": COMMIT},
        "steps": [{"key": "verify", "state": "done"}, {"key": "build", "state": "running"}],
    }
    _ready(folders, run=run)
    view = _apply_view(client)
    assert view["update_blocked"] == "running"
    assert view["run"]["steps"][1] == {"key": "build", "state": "running"}
    # Not moved for hours: the apply step was cut short; it records that at its next start.
    old = dict(run, updated_at=_iso(NOW - timedelta(hours=3)))
    _ready(folders, run=old)
    view = _apply_view(client)
    assert view["update_blocked"] is None
    assert view["run"] is None


def test_untrusted_fields_are_dropped(
    client: TestClient, folders: tuple[Path, Path], owner_secret: str
) -> None:
    login(client, owner_secret)
    history = [
        {"id": "../../etc", "action": "update", "result": "success"},
        _entry(error="rm -rf /", by="<script>trung</script>", backup="/var/backups/x"),
        "not an object",
    ]
    _ready(folders, history=history, rollback={"update_id": "x"})
    view = _apply_view(client)
    assert len(view["history"]) == 1
    shown = view["history"][0]
    assert shown["error"] == "internal"
    assert shown["by"] == "scripttrungscript"
    assert "backup" not in shown
    assert view["rollback"] is None


@pytest.mark.parametrize("body", ["{", "[]", json.dumps(_apply(schema=2)), "x" * 1_000_001])
def test_bad_apply_file(tmp_path: Path, body: str) -> None:
    (tmp_path / "apply.json").write_text(body, encoding="utf-8")
    read = read_apply(tmp_path)
    assert read.installed is True
    assert read.status is None
    assert read.problem in ("unreadable", "too_large")


def test_apply_file_link_not_followed(tmp_path: Path) -> None:
    target = tmp_path / "elsewhere.json"
    target.write_text(json.dumps(_apply()), encoding="utf-8")
    (tmp_path / "apply.json").symlink_to(target)
    assert read_apply(tmp_path).problem == "unreadable"


def test_history_capped() -> None:
    entries = [_entry(id=f"20261201T08{i:04d}Z-0123abcd"[:26]) for i in range(80)]
    status = ApplyStatus.model_validate(_apply(history=entries))
    assert len(status.history) == 50


# ---- "Cập nhật ngay" ---------------------------------------------------------------------


def _update(client: TestClient, token: str, **body: Any) -> Any:
    payload = {"tag": f"eve-v{NEWER}", "commit": COMMIT, **body}
    return client.post("/api/system/update/apply", json=payload, headers={"X-CSRF-Token": token})


def test_update_leaves_request(
    client: TestClient, state: AppState, folders: tuple[Path, Path], owner_secret: str
) -> None:
    token = login(client, owner_secret)
    _ready(folders)
    response = _update(client, token)
    assert response.status_code == 202, response.text
    ident = response.json()["id"]
    path = folders[1] / f"update-{ident}.json"
    body = json.loads(path.read_text(encoding="ascii"))
    assert body == {
        "schema": 1,
        "action": "update",
        "id": ident,
        "requested_at": body["requested_at"],
        "by": "trung",
        "tag": f"eve-v{NEWER}",
        "commit": COMMIT,
    }
    if os.name != "nt":  # Windows has no such mode
        assert path.stat().st_mode & 0o777 == 0o644
    with state.core.db.session() as session:
        event = session.scalars(
            select(AuditEvent).where(AuditEvent.action == "system.update")
        ).one()
    assert event.target == ident
    # A second press while the first waits is refused.
    again = _update(client, token)
    assert again.status_code == 409
    assert _err(again) == ("update_blocked", "pending")
    assert _apply_view(client)["update_blocked"] == "pending"


def test_update_needs_no_totp_code(
    client: TestClient, folders: tuple[Path, Path], owner_secret: str
) -> None:
    """Trung 28/11/2026: "Cập nhật ngay" asks no TOTP code; a code sent anyway is ignored,
    a wrong one included. Rollback keeps its code (test_rollback_*)."""
    token = login(client, owner_secret)
    _ready(folders)
    response = _update(client, token, code="000000")
    assert response.status_code == 202, response.text
    assert len(list(folders[1].iterdir())) == 1


def test_update_needs_csrf(
    client: TestClient, folders: tuple[Path, Path], owner_secret: str
) -> None:
    login(client, owner_secret)
    _ready(folders)
    response = client.post(
        "/api/system/update/apply",
        json={"tag": f"eve-v{NEWER}", "commit": COMMIT},
    )
    assert response.status_code == 403
    assert not list(folders[1].iterdir())


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"tag": "eve-v8.0.0"}, 409),  # not the newest release
        ({"commit": "8" * 40}, 409),
        ({"tag": "eve-v9.0.0-rc1"}, 422),
        ({"commit": "../../x"}, 422),
    ],
)
def test_update_only_to_newest(
    client: TestClient,
    folders: tuple[Path, Path],
    owner_secret: str,
    body: dict[str, Any],
    status: int,
) -> None:
    token = login(client, owner_secret)
    _ready(folders)
    response = _update(client, token, **body)
    assert response.status_code == status
    if status == 409:
        assert _err(response) == ("update_blocked", "not_latest")
    assert not list(folders[1].iterdir())


def test_update_of_an_unsigned_release_is_refused(
    client: TestClient, folders: tuple[Path, Path], owner_secret: str
) -> None:
    token = login(client, owner_secret)
    _ready(folders, signed=False)
    response = _update(client, token)
    assert _err(response) == ("update_blocked", "not_signed")
    assert not list(folders[1].iterdir())
    _ready(folders)
    assert _update(client, token).status_code == 202


def test_stale_request_is_removed(
    client: TestClient, folders: tuple[Path, Path], owner_secret: str
) -> None:
    token = login(client, owner_secret)
    _ready(folders)
    old = folders[1] / "update-20261201T000000Z-0123abcd.json"
    old.write_text("{}", encoding="ascii")
    past = time.time() - 3600
    os.utime(old, (past, past))
    assert _apply_view(client)["pending"] is False
    assert _update(client, token).status_code == 202
    assert not old.exists()


def test_member_cannot_update(state: AppState) -> None:
    from eve.system.routes import _owner

    class Fake:
        role = "member"

    with pytest.raises(Exception, match="only the owner"):
        _owner(Fake())  # type: ignore[arg-type]


# ---- "Quay lại bản trước" ----------------------------------------------------------------


def _offer(**extra: Any) -> dict[str, Any]:
    return {
        "update_id": "20261201T080000Z-0123abcd",
        "to": {"version": __version__, "tag": None, "commit": "1" * 40},
        "until": _iso(NOW + timedelta(days=6)),
        "restores_data": False,
        "backup_at": _iso(NOW - timedelta(hours=1)),
        **extra,
    }


def _rollback(client: TestClient, token: str, **body: Any) -> Any:
    payload = {"update_id": "20261201T080000Z-0123abcd", **body}
    return client.post("/api/system/update/rollback", json=payload, headers={"X-CSRF-Token": token})


def test_rollback_leaves_request(
    client: TestClient, folders: tuple[Path, Path], owner_secret: str
) -> None:
    token = login(client, owner_secret)
    _ready(folders, history=[_entry()], rollback=_offer())
    view = _apply_view(client)
    assert view["rollback"]["update_id"] == "20261201T080000Z-0123abcd"
    assert view["rollback_blocked"] is None
    response = _rollback(client, token, code=code(owner_secret))
    assert response.status_code == 202, response.text
    ident = response.json()["id"]
    body = json.loads((folders[1] / f"rollback-{ident}.json").read_text(encoding="ascii"))
    assert body["update_id"] == "20261201T080000Z-0123abcd"
    assert body["action"] == "rollback"


def test_rollback_offer_expires_on_eves_clock(
    client: TestClient, folders: tuple[Path, Path], owner_secret: str
) -> None:
    token = login(client, owner_secret)
    _ready(folders, rollback=_offer(until=_iso(NOW - timedelta(minutes=1))))
    assert _apply_view(client)["rollback"] is None
    response = _rollback(client, token, code=code(owner_secret))
    assert _err(response) == ("update_blocked", "no_rollback")


def test_rollback_other_id_refused(
    client: TestClient, folders: tuple[Path, Path], owner_secret: str
) -> None:
    token = login(client, owner_secret)
    _ready(folders, rollback=_offer())
    response = _rollback(
        client, token, update_id="20261130T080000Z-0123abcd", code=code(owner_secret)
    )
    assert _err(response) == ("update_blocked", "no_rollback")


# ---- the bell after a run ----------------------------------------------------------------


def test_result_told_once(state: AppState, folders: tuple[Path, Path]) -> None:
    _ready(folders, history=[_entry(result="reverted", error="health_failed")])
    assert state.core.announce_apply() is True
    assert state.core.announce_apply() is False
    inbox = state.core.brains.default().jobs.inbox
    notices = inbox.items(kind=InboxKind.SYSTEM.value, limit=20)
    assert len(notices) == 1
    assert "tự quay lại" in notices[0].body or "tự quay lại" in notices[0].title
    with state.core.db.session() as session:
        event = session.scalars(
            select(AuditEvent).where(AuditEvent.action == "system.update_result")
        ).one()
    assert event.target == "20261201T080000Z-0123abcd"
    assert event.outcome == "failure"


def test_old_result_not_told(state: AppState, folders: tuple[Path, Path]) -> None:
    _ready(folders, history=[_entry(finished_at=_iso(NOW - timedelta(days=2)))])
    assert state.core.announce_apply() is False


def test_busy_while_running(state: AppState, folders: tuple[Path, Path]) -> None:
    _ready(folders)
    assert state.core.update_busy() is False
    (folders[1] / "update-20261201T080000Z-0123abcd.json").write_text("{}", encoding="ascii")
    assert state.core.update_busy() is True


def test_result_text_fixed_words() -> None:
    from eve.system.apply import HistoryEntry

    entry = HistoryEntry.model_validate(_entry())
    title, body = updates.result_text(entry)
    assert title == f"Cập nhật lên v{NEWER} đã xong"
    entry = HistoryEntry.model_validate(_entry(action="rollback", result="revert_failed"))
    title, body = updates.result_text(entry)
    assert title.startswith("Quay lại bản trước")
    assert "sổ tay vận hành" in body
