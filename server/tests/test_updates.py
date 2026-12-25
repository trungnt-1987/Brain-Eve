# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Hệ thống > Cập nhật (M9 PR11a, round 13; ADR 0013): the updater's state file, the "check
again" requests and the one bell notice per release."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.auth.models import User
from eve.core.errors import RateLimitedError
from eve.jobs.inbox import InboxKind
from eve.security.models import AuditEvent
from eve.state import AppState
from eve.system import about, updates
from tests.conftest import login


def _release(version: str, **extra: Any) -> dict[str, Any]:
    return {
        "tag": f"eve-v{version}",
        "version": version,
        "commit": (version.replace(".", "") + "a" * 40)[:40],
        "date": "2026-12-01",
        "sections": [
            {
                "kind": "features",
                "title": "Tính năng",
                "items": [{"title": f"Mới ở {version}", "summary": "Một câu tóm tắt."}],
            },
            {"kind": "security", "title": "Bảo mật", "items": [{"title": "Vá lỗi", "summary": ""}]},
        ],
        "migrations": 1,
        **extra,
    }


def _status(*releases: dict[str, Any], ok: bool = True, error: str | None = None) -> dict[str, Any]:
    return {
        "schema": 1,
        "updater": "1",
        "checked_at": "2026-11-28T20:00:03+00:00",
        "check": {"ok": ok, "error": error},
        "host_commit": "1588eb3" + "0" * 33,
        "releases": list(releases),
    }


@pytest.fixture(autouse=True)
def _running_0_0_0(monkeypatch: pytest.MonkeyPatch) -> None:
    """The release lists below are written around a server that runs 0.0.0, whatever number the
    code carries now (it moves with every release)."""
    monkeypatch.setattr(updates, "__version__", "0.0.0")


@pytest.fixture
def folders(state: AppState, tmp_path: Path) -> tuple[Path, Path]:
    state_dir = tmp_path / "updater" / "state"
    requests = tmp_path / "updater" / "requests"
    state_dir.mkdir(parents=True)
    requests.mkdir(parents=True)
    state.core.updates = updates.UpdateService(state_dir, requests)
    return state_dir, requests


def _write(folder: Path, body: dict[str, Any] | str) -> None:
    text = body if isinstance(body, str) else json.dumps(body)
    (folder / "status.json").write_text(text, encoding="utf-8")


def _post(client: TestClient, token: str, path: str) -> Any:
    return client.post(path, headers={"X-CSRF-Token": token})


# ---- reading the state file ----------------------------------------------------------------


def test_not_installed(client: TestClient, state: AppState, owner_secret: str) -> None:
    login(client, owner_secret)
    response = client.get("/api/system/update")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["installed"] is False
    assert body["available"] is False
    assert body["can_check"] is False
    assert body["running"]["version"] == "0.0.0"


def test_new_release(client: TestClient, folders: tuple[Path, Path], owner_secret: str) -> None:
    _write(folders[0], _status(_release("0.0.0"), _release("0.0.2"), _release("0.0.1")))
    login(client, owner_secret)
    body = client.get("/api/system/update").json()
    assert body["installed"] is True
    assert body["problem"] is None
    assert body["available"] is True
    assert [r["version"] for r in body["newer"]] == ["0.0.2", "0.0.1"]
    assert [r["version"] for r in body["earlier"]] == ["0.0.0"]
    assert body["latest"]["tag"] == "eve-v0.0.2"
    assert body["latest"]["date"] == "2026-12-01"
    assert body["latest"]["sections"][0]["items"][0]["title"] == "Mới ở 0.0.2"
    assert body["check_ok"] is True
    assert body["can_check"] is True
    brief = client.get("/api/system/update/brief").json()
    assert brief["available"] is True
    assert brief["version"] == "0.0.2"
    assert brief["running"]["version"] == "0.0.0"
    assert body["more_newer"] is False


def test_server_further_behind_than_the_list(folders: tuple[Path, Path]) -> None:
    """B4: the list keeps the newest releases only; the page says when it ends too soon."""
    service = updates.UpdateService(folders[0], folders[1])
    newest = [_release(f"0.{i}.0") for i in range(updates.MAX_RELEASES, 0, -1)]
    _write(folders[0], _status(*newest))
    view = service.view()
    assert len(view.newer) == updates.MAX_RELEASES
    assert view.earlier == []
    assert view.more_newer is True
    _write(folders[0], _status(*newest[1:], _release("0.0.0")))
    assert service.view().more_newer is False  # the running one is in the list


def test_running_tag(folders: tuple[Path, Path]) -> None:
    release = _release("0.0.0")
    _write(folders[0], _status(release))
    service = updates.UpdateService(
        folders[0], folders[1], build=lambda: about.Build(release["commit"][:7], None)
    )
    view = service.view()
    assert view.running.tag == "eve-v0.0.0"
    assert view.available is False


def test_brief_says_what_runs(
    client: TestClient, state: AppState, folders: tuple[Path, Path], owner_secret: str
) -> None:
    """The sidebar's version line: version, commit and build time of this server (Hỏi đáp 01/12)."""
    release = _release("0.0.0")
    _write(folders[0], _status(release))
    built = datetime(2026, 12, 1, 3, 4, 5, tzinfo=UTC)
    state.core.updates = updates.UpdateService(
        folders[0], folders[1], build=lambda: about.Build(release["commit"][:7], built)
    )
    login(client, owner_secret)
    response = client.get("/api/system/update/brief")
    assert response.headers["cache-control"] == "no-store"
    running = response.json()["running"]
    assert running == {
        "version": "0.0.0",
        "commit": release["commit"][:7],
        "built_at": "2026-12-01T03:04:05Z",
        "tag": "eve-v0.0.0",
    }


def test_brief_without_build_stamp(client: TestClient, state: AppState, owner_secret: str) -> None:
    """Built without EVE_COMMIT (or run from a checkout): version only, no commit."""
    state.core.updates = updates.UpdateService(None, None, build=lambda: about.Build(None, None))
    login(client, owner_secret)
    running = client.get("/api/system/update/brief").json()["running"]
    assert running == {"version": "0.0.0", "commit": None, "built_at": None, "tag": None}


@pytest.mark.parametrize(
    "body",
    [
        "not json",
        {"schema": 2, "checked_at": "2026-11-28T20:00:00Z", "check": {"ok": True}},
        {**_status(), "releases": "not a list"},
        {**_status(), "check": {"ok": "maybe"}},
    ],
)
def test_bad_state_file(folders: tuple[Path, Path], body: Any) -> None:
    _write(folders[0], body)
    read = updates.read_status(folders[0])
    assert read.installed is True
    assert read.status is None
    assert read.problem == "unreadable"


def test_bad_release_is_left_out(folders: tuple[Path, Path]) -> None:
    """One release that does not fit costs that release only, not the page (review L4)."""
    _write(
        folders[0],
        _status(
            _release("0.0.1", tag="eve-v0.0.9"),  # tag and version differ
            {**_release("0.0.1"), "tag": "eve-v0.0.1-rc1", "version": "0.0.1-rc1"},  # not stable
            _release("0.0.1", commit="<script>"),
            _release("0.0.1", migrations=5000),
            _release("0.0.2"),
        ),
    )
    read = updates.read_status(folders[0])
    assert read.problem is None
    assert read.status is not None
    assert [r.version for r in read.status.releases] == ["0.0.2"]
    _write(folders[0], _status(*[_release(f"0.{i}.0") for i in range(40)]))
    many = updates.read_status(folders[0]).status
    assert many is not None
    assert len(many.releases) == updates.MAX_RELEASES


def test_too_large(folders: tuple[Path, Path]) -> None:
    (folders[0] / "status.json").write_bytes(b" " * (updates.MAX_STATUS_BYTES + 1))
    assert updates.read_status(folders[0]).problem == "too_large"


def test_link_not_followed(folders: tuple[Path, Path], tmp_path: Path) -> None:
    secret = tmp_path / "master.key"
    secret.write_text(json.dumps(_status(_release("0.0.1"))))
    (folders[0] / "status.json").symlink_to(secret)
    read = updates.read_status(folders[0])
    assert read.status is None
    assert read.problem == "unreadable"


def test_folder_is_not_a_file(folders: tuple[Path, Path]) -> None:
    (folders[0] / "status.json").mkdir()
    assert updates.read_status(folders[0]).problem == "unreadable"


@pytest.mark.skipif(os.name != "posix", reason="named pipes")
def test_fifo_does_not_block(folders: tuple[Path, Path]) -> None:
    os.mkfifo(folders[0] / "status.json")
    assert updates.read_status(folders[0]).problem == "unreadable"


def test_text_is_cleaned(folders: tuple[Path, Path]) -> None:
    release = _release("0.0.1")
    release["sections"][0]["items"][0] = {
        "title": "Sạch‮\x00 chữ​﻿",
        "summary": "a\x1bb\u2028c\x85d",
    }
    _write(folders[0], _status(release))
    status = updates.read_status(folders[0]).status
    assert status is not None
    item = status.releases[0].sections[0].items[0]
    assert item.title == "Sạch chữ"
    assert item.summary == "ab c d"


def test_unknown_error_code(folders: tuple[Path, Path]) -> None:
    _write(folders[0], _status(ok=False, error="ghp_secret_token_here"))
    status = updates.read_status(folders[0]).status
    assert status is not None
    assert status.check.error == "internal"


def test_version_order() -> None:
    key = updates.version_key
    assert key("0.0.1-dev") < key("0.0.1") < key("0.0.2") < key("0.1.0")  # type: ignore[operator]
    assert key("0.0.3") < key("0.1.0") < key("0.1.1") < key("0.2.0")  # type: ignore[operator]
    assert key("1.2") is None
    assert key("v0.0.1") is None


def test_reread_only_on_change(folders: tuple[Path, Path]) -> None:
    service = updates.UpdateService(folders[0], folders[1])
    _write(folders[0], _status(_release("0.0.1")))
    first = service.read()
    assert service.read() is first
    _write(folders[0], _status(_release("0.0.1"), _release("0.0.2")))
    second = service.read()
    assert second is not first
    assert second.status is not None
    assert len(second.status.releases) == 2


# ---- "Kiểm tra lại" -------------------------------------------------------------------------


def test_check_request(
    client: TestClient, state: AppState, folders: tuple[Path, Path], owner_secret: str
) -> None:
    token = login(client, owner_secret)
    response = _post(client, token, "/api/system/update/check")
    assert response.status_code == 202
    ident = response.json()["id"]
    assert response.json()["made"] is True
    files = sorted(p.name for p in folders[1].iterdir())
    assert files == [f"check-{ident}.json"]
    path = folders[1] / files[0]
    if os.name == "posix":  # Windows: the folder says who may open it
        assert oct(path.stat().st_mode & 0o777) == "0o644"
    body = json.loads(path.read_text())
    assert body == {
        "schema": 1,
        "action": "check",
        "id": ident,
        "requested_at": body["requested_at"],
        "by": "trung",
    }
    # A request that still waits is reused, not doubled.
    again = _post(client, token, "/api/system/update/check")
    assert again.status_code == 202
    assert again.json() == {"id": ident, "made": False}
    assert len(list(folders[1].iterdir())) == 1
    assert client.get("/api/system/update").json()["pending_check"] is True
    with state.core.db.session() as session:
        rows = session.query(AuditEvent).filter(AuditEvent.action == "system.update_check").all()
        assert [(r.actor, r.target, r.outcome) for r in rows] == [("trung", ident, "success")]


def test_check_rate_limited(folders: tuple[Path, Path]) -> None:
    now = [100.0]
    service = updates.UpdateService(folders[0], folders[1], clock=lambda: now[0])
    service.request_check("trung")
    for entry in folders[1].iterdir():
        entry.unlink()  # the updater took it
    with pytest.raises(RateLimitedError):
        service.request_check("trung")
    now[0] += updates.CHECK_EVERY_SECONDS + 1
    assert service.request_check("trung")[1] is True


def test_check_folder_full(folders: tuple[Path, Path]) -> None:
    # Folders the updater set aside wait for the owner and do not block the button (N6).
    for i in range(updates.MAX_REQUEST_FILES):
        (folders[1] / f".bad-{i:016x}").mkdir()
    service = updates.UpdateService(folders[0], folders[1])
    assert service.request_check("trung")[1] is True
    for entry in folders[1].glob("check-*"):
        entry.unlink()
    for i in range(updates.MAX_REQUEST_FILES):
        (folders[1] / f"junk-{i}").write_text("x")
    service = updates.UpdateService(folders[0], folders[1])
    with pytest.raises(updates.UpdaterBusyError):
        service.request_check("trung")


@pytest.mark.skipif(os.name != "posix", reason="Windows refuses such a name")
def test_odd_request_name_is_not_waiting(folders: tuple[Path, Path]) -> None:
    """N2: a name ending in a newline is not Eve's request."""
    (folders[1] / "check-20261128T200000Z-0123abcd.json\n").write_text("{}")
    service = updates.UpdateService(folders[0], folders[1])
    assert service.pending_check() is False
    ident, made = service.request_check("trung")
    assert made is True
    assert "\n" not in ident


def test_check_without_updater(client: TestClient, owner_secret: str) -> None:
    token = login(client, owner_secret)
    response = _post(client, token, "/api/system/update/check")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "updater_not_installed"


@pytest.mark.skipif(os.name != "posix", reason="folder modes")
def test_check_read_only_folder(folders: tuple[Path, Path]) -> None:
    if os.geteuid() == 0:
        pytest.skip("root writes anywhere")
    folders[1].chmod(0o555)
    try:
        service = updates.UpdateService(folders[0], folders[1])
        assert service.can_check() is False
        with pytest.raises(updates.UpdaterNotInstalledError):
            service.request_check("trung")
    finally:
        folders[1].chmod(0o755)


def test_owner_only(
    client: TestClient, state: AppState, folders: tuple[Path, Path], owner_secret: str
) -> None:
    assert client.get("/api/system/update").status_code == 401
    token = login(client, owner_secret)
    with state.core.db.session() as session:
        user = session.query(User).filter(User.username == "trung").one()
        user.role = "member"
    assert client.get("/api/system/update").status_code == 403
    assert client.get("/api/system/update/brief").status_code == 403
    assert _post(client, token, "/api/system/update/check").status_code == 403
    assert list(folders[1].iterdir()) == []


# ---- the bell notice -----------------------------------------------------------------------


def test_announce_once(state: AppState, folders: tuple[Path, Path], owner_secret: str) -> None:
    core = state.core
    assert core.announce_update() is False  # no state file yet
    _write(folders[0], _status(_release("0.0.0")))
    assert core.announce_update() is False  # nothing newer
    _write(folders[0], _status(_release("0.0.0"), _release("0.0.1")))
    assert core.announce_update() is True
    assert core.announce_update() is False  # once per release, also after a restart
    inbox = core.brains.default().jobs.inbox
    items = inbox.items(kind=InboxKind.SYSTEM.value, limit=20)
    assert len(items) == 1
    assert items[0].title == "Eve có bản mới v0.0.1"
    assert items[0].source_ref == "update:eve-v0.0.1"
    assert "Tính năng: 1 mục" in items[0].body
    _write(folders[0], _status(_release("0.0.0"), _release("0.0.1"), _release("0.0.2")))
    assert core.announce_update() is True


def test_announce_every_new_release(
    state: AppState, folders: tuple[Path, Path], owner_secret: str
) -> None:
    """A release told already never hides a later one (review M1), and the notice says only
    fixed words and counts, never text of the repository (L5)."""
    core = state.core
    odd = _release("9.0.0")
    odd["sections"][0]["title"] = "Tính năng: đăng nhập lại tại https://evil.example"
    _write(folders[0], _status(_release("0.0.0"), odd))
    assert core.announce_update() is True
    _write(folders[0], _status(_release("0.0.0"), odd, _release("0.0.2")))
    assert core.announce_update() is True
    items = core.brains.default().jobs.inbox.items(kind=InboxKind.SYSTEM.value, limit=20)
    assert sorted(i.title for i in items) == ["Eve có bản mới v0.0.2", "Eve có bản mới v9.0.0"]
    assert all("evil" not in i.body for i in items)


def test_announce_again_when_the_notice_was_not_stored(
    state: AppState, folders: tuple[Path, Path], owner_secret: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """N7: the audit record is written only once the notice is stored."""
    from eve.core.errors import EveError

    core = state.core
    inbox = core.brains.default().jobs.inbox
    _write(folders[0], _status(_release("0.0.0"), _release("0.0.1")))

    def broken(*args: Any, **kwargs: Any) -> None:
        raise EveError("disk full")

    real = inbox.add
    monkeypatch.setattr(inbox, "add", broken)
    assert core.announce_update() is False
    monkeypatch.setattr(inbox, "add", real)  # not undo(): that would drop the 0.0.0 pin too
    assert core.announce_update() is True


def test_notice_link() -> None:
    from datetime import UTC, datetime

    from eve.jobs.inbox import InboxView
    from eve.jobs.module import notice_url

    view = InboxView(
        id=7,
        kind="system",
        level="info",
        title="Eve có bản mới v0.0.1",
        body="",
        source_ref="update:eve-v0.0.1",
        untrusted=False,
        read=False,
        archived=False,
        created_at=datetime.now(UTC),
    )
    assert notice_url(view) == "/settings/update"
