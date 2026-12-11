# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Sign in to GitHub with a short code (device flow, v0.1.0 B8). No network: GitHub is a mock."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from eve.github.client import GitHubClient
from eve.github.oauth import DeviceFlow, DeviceFlowError
from eve.github.service import TOKEN_SECRET
from eve.state import AppState
from tests.conftest import PASSWORD, login

CLIENT_ID = "Iv23ctTESTCLIENT0001"
DEVICE = "d" * 40
USER_TOKEN = "ghu_" + "u" * 36


class Github:
    """A scripted github.com: the answers of the token endpoint come one by one."""

    def __init__(self, *answers: dict[str, Any]) -> None:
        self.answers = list(answers)
        self.calls: list[tuple[str, dict[str, str]]] = []
        self.code: dict[str, Any] = {
            "device_code": DEVICE,
            "user_code": "WDJB-MJHT",
            "verification_uri": "https://evil.example/login/device",
            "expires_in": 900,
            "interval": 5,
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        form = dict(httpx.QueryParams(request.content.decode()))
        self.calls.append((request.url.path, form))
        assert request.url.host == "github.com"
        if request.url.path == "/login/device/code":
            return httpx.Response(200, json=self.code)
        assert form["device_code"] == DEVICE
        body = self.answers.pop(0) if self.answers else {"error": "authorization_pending"}
        return httpx.Response(200, json=body)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def flow(github: Github, clock: Clock, client_id: str = CLIENT_ID) -> DeviceFlow:
    return DeviceFlow(client_id, "eve-brain", transport=httpx.MockTransport(github), clock=clock)


def test_start_never_returns_the_device_code_or_a_foreign_page() -> None:
    github, clock = Github(), Clock()
    out = flow(github, clock).start(1)
    assert out == {
        "user_code": "WDJB-MJHT",
        "verification_uri": "https://github.com/login/device",
        "interval": 5,
        "expires_in": 900,
    }
    assert DEVICE not in str(out)
    assert github.calls == [("/login/device/code", {"client_id": CLIENT_ID})]
    github.code["user_code"] = "<script>"
    with pytest.raises(DeviceFlowError) as bad:
        flow(github, clock).start(1)
    assert bad.value.reason == "other"


def test_without_a_client_id_there_is_no_sign_in() -> None:
    nothing = flow(Github(), Clock(), client_id="")
    assert nothing.enabled() is False
    with pytest.raises(DeviceFlowError) as err:
        nothing.start(1)
    assert err.value.reason == "client"


def test_polls_keep_githubs_pace_and_end_with_the_token() -> None:
    github = Github(
        {"error": "authorization_pending"},
        {"error": "slow_down", "interval": 10},
        {"access_token": USER_TOKEN, "token_type": "bearer"},
    )
    clock = Clock()
    f = flow(github, clock)
    f.start(1)
    assert f.poll(1) == ("pending", None)  # too early: GitHub is not asked
    assert len(github.calls) == 1
    clock.now += 5
    assert f.poll(1) == ("pending", None)  # authorization_pending
    clock.now += 5
    assert f.poll(1) == ("pending", None)  # slow_down: the interval is 10 now
    clock.now += 6
    assert f.poll(1) == ("pending", None)  # not yet: 6 < 10
    assert len(github.calls) == 3
    clock.now += 5
    assert f.poll(1) == ("done", USER_TOKEN)
    assert f.waiting() is False
    with pytest.raises(DeviceFlowError) as gone:
        f.poll(1)
    assert gone.value.reason == "not_started"


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        ("access_denied", "denied"),
        ("expired_token", "expired"),
        ("device_flow_disabled", "disabled"),
        ("incorrect_client_credentials", "client"),
        ("something_new", "other"),
    ],
)
def test_github_refusals_end_the_sign_in_with_a_reason(error: str, reason: str) -> None:
    clock = Clock()
    f = flow(Github({"error": error}), clock)
    f.start(1)
    clock.now += 5
    with pytest.raises(DeviceFlowError) as err:
        f.poll(1)
    assert err.value.reason == reason
    assert f.waiting() is False


def test_a_code_that_ran_out_cancel_and_someone_elses_poll() -> None:
    clock = Clock()
    f = flow(Github(), clock)
    f.start(1)
    with pytest.raises(DeviceFlowError) as other:
        f.poll(2)  # another user never sees this sign-in
    assert other.value.reason == "not_started"
    f.cancel(2)  # and cannot end it
    assert f.waiting() is True
    f.cancel(1)
    assert f.waiting() is False
    f.start(1)
    clock.now += 901
    with pytest.raises(DeviceFlowError) as late:
        f.poll(1)
    assert late.value.reason == "expired"


def test_a_network_blip_is_not_the_end() -> None:
    clock = Clock()

    def down(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login/device/code":
            return httpx.Response(200, json=Github().code)
        raise httpx.ConnectError("offline")

    f = DeviceFlow(CLIENT_ID, "", transport=httpx.MockTransport(down), clock=clock)
    f.start(1)
    clock.now += 5
    assert f.poll(1) == ("pending", None)
    assert f.waiting() is True
    assert f.install_url() is None  # no slug, no link


# -- through the routes ----------------------------------------------------------------------


@pytest.fixture
def brain(state: AppState, owner_secret: str) -> AppState:
    state.init_vault()
    return state


def wire(brain: AppState, github: Github, clock: Clock) -> None:
    service = brain.chat.github
    assert service is not None
    service.oauth = flow(github, clock)

    def api(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.github.com"
        if request.headers.get("authorization") == f"Bearer {USER_TOKEN}":
            return httpx.Response(200, json={"login": "trung"})
        return httpx.Response(401, json={"message": "Bad credentials"})

    service.client = GitHubClient(service.token, transport=httpx.MockTransport(api))


def test_the_routes_sign_in_without_the_token_ever_reaching_the_page(
    client: TestClient,
    brain: AppState,
    owner_secret: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    github, clock = (
        Github({"error": "authorization_pending"}, {"access_token": USER_TOKEN}),
        Clock(),
    )
    wire(brain, github, clock)
    status = client.get("/api/github").json()
    assert status["signin"] == {
        "enabled": True,
        "install_url": "https://github.com/apps/eve-brain/installations/new",
    }
    # It asks for the password like pasting a token does.
    assert client.post("/api/github/oauth/start", json={}, headers=headers).status_code in (
        400,
        401,
        403,
    )
    started = client.post("/api/github/oauth/start", json={"code": PASSWORD}, headers=headers)
    assert started.status_code == 200, started.text
    assert started.json()["user_code"] == "WDJB-MJHT"
    assert DEVICE not in started.text
    assert client.post("/api/github/oauth/poll", headers=headers).json() == {"status": "pending"}
    clock.now += 5
    assert client.post("/api/github/oauth/poll", headers=headers).json() == {"status": "pending"}
    clock.now += 5
    done = client.post("/api/github/oauth/poll", headers=headers).json()
    assert done["status"] == "connected"
    assert done["login"] == "trung"
    assert done["kind"] == "app"
    assert brain.core.secrets.get(TOKEN_SECRET) == USER_TOKEN  # the backup's slot
    assert USER_TOKEN not in str(done) + client.get("/api/github").text + caplog.text
    audited = " ".join(str(e.details) for e in brain.core.audit.recent(limit=50))
    assert USER_TOKEN not in audited
    assert "device" in audited


def test_a_refusal_is_a_reason_not_an_error_page_and_cancel_works(
    client: TestClient, brain: AppState, owner_secret: str
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    clock = Clock()
    wire(brain, Github({"error": "access_denied"}), clock)
    client.post("/api/github/oauth/start", json={"code": PASSWORD}, headers=headers)
    clock.now += 5
    assert client.post("/api/github/oauth/poll", headers=headers).json() == {
        "status": "error",
        "reason": "denied",
    }
    assert brain.chat.github is not None
    assert brain.chat.github.token() == ""
    client.post("/api/github/oauth/start", json={"code": PASSWORD}, headers=headers)
    assert client.post("/api/github/oauth/cancel", headers=headers).status_code == 204
    assert client.post("/api/github/oauth/poll", headers=headers).json()["reason"] == "not_started"


def test_a_sign_in_cancelled_while_github_answers_gives_no_token() -> None:
    clock = Clock()
    holder: list[DeviceFlow] = []

    def github(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login/device/code":
            return httpx.Response(200, json=Github().code)
        holder[0].cancel(1)  # the owner pressed Cancel while GitHub was answering
        return httpx.Response(200, json={"access_token": USER_TOKEN})

    f = DeviceFlow(CLIENT_ID, "", transport=httpx.MockTransport(github), clock=clock)
    holder.append(f)
    f.start(1)
    clock.now += 5
    with pytest.raises(DeviceFlowError) as err:
        f.poll(1)
    assert err.value.reason == "not_started"


def test_a_second_poll_does_not_reach_github_while_the_first_waits() -> None:
    github, clock = Github({"error": "authorization_pending"}), Clock()
    f = flow(github, clock)
    f.start(1)
    clock.now += 5
    assert f.poll(1) == ("pending", None)
    assert f.poll(1) == ("pending", None)  # same moment: GitHub is asked once
    assert len(github.calls) == 2  # the code and one poll


def test_slow_down_never_shortens_the_wait() -> None:
    github, clock = Github({"error": "slow_down", "interval": 1}), Clock()
    f = flow(github, clock)
    f.start(1)
    clock.now += 5
    f.poll(1)
    clock.now += 6  # 6 < 10: still too early
    f.poll(1)
    assert len(github.calls) == 2
