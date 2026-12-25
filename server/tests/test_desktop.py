# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Eve for Windows (ADR 0029): the window's key, tickets, the account without a password, the
lock, the settings page and the start command. Runs on Linux too: nothing here is Windows only."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import tomllib
import urllib.request
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from packaging.requirements import Requirement

from eve import __version__
from eve.auth.models import AuthSession, User
from eve.auth.passwords import WeakPasswordError
from eve.auth.service import DESKTOP_AGENT, WeakPinError
from eve.backup.cloud import new_code, show_code
from eve.channels.zalo_personal import write_link
from eve.core import hostos, load
from eve.core.config import Settings
from eve.core.db import utcnow
from eve.core.errors import ConflictError
from eve.desktop import routes, start
from eve.desktop.helpers import Helper, Helpers, zalo_helper
from eve.desktop.host import LOCKED_TITLES, Desktop, account_name, read_settings, unknown_password
from eve.desktop.returns import back_to_eve
from eve.desktop.sizes import folder_mb
from eve.jobs.push import PushMessage
from eve.providers.claude_login import ClaudeLogin, ClaudeSessions, LoginStatus
from eve.providers.claude_signin import SignInFailedError
from eve.state import AppState

KEY = secrets.token_hex(32)
PORT = 8123
BASE = f"http://127.0.0.1:{PORT}"
PUBLIC = "https://abc.trycloudflare.com"
AWAY = {"Host": "abc.trycloudflare.com", "Origin": PUBLIC}
SHELL = {"X-Eve-Desktop": KEY}
PIN = "493817"
PASSWORD = "mat khau rieng cua Eve 27"


@pytest.fixture
def desktop(state: AppState, tmp_path: Path) -> Desktop:
    home = tmp_path / "Eve Brain"
    home.mkdir()
    state.core.desktop = Desktop(KEY, home, state.auth, port=PORT)
    return state.core.desktop


@pytest.fixture
def settings(settings: Settings) -> Settings:
    """As ``start.environment`` sets them (``test_environment_...`` looks at that)."""
    return settings.model_copy(
        update={
            "strict_hosts": True,
            "allowed_hosts": ["127.0.0.1", "localhost"],
            "allowed_origins": [BASE],
            "trusted_proxy_header": "CF-Connecting-IP",
            "trusted_proxy_cidrs": ["127.0.0.1/32"],
        }
    )


@pytest.fixture
def window(app_and_state: tuple[object, AppState], desktop: Desktop) -> Iterator[TestClient]:
    """The page in the Eve window: this computer, this address."""
    with TestClient(
        app_and_state[0],  # type: ignore[arg-type]
        base_url=BASE,
        headers={"Origin": BASE},
        client=("127.0.0.1", 50001),
    ) as client:
        yield client


def enter(window: TestClient) -> dict[str, object]:
    """What the window does when it starts. Returns the session."""
    ticket = window.post("/api/desktop/shell/ticket", headers=SHELL)
    assert ticket.status_code == 200, ticket.text
    opened = window.get(ticket.json()["path"], follow_redirects=False)
    assert opened.status_code == 303, opened.text
    assert opened.headers["location"] == "/"
    session: dict[str, object] = window.get("/api/auth/session").json()
    window.headers["X-CSRF-Token"] = str(session["csrf_token"])
    return session


def protect(window: TestClient) -> None:
    body = {"pin": PIN, "password": PASSWORD}
    assert window.post("/api/desktop/protect", json=body).status_code == 204


# -- who may ask ----


def test_nothing_is_there_without_the_window(client: TestClient) -> None:
    for path in ("/api/desktop/shell/events", "/api/desktop/open?ticket=x"):
        assert client.get(path, headers=SHELL).status_code == 404


@pytest.mark.parametrize("key", [None, "", KEY[:-1], KEY + "0", "é"])
def test_the_wrong_key_finds_nothing(window: TestClient, key: str | None) -> None:
    headers = {} if key is None else {"X-Eve-Desktop": key.encode("latin-1")}
    answer = window.post("/api/desktop/shell/ticket", headers=headers)
    assert answer.status_code == 404


def test_the_key_does_not_work_through_remote_access(window: TestClient, state: AppState) -> None:
    """cloudflared connects from this computer too: the Host tells it apart."""
    state.core.remote._tunnel_url = lambda: PUBLIC  # type: ignore[method-assign]
    visitor = {**AWAY, "CF-Connecting-IP": "203.0.113.5"}
    for headers, status in ((visitor, 404), (AWAY, 403), ({"Host": "eve.local"}, 403)):
        answer = window.get("/api/desktop/shell/events", headers={**SHELL, **headers})
        assert answer.status_code == status
        ticket = window.post("/api/desktop/shell/ticket", headers=SHELL).json()["path"]
        assert window.get(ticket, headers=headers).status_code == status


def test_a_ticket_works_once_and_for_thirty_seconds(state: AppState, tmp_path: Path) -> None:
    now = [100.0]
    desktop = Desktop(KEY, tmp_path, state.auth, port=PORT, clock=lambda: now[0])
    first, second = desktop.ticket(), desktop.ticket()
    desktop.open(first)
    with pytest.raises(Exception, match="used or ran out"):
        desktop.open(first)
    now[0] += 31
    with pytest.raises(Exception, match="used or ran out"):
        desktop.open(second)


# -- the account ----


def test_the_first_window_makes_the_owner(window: TestClient, state: AppState) -> None:
    session = enter(window)
    assert (session["desktop"], session["no_secret"], session["first_run"]) == (True, True, True)
    assert session["welcome"] is False
    assert session["lock_minutes"] == 0
    assert state.auth.has_owner()
    assert window.post("/api/desktop/first-run/done").status_code == 204
    assert window.get("/api/auth/session").json()["first_run"] is False
    assert enter(window)["username"] == session["username"]  # the same account next time


def test_account_names_from_windows_names() -> None:
    assert account_name("Nguyễn Văn Đức") == "nguyen.van.duc"
    assert account_name("PC-Của-Tôi") == "pc.cua.toi"
    assert account_name("An") == "eve.an"
    assert account_name("田中") == "eve"
    assert account_name("x" * 90) == "x" * 64
    assert len(unknown_password("eve")) == 64


def test_no_secret_needs_no_confirmation_until_there_is_one(
    window: TestClient, state: AppState
) -> None:
    enter(window)
    user = 1
    state.auth.confirm_secret(user, "-")
    state.auth.confirm_totp(user, "-")
    protect(window)
    with pytest.raises(Exception, match="not valid"):
        state.auth.confirm_secret(user, "-")
    state.auth.confirm_secret(user, PIN)
    state.auth.confirm_secret(user, PASSWORD)


def test_the_first_pin_comes_with_a_password(window: TestClient, state: AppState) -> None:
    enter(window)
    answer = window.put("/api/auth/pin", json={"pin": PIN, "totp": "-"})
    assert answer.status_code == 409
    with pytest.raises(WeakPinError):
        state.auth.protect(1, "111111", PASSWORD)
    with pytest.raises(WeakPasswordError):
        state.auth.protect(1, PIN, "ngan")
    protect(window)
    with pytest.raises(ConflictError):
        state.auth.protect(1, "583920", PASSWORD + " moi")


def test_remote_access_needs_a_password_first(window: TestClient) -> None:
    enter(window)
    answer = window.post("/api/remote-access/enable", json={"mode": "quick", "code": "-"})
    assert answer.status_code == 400
    assert "choose a password first" in answer.text


def test_a_browser_cannot_pass_for_the_window(window: TestClient, state: AppState) -> None:
    enter(window)
    protect(window)
    name = window.get("/api/auth/session").json()["username"]
    window.cookies.clear()
    sign_in = {"username": name, "password": PASSWORD}
    agent = {"User-Agent": DESKTOP_AGENT + "9"}
    # On this computer Eve opens in its window: no password is even looked at.
    refused = window.post("/api/auth/login", json=sign_in, headers=agent)
    assert refused.status_code == 403
    # Through Remote access the password works, without the powers of the window.
    state.core.remote._tunnel_url = lambda: PUBLIC  # type: ignore[method-assign]
    away = {**AWAY, "CF-Connecting-IP": "203.0.113.5", **agent}
    answer = window.post("/api/auth/login", json=sign_in, headers=away)
    assert answer.status_code == 200, answer.text
    assert answer.json()["desktop"] is False
    window.headers["Cookie"] = answer.headers["set-cookie"].split(";")[0]
    for path in ("/api/desktop", "/api/desktop/update"):
        assert window.get(path, headers=away).status_code == 403


# -- the lock ----


def lock(window: TestClient, reason: str = "user") -> bool:
    answer = window.post("/api/desktop/shell/lock", headers=SHELL, json={"reason": reason})
    return bool(answer.json()["locked"])


def test_without_a_pin_nothing_locks(window: TestClient) -> None:
    enter(window)
    assert lock(window) is False
    window.post("/api/auth/lock")
    assert window.get("/api/auth/session").json()["locked"] is False


def test_closing_and_opening_does_not_unlock(window: TestClient, state: AppState) -> None:
    enter(window)
    protect(window)
    assert enter(window)["locked"] is False
    assert lock(window) is True
    assert enter(window)["locked"] is True
    # Wrong PINs end the session; the next window is locked all the same.
    codes = [window.post("/api/auth/unlock", json={"pin": "000000"}).status_code for _ in range(5)]
    assert codes[-1] == 401
    assert enter(window)["locked"] is True
    # A sign-in elsewhere cleans up ended sessions, but not what this one remembers.
    state.auth.purge_expired()
    assert enter(window)["locked"] is True
    assert window.post("/api/auth/unlock", json={"password": PASSWORD}).status_code == 200
    window.headers["X-CSRF-Token"] = window.get("/api/auth/session").json()["csrf_token"]
    assert enter(window)["locked"] is False


def test_signed_out_from_another_device_opens_locked(window: TestClient, state: AppState) -> None:
    enter(window)
    protect(window)
    with state.core.db.session() as session:
        session.query(AuthSession).update({"revoked_at": utcnow()})
    assert enter(window)["locked"] is True


def test_an_idle_window_opens_locked(window: TestClient, state: AppState) -> None:
    enter(window)
    protect(window)
    state.auth.set_lock_minutes(1, 5)
    with state.core.db.session() as session:
        session.query(AuthSession).update({"last_seen_at": utcnow() - timedelta(minutes=9)})
    assert state.auth.desktop_locked() is True
    assert enter(window)["locked"] is True


def test_restored_data_opens_locked(state: AppState, tmp_path: Path) -> None:
    first_open(state, tmp_path)
    state.auth.protect(1, PIN, PASSWORD)
    with state.core.db.session() as session:
        session.query(AuthSession).delete()
    again = Desktop(KEY, tmp_path, state.auth, port=PORT, start_locked=True)
    again.open(again.ticket())
    assert state.auth.desktop_locked() is True


def first_open(state: AppState, home: Path) -> Desktop:
    desktop = Desktop(KEY, home, state.auth, port=PORT)
    desktop.open(desktop.ticket())
    return desktop


def test_windows_locks_eve_only_when_wanted(window: TestClient) -> None:
    enter(window)
    refused = window.patch("/api/desktop", json={"lock_with_windows": True})
    assert refused.status_code == 403
    protect(window)  # "Lưu và bật khoá"
    assert window.get("/api/desktop").json()["lock_with_windows"] is True
    window.patch("/api/desktop", json={"lock_with_windows": False})
    assert lock(window, "windows") is False
    assert window.patch("/api/desktop", json={"lock_with_windows": True}).status_code == 200
    assert lock(window, "windows") is True


def test_without_a_pin_windows_does_not_lock_eve(
    window: TestClient, state: AppState, desktop: Desktop
) -> None:
    enter(window)
    protect(window)
    with state.core.db.session() as session:
        owner = session.query(User).one().id
    state.auth.remove_pin(owner)
    assert window.get("/api/desktop").json()["lock_with_windows"] is False
    assert lock(window, "windows") is False


def test_a_new_start_takes_no_old_cookie_and_asks_for_the_pin(
    window: TestClient, state: AppState, desktop: Desktop
) -> None:
    enter(window)
    again = Desktop(KEY, desktop.home, state.auth, port=PORT)
    state.core.desktop = again
    assert window.get("/api/desktop").status_code == 401
    assert enter(window)["locked"] is False  # no PIN yet: Windows' own sign-in is enough
    protect(window)
    assert enter(window)["locked"] is False  # the same run: only the page asked again
    state.core.desktop = Desktop(KEY, desktop.home, state.auth, port=PORT)
    assert enter(window)["locked"] is True


def test_other_programs_cannot_use_up_the_tries_of_the_window(
    window: TestClient, state: AppState, desktop: Desktop
) -> None:
    wrong = "/api/desktop/open?ticket=wrong"
    state.login_limiter.limit = 10
    codes = [window.get(wrong, follow_redirects=False).status_code for _ in range(12)]
    assert codes[0] == 303
    assert codes[-1] == 429
    assert "set-cookie" not in window.get(wrong, follow_redirects=False).headers
    enter(window)
    ticket = window.post("/api/desktop/shell/ticket", headers=SHELL).json()["path"]
    assert window.get(ticket, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 404
    state.core.api_limiter.limit = 1
    anyone = {"Cookie": ""}
    window.get("/api/health", headers=anyone)
    assert window.get("/api/health", headers=anyone).status_code == 429
    assert window.get("/api/desktop").status_code == 200  # the window itself, by its cookie
    protect(window)
    lock(window, "user")
    assert window.post("/api/auth/unlock", json={"pin": PIN}).status_code == 200
    assert window.get("/api/desktop").status_code == 200  # and by the one it got just now
    fresh = window.post("/api/desktop/shell/ticket", headers=SHELL).json()["path"]
    assert window.get(fresh, headers=anyone, follow_redirects=False).status_code == 303
    assert window.post("/api/desktop/shell/ticket", headers=SHELL).status_code == 200
    assert window.post("/api/desktop/shell/ticket").status_code == 429


def test_other_programs_cannot_lock_the_password_of_the_window(
    window: TestClient, state: AppState
) -> None:
    owner = str(enter(window)["username"])
    protect(window)
    tries = [
        window.post(
            "/api/auth/login",
            json={"username": owner, "password": "sai mat khau", "totp": ""},
            headers={"CF-Connecting-IP": f"203.0.113.{n}", "Cookie": ""},
        ).status_code
        for n in range(30)
    ]
    assert set(tries) <= {403, 429}
    with state.core.db.session() as session:
        assert session.query(User).one().failed_logins == 0
    lock(window, "user")
    assert window.post("/api/auth/unlock", json={"password": PASSWORD}).status_code == 200


@pytest.mark.parametrize("name", ["127.0.0.2", "[::1]", "eve", "pc.local", "abc.trycloudflare.com"])
def test_another_name_does_not_make_this_computer_a_visitor(
    window: TestClient, state: AppState, name: str
) -> None:
    """A local program picks its Host and its CF-Connecting-IP; the window must not pay for it."""
    owner = str(enter(window)["username"])
    protect(window)
    wrong = {"username": owner, "password": "sai mat khau", "totp": ""}
    other = {"Host": name, "Origin": f"http://{name}", "Cookie": ""}
    for visitor in ({}, {"CF-Connecting-IP": "203.0.113.5"}, {"CF-Connecting-IP": "127.0.0.1"}):
        answer = window.post("/api/auth/login", json=wrong, headers={**other, **visitor})
        assert answer.status_code in (400, 403), answer.text
    # With Remote access on, its public name belongs to visitors the tunnel names.
    state.core.remote._tunnel_url = lambda: PUBLIC  # type: ignore[method-assign]
    for visitor in ({}, {"CF-Connecting-IP": "127.0.0.1"}, {"CF-Connecting-IP": "::1"}):
        for _ in range(6):
            headers = {**AWAY, "Cookie": "", **visitor}
            assert window.post("/api/auth/login", json=wrong, headers=headers).status_code == 403
    with state.core.db.session() as session:
        assert session.query(User).one().failed_logins == 0
    visitor = {**AWAY, "Cookie": "", "CF-Connecting-IP": "203.0.113.5"}
    codes = [
        window.post("/api/auth/login", json=wrong, headers=visitor).status_code for _ in range(6)
    ]
    assert codes == [401] * 5 + [403]
    lock(window, "user")
    assert window.post("/api/auth/unlock", json={"password": PASSWORD}).status_code == 200


def test_a_doubled_host_is_nobody(window: TestClient) -> None:
    twice = [("Host", "127.0.0.1"), ("Host", "127.0.0.1"), ("CF-Connecting-IP", "203.0.113.5")]
    wrong = {"username": "x", "password": "y", "totp": ""}
    answer = window.post("/api/auth/login", json=wrong, headers=httpx.Headers(twice))
    assert answer.status_code == 400
    assert "invalid host" in answer.text


def test_the_way_of_remote_access_still_says_who_asks(state: AppState) -> None:
    from eve.security.web import from_here

    def scope(host: bytes, client: str = "127.0.0.1") -> dict[str, object]:
        return {"client": (client, 5), "headers": [(b"host", host)]}

    assert from_here(scope(b"127.0.0.1:8137"))
    assert from_here(scope(b"localhost"))
    assert not from_here(scope(b"abc.trycloudflare.com"))
    assert not from_here(scope(b"127.0.0.1", "192.168.1.9"))
    assert not from_here({"client": None, "headers": []})


# -- notices and events ----


def test_a_notice_keeps_its_words_to_itself_while_locked(
    window: TestClient, state: AppState, desktop: Desktop
) -> None:
    enter(window)
    protect(window)
    state.core.push.on_this_computer = desktop.notice
    seen: list[dict[str, object]] = []
    desktop.emit = lambda kind, **data: seen.append({"kind": kind, **data})  # type: ignore[method-assign]
    message = PushMessage("Hẹn khám", "Bác sĩ An, 15:00", url="/b/x/tasks", tag="inbox-1")
    asyncio.run(state.core.push.send_all(message))
    lock(window)
    asyncio.run(state.core.push.send_all(message))
    assert seen[0]["title"] == "Hẹn khám"
    assert seen[0]["url"] == "/b/x/tasks"
    assert seen[1] == {
        "kind": "notice",
        "title": LOCKED_TITLES["vi"],
        "body": "",
        "url": "",
        "tag": "locked",
    }


def test_events_wait_and_never_get_lost(desktop: Desktop) -> None:
    async def listen() -> None:
        last, found = await desktop.events(0, wait=0.05)
        assert found == []
        desktop.emit("report")  # between two questions
        last, found = await desktop.events(last, wait=1)
        assert [e["kind"] for e in found] == ["report"]
        threading.Timer(0.1, desktop.emit, ("show",), {"what": "log"}).start()
        began = time.monotonic()
        last, found = await desktop.events(last, wait=5)
        assert found == [{"kind": "show", "what": "log"}]
        assert time.monotonic() - began < 2
        assert (await desktop.events(0, wait=0.05))[1] == []  # a new window skips the past

    asyncio.run(listen())


# -- the settings page ----


def test_settings_are_saved_for_the_window(window: TestClient, desktop: Desktop) -> None:
    enter(window)
    shown = window.get("/api/desktop").json()
    assert (shown["close"], shown["level"], shown["limit_mb"]) == (None, "balanced", 2048)
    assert shown["version"] == __version__
    shown = window.patch("/api/desktop", json={"close": "tray", "level": "save"}).json()
    assert (shown["close"], shown["limit_mb"]) == ("tray", 1024)
    assert read_settings(desktop.home).level == "save"
    assert window.patch("/api/desktop", json={"level": "max"}).status_code == 422
    (desktop.home / "windows.json").write_text("{ broken", encoding="utf-8")
    assert read_settings(desktop.home).close is None


def test_the_level_limits_background_work_at_once(window: TestClient) -> None:
    enter(window)
    for level, turns in (("save", 1), ("balanced", 2), ("strong", 0)):
        window.patch("/api/desktop", json={"level": level})
        assert load.background.limit == turns


def test_the_device_list_names_the_window(window: TestClient) -> None:
    enter(window)
    (row,) = window.get("/api/auth/sessions").json()["sessions"]
    device = row["device"]
    assert (device["browser"], device["os"], device["kind"]) == ("Eve Brain", "Windows", "desktop")


def test_a_sign_in_elsewhere_ends_in_the_window(state: AppState, desktop: Desktop) -> None:
    """Google, Meta and the channels answer in the user's own browser, which has no session."""
    answer = back_to_eve(state.core, "/b/x/connections?google=ok", asked=True)
    assert answer.status_code == 200
    assert "location" not in answer.headers
    _, told = desktop._events[-1]
    assert (told["kind"], told["url"]) == ("open", "/b/x/connections?google=ok")
    back_to_eve(state.core, "/b/x/connections?google=expired", asked=False)
    assert len(desktop._events) == 1  # an answer nobody waits for does not raise the window
    state.core.desktop = None
    assert back_to_eve(state.core, "/b/x/connections", asked=False).status_code == 303


def test_ollama_on_this_computer(window: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    enter(window)
    monkeypatch.setattr(routes, "OLLAMA", "http://127.0.0.1:9")  # nothing listens there
    assert window.get("/api/desktop/ollama").json() == {"url": None, "models": []}

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"models": [{"name": "qwen3:8b"}]})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        routes.httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(answer), timeout=kw["timeout"]),
    )
    found = window.get("/api/desktop/ollama").json()
    assert found == {"url": "http://127.0.0.1:9", "models": ["qwen3:8b"]}


def test_a_locked_window_changes_nothing(window: TestClient) -> None:
    enter(window)
    protect(window)
    lock(window)
    assert window.get("/api/desktop").status_code == 423
    assert window.post("/api/desktop/show/data").status_code == 423


def test_folder_size(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "b").write_bytes(b"x" * 3_200_000)
    assert folder_mb(tmp_path) == 3


# -- Claude Code's own window ----


@pytest.mark.skipif(os.name != "posix", reason="runs a fake command (POSIX)")
def test_claude_signs_in_in_its_own_window(tmp_path: Path) -> None:
    fake = tmp_path / "claude"
    go = tmp_path / "go"
    fake.write_text(
        f"#!{sys.executable}\nimport os,time,pathlib\n"
        f"while not pathlib.Path({str(go)!r}).exists(): time.sleep(.02)\n"
        "pathlib.Path(os.environ['CLAUDE_CONFIG_DIR'], '.credentials.json').write_text('{}')\n"
    )
    fake.chmod(0o755)

    def status(cli: str, folder: Path) -> LoginStatus:
        return LoginStatus((folder / ".credentials.json").exists(), email="a@b.vn", plan="Max")

    login = ClaudeLogin(ClaudeSessions(tmp_path / "s"), cli=lambda: str(fake), status=status)
    run = login.start_window()
    assert login.finish_window(run) is None
    with pytest.raises(SignInFailedError):
        login.finish_window("another")
    go.touch()
    deadline = time.monotonic() + 10
    while (result := login.finish_window(run)) is None and time.monotonic() < deadline:
        time.sleep(0.05)
    assert result is not None
    assert result.email == "a@b.vn"
    assert (result.folder / ".credentials.json").is_file()
    # Stopped before it finished: nothing stays behind.
    go.unlink()
    run = login.start_window()
    login.stop(run)
    assert [p.name for p in (tmp_path / "s").iterdir()] == [result.folder.name]


# -- side programs ----


def test_side_programs_follow_their_switch(tmp_path: Path) -> None:
    wanted: list[str | None] = [None]
    now = [0.0]
    helper = Helper(
        "demo",
        [sys.executable, "-c", "import time; time.sleep(60)"],
        tmp_path,
        dict(os.environ),
        lambda: wanted[0],
    )
    helpers = Helpers(tmp_path, [helper], clock=lambda: now[0])
    helpers.step()
    assert helper.proc is None
    wanted[0] = "a"
    helpers.step()
    first = helper.proc
    assert first is not None
    wanted[0] = "b"
    helpers.step()  # another secret: a fresh start
    assert first.poll() is not None
    assert helper.proc is not None
    helper.proc.kill()
    helper.proc.wait()
    helpers.step()
    assert helper.proc is None  # it waits before it tries again
    now[0] += 4
    helpers.step()
    assert helper.proc is not None
    wanted[0] = None
    helpers.step()
    assert helper.proc is None


def test_zalo_runs_only_while_a_brain_uses_it(state: AppState, tmp_path: Path) -> None:
    (tmp_path / "zalo-link").mkdir()
    write_link(tmp_path / "zalo-link", "a" * 64, "/webhooks/ch/zalo_personal/" + "b" * 32)
    on = [False]
    helper = zalo_helper(tmp_path, tmp_path, eve_port=1, on=lambda: on[0])
    assert helper.wanted() is None  # switched off, though its link is still there
    on[0] = True
    assert helper.wanted() == "a" * 64

    assert state.core.zalo_on() is False
    state.chatbots.store.add_account(
        channel="zalo_personal", external_id="acc_1", label="Shop", actor="chu"
    )
    assert state.core.zalo_on() is True


def test_eve_only_talks_to_the_side_program_it_started(tmp_path: Path) -> None:
    said = tmp_path / "port.json"
    code = (
        "import json, os, pathlib, sys, time;"
        "pathlib.Path(sys.argv[1]).write_text(json.dumps({'port': 4321, 'pid': os.getpid()}));"
        "time.sleep(60)"
    )
    wanted: list[str | None] = [None]
    argv = [sys.executable, "-c", code, str(said)]
    helper = Helper("demo", argv, tmp_path, dict(os.environ), lambda: wanted[0], port_file=said)
    helpers = Helpers(tmp_path, [helper])
    said.write_text('{"port": 4321, "pid": 1}', "utf-8")  # left by an earlier run
    helpers.step()
    assert helpers.address("demo") is None
    wanted[0] = "a"
    helpers.step()
    for _ in range(100):
        if helpers.address("demo"):
            break
        time.sleep(0.1)
    assert helpers.address("demo") == "http://127.0.0.1:4321"
    assert helpers.address("other") is None
    assert helper.proc is not None
    helper.proc.kill()
    helper.proc.wait()
    assert helpers.address("demo") is None  # at once: its port is anybody's now
    helpers.stop()


def test_zalo_starts_when_it_is_asked_for(state: AppState, tmp_path: Path) -> None:
    core, asked = state.core, []

    class Later(Helpers):
        def address(self, name: str) -> str | None:
            asked.append(core.zalo_on())
            return "http://127.0.0.1:9" if len(asked) > 2 else None

    core.helpers = Later(tmp_path)
    assert core.zalo_on() is False
    assert asyncio.run(core.zalo_address()) == "http://127.0.0.1:9"
    assert asked == [True, True, True]  # wanted from the first question on
    core.zalo_asked -= 61
    assert core.zalo_on() is False
    core.helpers = None
    assert asyncio.run(core.zalo_address()) == core.settings.zalo_personal_url


# -- the start command ----


def start_eve(home: Path, app: Path, port: int, *more: str) -> subprocess.Popen[bytes]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("EVE_")}
    command = [sys.executable, "-m", "eve", "desktop", "--home", str(home), "--app", str(app)]
    proc = subprocess.Popen(  # noqa: S603
        [*command, "--port", str(port), *more],
        stdin=subprocess.PIPE,
        stdout=(home.parent / "eve.txt").open("ab"),  # a full pipe would stop the server
        stderr=subprocess.STDOUT,
        env={
            **env,
            "EVE_BRAIN_MIN_FREE_MB": "0",
            "PYTHONPATH": str(Path(start.__file__).parents[2]),
        },
        cwd=home.parent,
    )
    assert proc.stdin is not None
    proc.stdin.write(KEY.encode() + b"\n")
    proc.stdin.flush()
    return proc


def ask(port: int, path: str, method: str = "GET") -> dict[str, object]:
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        method=method,
        headers={**SHELL, "Origin": f"http://127.0.0.1:{port}"},
    )
    with urllib.request.urlopen(request, timeout=5) as answer:  # noqa: S310
        found: dict[str, object] = json.load(answer)
        return found


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def wait_up(home: Path, proc: subprocess.Popen[bytes]) -> int:
    """The way the window does it: the port is in ``start.json``, never guessed."""
    for _ in range(600):
        assert proc.poll() is None, (home.parent / "eve.txt").read_text("utf-8")[-3000:]
        with contextlib.suppress(OSError, ValueError):
            state = json.loads((home / "start.json").read_text("utf-8"))
            if state["phase"] == "serving":
                ask(state["port"], "/api/health")
                return int(state["port"])
        time.sleep(0.1)
    raise AssertionError("eve did not start")


def test_start_serve_and_stop_with_the_window(tmp_path: Path) -> None:
    home, port = tmp_path / "Eve Brain", free_port()
    for again in (False, True):
        proc = start_eve(home, tmp_path / "app", port)
        assert wait_up(home, proc) == port
        assert ask(port, "/api/desktop/shell/ticket", "POST")["path"]
        # The window's open question must not hold up the end.
        asking = threading.Thread(target=ask, args=(port, "/api/desktop/shell/events"), daemon=True)
        asking.start()
        time.sleep(0.5)
        began = time.monotonic()
        assert proc.stdin is not None
        proc.stdin.close()  # the window ended
        assert proc.wait(15) == start.STOPPED
        assert time.monotonic() - began < 3
        assert "Cancel " not in (tmp_path / "eve.txt").read_text("utf-8")
        assert (home / "backups").is_dir()
        assert list((home / "backups").glob("*.tar.gz")) == [], again
    assert (home / "keys" / "master.key").is_file()
    assert start.last_version(home) == __version__


def test_eve_owns_its_address_before_it_tells_anyone() -> None:
    door = start.listen(0)
    port = door.getsockname()[1]
    other = start.listen(port)  # somebody else has the wanted one: another is taken
    assert other.getsockname()[1] != port
    door.close()
    other.close()


def test_an_upgrade_makes_a_backup_first(settings: Settings, tmp_path: Path) -> None:
    home = settings.data_dir.parent
    start.ready_data(settings, home)
    backups = settings.resolved_backup_dir
    assert not list(backups.glob("*.tar.gz"))
    (home / "version.json").write_text('{"version": "0.0.9"}', encoding="utf-8")
    assert start.ready_data(settings, home) is False
    assert len(list(backups.glob("*.tar.gz"))) == 1
    assert start.last_version(home) == __version__


def test_it_refuses_rather_than_harms(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = settings.data_dir.parent
    start.ready_data(settings, home)
    (home / "version.json").write_text('{"version": "99.0.0"}', encoding="utf-8")
    with pytest.raises(start.CannotStartError, match="newer"):
        start.ready_data(settings, home)
    settings.resolved_master_key_file.unlink()
    with pytest.raises(start.CannotStartError, match="key"):
        start.ready_data(settings, home)
    monkeypatch.setattr(start, "MIN_FREE_MB", 10**9)
    with pytest.raises(start.CannotStartError) as caught:
        start.prepare(home)
    assert caught.value.reason == "disk"


def test_a_failed_upgrade_makes_one_backup_only(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = settings.data_dir.parent
    start.ready_data(settings, home)
    (home / "version.json").write_text('{"version": "0.0.9"}', encoding="utf-8")

    def broken(args: object) -> None:
        raise RuntimeError("no migration today")

    monkeypatch.setattr("eve.__main__.cmd_db", broken)
    for _ in range(3):
        with pytest.raises(RuntimeError):
            start.ready_data(settings, home)
    assert len(list(settings.resolved_backup_dir.glob("*.tar.gz"))) == 1
    assert start.last_version(home) == "0.0.9"


def back_up() -> Path:
    """Like the program's own command, which ends and lets go of the database after it."""
    from eve.__main__ import _backup_service

    service = _backup_service()
    try:
        return service.create()[0].path
    finally:
        assert service.core_db is not None
        service.core_db.dispose()


def mark(archive_or_db: Path, revision: str) -> None:
    with contextlib.closing(sqlite3.connect(archive_or_db)) as db, db:
        db.execute("UPDATE alembic_version SET version_num = ?", (revision,))


def test_a_restore_that_did_not_finish_is_finished_later(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from eve.__main__ import cmd_db

    home = settings.data_dir.parent
    start.ready_data(settings, home)
    back_up()
    start.restore_latest(settings, home)

    def broken(args: object) -> None:
        raise RuntimeError("no migration today")

    monkeypatch.setattr("eve.__main__.cmd_db", broken)
    with pytest.raises(RuntimeError):
        start.ready_data(settings, home)
    monkeypatch.setattr("eve.__main__.cmd_db", cmd_db)
    assert start.ready_data(settings, home) is True  # migrated now, and it still opens locked
    assert start.ready_data(settings, home) is False


def test_data_of_a_newer_eve_goes_back_to_a_backup_that_fits(settings: Settings) -> None:
    home = settings.data_dir.parent
    start.ready_data(settings, home)
    good = back_up()
    mark(settings.data_dir / "core.db", "c9999_future")
    newer = back_up()
    if newer == good:  # both in the same second
        pytest.skip("one archive only")
    (home / "version.json").write_text('{"version": "99.0.0"}', encoding="utf-8")
    with pytest.raises(start.CannotStartError, match="newer"):
        start.ready_data(settings, home)
    assert start.restore_latest(settings, home) == good.name
    assert start.ready_data(settings, home) is True
    assert start.last_version(home) == __version__


@pytest.mark.parametrize("damaged", [False, True])
def test_a_lost_key_comes_back_from_the_recovery_file(settings: Settings, damaged: bool) -> None:
    home, key = settings.data_dir.parent, settings.resolved_master_key_file
    start.ready_data(settings, home)
    back_up()
    kept = key.read_text("utf-8")
    key.write_bytes(b"" if damaged else b"x")
    if not damaged:
        key.unlink()
    with pytest.raises(start.CannotStartError, match="key"):
        start.ready_data(settings, home)
    with pytest.raises(start.CannotStartError, match="key"):
        start.restore_latest(settings, home)
    keys = {p.stem: p.read_text("utf-8") for p in settings.brain_keys_dir.glob("*.key")}
    code = show_code(new_code())
    text = {"format": "eve-recovery/1", "code": code, "master_key": kept, "brain_keys": keys}
    (home / "eve-tep-khoa-khoi-phuc-20261224.json").write_text(json.dumps(text), encoding="utf-8")
    start.restore_latest(settings, home)
    assert start.ready_data(settings, home) is True
    assert key.read_text("utf-8") == kept
    # Every key in plain text: not left where tools may read.
    assert not list(home.glob("*.json*khoa*")) + list(home.glob("eve-tep-khoa-*"))
    assert len(list(key.parent.glob("eve-tep-khoa-*"))) == 1


def test_the_recovery_file_also_brings_back_the_key_of_one_brain(state: AppState) -> None:
    settings = state.core.settings
    home = settings.data_dir.parent
    state.core.backup.service.create(actor="t")
    state.core.brains.close()
    state.core.db.dispose()
    keys = {p.stem: p.read_text("utf-8") for p in settings.brain_keys_dir.glob("*.key")}
    text = {
        "format": "eve-recovery/1",
        "code": show_code(new_code()),
        "master_key": settings.resolved_master_key_file.read_text("utf-8"),
        "brain_keys": keys,
    }
    for path in settings.brain_keys_dir.glob("*.key"):
        path.unlink()
    with pytest.raises(start.CannotStartError, match="no_backup"):
        start.restore_latest(settings, home)
    (home / "eve-tep-khoa-khoi-phuc-20261224.json").write_text(json.dumps(text), encoding="utf-8")
    start.restore_latest(settings, home)
    assert start.ready_data(settings, home) is True
    assert {p.stem for p in settings.brain_keys_dir.glob("*.key")} == set(keys)


def recovery_file(settings: Settings, **changes: object) -> dict[str, object]:
    keys = {p.stem: p.read_text("utf-8") for p in settings.brain_keys_dir.glob("*.key")}
    return {
        "format": "eve-recovery/1",
        "code": show_code(new_code()),
        "master_key": settings.resolved_master_key_file.read_text("utf-8"),
        "brain_keys": keys,
        **changes,
    }


@pytest.mark.parametrize("harm", ["empty", "wrong"])
def test_keys_that_do_not_open_the_backup_are_not_used(state: AppState, harm: str) -> None:
    settings = state.core.settings
    home = settings.data_dir.parent
    state.secrets.set("thu", "bi mat")
    state.core.backup.service.create(actor="t")
    good = recovery_file(settings)
    state.core.brains.close()
    state.core.db.dispose()
    (key,) = settings.brain_keys_dir.glob("*.key")
    key.write_bytes(b"" if harm == "empty" else Fernet.generate_key())
    with pytest.raises(start.CannotStartError, match="no_backup"):
        start.restore_latest(settings, home)
    (home / "eve-tep-khoa-khoi-phuc-20261224.json").write_text(json.dumps(good), encoding="utf-8")
    start.restore_latest(settings, home)
    assert start.ready_data(settings, home) is True
    assert {p.stem: p.read_text("utf-8") for p in settings.brain_keys_dir.glob("*.key")} == good[
        "brain_keys"
    ]


def test_a_backup_of_damaged_data_does_not_stand_in_the_way(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = settings.data_dir.parent
    start.ready_data(settings, home)
    first = back_up()
    second = first.with_name(first.name.replace(first.name[11:15], "2099"))
    shutil.copy2(first, second)
    asked: list[Path] = []

    def opens(settings: Settings, staged: Path) -> bool:
        asked.append(staged)
        if len(asked) == 1:
            raise sqlite3.DatabaseError("database disk image is malformed")
        return True

    monkeypatch.setattr(start, "_opens", opens)
    assert start.restore_latest(settings, home) == first.name
    assert len(asked) == 2


def test_the_recovery_file_gets_its_turn_with_a_backup_tried_without_it(
    settings: Settings,
) -> None:
    from eve.backup import restore

    home = settings.data_dir.parent
    start.ready_data(settings, home)
    archive = back_up()
    done = settings.resolved_backup_dir / restore.DONE
    (home / "version.json").write_text('{"restored": true}', encoding="utf-8")  # did not start
    done.write_text(json.dumps({"archive": archive.name, "keys": False}), encoding="utf-8")
    with pytest.raises(start.CannotStartError, match="no_backup"):
        start.restore_latest(settings, home)
    text = json.dumps(recovery_file(settings))
    (home / "eve-tep-khoa-khoi-phuc-20261224.json").write_text(text, encoding="utf-8")
    assert start.restore_latest(settings, home) == archive.name
    restore.unstage(settings)
    done.write_text(json.dumps({"archive": archive.name, "keys": True}), encoding="utf-8")
    with pytest.raises(start.CannotStartError, match="no_backup"):
        start.restore_latest(settings, home)


def test_a_start_that_ends_right_after_the_swap_still_migrates(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from eve.backup import restore

    home = settings.data_dir.parent
    start.ready_data(settings, home)
    back_up()
    start.restore_latest(settings, home)
    apply = restore.apply_pending

    def killed(settings: Settings) -> str | None:
        apply(settings)
        raise KeyboardInterrupt

    monkeypatch.setattr(restore, "apply_pending", killed)
    with pytest.raises(KeyboardInterrupt):
        start.ready_data(settings, home)
    monkeypatch.setattr(restore, "apply_pending", apply)
    assert start.ready_data(settings, home) is True


def test_half_an_unpacked_backup_does_not_fill_the_disk(settings: Settings) -> None:
    from eve.backup import restore

    home = settings.data_dir.parent
    left = home / "backups" / restore.STAGING / "20261224T000000Z"
    left.mkdir(parents=True)
    start.prepare(home)
    assert not left.exists()
    left.mkdir(parents=True)
    (home / "backups" / restore.PENDING).write_text("{}", encoding="utf-8")
    start.prepare(home)
    assert left.exists()  # a restore that waits needs it


def test_a_restore_that_was_cut_off_is_finished_not_started_over(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from eve.backup import restore

    home = settings.data_dir.parent
    start.ready_data(settings, home)
    kept = settings.resolved_master_key_file.read_text("utf-8")
    back_up()
    start.restore_latest(settings, home)
    monkeypatch.setattr(restore, "HELD_TRIES", 1)
    really = os.replace

    def held(src: Path, dst: Path) -> None:
        if Path(dst) == settings.data_dir / "core.db":
            raise PermissionError(32, "held by another program")
        really(src, dst)

    monkeypatch.setattr(restore.os, "replace", held)
    with pytest.raises(PermissionError):
        start.ready_data(settings, home)
    monkeypatch.setattr(restore.os, "replace", really)
    start.restore_latest(settings, home)  # the button of the error page
    assert start.ready_data(settings, home) is True
    assert settings.resolved_master_key_file.read_text("utf-8") == kept


def test_data_that_is_gone_is_not_started_over(settings: Settings) -> None:
    home = settings.data_dir.parent
    start.ready_data(settings, home)
    (settings.data_dir / "core.db").unlink()
    with pytest.raises(start.CannotStartError, match="data"):
        start.ready_data(settings, home)


def test_a_newer_eve_that_failed_half_way_is_noticed(settings: Settings) -> None:
    home = settings.data_dir.parent
    start.ready_data(settings, home)
    mark(settings.data_dir / "core.db", "c9999_future")
    with pytest.raises(start.CannotStartError, match="newer") as caught:
        start.ready_data(settings, home)
    assert caught.value.details["data"] == ""


def test_the_folder_is_closed_before_anything_is_in_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "Eve Brain"
    asked: list[int] = []

    def refused(folder: Path) -> None:
        asked.append(1)
        raise subprocess.CalledProcessError(5, "icacls")

    close = start.make_private
    monkeypatch.setattr(start, "make_private", refused)
    for _ in range(2):
        with pytest.raises(start.CannotStartError, match="private"):
            start.prepare(home)
    assert len(asked) == 2
    assert not (home / "data").exists()
    monkeypatch.setattr(start, "make_private", close)
    start.prepare(home)
    assert (home / "data").is_dir()


def test_damaged_data_says_so(settings: Settings) -> None:
    home = settings.data_dir.parent
    start.ready_data(settings, home)
    (settings.data_dir / "core.db").write_bytes(b"not a database" * 100)
    (home / "version.json").unlink()
    with pytest.raises(SystemExit) as ended, start._failures(home):
        start.ready_data(settings, home)
    assert ended.value.code == start.CANNOT_START
    assert json.loads((home / "start.json").read_text("utf-8"))["reason"] == "data"


def test_restore_the_newest_good_backup(settings: Settings) -> None:
    home = settings.data_dir.parent
    start.ready_data(settings, home)
    with pytest.raises(start.CannotStartError, match="no_backup"):
        start.restore_latest(settings, home)
    made = back_up()
    broken = made.with_name(made.name.replace(made.name[11:15], "2099"))
    broken.write_bytes(b"not an archive")
    assert start.restore_latest(settings, home) in {made.name}
    assert start.ready_data(settings, home) is True


def test_a_wrong_key_line_stops_the_command() -> None:
    import io

    for line in (b"", b"abc\n", b"Z" * 64 + b"\n"):
        with pytest.raises(SystemExit):
            start.read_key(io.BytesIO(line))
    assert start.read_key(io.BytesIO(KEY.encode() + b"\n")) == KEY


def test_a_restore_asks_the_window_for_a_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[bool] = []
    monkeypatch.setattr(hostos, "stop_hook", lambda: asked.append(True))
    hostos.stop_self()
    assert asked == [True]


def test_only_the_owner_row_changes(state: AppState, tmp_path: Path) -> None:
    first_open(state, tmp_path)
    with state.core.db.session() as session:
        users = session.query(User).all()
        assert [u.role for u in users] == ["owner"]
        assert users[0].pin_hash is None


def test_what_a_power_cut_left_behind_is_removed(tmp_path: Path) -> None:
    (tmp_path / "tam").mkdir()
    (tmp_path / "tam" / "eve-1.tmp").write_bytes(b"x")
    folder = start.own_temp(tmp_path)
    assert folder.is_dir()
    assert list(folder.iterdir()) == []


def test_the_window_asks_before_it_cuts_a_meeting_off(window: TestClient, desktop: Desktop) -> None:
    url = "/api/desktop/shell/leaving"
    assert window.post(url, json={}).status_code == 404
    assert window.post(url, json={}, headers=SHELL).json() == {"recording": False}
    desktop.arriving = lambda *within: True
    assert window.post(url, json={}, headers=SHELL).json() == {"recording": True}


def test_environment_points_into_the_two_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = tmp_path / "app"
    (app / "web").mkdir(parents=True)
    env = start.environment(tmp_path / "home", app, port=8137)
    assert env["EVE_WEB_DIR"] == str(app / "web")
    assert "EVE_CODEX_BIN" not in env  # not in this package: Eve's own default stays
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    read = Settings()
    assert read.auto_hosts is False
    assert read.allowed_hosts == ["127.0.0.1", "localhost"]
    assert read.allowed_origins == ["http://127.0.0.1:8137", "http://localhost:8137"]
    assert read.trusted_proxy_header == "CF-Connecting-IP"


# -- the package ----


def test_the_package_has_the_same_versions_as_the_images() -> None:
    repo = Path(__file__).parents[2]
    parts = (repo / "desktop/windows/thanh-phan.py").read_text(encoding="utf-8")
    tunnel = (repo / "sidecars/tunnel/Dockerfile").read_text(encoding="utf-8")
    version = re.search(r'^CLOUDFLARED = "(.+)"$', parts, re.MULTILINE)
    assert version is not None
    assert f"ARG CLOUDFLARED_TAG={version[1]}\n" in tunnel
    notices = (repo / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    pins = re.search(r"^GIT, NODE, RCLONE = (.+)$", parts, re.MULTILINE)
    assert pins is not None
    for number in pins[1].replace('"', "").split(", "):
        assert number in notices, f"THIRD_PARTY_NOTICES.md does not name {number}"


def test_every_python_package_of_the_package_is_locked() -> None:
    repo = Path(__file__).parents[2]
    wanted = tomllib.loads((repo / "server/pyproject.toml").read_text(encoding="utf-8"))
    locked = (repo / "desktop/windows/python-requirements.txt").read_text(encoding="utf-8")
    pins = dict(re.findall(r"^([a-z0-9-]+)==(\S+) ", locked, re.MULTILINE))
    assert locked.count("--hash=sha256:") >= len(pins) > 40
    for line in wanted["project"]["dependencies"]:
        need = Requirement(line)
        assert need.specifier.contains(pins[need.name]), f"make the lock file again: {need}"
