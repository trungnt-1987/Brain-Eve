# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The host updater's check step (deploy/updater/eve_updater.py, M9 PR11a, ADR 0013).

Runs against throw-away git repositories: an "origin" with an ``eve`` branch and release tags,
and the host checkout that fetches from it. The status file it writes must be what Eve reads.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from eve.system import updates

SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "updater" / "eve_updater.py"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")

CHANGELOG = """# Nhật ký thay đổi

## [Unreleased]

### Tính năng

- **Chưa phát hành** không được vào ghi chú.

## [{version}] - 2026-12-01

### Tính năng

- **Trang Cập nhật** trong menu Hệ thống. Có nút "Kiểm tra lại" và [liên kết](https://x.test).
  Dòng này nối tiếp mục trên.
  - Chi tiết lồng nhau không vào tóm tắt.
- `Mã` trong tiêu đề mà không in đậm, câu đầu tiên đủ dài để cắt. Câu thứ hai bị bỏ.

### Sửa lỗi

| Nhóm | Nội dung |
|---|---|
| Chat | Sửa lỗi cuộn. Thêm nữa. |

### Bảo mật

- **Vá‮ lỗi** đọc tệp.

### Lưu ý khi cập nhật

- **Đổi cổng** mặc định sang 8081.

## [0.0.0] - 2026-11-20

### Tính năng

- **Bản đầu tiên.**
"""


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("eve_updater", SCRIPT)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["eve_updater"] = module
    spec.loader.exec_module(module)
    return module


eve_updater = _load()


def _git(cwd: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_NOSYSTEM": "1",
        "HOME": str(cwd),
    }
    done = subprocess.run(  # noqa: S603 - test repositories only
        ["git", *args],  # noqa: S607
        cwd=cwd,
        env=env,
        capture_output=True,
        check=True,
    )
    return done.stdout.decode().strip()


def _commit(work: Path, message: str, files: dict[str, str]) -> str:
    for name, text in files.items():
        path = work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", message)
    return _git(work, "rev-parse", "HEAD")


@pytest.fixture
def repos(tmp_path: Path) -> dict[str, Path]:
    origin = tmp_path / "origin.git"
    work = tmp_path / "work"
    host = tmp_path / "host"
    _git(tmp_path, "init", "-q", "--bare", "-b", "eve", str(origin))
    _git(tmp_path, "init", "-q", "-b", "eve", str(work))
    _git(work, "remote", "add", "origin", str(origin))
    _commit(
        work,
        "v0",
        {
            "CHANGELOG.md": CHANGELOG.format(version="0.0.1").split("## [0.0.1]")[0]
            + "## [0.0.0] - 2026-11-20\n\n### Tính năng\n\n- **Bản đầu tiên.**\n"
        },
    )
    _git(work, "tag", "eve-v0.0.0")
    _git(work, "push", "-q", "origin", "eve", "--tags")
    _git(tmp_path, "clone", "-q", "-b", "eve", str(origin), str(host))
    # Later work: a release with a migration, a tag off the branch, a pre-release, a bad name.
    _commit(
        work,
        "v1",
        {
            "CHANGELOG.md": CHANGELOG.format(version="0.0.1"),
            "server/eve/migrations/versions/0015_x.py": "# migration\n",
            "server/eve/migrations_core/versions/c0004_y.py": "# migration\n",
            "server/eve/migrations/versions/__init__.py": "",
        },
    )
    _git(work, "tag", "-a", "eve-v0.0.1", "-m", "Eve v0.0.1")
    _git(work, "tag", "eve-v0.0.2-rc1")
    _git(work, "tag", "v9.9.9")
    _git(work, "push", "-q", "origin", "eve", "--tags")
    _git(work, "checkout", "-q", "-b", "side")
    _commit(work, "side", {"x.txt": "x"})
    _git(work, "tag", "eve-v0.0.3")  # on a side branch only: never offered
    _git(work, "push", "-q", "origin", "side", "--tags")
    return {"origin": origin, "work": work, "host": host, "root": tmp_path}


def _run(repos: dict[str, Path], **kwargs: object) -> tuple[int, dict[str, Any]]:
    state = repos["root"] / "state"
    requests = repos["root"] / "requests"
    requests.mkdir(exist_ok=True)
    kwargs.setdefault("cooldown", 0)
    code = eve_updater.check(repos["host"], state, requests, **kwargs)
    return code, json.loads((state / "status.json").read_text(encoding="utf-8"))


def test_check_finds_stable_releases(repos: dict[str, Path]) -> None:
    code, status = _run(repos)
    assert code == 0
    assert status["schema"] == 1
    assert status["check"] == {"ok": True, "error": None}
    releases = status["releases"]
    assert isinstance(releases, list)
    assert [r["tag"] for r in releases] == ["eve-v0.0.1", "eve-v0.0.0"]
    new = releases[0]
    assert new["date"]
    assert new["migrations"] == 2
    assert releases[1]["migrations"] is None  # not newer than the host's checkout
    kinds = [(s["kind"], s["title"]) for s in new["sections"]]
    assert kinds == [
        ("features", "Tính năng"),
        ("fixes", "Sửa lỗi"),
        ("security", "Bảo mật"),
        ("notes", "Lưu ý khi cập nhật"),
    ]
    features = new["sections"][0]["items"]
    assert features[0] == {"title": "Trang Cập nhật", "summary": "trong menu Hệ thống."}
    assert features[1] == {
        "title": "Mã trong tiêu đề mà không in đậm, câu đầu tiên đủ dài để cắt",
        "summary": "",
    }
    assert new["sections"][1]["items"] == [{"title": "Chat", "summary": "Sửa lỗi cuộn."}]
    assert new["sections"][2]["items"][0]["title"] == "Vá lỗi"  # bidi override dropped
    # What the updater writes is exactly what Eve accepts.
    read = updates.read_status(repos["root"] / "state")
    assert read.status is not None
    assert read.problem is None
    assert [r.tag for r in read.status.releases] == ["eve-v0.0.1", "eve-v0.0.0"]
    mode = (repos["root"] / "state" / "status.json").stat().st_mode & 0o777
    assert mode == 0o644


def test_requests_are_taken(repos: dict[str, Path]) -> None:
    requests = repos["root"] / "requests"
    requests.mkdir()
    good = "20261128T200000Z-0123abcd"
    (requests / f"check-{good}.json").write_text(
        json.dumps({"schema": 1, "action": "check", "id": good, "by": "trung"})
    )
    bad = "20261128T200001Z-0123abce"
    (requests / f"check-{bad}.json").write_text(
        json.dumps({"schema": 1, "action": "update", "id": bad})
    )
    (requests / "check-20261128T200002Z-0123abcf.json").symlink_to(repos["host"] / "CHANGELOG.md")
    (requests / "check-20261128T200003Z-0123abd0.json").mkdir()
    (requests / "other.txt").write_text("left alone")
    # Names the path unit's check-*.json sees but Eve never writes go too, or the unit would
    # start again and again (security review PR11a, M2).
    (requests / "check-x.json").write_text("{}")
    (requests / f"check-{good}.json.json").write_text("{}")
    # Eve's half-written file: kept while fresh, removed once it is a crash leftover.
    fresh = requests / f".check-{good}.json.0123abcd.tmp"
    fresh.write_text("{}")
    stale = requests / f".check-{bad}.json.0123abcd.tmp"
    stale.write_text("{}")
    os.utime(stale, (1, 1))
    taken = eve_updater.take_requests(requests)
    assert taken == [good]
    left = sorted(p.name for p in requests.iterdir())
    assert left[0].startswith(".bad-")  # the folder, set aside where the path unit cannot see it
    assert left[1:] == [fresh.name, "other.txt"]
    assert (repos["host"] / "CHANGELOG.md").exists()  # the link went, not its target


def test_one_bad_entry_does_not_stop_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = ["20261128T200000Z-0123abcd", "20261128T200001Z-0123abce"]
    for ident in ids:
        (tmp_path / f"check-{ident}.json").write_text(
            json.dumps({"schema": 1, "action": "check", "id": ident})
        )
    real = eve_updater._take

    def flaky(dir_fd: int, name: str, read: Any) -> str | None:
        if ids[0] in name:
            raise IsADirectoryError(21, "Is a directory")  # swapped for a folder meanwhile
        taken: str | None = real(dir_fd, name, read)
        return taken

    monkeypatch.setattr(eve_updater, "_take", flaky)
    assert eve_updater.take_requests(tmp_path) == [ids[1]]


def test_request_shape(tmp_path: Path) -> None:
    ident = "20261128T200000Z-0123abcd"
    path = tmp_path / f"check-{ident}.json"
    folder = os.open(tmp_path, os.O_RDONLY)
    try:
        for body in (
            b"x" * 5000,
            b"\xff\xfe",
            b"[]",
            json.dumps({"schema": 1, "action": "check", "id": "../../etc"}).encode(),
            json.dumps({"schema": 1, "action": "check", "id": f"{ident}\n"}).encode(),
            json.dumps(
                {"schema": 1, "action": "check", "id": "20261128T200000Z-0123abce"}
            ).encode(),
        ):
            path.write_bytes(body)
            assert eve_updater._read_request(folder, path.name) is None
        path.write_text(json.dumps({"schema": 1, "action": "check", "id": ident}))
        assert eve_updater._read_request(folder, path.name) == ident
    finally:
        os.close(folder)


def test_fetch_failure_keeps_what_was_fetched(repos: dict[str, Path]) -> None:
    assert _run(repos)[0] == 0
    _git(
        repos["host"],
        "remote",
        "set-url",
        "origin",
        "https://user:ghp_secret@invalid.invalid/x.git",
    )
    code, status = _run(repos)
    assert code == 1
    assert status["check"] == {"ok": False, "error": "fetch_failed"}
    assert [r["tag"] for r in status["releases"]] == ["eve-v0.0.1", "eve-v0.0.0"]
    assert "ghp_secret" not in json.dumps(status)


def test_no_branch(tmp_path: Path) -> None:
    host = tmp_path / "host"
    _git(tmp_path, "init", "-q", "-b", "main", str(host))
    _commit(host, "x", {"a.txt": "a"})
    code = eve_updater.check(host, tmp_path / "state", None, fetch=False)
    status = json.loads((tmp_path / "state" / "status.json").read_text())
    assert code == 1
    assert status["check"] == {"ok": False, "error": "no_branch"}
    assert status["releases"] == []


def test_credentials_never_logged(caplog: pytest.LogCaptureFixture, repos: dict[str, Path]) -> None:
    _git(
        repos["host"],
        "remote",
        "set-url",
        "origin",
        "https://user:ghp_secret@invalid.invalid/x.git",
    )
    with caplog.at_level("WARNING"):
        _run(repos)
    assert "ghp_secret" not in caplog.text


def test_reference_is_not_a_summary() -> None:
    text = (
        "## [0.0.1]\n\n### Tính năng\n\n"
        "- **Eve trên điện thoại** (M9 PR10a, vòng 12 P1\u2013P3):\n"
        "  - **Cài Eve lên máy** như một ứng dụng. Chi tiết.\n"
        "    còn nữa\n"
        "  - Mục thứ hai.\n"
        "- Màn hình Công cụ (M11, EVE-103): tab Công cụ có tìm kiếm. Thêm.\n"
    )
    items = eve_updater.parse_changelog(text, "0.0.1")[0]["items"]
    assert items == [
        {"title": "Eve trên điện thoại", "summary": "Cài Eve lên máy như một ứng dụng."},
        {"title": "Màn hình Công cụ (M11, EVE-103)", "summary": "tab Công cụ có tìm kiếm."},
    ]


def test_parse_changelog_limits() -> None:
    text = "## [0.0.1]\n\n### Tính năng\n\n" + "".join(f"- **M{i}** x.\n" for i in range(500))
    sections = eve_updater.parse_changelog(text, "0.0.1")
    assert len(sections[0]["items"]) == eve_updater.MAX_ITEMS
    assert eve_updater.parse_changelog(text, "9.9.9") == []


# ---- security review PR11a ---------------------------------------------------------------


def test_tag_on_an_old_commit_is_rejected(repos: dict[str, Path]) -> None:
    """M1: anyone who may push a tag cannot make an old commit look like the newest release."""
    work = repos["work"]
    first = _git(work, "rev-list", "--max-parents=0", "eve")
    _git(work, "tag", "eve-v9.0.0", first)
    _git(work, "push", "-q", "origin", "eve-v9.0.0")
    code, status = _run(repos)
    assert code == 1
    assert status["check"] == {"ok": False, "error": "tag_rejected"}
    assert [r["tag"] for r in status["releases"]] == ["eve-v0.0.1", "eve-v0.0.0"]


def test_tag_without_its_notes_is_rejected(repos: dict[str, Path]) -> None:
    work = repos["work"]
    _git(work, "checkout", "-q", "eve")
    _commit(work, "later", {"y.txt": "y"})  # CHANGELOG.md still says 0.0.1
    _git(work, "tag", "eve-v0.4.0")
    _git(work, "push", "-q", "origin", "eve", "eve-v0.4.0")
    _, status = _run(repos)
    assert status["check"]["error"] == "tag_rejected"
    assert "eve-v0.4.0" not in [r["tag"] for r in status["releases"]]


def test_moved_tag_is_refused_and_deleted_tag_goes(repos: dict[str, Path]) -> None:
    """L3: a release tag that moved upstream is never followed, and says so."""
    assert _run(repos)[0] == 0
    work = repos["work"]
    _git(work, "checkout", "-q", "eve")
    _commit(work, "moved", {"z.txt": "z"})
    _git(work, "tag", "-f", "eve-v0.0.1")
    _git(work, "push", "-q", "-f", "origin", "eve", "eve-v0.0.1")
    old = _git(repos["host"], "rev-parse", "eve-v0.0.1^{commit}")
    code, status = _run(repos)
    assert status["check"] == {"ok": False, "error": "tag_moved"}
    assert _git(repos["host"], "rev-parse", "eve-v0.0.1^{commit}") == old
    assert [r["tag"] for r in status["releases"]] == ["eve-v0.0.1", "eve-v0.0.0"]
    # A release tag deleted upstream goes from the host too (the moved one is put back first).
    _git(work, "push", "-q", "origin", ":refs/tags/eve-v0.0.1")
    _git(work, "push", "-q", "origin", ":refs/tags/eve-v0.0.2-rc1")
    code, status = _run(repos)
    assert code == 0
    assert _git(repos["host"], "tag", "-l", "eve-v0.0.2-rc1") == ""
    assert [r["tag"] for r in status["releases"]] == ["eve-v0.0.0"]


def test_odd_tags_do_not_empty_the_list(repos: dict[str, Path]) -> None:
    """L2: a release-named tag on a blob is skipped, the rest still shows."""
    work = repos["work"]
    blob = _git(work, "hash-object", "-w", "CHANGELOG.md")
    _git(work, "tag", "eve-v0.0.7", blob)
    _git(work, "push", "-q", "origin", "eve-v0.0.7")
    code, status = _run(repos)
    assert code == 0
    assert [r["tag"] for r in status["releases"]] == ["eve-v0.0.1", "eve-v0.0.0"]


def test_only_release_tags_are_fetched(repos: dict[str, Path]) -> None:
    _run(repos)
    assert _git(repos["host"], "tag", "-l", "v9.9.9") == ""


def test_long_lines_parse_fast() -> None:
    """L1: one long line of brackets once took seconds, growing with the square of its size."""
    import time

    text = "## [0.0.1]\n\n### Tính năng\n\n- **A** " + "[" * 1_000_000 + "\n- **B** b.\n"
    started = time.monotonic()
    items = eve_updater.parse_changelog(text, "0.0.1")[0]["items"]
    assert time.monotonic() - started < 1.0
    assert [i["title"] for i in items] == ["A", "B"]


def test_status_fits_under_the_limit() -> None:
    """L4: notes of the oldest releases go first, so Eve always gets a file it accepts."""
    item = {"title": "x" * 200, "summary": "y" * 500}
    releases = [
        {
            "tag": f"eve-v0.0.{i}",
            "version": f"0.0.{i}",
            "commit": "a" * 40,
            "migrations": None,
            "sections": [{"kind": "features", "title": "Tính năng", "items": [item] * 200}],
        }
        for i in range(10, 0, -1)
    ]
    status = {"schema": 1, "releases": releases}
    body = eve_updater.fit(status)
    assert len(body) <= eve_updater.MAX_STATUS_BYTES
    assert releases[0]["sections"]  # the newest keeps its notes
    assert not releases[-1]["sections"]
    assert len(releases) == 10


def test_checks_are_spaced_on_the_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """M2: however often Eve asks, fetches are at least the cooldown apart."""
    slept: list[float] = []
    monkeypatch.setattr(eve_updater.time, "sleep", slept.append)
    eve_updater._cool_down(tmp_path, 30)
    assert slept == []  # never fetched yet
    (tmp_path / eve_updater.LAST_FETCH_NAME).touch()
    eve_updater._cool_down(tmp_path, 30)
    assert len(slept) == 1
    assert 25 < slept[0] <= 30


def test_invisible_characters_are_dropped() -> None:
    """N1: zero-width, byte order mark, line separators and C1 controls go too."""
    dirty = "A\u200bB\ufeffC\u2028D\u0085E\u061cF\u2060G\u202eH"
    assert eve_updater.clean_text(dirty) == "ABC D EFGH"


def test_buildx_is_asked_as_root_runs_docker(tmp_path: Path) -> None:
    """K8: ``docker buildx version`` with the updater's own environment (DOCKER_CONFIG under its
    home, a fixed PATH), so a buildx installed for one user only is not counted."""
    seen: list[tuple[list[str], dict[str, str]]] = []

    def run(argv: list[str], env: dict[str, str], timeout: float, cwd: Path) -> Any:
        seen.append((argv, env))
        code = 0 if argv[:2] == ["docker", "buildx"] and "ok" in str(cwd) else 1
        return subprocess.CompletedProcess(argv, code, b"github.com/docker/buildx v0.20.0\n", b"")

    assert eve_updater.Compose(tmp_path / "ok", tmp_path / "home", run).has_buildx() is True
    assert eve_updater.Compose(tmp_path / "no", tmp_path / "home", run).has_buildx() is False
    argv, env = seen[0]
    assert argv == ["docker", "buildx", "version"]
    assert env["DOCKER_CONFIG"] == str(tmp_path / "home" / "docker")
