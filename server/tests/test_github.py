# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The GitHub connection and repository snapshots of chats (v0.1.0, F10). No network: every
request goes to a mock transport."""

from __future__ import annotations

import asyncio
import io
import json
import zipfile
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from eve.chatbots.runtime import NEVER
from eve.core.errors import ConflictError
from eve.github.client import GitHubClient, GitHubError
from eve.github.service import TOKEN_SECRET, GitHubService
from eve.mcp.types import ToolContext
from eve.providers.base import ToolCall
from eve.state import AppState
from tests.conftest import PASSWORD, login
from tests.fakes import FakeProvider
from tests.test_chat import reply

TOKEN = "github_pat_" + "a" * 40
PUBLIC_IP = "140.82.121.9"
Seen = list[httpx.Request]


def archive(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for name, text in files.items():
            zf.writestr(f"trung-demo-abc1234/{name}", text)
    return buffer.getvalue()


CODE = archive(
    {
        "README.md": "# Demo\nxin chào\n",
        "src/app.py": "def main():\n    return 'ok'\n",
        ".env": "SECRET=hunter2hunter2\n",
    }
)


def handler(
    seen: Seen,
    *,
    size: int = 100,
    redirect: str = "https://codeload.github.com/x/zip/1",
    token_ok: bool = True,
) -> Callable[[httpx.Request], httpx.Response]:
    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        host, path = request.url.host, request.url.path
        if host == "api.github.com":
            if not token_ok or request.headers.get("authorization") != f"Bearer {TOKEN}":
                return httpx.Response(401, json={"message": "Bad credentials"})
            if path == "/user":
                return httpx.Response(200, json={"login": "trung"})
            if path == "/user/repos":
                rows = [
                    {
                        "full_name": "trung/demo",
                        "private": True,
                        "default_branch": "main",
                        "pushed_at": "2026-12-01T00:00:00Z",
                        "size": 10,
                    },
                    {
                        "full_name": "trung/other",
                        "private": False,
                        "default_branch": "dev",
                        "pushed_at": "2026-11-01T00:00:00Z",
                        "size": 10,
                    },
                ]
                return httpx.Response(200, json=rows)
            if path == "/repos/trung/demo":
                return httpx.Response(
                    200, json={"private": True, "default_branch": "main", "size": size}
                )
            if path.startswith("/repos/trung/demo/zipball"):
                return httpx.Response(302, headers={"location": redirect})
        if host == "codeload.github.com":
            return httpx.Response(200, content=CODE)
        return httpx.Response(404, json={"message": "Not Found"})

    return answer


@pytest.fixture
def brain(state: AppState, owner_secret: str) -> AppState:
    state.init_vault()
    return state


@pytest.fixture
def owner_id(brain: AppState) -> int:
    with brain.core.db.engine.connect() as conn:
        return int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())


def wire(brain: AppState, seen: Seen, **kw: Any) -> GitHubService:
    service = brain.chat.github
    assert service is not None
    service.client = GitHubClient(
        service.token,
        transport=httpx.MockTransport(handler(seen, **kw)),
        resolver=lambda host: [PUBLIC_IP],
    )
    return service


def connect(brain: AppState, seen: Seen, **kw: Any) -> GitHubService:
    service = wire(brain, seen, **kw)
    service.connect(TOKEN, actor="t")
    return service


def test_connect_checks_with_github_and_shares_the_backup_slot(brain: AppState) -> None:
    seen: Seen = []
    service = wire(brain, seen)
    with pytest.raises(Exception, match="not a GitHub token"):
        service.connect("has space", actor="t")
    assert service.status()["connected"] is False
    status = service.connect(TOKEN, actor="t")
    assert status == {
        "connected": True,
        "state": "ok",
        "login": "trung",
        "kind": "fine-grained",
        "backup_uses_it": False,
    }
    # The very slot the GitHub backup reads: connect once, both use it.
    assert brain.core.secrets.get(TOKEN_SECRET) == TOKEN
    assert brain.core.github_sync.token() == TOKEN
    assert TOKEN not in json.dumps(status)


def test_a_token_github_rejects_is_not_stored(brain: AppState) -> None:
    service = wire(brain, [], token_ok=False)
    with pytest.raises(Exception, match="does not accept"):
        service.connect(TOKEN, actor="t")
    assert service.token() == ""


def test_not_being_able_to_check_is_not_the_same_as_not_connected(brain: AppState) -> None:
    service = connect(brain, [])

    def down(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline")

    service.client = GitHubClient(service.token, transport=httpx.MockTransport(down))
    service._checked = None
    status = service.status()
    assert status["connected"] is True
    assert status["state"] == "unknown"


def test_the_routes_need_the_password_and_never_return_the_token(
    client: TestClient, brain: AppState, owner_secret: str, caplog: pytest.LogCaptureFixture
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    wire(brain, [])
    assert client.get("/api/github").json()["connected"] is False
    refused = client.put("/api/github/token", json={"token": TOKEN}, headers=headers)
    assert refused.status_code in (400, 401, 403)
    wrong = client.put("/api/github/token", json={"token": TOKEN, "code": "x" * 9}, headers=headers)
    assert wrong.status_code == 400
    assert brain.chat.github is not None
    assert brain.chat.github.token() == ""
    done = client.put("/api/github/token", json={"token": TOKEN, "code": PASSWORD}, headers=headers)
    assert done.status_code == 200, done.text
    assert done.json()["login"] == "trung"
    everything = done.text + client.get("/api/github").text + caplog.text
    assert TOKEN not in everything
    audited = [str(e.details) for e in brain.core.audit.recent(limit=50)]
    assert TOKEN not in " ".join(audited)
    repos = client.get("/api/github/repos?q=other").json()["repos"]
    assert [r["full_name"] for r in repos] == ["trung/other"]
    gone = client.post("/api/github/disconnect", json={}, headers=headers)
    assert gone.status_code in (400, 401, 403)
    ok = client.post("/api/github/disconnect", json={"code": PASSWORD}, headers=headers)
    assert ok.status_code == 200
    assert ok.json()["connected"] is False
    assert brain.chat.github.token() == ""


def attach(
    brain: AppState, owner: int, service: GitHubService, ref: str = ""
) -> tuple[str, dict[str, Any]]:
    conv = brain.chat.create(owner).id
    return conv, service.attach(conv, "trung", "demo", ref, actor="t")


def test_a_snapshot_is_read_without_the_token_on_the_download_host(
    brain: AppState, owner_id: int
) -> None:
    seen: Seen = []
    service = connect(brain, seen)
    conv, made = attach(brain, owner_id, service)
    assert made["repo"] == "trung/demo"
    assert made["ref"] == "main"
    assert made["private"] is True
    download = [r for r in seen if r.url.host == "codeload.github.com"]
    assert len(download) == 1
    assert "authorization" not in download[0].headers
    api = [r for r in seen if r.url.host == "api.github.com"]
    assert all(r.method == "GET" for r in api + download)
    ctx = ToolContext(actor="trung", user_id=owner_id, conversation_id=conv)

    def call(**args: Any) -> Any:
        return asyncio.run(
            brain.tooling.hub.call(ToolCall("1", "eve_repo_read", args), ctx, _mode(), None)
        )

    tree = call(action="tree")
    assert tree.status == "ok"
    assert "src/" in tree.text
    assert "[tệp bí mật: không đọc]" in tree.text
    assert "def main" in call(action="read", path="src/app.py").text
    secret = call(action="read", path=".env")
    assert secret.status != "ok"
    assert "hunter2" not in secret.text
    assert "src/app.py" in call(action="grep", pattern="def main").text
    assert call(action="list").text.startswith("trung/demo@main")
    escape = call(action="read", path="../x")
    assert escape.status == "error"


def _mode() -> Any:
    from eve.mcp.types import Mode

    return Mode.SAFE


@pytest.mark.parametrize(
    "redirect",
    [
        "http://codeload.github.com/x",
        "https://evil.example.com/x.zip",
        "https://codeload.github.com.evil.com/x",
        "https://169.254.169.254/x",
        "file:///etc/passwd",
    ],
)
def test_a_download_redirected_somewhere_else_is_refused(
    brain: AppState, owner_id: int, redirect: str
) -> None:
    service = connect(brain, [], redirect=redirect)
    with pytest.raises(GitHubError, match="does not follow"):
        attach(brain, owner_id, service)
    assert service.store.all() == []


def test_a_download_host_that_resolves_to_a_private_address_is_refused(
    brain: AppState, owner_id: int
) -> None:
    service = connect(brain, [])
    service.client = GitHubClient(
        service.token,
        transport=httpx.MockTransport(handler([])),
        resolver=lambda host: ["10.0.0.5"],
    )
    with pytest.raises(GitHubError, match="does not follow"):
        attach(brain, owner_id, service)


def test_names_size_and_connection_are_checked_first(brain: AppState, owner_id: int) -> None:
    seen: Seen = []
    service = wire(brain, seen)
    conv = brain.chat.create(owner_id).id
    with pytest.raises(ConflictError):
        service.attach(conv, "trung", "demo", actor="t")  # not connected
    service.connect(TOKEN, actor="t")
    seen.clear()
    for owner, name, ref in [("../x", "demo", ""), ("trung", "a/b", ""), ("trung", "demo", "x y")]:
        with pytest.raises(GitHubError):
            service.attach(conv, owner, name, ref, actor="t")
    assert seen == []  # nothing was asked of GitHub
    big = connect(brain, [], size=151 * 1024 + 1)
    with pytest.raises(GitHubError, match="Eve reads up to"):
        big.attach(conv, "trung", "demo", actor="t")


def test_the_snapshot_follows_its_chat_and_the_connection(brain: AppState, owner_id: int) -> None:
    service = connect(brain, [])
    conv, made = attach(brain, owner_id, service)
    assert [r["repo"] for r in service.attached(conv)] == ["trung/demo"]
    # Removed by hand.
    service.detach(conv, made["id"], actor="t")
    assert service.attached(conv) == []
    assert service.store.all() == []
    # Deleting the chat takes the copy with it.
    conv2, _ = attach(brain, owner_id, service)
    assert len(service.store.all()) == 1
    brain.chat.delete(owner_id, conv2, actor="t")
    assert service.store.all() == []
    # Disconnecting removes what came from a private repository.
    conv3, _ = attach(brain, owner_id, service)
    service.disconnect(actor="t")
    assert service.store.all() == []
    assert service.attached(conv3) == []


def test_the_tool_is_offered_only_where_a_repository_is_attached(
    brain: AppState, owner_id: int
) -> None:
    service = connect(brain, [])
    provider = FakeProvider()
    brain.chat.registry.override("fake", lambda: provider)
    reply(brain, owner_id, "xin chào", provider="fake")
    assert "eve_repo_read" not in {t.name for t in provider.requests[0].tools}
    conv, _ = attach(brain, owner_id, service)
    reply(brain, owner_id, "xem mã", provider="fake", conversation_id=conv)
    assert "eve_repo_read" in {t.name for t in provider.requests[1].tools}
    assert "trung/demo@main" in str(provider.requests[1].system)
    assert "eve_repo_read" in NEVER


def test_chat_routes_attach_list_and_remove(
    client: TestClient, brain: AppState, owner_secret: str
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    connect(brain, [])
    with brain.core.db.engine.connect() as conn:
        owner = int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())
    conv = brain.chat.create(owner).id
    url = f"/api/chat/conversations/{conv}/repos"
    made = client.post(url, json={"owner": "trung", "name": "demo"}, headers=headers)
    assert made.status_code == 201, made.text
    assert client.get(url).json()["repos"][0]["repo"] == "trung/demo"
    assert client.delete(f"{url}/{made.json()['id']}", headers=headers).status_code == 204
    assert client.get(url).json()["repos"] == []
    bad = client.post(url, json={"owner": "../x", "name": "demo"}, headers=headers)
    assert bad.status_code in (422, 502)
    other = "0" * 32
    assert client.get(f"/api/chat/conversations/{other}/repos").status_code == 404


def test_the_repositories_of_an_assistant_reach_each_of_its_chats_once(
    brain: AppState, owner_id: int
) -> None:
    service = connect(brain, [])
    slug = brain.agents.free_slug("Lập trình")
    brain.agents.save(slug, name="Lập trình", role="", prompt="", skills=[], actor="t")
    brain.agents.add_repo(slug, "trung/demo", actor="t")
    brain.agents.add_repo(slug, "trung/demo", actor="t")  # the same repository is kept once
    agent = brain.agents.get(slug)
    assert [(r.repo, r.ref) for r in agent.repos] == [("trung/demo", "")]
    # A bad name is refused; a repository can be taken off.
    from eve.agents.store import InvalidAgentError

    with pytest.raises(InvalidAgentError):
        brain.agents.add_repo(slug, "../etc/passwd", actor="t")
    conv = brain.chat.create(owner_id, persona=f"agent:{slug}").id
    repos = tuple((r.repo, r.ref) for r in agent.repos)
    service.seed(conv, repos, actor="t")
    service.seed(conv, repos, actor="t")
    assert [r["repo"] for r in service.attached(conv)] == ["trung/demo"]
    # A repository that cannot be fetched is skipped, not an error for the chat.
    service.seed(conv, (("trung/nope", ""),), actor="t")
    assert [r["repo"] for r in service.attached(conv)] == ["trung/demo"]
    brain.agents.remove_asset(slug, "repo", "trung/demo", actor="t")
    assert brain.agents.get(slug).repos == ()
