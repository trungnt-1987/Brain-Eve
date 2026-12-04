# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""M12 D2-17: "Kết nối Claude" step 1, the full claude.ai sign-in (``claude auth login``), and
Claude Code runs that use the session first and the backup token when Claude refuses it."""

from __future__ import annotations

import asyncio
import json
import os
import stat
import sys
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.providers.base import Message, ProviderError, ProviderRequest, Role, TextDelta
from eve.providers.claude_code import ClaudeCodeProvider, mark_session_lost, session_lost
from eve.providers.claude_login import (
    ClaudeLogin,
    ClaudeSessions,
    LoginStatus,
    read_status,
)
from eve.providers.claude_signin import SignInFailedError
from eve.providers.service import ModelsService
from eve.state import AppState
from tests.conftest import login

pytestmark = pytest.mark.skipif(os.name != "posix", reason="runs a fake command (POSIX)")

LINK = "https://claude.ai/oauth/authorize?code=true&client_id=abc&state=s1"
GOOD = "GoodCode1234#s1"
EMAIL = "trung@example.com"

# The fake ``claude``: ``auth login`` prints the link and a prompt without a line end, a good
# code saves a session file in CLAUDE_CONFIG_DIR; ``auth status`` reads that file.
FAKE = r"""#!{python}
import json, os, sys, time
args = sys.argv[1:]
folder = os.environ.get("CLAUDE_CONFIG_DIR", "")
if args[:2] == ["auth", "status"]:
    have = os.path.isfile(os.path.join(folder, ".credentials.json"))
    out = {{"loggedIn": have, "authMethod": "claude.ai"}}
    if have:
        out.update(email={email!r}, subscriptionType="max")
    print(json.dumps(out))
    sys.exit(0)
with open({dump!r}, "w") as f:
    json.dump({{"env": sorted(os.environ), "home": os.environ.get("HOME", ""), "argv": args,
               "folder": folder}}, f)
w = sys.stdout.write
w("Opening browser to sign in…\nIf the browser didn't open, visit:\n{link}\n")
w("Paste code here if prompted > ")
sys.stdout.flush()
mode = {mode!r}
code = sys.stdin.readline().strip()
if code == {good!r}:
    if mode != "nosave":
        with open(os.path.join(folder, ".credentials.json"), "w") as f:
            f.write('{{"claudeAiOauth": {{"accessToken": "x"}}}}')
    w("Login successful.\n")
    sys.stdout.flush()
    sys.exit(0)
w("OAuth error: Invalid code\n")
sys.stdout.flush()
time.sleep(30)
"""


def _fake(tmp_path: Path, mode: str = "normal") -> tuple[str, Path]:
    dump = tmp_path / f"env-{mode}.json"
    script = tmp_path / f"claude-{mode}"
    script.write_text(
        FAKE.format(
            python=sys.executable, dump=str(dump), link=LINK, good=GOOD, email=EMAIL, mode=mode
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
    tested: list[tuple[str | None, str | None]] = []

    async def ok(self: ModelsService, provider: str, **kw: Any) -> list[dict[str, str]]:
        folder = kw.get("session_dir")
        tested.append((kw.get("credential"), folder.name if folder else None))
        return []

    monkeypatch.setattr(ModelsService, "check", ok)
    service.login = ClaudeLogin(
        service.sessions, cli=lambda: fake_cli[0], start_wait=10, code_wait=10
    )
    service.tested = tested  # type: ignore[attr-defined]
    return service


@pytest.fixture
def api(client: TestClient, owner_secret: str) -> TestClient:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    return client


def _sign_in(api: TestClient, body: dict[str, Any] | None = None) -> dict[str, Any]:
    started = api.post("/api/models/claude_code/login", json=body or {})
    assert started.status_code == 200, started.text
    run = started.json()["run"]
    assert started.json()["link"] == LINK
    saved = api.post("/api/models/claude_code/login/code", json={"code": f" {GOOD} ", "run": run})
    assert saved.status_code == 201, saved.text
    return dict(saved.json())


def test_step_one_adds_an_account_signed_in_to_claude_ai(
    api: TestClient, state: AppState, models: ModelsService, fake_cli: tuple[str, Path]
) -> None:
    body = _sign_in(api, {"label": "Gói Max"})
    assert (body["session"], body["email"], body["plan"], body["has_key"]) == (
        True,
        EMAIL,
        "Max",
        False,
    )
    assert body["label"] == "Gói Max"
    account = body["id"]
    folder = models.sessions.folder(account)
    assert (folder / ".credentials.json").is_file()
    # The session folder and its root are the server's only.
    assert stat.S_IMODE(models.sessions.root.stat().st_mode) == 0o700
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    # Tested with the session, no token; the card is connected without one.
    ((credential, tested_in),) = models.tested  # type: ignore[attr-defined]
    assert credential is None
    assert tested_in.startswith(".login-")
    assert models.usable("claude_code") == [(account, 0.0)]
    assert models.credential("claude_code", account) is None
    assert models.session_dir("claude_code", account) == folder
    events = [e for e in state.audit.recent(20) if e.action.startswith("models.")]
    assert {"models.login_start", "models.connect"} <= {e.action for e in events}
    assert all(GOOD not in json.dumps(e.details or {}) for e in events)
    # The command got its own folder as home and none of Eve's settings or keys.
    seen = json.loads(fake_cli[1].read_text(encoding="utf-8"))
    assert seen["argv"] == ["auth", "login", "--claudeai"]
    assert not [k for k in seen["env"] if k.startswith("EVE_") or "API_KEY" in k or "OAUTH" in k]
    assert {"DISABLE_AUTOUPDATER", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"} <= set(seen["env"])
    assert Path(seen["folder"]).name.startswith(".login-")
    # Nothing of the sign-in is left beside the account's folder.
    assert sorted(p.name for p in models.sessions.root.iterdir()) == [account]
    assert api.get("/api/models/claude_code/login").json()["state"] == "idle"


def test_step_two_adds_the_backup_token_and_remove_drops_the_session(
    api: TestClient, state: AppState, models: ModelsService
) -> None:
    account = _sign_in(api)["id"]
    token = "sk-ant-oat01-" + "B" * 40
    changed = api.put(f"/api/models/claude_code/accounts/{account}/key", json={"value": token})
    assert changed.status_code == 200, changed.text
    assert (changed.json()["has_key"], changed.json()["session"]) == (True, True)
    assert models.credential("claude_code", account) == token
    removed = api.delete(f"/api/models/claude_code/accounts/{account}")
    assert removed.status_code == 204
    assert not models.sessions.folder(account).exists()
    assert models.usable("claude_code") == []


def test_a_sign_in_without_a_backup_token_rings_the_bell_once(
    api: TestClient, state: AppState, models: ModelsService
) -> None:
    """Keep/remove E2 (owner 03/12): the card line stays, plus one bell notice 15 minutes on."""
    account = _sign_in(api)["id"]
    inbox = state.core.brains.default().jobs.inbox
    before = len(inbox.items(limit=100))
    assert models.remind_backup() == []  # too early
    later = time.time() + 16 * 60
    assert models.remind_backup(later) == [("claude_code", account)]
    items = inbox.items(limit=100)
    assert len(items) == before + 1
    notice = items[0]
    assert notice.title == "Claude Code chưa có token dự phòng"
    assert EMAIL in notice.body
    assert "Lấy token dự phòng" in notice.body
    assert models.remind_backup(later + 3600) == []  # once only
    # With a backup token there is nothing to tell, even for a new account.
    second = _sign_in(api)["id"]
    token = "sk-ant-oat01-" + "C" * 40
    api.put(f"/api/models/claude_code/accounts/{second}/key", json={"value": token})
    assert models.remind_backup(later + 7200) == []


def test_change_claude_ai_account_replaces_only_after_success(
    api: TestClient, models: ModelsService, tmp_path: Path
) -> None:
    account = _sign_in(api)["id"]
    old = models.sessions.folder(account) / "marker"
    old.write_text("old", encoding="utf-8")
    # A wrong code: the old session stays.
    started = api.post("/api/models/claude_code/login", json={"account": account}).json()
    wrong = api.post(
        "/api/models/claude_code/login/code", json={"code": "WrongCode99", "run": started["run"]}
    )
    assert wrong.status_code == 422
    assert wrong.json()["error"]["details"]["reason"] == "refused"
    assert old.read_text(encoding="utf-8") == "old"
    # A good one replaces it; the account keeps its id.
    again = _sign_in(api, {"account": account})
    assert again["id"] == account
    assert not old.exists()
    assert models.sessions.has(account)
    assert sorted(p.name for p in models.sessions.root.iterdir()) == [account]


def test_a_login_that_saved_nothing_is_not_an_account(
    api: TestClient, models: ModelsService, tmp_path: Path
) -> None:
    cli, _ = _fake(tmp_path, "nosave")
    models.login = ClaudeLogin(models.sessions, cli=lambda: cli, start_wait=10, code_wait=10)
    run = api.post("/api/models/claude_code/login", json={}).json()["run"]
    failed = api.post("/api/models/claude_code/login/code", json={"code": GOOD, "run": run})
    assert failed.status_code == 422
    assert failed.json()["error"]["details"]["reason"] == "not_saved"
    assert models.accounts("claude_code") == []
    assert list(models.sessions.root.iterdir()) == []


def test_a_failed_test_keeps_nothing(
    api: TestClient, models: ModelsService, monkeypatch: pytest.MonkeyPatch
) -> None:
    from eve.providers.service import KeyTestFailedError

    async def refuse(self: ModelsService, provider: str, **kw: Any) -> list[dict[str, str]]:
        raise KeyTestFailedError("refused", kind="auth")

    monkeypatch.setattr(ModelsService, "check", refuse)
    run = api.post("/api/models/claude_code/login", json={}).json()["run"]
    failed = api.post("/api/models/claude_code/login/code", json={"code": GOOD, "run": run})
    assert failed.status_code == 422
    assert models.accounts("claude_code") == []
    assert list(models.sessions.root.iterdir()) == []


def test_cancel_and_other_cards(api: TestClient, models: ModelsService) -> None:
    run = api.post("/api/models/claude_code/login", json={}).json()["run"]
    assert api.get("/api/models/claude_code/login", params={"run": run}).json()["state"] == (
        "waiting"
    )
    assert api.delete("/api/models/claude_code/login", params={"run": run}).status_code == 204
    assert api.get("/api/models/claude_code/login", params={"run": run}).json()["state"] == "ended"
    assert list(models.sessions.root.iterdir()) == []
    assert api.post("/api/models/anthropic/login", json={}).status_code == 400
    assert api.post("/api/models/chatgpt/login", json={}).status_code == 400
    bad = api.post("/api/models/claude_code/login", json={"account": "../../x"})
    assert bad.status_code == 422


def test_the_sessions_never_leave_their_root(tmp_path: Path) -> None:
    sessions = ClaudeSessions(tmp_path / "s")
    for bad in ("..", "../x", "MAIN", "abc", "a/b"):
        with pytest.raises(ValueError, match="bad account id"):
            sessions.folder(bad)
        assert not sessions.has(bad)
    with pytest.raises(ValueError, match="not a sign-in folder"):
        sessions.adopt(tmp_path, "main")
    sessions.discard(tmp_path)  # not a sign-in folder: left alone
    assert tmp_path.is_dir()
    leftover = sessions.new_folder()
    sessions.clean()  # a sign-in that may still run is left alone
    assert leftover.exists()
    sessions.clean(older_than=-1)
    assert not leftover.exists()
    # Adopting a folder that is gone keeps the working session.
    sessions.root.joinpath("main").mkdir()
    sessions.root.joinpath("main", ".credentials.json").write_text("{}", encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        sessions.adopt(sessions.root / ".login-gone", "main")
    assert sessions.has("main")


def test_status_needs_the_session_file_and_an_email(tmp_path: Path) -> None:
    cli, _ = _fake(tmp_path)
    folder = tmp_path / "f"
    folder.mkdir()
    assert read_status(cli, folder) == LoginStatus(False)
    (folder / ".credentials.json").write_text("{}", encoding="utf-8")
    assert read_status(cli, folder) == LoginStatus(True, email=EMAIL, plan="Max")


def test_the_service_stops_a_login_left_open(tmp_path: Path) -> None:
    cli, _ = _fake(tmp_path)
    now = [0.0]
    sessions = ClaudeSessions(tmp_path / "s")
    runner = ClaudeLogin(sessions, cli=lambda: cli, clock=lambda: now[0], session=60)
    run, link = runner.start()
    assert link == LINK
    now[0] = 61.0
    assert runner.state(run).state == "ended"
    with pytest.raises(SignInFailedError):
        runner.send_code(GOOD, run)
    assert list(sessions.root.iterdir()) == []


# -- runs: the session first, the token behind it --------------------------------------------


class _Err:
    def __init__(self, error: str) -> None:
        self.error = error
        self.content: list[object] = []


AssistantMessage = type("AssistantMessage", (_Err,), {})


class _Text:
    def __init__(self, text: str) -> None:
        self.text = text


TextBlock = type("TextBlock", (_Text,), {})


class _Ok:
    def __init__(self) -> None:
        self.error = None
        self.content = [TextBlock("hi")]


OkMessage = type("AssistantMessage", (_Ok,), {})


def _query(seen: list[dict[str, str]], refuse_session: bool):  # type: ignore[no-untyped-def]
    async def query(*, prompt: str, options: Any) -> AsyncIterator[object]:
        env = dict(options.env)
        seen.append(env)
        on_session = env.get("CLAUDE_CODE_OAUTH_TOKEN") == ""
        if on_session and refuse_session:
            yield AssistantMessage("authentication_failed")
            return
        yield OkMessage()

    return query


def _provider(tmp_path: Path, seen: list[dict[str, str]], *, token: str, refuse: bool) -> Any:
    folder = tmp_path / "sess"
    folder.mkdir(exist_ok=True)
    (folder / ".credentials.json").write_text("{}", encoding="utf-8")
    return ClaudeCodeProvider(
        credential_env={"CLAUDE_CODE_OAUTH_TOKEN": token},
        default_model="claude-opus-5-5",
        context_window=1_000_000,
        timeout=10,
        workspace=tmp_path / "ws",
        session_dir=folder,
        query_fn=_query(seen, refuse),
    ), folder


async def _text(provider: Any) -> str:
    out = []
    async for event in provider.run(ProviderRequest(messages=[Message(Role.USER, "q")])):
        if isinstance(event, TextDelta):
            out.append(event.text)
    return "".join(out)


def test_runs_use_the_session_first(tmp_path: Path) -> None:
    seen: list[dict[str, str]] = []
    provider, folder = _provider(tmp_path, seen, token="sk-ant-oat01-t", refuse=False)
    assert asyncio.run(_text(provider)) == "hi"
    assert len(seen) == 1
    assert seen[0]["CLAUDE_CONFIG_DIR"] == str(folder)
    assert seen[0]["CLAUDE_CODE_OAUTH_TOKEN"] == ""


def test_a_refused_session_hands_over_to_the_token_until_signed_in_again(tmp_path: Path) -> None:
    seen: list[dict[str, str]] = []
    provider, folder = _provider(tmp_path, seen, token="sk-ant-oat01-t", refuse=True)
    assert asyncio.run(_text(provider)) == "hi"
    assert [e["CLAUDE_CODE_OAUTH_TOKEN"] for e in seen] == ["", "sk-ant-oat01-t"]
    assert seen[1]["CLAUDE_CONFIG_DIR"] == str(tmp_path / "ws" / ".claude")
    assert session_lost(folder)
    # The next run goes straight to the token.
    seen.clear()
    assert asyncio.run(_text(provider)) == "hi"
    assert [e["CLAUDE_CODE_OAUTH_TOKEN"] for e in seen] == ["sk-ant-oat01-t"]
    # A new sign-in writes the session file again: the mark is lifted.
    (folder / ".credentials.json").write_text('{"new": 1}', encoding="utf-8")
    assert not session_lost(folder)


def test_a_refused_session_without_a_token_fails_as_a_lost_sign_in(tmp_path: Path) -> None:
    seen: list[dict[str, str]] = []
    provider, folder = _provider(tmp_path, seen, token="", refuse=True)
    with pytest.raises(ProviderError) as caught:
        asyncio.run(_text(provider))
    assert caught.value.kind == "auth"
    assert len(seen) == 1
    mark_session_lost(folder)
    # Still tried (nothing else to try), so a fixed session works again.
    seen.clear()
    with pytest.raises(ProviderError):
        asyncio.run(_text(provider))
    assert len(seen) == 1


def test_one_code_per_sign_in_and_a_stop_wins(tmp_path: Path) -> None:
    cli, _ = _fake(tmp_path)
    sessions = ClaudeSessions(tmp_path / "s")
    runner = ClaudeLogin(sessions, cli=lambda: cli, start_wait=10, code_wait=10)
    run, _ = runner.start()
    assert runner._run is not None
    runner._run.code_sent = True  # a first code is being checked
    with pytest.raises(SignInFailedError) as caught:
        runner.send_code(GOOD, run)
    assert caught.value.details["reason"] == "busy"
    runner.stop()

    # A stop while Claude is asked about the session: nothing is kept.
    def stopped(cli: str, folder: Path) -> LoginStatus:
        runner.stop()
        return LoginStatus(True, email=EMAIL, plan="Max")

    runner = ClaudeLogin(sessions, cli=lambda: cli, status=stopped, start_wait=10, code_wait=10)
    run, _ = runner.start()
    with pytest.raises(SignInFailedError) as caught:
        runner.send_code(GOOD, run)
    assert caught.value.details["reason"] == "ended"
    assert list(sessions.root.iterdir()) == []
