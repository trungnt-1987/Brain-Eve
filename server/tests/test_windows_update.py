# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Eve for Windows brings itself up to date: only what the owner signed, whole and unchanged."""

from __future__ import annotations

import asyncio
import functools
import hashlib
import json
import re
import shutil
import subprocess
from collections.abc import Callable, Coroutine, Iterator
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from eve import __version__
from eve.core import load
from eve.desktop import signed, update
from eve.desktop.host import MEETING_OVER, Desktop, DesktopReport
from eve.desktop.update import SETUP_FILE, SIGNED_FILE, WindowsUpdates
from eve.state import AppState
from eve.system.updates import UpdateService
from tests.test_desktop import SHELL, desktop, enter, settings, window  # noqa: F401

REPO = Path(__file__).resolve().parents[2]
SETUP = b"MZ" + bytes(range(256)) * 9000
FILES = "https://release-assets.githubusercontent.com/file"
KEYGEN = shutil.which("ssh-keygen")

pytestmark = pytest.mark.skipif(KEYGEN is None, reason="needs ssh-keygen")


def awaited(test: Callable[..., Coroutine[Any, Any, None]]) -> Callable[..., None]:
    @functools.wraps(test)
    def run(*args: Any, **values: Any) -> None:
        asyncio.run(test(*args, **values))

    return run


class Signer:
    """The owner's computer: ``git tag -s`` with an SSH key."""

    def __init__(self, folder: Path) -> None:
        folder.mkdir()
        self.folder = folder
        self.key = folder / "khoa"
        self._run("-q", "-t", "ed25519", "-N", "", "-C", "thu", "-f", str(self.key))
        self.public = (folder / "khoa.pub").read_text(encoding="utf-8").split()[1]

    def _run(self, *argv: str) -> None:
        subprocess.run([str(KEYGEN), *argv], check=True, capture_output=True)  # noqa: S603

    def sign(self, text: str, namespace: str = "git") -> bytes:
        path = self.folder / "tag"
        path.write_bytes(text.encode("utf-8"))
        path.with_suffix(".sig").unlink(missing_ok=True)
        self._run("-Y", "sign", "-n", namespace, "-f", str(self.key), str(path))
        return path.read_bytes() + path.with_suffix(".sig").read_bytes()

    def tag(self, version: str = "9.0.1", *, name: str | None = None, **values: Any) -> bytes:
        body = {
            "schema": 1,
            "version": version,
            "size": len(SETUP),
            "sha256": hashlib.sha256(SETUP).hexdigest(),
            "installed": 1000,
            "releases": [
                {
                    "version": version,
                    "date": "2027-01-02",
                    "sections": [
                        {
                            "kind": "features",
                            "title": "Thêm",
                            "items": [{"title": "Nhanh hơn", "summary": "Mở trong 2 giây."}],
                        }
                    ],
                }
            ],
            **values,
        }
        head = f"object {'a' * 40}\ntype commit\ntag {name or f'windows-v{version}'}\n"
        head += "tagger Chủ Eve <chu@example.com> 1798000000 +0700\n\n"
        return self.sign(head + json.dumps(body, ensure_ascii=False) + "\n")


@pytest.fixture(scope="module")
def signer(tmp_path_factory: pytest.TempPathFactory) -> Signer:
    return Signer(tmp_path_factory.mktemp("khoa") / "chu")


class GitHub:
    """The release page: what it has, and what was asked."""

    def __init__(self, tag: bytes | None, setup: bytes = SETUP) -> None:
        self.tag, self.setup = tag, setup
        self.asked: list[tuple[str, str | None]] = []
        self.cut_at: int | None = None
        self.ranges = True
        self.send_on = FILES

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url, wanted = str(request.url), request.headers.get("range")
        self.asked.append((url, wanted))
        if url.startswith(update.RELEASES):
            return httpx.Response(
                302, headers={"location": f"{self.send_on}/{url.rsplit('/')[-1]}"}
            )
        if url.endswith(SIGNED_FILE):
            return httpx.Response(200, content=self.tag) if self.tag else httpx.Response(404)
        start = int(wanted[6:-1]) if wanted and self.ranges else 0
        data = self.setup[start : self.cut_at]
        self.cut_at = None
        return httpx.Response(206 if start else 200, content=data)


@pytest.fixture
def make(tmp_path: Path, signer: Signer) -> Callable[..., WindowsUpdates]:
    home, app = tmp_path / "Eve Brain", tmp_path / "Programs" / "Eve Brain"
    home.mkdir(exist_ok=True)
    app.mkdir(parents=True, exist_ok=True)

    def one(github: GitHub, **values: Any) -> WindowsUpdates:
        async def quiet() -> bool:
            return True

        async def recording() -> bool:
            return False

        given = {
            "run_setup": lambda path, night: None,
            "quiet": quiet,
            "recording": recording,
            "keys": (signer.public,),
        }
        return WindowsUpdates(
            home, app, transport=httpx.MockTransport(github), **{**given, **values}
        )

    return one


# -- the signature  ----


def test_eve_knows_the_key_that_signs_every_release() -> None:
    text = (REPO / "deploy" / "eve-cai-dat.sh").read_text(encoding="utf-8")
    pinned = re.search(r'^RELEASE_SIGNER="ssh-ed25519 (\S+)"$', text, re.MULTILINE)
    assert pinned is not None
    assert (pinned[1],) == signed.KEYS


def test_a_signed_tag_is_read(signer: Signer) -> None:
    setup = signed.read(signer.tag(), (signer.public,))
    assert (setup.version, setup.size, setup.commit) == ("9.0.1", len(SETUP), "a" * 40)
    assert setup.releases[0].sections[0]["items"][0]["title"] == "Nhanh hơn"


def test_nothing_else_is_believed(signer: Signer, tmp_path: Path) -> None:
    good, keys = signer.tag(), (signer.public,)
    other = Signer(tmp_path / "nguoi-khac")
    begin = good.index(b"-----BEGIN")
    wrong = {
        "not signed": good[:begin],
        "changed": good.replace(b'"9.0.1"', b'"9.0.2"'),
        "a word more": good.replace(b"\n\n{", b"\n\n {", 1),
        "text behind": good + b"{}",
        "cut": good[:-60],
        "another key": other.tag(),
        "another use of the key": signer.sign(good[:begin].decode(), namespace="file"),
        "another tag": signer.tag(name="eve-v9.0.1"),
        "tag of another version": signer.tag(name="windows-v9.0.2"),
        "no tag at all": signer.sign('{"schema": 1}'),
        "not a hash": signer.tag(sha256="x"),
        "too large": signer.tag(size=signed.MAX_SETUP_BYTES + 1),
        "notes of another version": signer.tag(releases=[{"version": "9.0.0"}]),
        "not text": b"\xff" + good,
        "empty": b"",
        "endless": b"a" * (signed.MAX_BYTES + 1),
        "nonsense": good[:begin] + b"-----BEGIN SSH SIGNATURE-----\nU1NI\n" + signed.END.encode(),
    }
    for name, raw in wrong.items():
        try:
            signed.read(raw, keys)
        except signed.NotSignedError:
            continue
        pytest.fail(name)
    with pytest.raises(signed.NotSignedError):
        signed.read(good)  # with the real key


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_a_tag_made_by_git_itself(signer: Signer, tmp_path: Path) -> None:
    """The very commands of docs/ops/ky-ban-windows.md."""
    plain = signer.tag().partition(b"-----BEGIN")[0].partition(b"\n\n")[2]
    (tmp_path / "ban.json").write_bytes(plain)

    def git(*argv: str) -> bytes:
        who = ["-c", "user.name=Chủ Eve", "-c", "user.email=chu@example.com"]
        key = [
            "-c",
            "gpg.format=ssh",
            "-c",
            f"gpg.ssh.program={KEYGEN}",
            "-c",
            f"user.signingkey={signer.key}.pub",
        ]
        done = subprocess.run(  # noqa: S603
            ["git", *who, *key, *argv],  # noqa: S607
            cwd=tmp_path,
            check=True,
            capture_output=True,
        )
        return done.stdout

    git("init", "-q")
    git("commit", "-q", "--no-gpg-sign", "--allow-empty", "-m", "x")
    git("tag", "-s", "--cleanup=verbatim", "-F", "ban.json", "windows-v9.0.1")
    setup = signed.read(git("cat-file", "tag", "windows-v9.0.1"), (signer.public,))
    assert setup.version == "9.0.1"


# -- looking for a newer version  ----


@awaited
async def test_a_newer_version_is_found_and_kept(
    make: Callable[..., WindowsUpdates], signer: Signer
) -> None:
    updates = make(GitHub(signer.tag()))
    assert updates.setup is None
    assert await updates.check()
    assert updates.setup is not None
    assert updates.setup.version == "9.0.1"
    view = UpdateService(updates.folder, None).view()
    assert view.available
    assert view.newer[0].sections[0].items[0].title == "Nhanh hơn"
    # The next start knows it without asking.
    again = make(GitHub(None))
    assert again.setup is not None
    assert again.when is None


@pytest.mark.parametrize("version", ["0.0.1", __version__])
@awaited
async def test_an_older_or_the_same_version_is_nothing_new(
    make: Callable[..., WindowsUpdates], signer: Signer, version: str
) -> None:
    updates = make(GitHub(signer.tag(version)))
    assert await updates.check()
    assert updates.setup is None
    assert not (updates.folder / SIGNED_FILE).exists()


@awaited
async def test_never_back_to_an_older_offer(
    make: Callable[..., WindowsUpdates], signer: Signer
) -> None:
    github = GitHub(signer.tag("9.1.0"))
    updates = make(github)
    await updates.check()
    github.tag = signer.tag("9.0.1")
    updates.checked_at = None
    assert await updates.check()
    assert updates.setup is not None
    assert updates.setup.version == "9.1.0"


@awaited
async def test_no_answer_and_a_false_one(
    make: Callable[..., WindowsUpdates], signer: Signer
) -> None:
    updates = make(GitHub(None))
    assert await updates.check()  # the release has nothing for Windows yet
    assert updates.setup is None

    for bad in (GitHub(signer.tag().replace(b"9.0.1", b"9.0.2")), GitHub(signer.tag())):
        if bad.tag == signer.tag():
            bad.send_on = "https://evil.example/file"
        updates = make(bad)
        assert not await updates.check()
        assert updates.setup is None
        assert not any("evil" in url for url, _ in bad.asked)


# -- the update  ----


async def until(ready: Callable[[], bool]) -> None:
    for _ in range(400):
        if ready():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("it did not come")


@awaited
async def test_now_downloads_checks_and_runs_the_setup(
    make: Callable[..., WindowsUpdates], signer: Signer
) -> None:
    ran: list[bytes] = []
    github = GitHub(signer.tag())
    updates = make(github, run_setup=lambda path, night: ran.append(path.read_bytes()))
    await updates.check()
    looking = asyncio.create_task(updates.run())
    updates.choose("now")
    await until(lambda: bool(ran))
    assert ran == [SETUP]
    assert updates.phase == "installing"
    updates.choose("tonight")  # too late
    assert updates.when is None
    updates.ended(5)
    await until(lambda: updates.phase == "failed")
    assert updates.problem == "in_use"
    # The file is still right: nothing is downloaded a second time.
    asked = len(github.asked)
    updates.choose("now")
    await until(lambda: len(ran) == 2)
    assert len(github.asked) == asked
    looking.cancel()


@pytest.mark.parametrize("ranges", [True, False])
@awaited
async def test_a_cut_download_goes_on(
    make: Callable[..., WindowsUpdates], signer: Signer, ranges: bool
) -> None:
    github = GitHub(signer.tag())
    updates = make(github)
    await updates.check()
    assert updates.setup is not None
    github.cut_at, github.ranges = 1_500_000, ranges
    await updates._update(updates.setup)
    assert (updates.phase, updates.problem) == ("failed", "network")
    path = await updates._download(updates.setup)
    assert path.read_bytes() == SETUP
    assert github.asked[-1][1] == "bytes=1500000-"
    assert not (updates.folder / f"{SETUP_FILE}.part").exists()


@pytest.mark.parametrize("setup", [SETUP[:-1] + b"x", SETUP + b"x"])
@awaited
async def test_another_file_never_runs(
    make: Callable[..., WindowsUpdates], signer: Signer, setup: bytes
) -> None:
    ran: list[Path] = []
    updates = make(GitHub(signer.tag(), setup), run_setup=lambda path, night: ran.append(path))
    await updates.check()
    assert updates.setup is not None
    await updates._update(updates.setup)
    assert (updates.phase, updates.problem) == ("failed", "damaged")
    assert ran == []
    assert not list(updates.folder.glob(f"{SETUP_FILE}*"))


@awaited
async def test_a_file_changed_after_the_download_is_fetched_again(
    make: Callable[..., WindowsUpdates], signer: Signer
) -> None:
    updates = make(GitHub(signer.tag()))
    await updates.check()
    assert updates.setup is not None
    path = await updates._download(updates.setup)
    path.write_bytes(SETUP[:-1] + b"x")
    assert (await updates._download(updates.setup)).read_bytes() == SETUP


@awaited
async def test_a_full_disk_is_said_before_the_download(
    make: Callable[..., WindowsUpdates], signer: Signer, monkeypatch: pytest.MonkeyPatch
) -> None:
    github = GitHub(signer.tag())
    updates = make(github)
    await updates.check()
    assert updates.setup is not None
    monkeypatch.setattr(shutil, "disk_usage", lambda path: SimpleNamespace(free=1000))
    asked = len(github.asked)
    await updates._update(updates.setup)
    assert updates.problem == "disk"
    assert len(github.asked) == asked


@awaited
async def test_tonight_waits_for_the_night_and_a_quiet_computer(
    make: Callable[..., WindowsUpdates], signer: Signer, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[tuple[Path, bool]] = []
    hour, calm = [15], [False]

    async def quiet() -> bool:
        return calm[0]

    monkeypatch.setattr(update, "LOOK_S", 0.02)
    given: dict[str, Any] = {
        "run_setup": lambda path, night: ran.append((path, night)),
        "quiet": quiet,
        "now": lambda: datetime(2027, 1, 2, hour[0], 0),
    }
    updates = make(GitHub(signer.tag()), **given)
    await updates.check()
    updates.choose("tonight")
    # Eve was closed and opened again meanwhile.
    updates = make(GitHub(signer.tag()), **given)
    assert updates.when == "tonight"
    looking = asyncio.create_task(updates.run())
    await asyncio.sleep(0.1)
    calm[0] = True
    await asyncio.sleep(0.1)
    calm[0], hour[0] = False, 23
    await asyncio.sleep(0.1)
    assert ran == []
    calm[0] = True
    await until(lambda: bool(ran))
    assert updates.when is None  # not again every night
    updates.ended(2)
    await until(lambda: updates.phase == "failed")
    assert make(GitHub(None)).when is None
    looking.cancel()


@awaited
async def test_now_waits_for_the_end_of_a_meeting(
    make: Callable[..., WindowsUpdates], signer: Signer, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[Path] = []
    meeting = [True]

    async def recording() -> bool:
        return meeting[0]

    monkeypatch.setattr(update, "RECORDING_LOOK_S", 0.02)
    updates = make(
        GitHub(signer.tag()), run_setup=lambda path, night: ran.append(path), recording=recording
    )
    await updates.check()
    updates.choose("now")
    looking = asyncio.create_task(updates.run())
    await until(lambda: updates.waiting)
    await asyncio.sleep(0.1)
    assert (ran, updates.phase, updates.done) == ([], "downloading", len(SETUP))
    meeting[0] = False
    await until(lambda: bool(ran))
    assert not updates.waiting
    looking.cancel()


@awaited
async def test_tonight_looks_again_after_a_meeting(
    make: Callable[..., WindowsUpdates], signer: Signer, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[Path] = []
    hour, meeting = [23], [True]

    async def recording() -> bool:
        return meeting[0]

    monkeypatch.setattr(update, "RECORDING_LOOK_S", 0.02)
    updates = make(
        GitHub(signer.tag()),
        run_setup=lambda path, night: ran.append(path),
        recording=recording,
        now=lambda: datetime(2027, 1, 2, hour[0], 0),
    )
    await updates.check()
    updates.choose("tonight")
    looking = asyncio.create_task(updates.run())
    await until(lambda: updates.waiting)
    meeting[0], hour[0] = False, 9
    await until(lambda: updates.phase == "idle")
    assert (ran, updates.when, updates.waiting) == ([], "tonight", False)
    looking.cancel()


@awaited
async def test_somebody_comes_back_during_the_download(
    make: Callable[..., WindowsUpdates], signer: Signer
) -> None:
    ran: list[tuple[Path, bool]] = []
    calm = [True, False]

    async def quiet() -> bool:
        return calm.pop(0)

    updates = make(
        GitHub(signer.tag()),
        run_setup=lambda path, night: ran.append((path, night)),
        quiet=quiet,
        now=lambda: datetime(2027, 1, 2, 23, 0),
    )
    await updates.check()
    updates.choose("tonight")
    looking = asyncio.create_task(updates.run())
    await until(lambda: not calm and updates.phase == "idle")
    assert (ran, updates.when) == ([], "tonight")
    assert (updates.folder / SETUP_FILE).exists()
    # The next quiet moment.
    calm += [True, True]
    updates._wake.set()
    await until(lambda: bool(ran))
    assert ran == [(updates.folder / SETUP_FILE, True)]
    looking.cancel()


@awaited
async def test_now_stays_now_when_a_newer_one_appears(
    make: Callable[..., WindowsUpdates], signer: Signer
) -> None:
    github = GitHub(signer.tag())
    updates = make(github)
    await updates.check()
    updates.choose("now")
    github.tag, updates.checked_at = signer.tag("9.0.2"), None
    assert await updates.check()
    assert updates.setup is not None
    assert (updates.setup.version, updates.when) == ("9.0.2", "now")


@pytest.mark.parametrize(
    ("code", "problem"),
    [(1, "terms"), (2, "setup"), (4, "terms"), (5, "in_use"), (6, "disk"), (-1, "setup")],
)
@awaited
async def test_why_the_setup_did_not_work(
    make: Callable[..., WindowsUpdates], signer: Signer, code: int, problem: str
) -> None:
    ran: list[Path] = []
    updates = make(GitHub(signer.tag()), run_setup=lambda path, night: ran.append(path))
    await updates.check()
    updates.choose("now")
    looking = asyncio.create_task(updates.run())
    await until(lambda: bool(ran))
    updates.ended(code)
    await until(lambda: updates.phase == "failed")
    assert updates.problem == problem
    looking.cancel()
    # The setup had closed Eve already and brought the old one back: said after its start.
    again = make(GitHub(None))
    assert again.phase == "idle"
    again.ended(code)
    assert (again.phase, again.problem, again.when) == ("failed", problem, None)


@awaited
async def test_room_is_counted_again_when_the_file_is_there(
    make: Callable[..., WindowsUpdates], signer: Signer, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[Path] = []
    updates = make(GitHub(signer.tag()), run_setup=lambda path, night: ran.append(path))
    await updates.check()
    assert updates.setup is not None
    await updates._download(updates.setup)
    monkeypatch.setattr(shutil, "disk_usage", lambda path: SimpleNamespace(free=1000))
    await updates._update(updates.setup)
    assert (updates.problem, ran) == ("disk", [])


@awaited
async def test_what_an_update_leaves_behind_goes_away(
    make: Callable[..., WindowsUpdates], signer: Signer, monkeypatch: pytest.MonkeyPatch
) -> None:
    updates = make(GitHub(signer.tag()))
    await updates.check()
    assert updates.setup is not None
    await updates._download(updates.setup)
    updates.choose("tonight")
    monkeypatch.setattr(update, "__version__", "9.0.1")  # the new Eve starts
    assert make(GitHub(None)).setup is None
    assert list(updates.folder.iterdir()) == []


# -- the window  ----


@pytest.fixture
def offered(
    state: AppState,
    desktop: Desktop,  # noqa: F811
    make: Callable[..., WindowsUpdates],
    signer: Signer,
) -> Iterator[WindowsUpdates]:
    desktop.updates = updates = make(GitHub(signer.tag()))
    state.core.updates = UpdateService(updates.folder, None)
    yield updates
    desktop.updates = None


def test_the_window_offers_the_update(
    window: TestClient,  # noqa: F811
    offered: WindowsUpdates,
    state: AppState,
) -> None:
    enter(window)
    assert window.get("/api/desktop/update").json()["version"] is None
    assert window.post("/api/desktop/update", json={"when": "now"}).json()["when"] is None
    found = window.post("/api/desktop/update/check").json()
    assert (found["version"], found["check_ok"]) == ("9.0.1", True)
    assert found["newer"][0]["sections"][0]["items"][0]["title"] == "Nhanh hơn"
    assert window.get("/api/system/update/brief").json()["version"] == "9.0.1"
    assert window.post("/api/desktop/update", json={"when": "tonight"}).json()["when"] == "tonight"
    assert window.post("/api/desktop/update", json={"when": None}).json()["when"] is None
    assert window.post("/api/desktop/update", json={"when": "later"}).status_code == 422
    assert state.core.announce_update()
    notice = state.jobs.inbox.items()[0]
    assert "Eve trên Windows" in notice.body


def test_only_the_window_may_ask(
    window: TestClient,  # noqa: F811
    offered: WindowsUpdates,
    state: AppState,
) -> None:
    asks = {"when": "now"}
    assert window.get("/api/desktop/update").status_code == 401
    assert window.post("/api/desktop/update", json=asks).status_code == 401
    assert window.post("/api/desktop/shell/update", json={"code": 2}).status_code == 404
    assert (
        window.post("/api/desktop/shell/update", json={"code": 2}, headers=SHELL).status_code == 204
    )
    assert offered.when is None


@awaited
async def test_quiet_means_nobody_there_and_nothing_running(
    desktop: Desktop,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def report(wait: float = 0) -> DesktopReport:
        return DesktopReport(idle_s=idle)

    monkeypatch.setattr(desktop, "report", report)
    idle = 30
    assert not await desktop.quiet()
    idle = 900
    assert await desktop.quiet()
    async with load.background.turn():
        assert not await desktop.quiet()
    desktop.arriving = lambda *within: within == (MEETING_OVER,)  # paused, or still recorded
    assert not await desktop.quiet()
    assert not await desktop.recording()
    desktop.arriving = lambda *within: False
    answer = asyncio.create_task(asyncio.sleep(5), name=load.ANSWER_TASK)
    assert not await desktop.quiet()
    answer.cancel()
