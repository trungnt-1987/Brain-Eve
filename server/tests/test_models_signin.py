# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""EVE-100 part (c): "Kết nối Claude" runs ``claude setup-token`` for the Claude Code card, and
plan tokens that run out within a week are reminded about in the bell."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.core.db import utcnow
from eve.jobs.module import notice_url
from eve.providers.claude_signin import (
    ClaudeSignIn,
    SignInFailedError,
    _last_words,
    clean_code,
    plain,
    printed_token,
    sign_in_link,
    supported,
)
from eve.providers.routing import Account
from eve.providers.service import ModelsService, ModelsSettingError
from eve.state import AppState
from tests.conftest import login

pytestmark = pytest.mark.skipif(not supported(), reason="needs a pseudo-terminal (POSIX)")

TOKEN = "sk-ant-oat01-" + "A1b2C3d4E5f6G7h8I9j0" * 4 + "-xyz_AA"
LINK = "https://claude.ai/oauth/authorize?code=true&client_id=abc&state=s1"
GOOD = "GoodCode1234#s1"

# The fake command draws like the real one: words placed with cursor moves, the link as a
# terminal hyperlink, a box for the code. A good code prints the token; another one is refused.
FAKE = r"""#!{python}
import json, os, sys, time
with open({dump!r}, "w") as f:
    seen = {{"env": sorted(os.environ), "home": os.environ.get("HOME", ""), "argv": sys.argv[1:]}}
    json.dump(seen, f)
w = sys.stdout.write
w("\x1b[2GWelcome\x1b[10Gto\x1b[13GClaude\x1b[20GCode\r\n\r\n")
w("\x1b]8;id=k1;{link}\x07\x1b[38;5;246m{link}\x1b[39m\x1b]8;;\x07\r\n")
w("\x1b[2GPaste\x1b[8Gcode\x1b[13Ghere\x1b[18Gif\x1b[21Gprompted\r\n")
sys.stdout.flush()
mode = {mode!r}
if mode == "silent":
    time.sleep(30)
    sys.exit(0)
code = sys.stdin.readline().strip()
if mode == "slow":
    time.sleep(30)
if code == {good!r}:
    w("\x1b[32mYour OAuth token (valid for 1 year):\x1b[39m\r\n\r\n")
    w("{token}\r\n\r\nStore it safely.\r\n")
    sys.stdout.flush()
    time.sleep(0.2)
    sys.exit(0)
w("\x1b[31mOAuth\x1b[37Gerror:\x1b[39m That code wasn't accepted. Press Enter to retry\r\n")
sys.stdout.flush()
time.sleep(30)
"""


def _fake(tmp_path: Path, mode: str = "normal") -> tuple[str, Path]:
    dump = tmp_path / "env.json"
    script = tmp_path / "claude"
    script.write_text(
        FAKE.format(
            python=sys.executable, dump=str(dump), link=LINK, good=GOOD, token=TOKEN, mode=mode
        ),
        encoding="utf-8",
    )
    script.chmod(0o755)
    return str(script), dump


@pytest.fixture
def fake_cli(tmp_path: Path) -> tuple[str, Path]:
    return _fake(tmp_path)


@pytest.fixture
def models(
    state: AppState, fake_cli: tuple[str, Path], monkeypatch: pytest.MonkeyPatch
) -> ModelsService:
    service = state.core.models
    tested: list[str] = []

    async def ok(self: ModelsService, provider: str, **kw: Any) -> list[dict[str, str]]:
        tested.append(kw.get("credential") or "")
        return []

    monkeypatch.setattr(ModelsService, "check", ok)
    service.signin = ClaudeSignIn(cli=lambda: fake_cli[0], start_wait=10, code_wait=10)
    service.tested = tested  # type: ignore[attr-defined]
    return service


@pytest.fixture
def api(client: TestClient, owner_secret: str) -> TestClient:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    return client


# -- reading the command's output ----------------------------------------------------------


def test_the_output_is_read_like_a_terminal_shows_it() -> None:
    raw = "\x1b[2GPaste\x1b[8Gcode\x1b[13Ghere\r\n"
    assert " ".join(plain(raw).split()) == "Paste code here"
    # A hyperlink's target wins over a visible text cut by the screen width.
    cut = f"\x1b]8;id=1;{LINK}\x07https://claude.ai/oauth/auth\x1b]8;;\x07"
    assert sign_in_link(cut) == LINK
    # Only claude.ai or Anthropic links are ever shown.
    assert sign_in_link("https://evil.example/oauth/authorize?x=1\r\n") == ""
    # The token counts once its line is complete.
    assert printed_token(f"\r\n{TOKEN[:30]}") == ""
    assert printed_token(f"\r\n{TOKEN}\r\n") == TOKEN
    assert printed_token(f"\r\n{TOKEN}", finished=True) == TOKEN


@pytest.mark.parametrize("code", ["short", "tab\tand\x1b[Aarrow", "ab\x03cdefghij", "x" * 1025])
def test_a_code_that_could_type_more_than_a_code_is_refused(code: str) -> None:
    with pytest.raises(SignInFailedError) as caught:
        clean_code(code)
    assert caught.value.details["reason"] == "bad_code"
    assert clean_code("  GoodCode1234#s1 \n") == GOOD


# -- the sign-in -----------------------------------------------------------------------------


def test_connect_claude_adds_an_account_for_one_year(
    api: TestClient, state: AppState, models: ModelsService, fake_cli: tuple[str, Path]
) -> None:
    started = api.post("/api/models/claude_code/signin", json={"label": "Gói Max"})
    assert started.status_code == 200, started.text
    run = started.json().pop("run")
    assert started.json() == {
        "state": "waiting",
        "link": LINK,
        "account": None,
        "available": True,
        "run": run,
        "user_code": "",
        "reason": "",
        "way": "",
    }
    assert len(run) >= 16
    look = api.get("/api/models/claude_code/signin", params={"run": run}).json()
    assert (look["state"], look["run"]) == ("waiting", run)

    saved = api.post("/api/models/claude_code/signin/code", json={"code": f" {GOOD} ", "run": run})
    assert saved.status_code == 201, saved.text
    body = saved.json()
    assert body["label"] == "Gói Max"
    assert body["expires_at"] == (utcnow().date() + timedelta(days=365)).isoformat()
    # Tested like a pasted token, kept encrypted, never sent back or written in the log.
    assert models.tested == [TOKEN]  # type: ignore[attr-defined]
    assert state.secrets.get("models.claude_code.oauth_token") == TOKEN
    assert TOKEN not in saved.text
    assert api.get("/api/models/claude_code/signin").json()["state"] == "idle"
    events = [e for e in state.audit.recent(20) if e.action.startswith("models.")]
    assert {"models.signin_start", "models.connect"} <= {e.action for e in events}
    assert all(
        TOKEN not in json.dumps(e.details or {}) and GOOD not in json.dumps(e.details or {})
        for e in events
    )

    # The command got a fresh, empty home and none of Eve's settings or keys.
    seen = json.loads(fake_cli[1].read_text(encoding="utf-8"))
    assert seen["argv"] == ["setup-token"]
    assert not [k for k in seen["env"] if k.startswith("EVE_") or "API_KEY" in k or "OAUTH" in k]
    assert {"DISABLE_AUTOUPDATER", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"} <= set(seen["env"])
    assert "eve-claude-signin-" in seen["home"]
    assert not Path(seen["home"]).exists()


def test_get_a_new_token_replaces_that_account(
    api: TestClient, state: AppState, models: ModelsService
) -> None:
    state.secrets.set("models.claude_code.oauth_token", "sk-ant-oat01-" + "old" * 10)
    started = api.post("/api/models/claude_code/signin", json={"account": "main"})
    assert started.status_code == 200
    run = started.json()["run"]
    saved = api.post("/api/models/claude_code/signin/code", json={"code": GOOD, "run": run})
    assert saved.status_code == 201, saved.text
    assert saved.json()["id"] == "main"
    assert state.secrets.get("models.claude_code.oauth_token") == TOKEN
    assert [a.id for a in models.accounts("claude_code")] == ["main"]
    # An account that does not exist is refused before anything runs.
    missing = api.post("/api/models/claude_code/signin", json={"account": "zz99zz99"})
    assert missing.status_code == 404


def test_a_wrong_code_ends_the_sign_in_and_says_why(api: TestClient, models: ModelsService) -> None:
    run = api.post("/api/models/claude_code/signin", json={}).json()["run"]
    refused = api.post(
        "/api/models/claude_code/signin/code", json={"code": "WrongCode99#s1", "run": run}
    )
    assert refused.status_code == 422
    error = refused.json()["error"]
    assert error["code"] == "models_signin_failed"
    assert error["details"]["reason"] == "refused"
    assert "wasn't accepted" in error["details"]["said"]
    assert "Press Enter" not in error["details"]["said"]
    # A new link is the retry.
    assert api.get("/api/models/claude_code/signin").json()["state"] == "idle"
    again = api.post("/api/models/claude_code/signin/code", json={"code": GOOD, "run": run})
    assert again.json()["error"]["details"]["reason"] == "no_session"


def test_a_code_with_a_control_key_is_never_typed(api: TestClient, models: ModelsService) -> None:
    run = api.post("/api/models/claude_code/signin", json={}).json()["run"]
    bad = api.post(
        "/api/models/claude_code/signin/code", json={"code": f"{GOOD}\x03{GOOD}", "run": run}
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["details"]["reason"] == "bad_code"
    # The sign-in is still waiting for a proper code.
    assert api.get("/api/models/claude_code/signin").json()["state"] == "waiting"
    # A code without its sign-in's id is refused by the form itself.
    assert api.post("/api/models/claude_code/signin/code", json={"code": GOOD}).status_code == 422
    assert api.delete("/api/models/claude_code/signin", params={"run": run}).status_code == 204
    assert api.get("/api/models/claude_code/signin").json()["state"] == "idle"


def test_only_the_claude_code_card_signs_in(api: TestClient, models: ModelsService) -> None:
    refused = api.post("/api/models/openai/signin", json={})
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "invalid_models_setting"
    assert api.post("/api/models/claude_code/signin", json={"extra": 1}).status_code == 422


def test_without_claude_code_the_page_asks_for_a_pasted_token(
    api: TestClient, models: ModelsService
) -> None:
    models.signin = ClaudeSignIn(cli=lambda: None)
    assert api.get("/api/models/claude_code/signin").json()["available"] is False
    missing = api.post("/api/models/claude_code/signin", json={})
    assert missing.status_code == 409
    assert missing.json()["error"]["code"] == "models_signin_unavailable"


def test_a_command_without_a_link_fails_and_a_sign_in_ends_after_its_time(tmp_path: Path) -> None:
    quiet = tmp_path / "quiet"
    quiet.write_text(
        f"#!{sys.executable}\nprint('Something went wrong: no network')\n", encoding="utf-8"
    )
    quiet.chmod(0o755)
    signin = ClaudeSignIn(cli=lambda: str(quiet), start_wait=5)
    with pytest.raises(SignInFailedError) as caught:
        signin.start()
    assert caught.value.details["reason"] == "no_link"
    assert "no network" in caught.value.details["said"]

    now = [100.0]
    cli, _ = _fake(tmp_path, mode="silent")
    signin = ClaudeSignIn(cli=lambda: cli, clock=lambda: now[0], start_wait=5, session=60)
    run, link = signin.start()
    assert link == LINK
    assert signin.state(run).state == "waiting"
    now[0] += 61
    assert signin.state().state == "ended"
    assert signin.state().state == "idle"
    assert signin.state(run).state == "ended"


def test_ending_twice_never_touches_another_file(tmp_path: Path) -> None:
    # Security review: Cancel while a code is being checked ended the sign-in twice and the
    # second close could hit a file the server had opened meanwhile under the same number.
    cli, _ = _fake(tmp_path, mode="slow")
    signin = ClaudeSignIn(cli=lambda: cli, start_wait=5, code_wait=20)
    run_id, _ = signin.start()
    run = signin._run
    assert run is not None
    failed: list[str] = []

    def type_code() -> None:
        try:
            signin.send_code(GOOD, run_id)
        except SignInFailedError as exc:
            failed.append(str(exc.details["reason"]))

    typing = threading.Thread(target=type_code)
    typing.start()
    time.sleep(0.5)
    signin.stop(run_id)  # Cancel on the page
    typing.join(10)
    assert failed == ["ended"]
    assert run.done.is_set()
    assert not run.fd_open
    with open(os.devnull, "rb") as other:  # likely gets the terminal's old number
        signin.stop()
        signin._end(run)
        signin.state(run_id)
        os.fstat(other.fileno())  # still open: nobody closed it by mistake


def test_two_sign_ins_at_once_leave_no_command_behind(tmp_path: Path) -> None:
    cli, _ = _fake(tmp_path)
    signin = ClaudeSignIn(cli=lambda: cli, start_wait=10, code_wait=10)
    runs: list[Any] = []
    spawn = signin._spawn

    def spawn_and_keep(*args: Any) -> Any:
        runs.append(spawn(*args))
        return runs[-1]

    signin._spawn = spawn_and_keep  # type: ignore[method-assign,assignment]
    started: list[str] = []
    ended: list[str] = []

    def start(label: str) -> None:
        try:
            started.append(signin.start(label=label)[0])
        except SignInFailedError as exc:
            ended.append(str(exc.details["reason"]))

    threads = [threading.Thread(target=start, args=(name,)) for name in ("A", "B")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert len(runs) == 2
    current = signin._run
    assert current is runs[-1]
    older = runs[0]
    assert older.done.wait(10)
    assert older.proc.poll() is not None
    # The older box (if it got a link) only ever sees its own sign-in as ended.
    assert signin.state(older.id).state == "ended"
    signin.stop(older.id)  # its Cancel does not stop the newer one
    assert signin.state(current.id).state == "waiting"
    with pytest.raises(SignInFailedError) as caught:
        signin.send_code(GOOD, older.id)
    assert caught.value.details["reason"] == "no_session"
    token, _, label = signin.send_code(GOOD, current.id)
    assert token == TOKEN
    assert label == current.label
    assert all(r.done.wait(10) and r.proc.poll() is not None for r in runs)
    assert not [r for r in runs if Path(r.home.name).exists()]


def test_what_the_command_says_never_carries_a_proxy_password() -> None:
    said = _last_words("Error: could not reach https://bob:s3cret@proxy.lan:3128 now\r\n")
    assert "s3cret" not in said
    assert "https://***@proxy.lan:3128" in said


def test_the_service_refuses_names_with_control_characters(models: ModelsService) -> None:
    import asyncio

    with pytest.raises(ModelsSettingError):
        asyncio.run(models.signin_start("claude_code", label="a\x1bb"))


# -- reminders -------------------------------------------------------------------------------


def test_a_token_is_reminded_about_once_a_day_in_its_last_week(state: AppState) -> None:
    models = state.core.models
    today = date(2026, 11, 29)
    models._change(
        lambda d: d.accounts.__setitem__(
            "claude_code",
            [
                Account(id="main", expires_at=today + timedelta(days=5)),
                Account(id="a1b2c3d4", label="Gói công ty", expires_at=today + timedelta(days=12)),
                Account(id="e5f6a7b8", label="Hết rồi", expires_at=today - timedelta(days=1)),
            ],
        ),
        None,
    )
    for account in ("main", "a1b2c3d4", "e5f6a7b8"):
        name = (
            "models.claude_code.oauth_token"
            if account == "main"
            else f"models.claude_code.token.{account}"
        )
        state.secrets.set(name, "sk-ant-oat01-" + "x" * 30)

    assert models.remind_tokens(today) == [("claude_code", "main")]
    assert models.remind_tokens(today) == []  # once a day
    notice = state.core.brains.default().jobs.inbox.items(limit=5)[0]
    assert notice.title == "Token Claude Code sắp hết hạn"
    assert "tài khoản 1" in notice.body
    assert "04/12/2026" in notice.body
    assert notice_url(notice) == "/settings/models"

    # A reminder that could not be posted is tried again the same day.
    def broken(*_: Any) -> None:
        raise OSError("the inbox is busy")

    post, models.on_token_soon = models.on_token_soon, broken
    tomorrow = today + timedelta(days=1)
    assert models.remind_tokens(tomorrow) == []
    models.on_token_soon = post
    assert models.remind_tokens(tomorrow) == [("claude_code", "main")]

    later = today + timedelta(days=2)
    assert models.remind_tokens(later) == [("claude_code", "main")]
    # The company plan enters its last week five days later; the expired one is never reminded.
    assert models.remind_tokens(today + timedelta(days=5)) == [("claude_code", "a1b2c3d4")]


def test_a_sign_in_works_when_the_server_holds_many_open_files(tmp_path: Path) -> None:
    # The terminal used to be watched with select(), which refuses descriptors numbered 1024 or
    # more: on a busy server (or late in the test suite) the sign-in ended at once, no link.
    import resource

    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if hard != resource.RLIM_INFINITY and hard < 1200:
        pytest.skip("the open-file limit is too low for this test")
    if soft != resource.RLIM_INFINITY and soft < 1200:
        resource.setrlimit(resource.RLIMIT_NOFILE, (1200, hard))
    held = [os.open(os.devnull, os.O_RDONLY) for _ in range(1100)]
    try:
        cli, _ = _fake(tmp_path, mode="silent")
        signin = ClaudeSignIn(cli=lambda: cli, start_wait=10)
        _run, link = signin.start()
        assert link == LINK
        signin.stop()
    finally:
        for fd in held:
            os.close(fd)
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))
