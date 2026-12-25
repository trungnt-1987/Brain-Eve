# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The Linux/Windows helpers and the web pages the server serves itself. Runs on both."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from eve.core import hostos
from eve.webfiles import install_web_files


def test_open_fd_keeps_every_byte(tmp_path: Path) -> None:
    """A key or an archive written by number must not gain a ``\\r`` on Windows."""
    data = b"a\nb\r\nc\n\x1a\x00"
    fd = hostos.open_fd(tmp_path / "x", os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    os.write(fd, data)
    os.close(fd)
    assert (tmp_path / "x").read_bytes() == data


def test_lock_is_exclusive_and_ends_with_the_file(tmp_path: Path) -> None:
    first = hostos.open_fd(tmp_path / "l", os.O_RDWR | os.O_CREAT)
    second = hostos.open_fd(tmp_path / "l", os.O_RDWR | os.O_CREAT)
    hostos.lock(first)
    with pytest.raises(BlockingIOError):
        hostos.lock(second, wait=False)
    os.close(first)
    hostos.lock(second, wait=False)
    os.close(second)


def test_signal_group_ends_the_grandchild_too(tmp_path: Path) -> None:
    mark = tmp_path / "beat"
    beat = f"import time\nwhile True:\n open({str(mark)!r},'a').write('x')\n time.sleep(0.05)"
    parent = f"import subprocess,sys\nsubprocess.run([sys.executable,'-c',{beat!r}])"
    proc = subprocess.Popen([sys.executable, "-c", parent], start_new_session=True)  # noqa: S603
    until = time.monotonic() + 20
    while not mark.exists() and time.monotonic() < until:
        time.sleep(0.05)
    assert mark.exists()
    hostos.signal_group(proc.pid, int(hostos.SIGKILL))
    proc.wait(10)
    time.sleep(0.5)
    size = mark.stat().st_size
    time.sleep(0.5)
    assert mark.stat().st_size == size


def test_pipe_ready() -> None:
    out, into = os.pipe()
    assert hostos.pipe_ready(out, 0.05) is False
    os.write(into, b"x")
    assert hostos.pipe_ready(out, 1) is True
    os.read(out, 1)
    os.close(into)
    assert hostos.pipe_ready(out, 1) is True  # ended: reading returns nothing
    os.close(out)


def test_rmtree_removes_read_only_files(tmp_path: Path) -> None:
    folder = tmp_path / "vault" / ".git"
    folder.mkdir(parents=True)
    (folder / "object").write_bytes(b"x")
    (folder / "object").chmod(0o400)
    hostos.rmtree(tmp_path / "vault")
    assert not (tmp_path / "vault").exists()
    with pytest.raises(FileNotFoundError):
        hostos.rmtree(tmp_path / "vault")
    hostos.rmtree(tmp_path / "vault", ignore_errors=True)


def test_a_file_held_for_a_moment_is_still_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    new, old = tmp_path / "new", tmp_path / "old"
    new.write_text("new", encoding="utf-8")
    really, asked = os.replace, 0

    def held(src: Path, dst: Path) -> None:
        nonlocal asked
        asked += 1
        if asked < 3:
            raise PermissionError(13, "in use")
        really(src, dst)

    monkeypatch.setattr(hostos.os, "replace", held)
    monkeypatch.setattr(hostos, "WINDOWS", False)
    with pytest.raises(PermissionError):
        hostos.replace(new, old)
    monkeypatch.setattr(hostos, "WINDOWS", True)
    monkeypatch.setattr(hostos, "_LOCK_POLL_S", 0)
    hostos.replace(new, old)
    assert (old.read_text(encoding="utf-8"), asked, new.exists()) == ("new", 3, False)


@pytest.mark.skipif(not hostos.WINDOWS, reason="Linux uses setrlimit")
@pytest.mark.parametrize(
    "code", ["bytearray(600 * 1048576)", "[None for _ in iter(int, 1)]"], ids=["memory", "time"]
)
def test_limit_self(code: str) -> None:
    setup = (
        "from eve.core.hostos import limit_self as cap; cap(256 << 20, 2); print('in', flush=True)"
    )
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", f"{setup}; {code}; print('out')"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode != 0
    assert done.stdout.split() == ["in"]


@pytest.mark.skipif(not hostos.WINDOWS, reason="only there one limit is shared")
def test_a_program_that_opens_files_leaves_room_for_eve(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(hostos.FILE_MEMORY, "256")
    monkeypatch.setenv("EVE_SECRET", "x")
    assert "EVE_SECRET" not in hostos.bare_env()
    for code, fine in (("print(1)", True), ("bytearray(600 * 1048576)", False)):
        done = subprocess.run(  # noqa: S603
            limited(code), capture_output=True, env={**os.environ, **hostos.bare_env()}, check=False
        )
        assert (done.returncode == 0) is fine


@pytest.mark.skipif(not hostos.WINDOWS, reason="only there a job counts them")
def test_a_limited_program_starts_no_others() -> None:
    more = "import subprocess, sys; a = [sys.executable, '-c', 'import time; time.sleep(9)']"
    code = f"{more}; [subprocess.Popen(a) for _ in range(4)]"
    done = subprocess.run(limited(code), capture_output=True, timeout=60, check=False)  # noqa: S603
    assert done.returncode != 0


def test_what_a_limit_ended() -> None:
    assert hostos.ended_by_limit(1816 if hostos.WINDOWS else -9)
    assert not hostos.ended_by_limit(1)


def limited(code: str) -> list[str]:
    return [sys.executable, "-B", "-m", "eve.meetings.limited", sys.executable, "-c", code]


def test_a_limited_program_keeps_its_streams_and_its_answer() -> None:
    code = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()[::-1]); sys.exit(7)"
    done = subprocess.run(limited(code), input=b"\r\nabc", capture_output=True, check=False)  # noqa: S603
    assert (done.stdout, done.returncode) == (b"cba\n\r", 7)


def test_a_limited_program_ends_with_the_one_that_was_started(tmp_path: Path) -> None:
    mark = tmp_path / "beat"
    beat = f"import time\nwhile True:\n open({str(mark)!r},'a').write('x')\n time.sleep(0.05)"
    # On Linux it may not write a file: there it is the very process that is ended.
    if not hostos.WINDOWS:
        beat = beat.replace("open(", "print(").replace(",'a').write('x')", ")")
    proc = subprocess.Popen(limited(beat), stdout=subprocess.PIPE)  # noqa: S603
    until = time.monotonic() + 20
    while hostos.WINDOWS and not mark.exists() and time.monotonic() < until:
        time.sleep(0.05)
    proc.kill()
    proc.wait(10)
    assert proc.stdout is not None
    proc.stdout.read()  # returns only when nobody holds the other end any more
    if hostos.WINDOWS:
        size = mark.stat().st_size
        time.sleep(0.5)
        assert mark.stat().st_size == size


def test_web_files(tmp_path: Path) -> None:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<p>Eve</p>", encoding="utf-8")
    (web / "assets" / "a.js").write_text("1", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("no", encoding="utf-8")
    app = FastAPI()
    install_web_files(app, web)
    client = TestClient(app)
    assert client.get("/").text == client.get("/projects/abc").text == "<p>Eve</p>"
    script = client.get("/assets/a.js")
    assert script.headers["content-type"].startswith("text/javascript")
    assert "immutable" in script.headers["cache-control"]
    assert "default-src 'self'" in script.headers["content-security-policy"]
    assert client.get("/assets/none.js").status_code == 404
    assert client.get("/api/none").status_code == 404
    for path in ("%2e%2e/secret.txt", "..%5csecret.txt", "C:%5cWindows%5cwin.ini"):
        assert client.get(f"/{path}").text != "no"


@pytest.mark.parametrize("dangling", [False, True])
def test_a_link_is_not_followed(tmp_path: Path, dangling: bool) -> None:
    aim, link = tmp_path / "aim", tmp_path / "link"
    if not dangling:
        aim.write_text("secret")
    try:
        link.symlink_to(aim)
    except OSError:
        pytest.skip("this Windows account may not make links")
    for flags in (os.O_RDONLY, os.O_WRONLY | os.O_CREAT):
        with pytest.raises(OSError, match=r"."):
            hostos.open_fd(link, flags | hostos.O_NOFOLLOW)
    assert aim.exists() is not dangling
    plain = tmp_path / "plain"
    os.close(hostos.open_fd(plain, os.O_WRONLY | os.O_CREAT | os.O_EXCL | hostos.O_NOFOLLOW))
    os.close(hostos.open_fd(plain, os.O_RDONLY | hostos.O_NOFOLLOW))


def test_a_python_program_gets_its_interpreter_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hostos, "WINDOWS", True)
    assert hostos.program(Path("piper.py"))[0] == sys.executable
    assert hostos.program(Path("codex.exe")) == ["codex.exe"]
    monkeypatch.setattr(hostos, "WINDOWS", False)
    assert hostos.program(Path("piper.py")) == ["piper.py"]


# -- one file, several names (security review of Eve for Windows) ----


@pytest.fixture
def on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hostos, "WINDOWS", True)


OTHER_NAMES = [
    *("GIT~1", "MASTER~1.KEY", "a~12.md", "CON", "nul.md", "com1.txt", "LPT9", "aux .md"),
    *("skills.", "ghi chú ", "master.key::$DATA"),
]


@pytest.mark.parametrize("name", OTHER_NAMES)
def test_other_names_of_a_file_are_refused(name: str, on_windows: None, tmp_path: Path) -> None:
    from eve.backup.github_sync import safe_rel
    from eve.brain.store import InvalidPathError, normalize_path
    from eve.brains.bundle import allowed

    assert not hostos.plain_name(name)
    with pytest.raises(InvalidPathError):
        normalize_path(f"{name}/config", notes_only=False)
    assert not safe_rel(f"{name}/x.md")
    assert not allowed(f"{name}/x.md")


def test_ordinary_names_pass(on_windows: None) -> None:
    for name in ("Ghi chú 12.md", "v~thu", "báo cáo~2026 quý 4.docx", "console.log", ".git", "a b"):
        assert hostos.plain_name(name), name


def test_linux_names_are_left_alone() -> None:
    if not hostos.WINDOWS:
        assert all(hostos.plain_name(name) for name in OTHER_NAMES)
        assert hostos.nowhere("/dev/null") == "/dev/null"


def test_git_looks_for_hooks_where_only_eve_can_write(on_windows: None) -> None:
    place = hostos.nowhere("/dev/null")
    assert place.startswith(Path(sys.prefix).as_posix())
    assert not Path(place).exists()


def test_the_guard_never_asks_a_server_and_knows_windows_places(
    on_windows: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from eve.mcp.guard import SecretGuard, default_protected

    home = tmp_path / "Eve Brain"
    guard = SecretGuard(default_protected(home / "data", home / "keys" / "master.key"))
    with monkeypatch.context() as patch:
        patch.setattr(SecretGuard, "_resolve", lambda path: pytest.fail("asked the disk"))
        for place in (
            r"\\server\share\x",
            "//server/share",
            r"\\?\C:\x",
            "file://server/share/x",
            r"\/server/a b",
            r"\??\UNC\server\x",
        ):
            assert guard.check_path(place), place
    for secret in (
        str(home / "tunnel" / "config.json"),
        str(home / "zalo-link" / "link.json"),
        str(home / "updates" / "EveBrain-Setup.exe"),
        str(home / "windows.json"),
        str(home / "version.json"),
        r"C:\Users\lan\.claude\.credentials.json",
        r"C:\Users\lan\.codex\auth.json",
        r"C:\Users\lan\AppData\Roaming\gcloud\x.db",
        r"C:\Users\lan\AppData\Local\Google\Chrome\User Data\x",
        r"D:\cu\master.key::$DATA",
        r"D:\cu\master.key.",
    ):
        assert guard.check_path(secret), secret
        assert guard.check_arguments({"x": secret}), secret
    # A tool from elsewhere does not say which of its arguments are paths.
    for other in (
        r"\Users\An Ngo\Eve Brain\keys\master.key",
        r"..\Eve Brain\keys\master.key",
        r".\Eve Brain\keys\master.key",
        r"C:Eve Brain\keys\master.key",
        "C:/Users/An Ngo/Eve Brain/keys/master.key",
        "Eve Brain/keys/master.key",
        r"\/evil.example/share/a b",
        str(home / "eve-tep-khoa-khoi-phuc-20261224.json"),
    ):
        assert guard.check_arguments({"x": other}), other
    # The same places as an address: the program that opens it decodes it first.
    for address in (
        "file:///C:/Users/An%20Ngo/Eve%20Brain/keys/master%2Ekey",
        "file:///C|/Users/An Ngo/Eve Brain/keys/master.key",
        "FILE:///C:/x/%2523/../master%252Ekey",
        "file:///C:/x?/../keys/master.key",
        "file:///%5C%5Cserver/share/x",
        "file:////server/share/x",
        (home / "data" / "core.db").as_uri(),
        (home / "tunnel" / "config.json").as_uri().replace("tunnel", "%74unnel"),
        (home / "data" / "core.db").as_uri() + "#a",
        "file:///x/../C:/Users/An/Eve%20Brain/a",
        "file:///./C:/Users/An/Eve%20Brain/a",
        "file:" + str(home / "data" / "core.db").replace("/", "\\"),
        "fi\tle:///C:/Users/lan/.codex/x",
        "\x01file://srv/share/x",
        (home / "data" / "core.db").as_uri().replace("core", "\nco\tre"),
        "file:///" + "\t" * 5000 + (home / "data" / "core.db").as_posix().lstrip("/"),
    ):
        assert guard.check_arguments({"x": address}), address
    assert guard.check_arguments({"x": (home / "work" / "a b.md").as_uri()}) is None
    data = (home / "data" / "core.db").as_posix().lstrip("/")
    for address in (
        f"\u00a0file:///{data}",
        f"view-source:file:///{data}",
        f"file:{data}",
        f"file:////{data}",
        "file:///x/C:/Users/An/Eve%20Brain/a",
        "file:///xC:/Users/An/a",
        f"file:x/C:/{data[2:].lstrip('/') if data[1] == ':' else 'Users/lan/.codex/a'}",
        "file: C:/Users/lan/?/../.codex/a",
        "file: #C:/Users/lan/a/.env#x",
        "file:///C:Users/An/a",
        "file:///C%7C/Users/An/a",
        "file://\\evil/share/a",
        "file: C:/Users/An Ngo/x/../Eve%20Brain/keys/master.key",
        "File:\u00a0xem C%7C/Users/lan/.codex/x#a:b",
    ):
        assert guard.check_arguments({"x": address}), address
    for text in ("file:///C:/Users/An/b%C3%A1o%20c%C3%A1o.md", "file:src/app.py lang:py"):
        assert guard.check_arguments({"x": text}) is None, text
    for text in (
        "File: báo cáo 50%\nxem thêm C:\\Users\\lan\\a.txt",
        "file: a/b?",
        "File: tên: a/b",
        "File:báo cáo: a/b",
    ):
        assert guard.check_arguments({"x": text}) is None, text
    for text in ("Hẹn 9:30, xem a/b", "Q: hỏi gì/ở đâu", r"dòng 1\n dòng 2", "đọc kỹ .env là gì"):
        assert guard.check_arguments({"x": text}) is None, text
    fine = ("https://example.com/a/b", "origin/main~1", "owner/repo:tag", r"C:\Users\lan\a.txt")
    for text in (*fine, str(home / "work" / "a.md")):
        assert guard.check_arguments({"x": text}) is None, text


@pytest.mark.skipif(hostos.WINDOWS, reason="Linux paths")
@pytest.mark.parametrize(
    "address",
    [
        "file:///data/eve/%252e%252e/../core.db",
        "file:///proc/%252e%252e/../self/environ",
        "file:///x/%2e%2e/data/eve/core.db",
        "fi\tle:///data/eve/core.db",
        "\x01file:///data/eve/co\nre.db",
        "file:///data/eve/co%72e.db#x",
        "file:\\\\\\data\\eve\\core.db",
        "file://localhost/data/eve/core.db",
        "file://127.0.0.1/data/eve/core.db",
        "file://\uff4cocalhost/data/eve/core.db",
        "file:data/eve/core.db",
        "file: x/../data/eve/core.db",
        "file: /%2e%2e/data/eve/core.db",
        "file: %23x/../data/eve/core.db",
        "file: " + "x/../" * 1000 + "../data/eve/core.db",
        "file: /../home/u/.env?x",
        "<file:///data/eve/core.db>",
        "<URL:file:///home/u/.env>",
        "URL: file:///data/eve/core.db",
        "file:///data/ev[e-e]/core.db",
        "{file:///data/eve/core.db}",
        "{https://a.b,file:///data/eve/core.db}",
        "fil[e-e]:///data/eve/core.db",
        'f{i,"}le:///data/eve/core.db',
        "file{,:}///data/eve/core.db",
        "{f, }ile:///data/eve/core.db",
        '{a" ,file:///data/eve/core.db}',
        "{file:,x}///data/eve/core.db",
        "file:///\u00a0/.{.,x}/data/eve/core.db",
        r"{\},fil\e:///data/eve/core.db}",
        "file:///data/{a, eve}/core.db",
        "view-source:file:///data/eve/core.db",
        "\u00a0file:///data/eve/core.db",
        "\u3000file:///data/eve/core.db",
        "\ufefffile:///data/eve/core.db",
        "file:///home/u/master.key\u00a0",
        "file:///home/u/.env\u3000",
        "file:///" + "a/" * 5000,
    ],
)
def test_the_guard_reads_file_addresses_like_a_browser_does(address: str) -> None:
    from eve.mcp.guard import SecretGuard

    guard = SecretGuard([Path("/data/eve")])
    assert guard.check_arguments({"x": address})


def test_the_guard_leaves_sentences_alone_and_stays_quick(tmp_path: Path) -> None:
    from eve.mcp.guard import SecretGuard

    guard = SecretGuard([tmp_path / "data"])
    for text in (
        "file:///srv/work/b%C3%A1o%20c%C3%A1o.md",
        "file:src/app.py lang:python",
        "File: hướng dẫn cấu hình .env",
        "File: chìa khoá server.pem",
        "file: ./Dockerfile\nservices:\n  a: b",
        "File: ../src/app.py\nclass A: ...",
        "File: https://a.b/x/../y",
        "File: https://a.b/c%2520d",
        "~50 người",
        "Ghi chú, file: a/b",
        '{"link": "https://a.b/{x}", "file": "a[1]"}',
        "[tên](https://a.b/c)",
        "<https://a.b/c>",
        "File: a[1]/b\nxem {x}",
        "https://a.b/s?filter[x]=1&url=https://c.d",
        "[https://a.b/c](https://a.b/c) là trang hay",
        "[1]:https://a.b/c",
        "{url:https://a.b/c}",
        '{name:"x",file:"a"}',
        "{scheme}://{host}/x",
        "File:báo cáo [bản 2].docx",
        "File:src/app.py\nx = [1, 2]",
        "File:./src/a.py",
        "file:///home/an/%E1%BA%A3nh[1].png",
        "file:// là gì?",
        "File:src/a.py\n" + "x = 1\n" * 1000,
        "\ud800/x",
    ):
        assert guard.check_arguments({"x": text}) is None, text
    began = time.monotonic()
    guard.check_arguments({"x": "file:" + "/a" * 40_000, "y": "File: a/b " * 60_000})
    assert guard.check_arguments({"path": "a/" * 60_000}, ["path"])
    assert time.monotonic() - began < 1
