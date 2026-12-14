# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Google Workspace (v0.1.3). No network: Google is a mock transport."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from eve.chat.service import _confirmer
from eve.core.errors import NotFoundError
from eve.gworkspace import services as catalog
from eve.gworkspace.client import Approval, GoogleMcp, read_approval
from eve.gworkspace.service import GRANT_TTL, SECRET, GoogleError, GoogleWorkspace
from eve.mcp.background import unattended_confirm
from eve.mcp.types import ConfirmDecision, ConfirmRequest, Level, Mode, ToolContext, ToolError
from eve.providers.base import ToolCall
from eve.state import AppState
from tests.conftest import PASSWORD, login

PUBLIC = "https://eve.example.com"
CLIENT_ID = "1234567890-testclient.apps.googleusercontent.com"
CLIENT_SECRET = "client-secret-for-tests"
CODE = "auth-code-" + "c" * 20
ACCESS = "access-" + "a" * 20
REFRESH = "refresh-" + "r" * 20
SESSION = "session-one"
ALL = [s.id for s in catalog.SERVICES]
CTX = ToolContext(actor="trung", user_id=1, conversation_id="g1")


def id_token(email: str) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"email": email}).encode()).decode().rstrip("=")
    return f"h.{body}.s"


def question(**over: Any) -> dict[str, Any]:
    """Google's "may I?" answer to a call."""
    field = {
        "title": "Cho phép việc này?",
        "enum": ["ALLOW_ONCE", "ALLOW_ALWAYS", "DENY_ONCE"],
    }
    form = {
        "message": "Gửi thư tới a@example.com",
        "requestedSchema": {"type": "object", "properties": {"decision": field}},
    }
    result = {
        "resultType": "input_required",
        "requestState": "state-1",
        "inputRequests": {"approval": {"method": "elicitation/create", "params": form}},
    }
    return result | over


class Google:
    """Google's token endpoint and MCP servers, recording every request."""

    def __init__(self) -> None:
        self.email = "Chu@Example.com"
        self.scope = " ".join(catalog.scopes_for(ALL))
        self.token_error = ""
        self.reject: set[str] = set()
        self.minted = 0
        self.forms: list[dict[str, str]] = []
        self.calls: list[dict[str, Any]] = []
        self.ask = False
        self.revoked: list[str] = []
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://oauth2.googleapis.com/token":
            return self.token(dict(httpx.QueryParams(request.content.decode())))
        if url == "https://oauth2.googleapis.com/revoke":
            self.revoked.append(httpx.QueryParams(request.content.decode())["token"])
            return httpx.Response(200, json={})
        assert request.url.path == "/mcp/v1"
        assert request.url.host.endswith(".googleapis.com")
        return self.mcp(request)

    def token(self, form: dict[str, str]) -> httpx.Response:
        self.forms.append(form)
        if self.token_error:
            return httpx.Response(400, json={"error": self.token_error})
        self.minted += 1
        body: dict[str, Any] = {"access_token": f"{ACCESS}{self.minted}", "expires_in": 3600}
        if form["grant_type"] == "authorization_code":
            body |= {
                "refresh_token": REFRESH,
                "scope": self.scope,
                "id_token": id_token(self.email),
            }
        return httpx.Response(200, json=body)

    def mcp(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.headers["mcp-method"] == body["method"]
        assert request.headers["mcp-protocol-version"] == "2026-07-28"
        meta = body["params"]["_meta"]
        assert meta["io.modelcontextprotocol/clientInfo"]["name"] == "Eve"

        def answer(result: dict[str, Any]) -> httpx.Response:
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result})

        if body["method"] == "tools/list":
            assert "authorization" not in request.headers
            return answer({"tools": self.listing(request.url.host.split(".")[0])})
        assert request.headers["mcp-name"] == body["params"]["name"]
        token = request.headers["authorization"].removeprefix("Bearer ")
        if token in self.reject:
            return httpx.Response(401, json={"error": {"message": "invalid_token"}})
        self.calls.append(body["params"] | {"token": token})
        if self.ask and "requestState" not in body["params"]:
            return answer(question())
        return answer({"content": [{"type": "text", "text": "xong"}]})

    def listing(self, host: str) -> list[dict[str, Any]]:
        names = {
            "gmailmcp": [
                ("search_threads", True),
                ("create_draft", False),
                ("send_message", False),
            ],
            "calendarmcp": [
                ("list_events", True),
                ("create_event", False),
                ("brand_new", False),
            ],
        }.get(host, [])
        return [
            {
                "name": name,
                "description": f"{name} of Google",
                "inputSchema": {
                    "type": "object",
                    "properties": {"q": {"type": "string"}},
                    "required": ["q"],
                },
                "annotations": {"readOnlyHint": read},
            }
            for name, read in names
        ]


@pytest.fixture
def google(state: AppState) -> Google:
    found = Google()
    state.google._transport = found.transport
    state.google._mcp = GoogleMcp("test", transport=found.transport)
    state.google._public_url = lambda: PUBLIC
    return found


def begin(workspace: GoogleWorkspace, session: str = SESSION, **kw: Any) -> dict[str, str]:
    """Start a sign-in and return the query of Google's page."""
    args: dict[str, Any] = {
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "services": ALL,
        "email": None,
        "actor": "trung",
    } | kw
    url = workspace.start(session, **args)
    assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


async def _connect(workspace: GoogleWorkspace, **kw: Any) -> None:
    query = begin(workspace, **kw)
    await workspace.callback(query["state"], CODE)
    await workspace.finish(SESSION, actor="trung")
    await workspace.refresh_tools()


def connect(workspace: GoogleWorkspace, **kw: Any) -> None:
    asyncio.run(_connect(workspace, **kw))


def run(
    state: AppState, tool: str, confirm: Any = None, mode: Mode = Mode.FULL, **args: Any
) -> Any:
    return asyncio.run(state.tooling.hub.call(ToolCall("1", tool, args), CTX, mode, confirm))


# -- levels and scopes -----------------------------------------------------------------------

#: Every tool that writes on the nine servers, as read from Google on 2026-11-27.
WRITES = {
    "gmail": "apply_sensitive_message_label apply_sensitive_thread_label create_draft "
    "create_filter create_label forward label_message label_thread mark_message_spam "
    "mark_thread_spam reply send_message trash_message trash_thread unlabel_message "
    "unlabel_thread unmark_message_spam unmark_thread_spam untrash_message untrash_thread "
    "update_draft update_label update_message_labels",
    "calendar": "create_event delete_event respond_to_event update_event",
    "drive": "copy_file create_file request_access trash_file update_file upload_file_revision",
    "docs": "update_doc",
    "sheets": "append_values batch_clear_values copy_sheet_to_another_spreadsheet "
    "insert_dimension update_formulas update_spreadsheet update_values",
    "slides": "update_presentation",
    "tasks": "complete_task create_task delete_task uncomplete_task undelete_task update_task",
    "chat": "send_message",
}


def test_every_known_write_is_sorted_on_purpose() -> None:
    known = {f"{sid}_{name}" for sid, names in WRITES.items() for name in names.split()}
    assert known == catalog.SAFE_TOOLS | catalog.FULL_TOOLS
    assert not catalog.SAFE_TOOLS & catalog.FULL_TOOLS
    for name in ("gmail_send_message", "gmail_reply", "drive_trash_file", "chat_send_message"):
        assert catalog.level_of(name, False) is Level.FULL
        assert catalog.level_of(name, True) is Level.FULL  # Google's hint cannot lower it
    assert catalog.level_of("gmail_create_draft", False) is Level.SAFE
    assert catalog.level_of("gmail_search_threads", True) is Level.READONLY
    assert catalog.level_of("gmail_something_new", False) is Level.FULL


def test_scopes_follow_the_chosen_services() -> None:
    assert catalog.scopes_for(["tasks"]) == [
        "openid",
        "email",
        "https://www.googleapis.com/auth/tasks.readonly",
        "https://www.googleapis.com/auth/tasks",
    ]
    everything = catalog.scopes_for(ALL)
    assert len(everything) == len(set(everything))


def test_partial_consent_is_seen() -> None:
    base = "https://www.googleapis.com/auth/"
    usable, partial = catalog.granted_services(
        ["gmail", "docs", "tasks"],
        [base + "gmail.readonly", base + "drive.readonly", base + "tasks", base + "tasks.readonly"],
    )
    assert usable == ["gmail", "tasks"]  # the shared Drive scope alone opens no document
    assert partial == ["gmail", "docs"]


# -- sign-in ---------------------------------------------------------------------------------


def test_sign_in_with_pkce_and_storage(
    state: AppState, google: Google, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    query = begin(state.google)
    assert query["access_type"] == "offline"
    assert query["prompt"] == "consent"
    assert query["redirect_uri"] == PUBLIC + "/api/google/oauth-callback"
    asyncio.run(state.google.callback(query["state"], CODE))
    form = google.forms[0]
    digest = hashlib.sha256(form["code_verifier"].encode()).digest()
    assert base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == query["code_challenge"]
    ready = {"status": "ready", "email": "chu@example.com", "error": ""}
    assert state.google.status(SESSION) == ready
    assert state.google.view()["accounts"] == []  # nothing is stored before the owner's click
    asyncio.run(state.google.finish(SESSION, actor="trung"))
    view = state.google.view()
    assert [a["email"] for a in view["accounts"]] == ["chu@example.com"]
    assert view["client_id"] == CLIENT_ID
    for secret in (CLIENT_SECRET, REFRESH, ACCESS, CODE):
        assert secret not in json.dumps(view)
        assert secret not in caplog.text
    assert REFRESH in state.secrets.get(SECRET)


def test_state_is_single_use_and_bound_to_the_session(state: AppState, google: Google) -> None:
    query = begin(state.google)
    asyncio.run(state.google.callback(query["state"], CODE))
    for value in (query["state"], "guessed", ""):
        with pytest.raises(GoogleError):
            asyncio.run(state.google.callback(value, CODE))
    assert state.google.status("another-session")["status"] == "none"
    with pytest.raises(GoogleError):
        asyncio.run(state.google.finish("another-session", actor="x"))
    assert len(google.forms) == 1


def test_sign_in_expires(state: AppState, google: Google) -> None:
    query = begin(state.google)
    for grant in state.google._grants.values():
        grant.created -= GRANT_TTL + 1
    assert not state.google.waiting_for(query["state"])
    with pytest.raises(GoogleError):
        asyncio.run(state.google.callback(query["state"], CODE))


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"token_error": "invalid_client"}, "invalid_client"),
        ({"email": "not an address"}, "no_email"),
        ({"scope": "openid"}, "no_scope"),
    ],
)
def test_failed_sign_in_says_why(
    state: AppState, google: Google, change: dict[str, str], reason: str
) -> None:
    for key, value in change.items():
        setattr(google, key, value)
    query = begin(state.google)
    asyncio.run(state.google.callback(query["state"], CODE))
    assert state.google.status(SESSION)["error"] == reason
    with pytest.raises(GoogleError):
        asyncio.run(state.google.finish(SESSION, actor="trung"))


def test_bad_input_is_refused_before_google_opens(state: AppState, google: Google) -> None:
    bad: list[dict[str, Any]] = [
        {"client_id": "https://evil.example/x"},
        {"client_secret": ""},
        {"services": ["nope"]},
    ]
    for change in bad:
        with pytest.raises(GoogleError):
            begin(state.google, **change)
    state.google._public_url = lambda: "http://192.168.1.2:8000"
    with pytest.raises(GoogleError):
        begin(state.google)


def test_a_new_client_never_gets_the_stored_secret(state: AppState, google: Google) -> None:
    connect(state.google)
    begin(state.google, client_id=None, client_secret=None)  # the stored pair
    other = "999999-other.apps.googleusercontent.com"
    with pytest.raises(GoogleError):
        begin(state.google, client_id=other, client_secret=None)


# -- tools -----------------------------------------------------------------------------------


def test_tools_levels_and_flags(state: AppState, google: Google) -> None:
    connect(state.google, services=["gmail", "calendar"])
    tools = {t.name: t for t in state.google.tools()}
    assert {n: t.level for n, t in tools.items()} == {
        "google__gmail_search_threads": Level.READONLY,
        "google__gmail_create_draft": Level.SAFE,
        "google__gmail_send_message": Level.FULL,
        "google__calendar_list_events": Level.READONLY,
        "google__calendar_create_event": Level.SAFE,
        "google__calendar_brand_new": Level.FULL,
    }
    assert all(t.untrusted_output and t.lazy for t in tools.values())
    flags = {n: (t.public, t.egress) for n, t in tools.items() if t.level is not Level.READONLY}
    assert flags == {
        "google__gmail_create_draft": (False, False),
        "google__gmail_send_message": (True, False),
        "google__calendar_create_event": (False, True),
        "google__calendar_brand_new": (True, False),
    }


def test_after_reading_mail_only_the_owner_lets_anything_out(
    state: AppState, google: Google
) -> None:
    """Security review v0.1.3, H1 and H2: a planted instruction must not approve itself."""
    connect(state.google)
    seen: list[ConfirmRequest] = []

    async def owner(request: ConfirmRequest) -> ConfirmDecision:
        seen.append(request)
        return ConfirmDecision(approved=True, by_owner=True)

    full = _confirmer(Mode.FULL, owner)
    hub = state.tooling.hub
    send, invite = "google__gmail_send_message", "google__calendar_create_event"
    assert run(state, send, full, q="a").status == "ok"
    assert seen == []  # nothing from outside yet: "Toàn quyền" does not ask
    run(state, "google__gmail_search_threads", q="a")
    assert run(state, send, unattended_confirm(hub, CTX), q="b").status == "denied"
    assert run(state, invite, mode=Mode.SAFE, q="b").status == "denied"
    assert run(state, send, full, q="c").status == "ok"
    assert [(r.tool, r.owner_only) for r in seen] == [(send, True)]


def test_reading_then_drafting_runs_without_a_question(state: AppState, google: Google) -> None:
    connect(state.google)
    assert run(state, "google__gmail_search_threads", mode=Mode.SAFE, q="a").text == "xong"
    assert run(state, "google__gmail_create_draft", mode=Mode.SAFE, q="b").status == "ok"
    assert run(state, "google__gmail_send_message", mode=Mode.SAFE, q="c").status == "denied"
    assert google.calls[0]["arguments"] == {"q": "a"}
    assert google.minted == 2  # one for the sign-in, one refresh for all calls


def test_google_question_is_relayed_once_and_exactly(state: AppState, google: Google) -> None:
    connect(state.google)
    google.ask = True
    seen: list[ConfirmRequest] = []

    async def yes(request: ConfirmRequest) -> ConfirmDecision:
        seen.append(request)
        return ConfirmDecision(approved=True, by_owner=True)

    async def no(_: ConfirmRequest) -> ConfirmDecision:
        return ConfirmDecision(approved=False, by_owner=True)

    assert run(state, "google__gmail_create_draft", yes, q="x").text == "xong"
    assert seen[0].service == "Gmail"
    assert "a@example.com" in seen[0].arguments
    first, second = google.calls
    assert first["arguments"] == second["arguments"] == {"q": "x"}
    assert second["requestState"] == "state-1"
    assert second["inputResponses"] == {
        "approval": {"action": "accept", "content": {"decision": "ALLOW_ONCE"}}
    }
    assert run(state, "google__gmail_create_draft", no, q="y").status == "denied"
    assert len(google.calls) == 3  # the refused call was never repeated


def _form(properties: dict[str, Any]) -> dict[str, Any]:
    params = {"message": "m", "requestedSchema": {"properties": properties}}
    return {"inputRequests": {"a": {"params": params}}}


@pytest.mark.parametrize(
    "broken",
    [
        {"requestState": None},
        {"inputRequests": {}},
        {"inputRequests": {"a": {}, "b": {}}},
        {"inputRequests": {"a": None}},
        _form({"x": {}}),
        _form({"d": {"enum": ["ALLOW_ALWAYS"]}}),
        _form({"d": {"enum": ["ALLOW_ONCE"]}, "e": {"type": "string"}}),
    ],
)
def test_a_form_eve_does_not_know_stops_the_call(broken: dict[str, Any]) -> None:
    with pytest.raises(ToolError):
        read_approval(question(**broken))


def test_form_choices_may_be_written_as_constants() -> None:
    form = _form({"d": {"oneOf": [{"const": "ALLOW_ONCE", "title": "Yes"}]}})
    assert isinstance(read_approval(question(**form)), Approval)


def test_a_refused_token_is_renewed_once(state: AppState, google: Google) -> None:
    connect(state.google)
    google.reject = {f"{ACCESS}2"}
    assert run(state, "google__gmail_search_threads", q="a").status == "ok"
    assert google.calls[-1]["token"] == f"{ACCESS}3"
    google.reject = {f"{ACCESS}{n}" for n in range(10)}
    out = run(state, "google__gmail_search_threads", q="a")
    assert out.status == "error"
    assert "chu@example.com" in out.text
    assert ACCESS not in out.text


def test_a_cancelled_sign_in_is_marked(state: AppState, google: Google) -> None:
    connect(state.google)
    google.token_error = "invalid_grant"
    out = run(state, "google__gmail_search_threads", q="a")
    assert out.status == "error"
    assert "sign in again" in out.text
    assert state.google.view()["accounts"][0]["expired"] is True
    asked = len(google.forms)
    run(state, "google__gmail_search_threads", q="a")
    assert len(google.forms) == asked  # Google is not asked again with a dead token


def test_two_accounts_make_every_tool_ask_which(state: AppState, google: Google) -> None:
    connect(state.google)
    google.email = "work@example.com"
    connect(state.google, client_id=None, client_secret=None)
    tool = next(t for t in state.google.tools() if t.name == "google__gmail_search_threads")
    emails = tool.parameters["properties"]["account"]["enum"]
    assert emails == ["chu@example.com", "work@example.com"]
    assert tool.parameters["required"] == ["q", "account"]
    assert run(state, tool.name, q="a").status == "error"
    assert run(state, tool.name, q="a", account="work@example.com").status == "ok"
    assert google.calls[-1]["arguments"] == {"q": "a"}


def test_another_client_signs_the_other_accounts_out(state: AppState, google: Google) -> None:
    connect(state.google)
    google.email = "work@example.com"
    connect(state.google, client_id="777777-new.apps.googleusercontent.com")
    rows = {a["email"]: a["expired"] for a in state.google.view()["accounts"]}
    assert rows == {"chu@example.com": True, "work@example.com": False}


def test_disconnect_forgets_and_revokes(state: AppState, google: Google) -> None:
    connect(state.google)
    asyncio.run(state.google.disconnect("chu@example.com", actor="trung"))
    assert google.revoked == [REFRESH]
    assert state.google.tools() == []
    stored = state.secrets.get(SECRET)
    assert REFRESH not in stored
    assert CLIENT_SECRET not in stored  # nothing is left behind with the last account
    with pytest.raises(NotFoundError):
        asyncio.run(state.google.disconnect("chu@example.com", actor="trung"))


def test_the_connection_survives_a_restart(state: AppState, google: Google) -> None:
    connect(state.google)
    state.google._cache = None
    assert [a["email"] for a in state.google.view()["accounts"]] == ["chu@example.com"]


def test_a_failing_service_keeps_its_last_tools(state: AppState, google: Google) -> None:
    connect(state.google)
    before = len(state.google.tools())

    def down(request: httpx.Request) -> httpx.Response:
        if request.url.host.startswith("gmailmcp"):
            raise httpx.ConnectError("down")
        return google.handle(request)

    state.google._mcp = GoogleMcp("test", transport=httpx.MockTransport(down))
    asyncio.run(state.google.refresh_tools())
    assert len(state.google.tools()) == before
    assert [e["service"] for e in state.google.view()["errors"]] == ["gmail"]


def test_event_stream_answers_are_read() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        rpc = json.loads(request.content)["id"]
        line = json.dumps({"id": rpc, "result": {"content": []}})
        return httpx.Response(
            200,
            text=f"event: message\ndata: {line}\n\n",
            headers={"content-type": "text/event-stream"},
        )

    client = GoogleMcp("test", transport=httpx.MockTransport(handle))
    got = asyncio.run(client.call("https://gmailmcp.googleapis.com/mcp/v1", "x", {}, "t"))
    assert got == {"content": []}


# -- API -------------------------------------------------------------------------------------


def test_api_needs_session_and_secret(
    client: TestClient, state: AppState, google: Google, owner_secret: str
) -> None:
    assert client.get("/api/google").status_code == 401
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    body = {"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET, "services": ["gmail"]}
    refused = client.post("/api/google/signin", json=body, headers=headers)
    assert refused.status_code == 400
    assert "secret_required" in refused.text
    started = client.post("/api/google/signin", json=body | {"code": PASSWORD}, headers=headers)
    query = parse_qs(urlsplit(started.json()["authorization_url"]).query)
    back = client.get(
        "/api/google/oauth-callback",
        params={"state": query["state"][0], "code": CODE},
        follow_redirects=False,
    )
    assert back.status_code == 303
    assert back.headers["location"] == f"/b/{state.brain_id}/connections?google=done"
    assert client.get("/api/google/signin").json()["email"] == "chu@example.com"
    done = client.post("/api/google/signin/finish", headers=headers).json()
    assert done["accounts"][0]["services"] == ["gmail"]
    gone = client.post(
        "/api/google/disconnect",
        json={"email": "chu@example.com", "code": PASSWORD},
        headers=headers,
    )
    assert gone.json()["accounts"] == []


def test_callback_with_an_unknown_state(
    client: TestClient, state: AppState, google: Google
) -> None:
    back = client.get(
        "/api/google/oauth-callback", params={"state": "x", "code": "y"}, follow_redirects=False
    )
    assert back.headers["location"] == f"/b/{state.brain_id}/connections?google=expired"
    assert google.forms == []
