# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Cài đặt > Truy cập từ xa (v0.1.0): the Cloudflare Tunnel turned on from the web."""

from __future__ import annotations

import asyncio
import base64
import importlib.util
import json
import os
import stat
import sys
import time
from pathlib import Path
from types import ModuleType

import httpx
import pytest
from fastapi.testclient import TestClient

from eve.remote.tunnel import (
    TOKEN_SECRET,
    RemoteAccess,
    RemoteAccessError,
    clean_hostname,
    extract_token,
    token_info,
)
from eve.state import AppState
from tests.conftest import PASSWORD, login

TOKEN = base64.b64encode(
    json.dumps({"a": "acc123", "t": "tunnel-id-1", "s": "c2VjcmV0c2VjcmV0c2VjcmV0"}).encode()
).decode()
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def remote(state: AppState, tmp_path: Path) -> RemoteAccess:
    folder = tmp_path / "tunnel"
    folder.mkdir()
    found = state.core.remote
    found._dir = folder
    return found


def answer(remote: RemoteAccess, **status: object) -> None:
    """What the tunnel container would write back for the current config."""
    assert remote._dir is not None
    config = json.loads((remote._dir / "config.json").read_text())
    (remote._dir / "status.json").write_text(json.dumps({"rev": config["rev"], **status}))
    remote._cache = remote._config_cache = None


def test_token_helpers() -> None:
    assert token_info(TOKEN) == {"account": "acc123", "tunnel_id": "tunnel-id-1"}
    assert token_info("eyJnot-a-token") is None
    assert extract_token(f"sudo cloudflared service install {TOKEN}") == TOKEN
    assert extract_token(f"docker run cloudflare/cloudflared tunnel run --token {TOKEN} x") == TOKEN
    assert extract_token("hello") == ""
    assert clean_hostname("https://Eve.Example.com/path") == "eve.example.com"
    assert clean_hostname("eve.example.com:8443") == ""
    assert clean_hostname("not a host") == ""


def test_quick_mode_address_is_used_everywhere(state: AppState, remote: RemoteAccess) -> None:
    assert remote.public_url() is None
    shown = remote.enable("quick", token=None, hostname=None, actor="trung")
    assert shown.enabled
    assert shown.state == "starting"
    assert remote._dir is not None
    config_file = remote._dir / "config.json"
    if os.name == "posix":  # Windows: the folder says who may open it
        assert stat.S_IMODE(config_file.stat().st_mode) == 0o640
    assert "token" not in json.loads(config_file.read_text())
    assert remote.public_url() is None  # no address until the container says one
    answer(remote, state="connected", hostname="blue-sky.trycloudflare.com")
    url = "https://blue-sky.trycloudflare.com"
    assert remote.public_url() == url
    assert remote.hosts() == ["blue-sky.trycloudflare.com"]
    assert remote.origins() == [url]
    assert remote.status().state == "connected"
    assert state.channels.public_url() == url
    assert state.channels.get("telegram").webhook_url.startswith(url)  # type: ignore[union-attr]
    # A status left from an older config is not used.
    remote.enable("quick", token=None, hostname=None, actor="trung")
    assert remote.public_url() is None
    # EVE_PUBLIC_URL wins.
    state.settings.public_url = "https://fixed.example.com"
    assert remote.public_url() == "https://fixed.example.com"
    assert remote.status().fixed_url == "https://fixed.example.com"


def test_token_mode_keeps_the_token_encrypted(state: AppState, remote: RemoteAccess) -> None:
    with pytest.raises(RemoteAccessError, match="paste"):
        remote.enable("token", token=None, hostname=None, actor="t")
    with pytest.raises(RemoteAccessError, match="no tunnel token"):
        remote.enable(
            "token", token="cloudflared service install nothing", hostname=None, actor="t"
        )
    with pytest.raises(RemoteAccessError, match="hostname"):
        remote.enable("token", token=TOKEN, hostname="bad host", actor="t")
    shown = remote.enable(
        "token", token=f"cloudflared.exe service install {TOKEN}", hostname=None, actor="t"
    )
    assert shown.has_token
    assert state.core.secrets.get(TOKEN_SECRET) == TOKEN
    assert remote._dir is not None
    assert json.loads((remote._dir / "config.json").read_text())["token"] == TOKEN
    answer(remote, state="connected", hostname="eve.example.com")
    assert remote.public_url() == "https://eve.example.com"
    # Off: the token leaves the shared folder but stays saved.
    off = remote.disable(actor="t")
    assert not off.enabled
    assert off.mode == "token"
    assert "token" not in json.loads((remote._dir / "config.json").read_text())
    assert remote.public_url() is None
    # On again without pasting: the saved token; the typed hostname wins over the log.
    remote.enable("token", token="", hostname="https://my.example.org", actor="t")
    assert json.loads((remote._dir / "config.json").read_text())["token"] == TOKEN
    answer(remote, state="connected", hostname="eve.example.com")
    assert remote.public_url() == "https://my.example.org"
    with pytest.raises(RemoteAccessError, match="mode"):
        remote.enable("ssh", token=None, hostname=None, actor="t")


def test_untrusted_status_is_checked(remote: RemoteAccess) -> None:
    remote.enable("quick", token=None, hostname=None, actor="t")
    answer(remote, state="connected", hostname="evil.example.com/../x")
    assert remote.public_url() is None
    answer(remote, state="weird", hostname="ok.trycloudflare.com", error="x" * 5000)
    shown = remote.status()
    assert shown.state == "starting"
    assert shown.url == "https://ok.trycloudflare.com"
    assert remote._dir is not None
    (remote._dir / "status.json").write_text("{" * 10000)
    remote._cache = None
    assert remote.public_url() is None


def test_no_tunnel_folder_means_unavailable(state: AppState) -> None:
    remote = state.core.remote
    assert not remote.available
    assert remote.status().available is False
    with pytest.raises(RemoteAccessError, match="container"):
        remote.enable("quick", token=None, hostname=None, actor="t")


def test_api_needs_the_password_and_never_returns_the_token(
    client: TestClient, owner_secret: str, remote: RemoteAccess
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    assert client.get("/api/remote-access").json()["enabled"] is False
    body = {"mode": "token", "token": TOKEN}
    assert client.post("/api/remote-access/enable", json=body, headers=headers).status_code == 400
    done = client.post(
        "/api/remote-access/enable", json={**body, "code": PASSWORD}, headers=headers
    )
    assert done.status_code == 200, done.text
    assert done.json()["has_token"] is True
    assert TOKEN not in done.text
    assert TOKEN not in client.get("/api/remote-access").text
    off = client.post("/api/remote-access/disable", headers=headers)
    assert off.json()["enabled"] is False


def test_the_tunnel_host_is_accepted_only_while_on(
    client: TestClient, owner_secret: str, remote: RemoteAccess
) -> None:
    host = "blue-sky.trycloudflare.com"
    assert client.get("/api/health", headers={"Host": host}).status_code == 400
    remote.enable("quick", token=None, hostname=None, actor="t")
    answer(remote, state="connected", hostname=host)
    assert client.get("/api/health", headers={"Host": host}).status_code == 200
    # Its origin may change state, another may not.
    csrf = login(client, owner_secret)
    out = client.post(
        "/api/remote-access/disable",
        headers={"Host": host, "Origin": f"https://{host}", "X-CSRF-Token": csrf},
    )
    assert out.status_code == 200
    remote._cache = remote._config_cache = None
    assert client.get("/api/health", headers={"Host": host}).status_code == 400


def test_a_new_address_registers_telegram_again(
    state: AppState, remote: RemoteAccess, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/setWebhook"):
            sent.append(json.loads(request.content)["url"])
        return httpx.Response(200, json={"ok": True, "result": True})

    state.channels.adapters["telegram"]._transport = httpx.MockTransport(handle)
    state.secrets.set("channel.telegram.bot_token", "123:abc")
    state.channels.set_enabled("telegram", True, actor="t")
    remote.enable("quick", token=None, hostname=None, actor="t")
    answer(remote, state="connected", hostname="one.trycloudflare.com")
    asyncio.run(state.channels.address_changed())
    assert sent
    assert sent[0].startswith("https://one.trycloudflare.com/webhooks/")


# -- the container's supervisor (sidecars/tunnel/supervisor.py) ---------------------------------


def supervisor() -> ModuleType:
    path = ROOT / "sidecars" / "tunnel" / "supervisor.py"
    spec = importlib.util.spec_from_file_location("eve_tunnel_supervisor", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_supervisor_reads_config_and_keeps_the_token_out_of_argv(tmp_path: Path) -> None:
    sup = supervisor()
    assert sup.read_config(tmp_path) is None
    (tmp_path / "config.json").write_text(json.dumps({"mode": "token", "token": TOKEN, "rev": 3}))
    config = sup.read_config(tmp_path)
    assert config == {"mode": "token", "token": TOKEN, "rev": 3}
    args, env = sup.command(config, "http://eve-web:8080")
    assert TOKEN not in " ".join(args)
    assert env["TUNNEL_TOKEN"] == TOKEN
    args, env = sup.command({"mode": "quick", "token": "", "rev": 1}, "http://eve-web:8080")
    assert args[-2:] == ["--url", "http://eve-web:8080"]
    assert "TUNNEL_TOKEN" not in env
    assert "[token]" in sup.clean_line(f"ERR bad token {TOKEN}")


def test_supervisor_reads_cloudflared_lines(tmp_path: Path) -> None:
    sup = supervisor().Supervisor(tmp_path)
    sup.config = {"mode": "quick", "token": "", "rev": 1}
    sup.note("INF |  https://blue-sky-words.trycloudflare.com                    |")
    sup.note("INF Requesting new quick Tunnel on trycloudflare.com...")
    sup.note("INF Registered tunnel connection connIndex=0 location=sin01")
    status = json.loads((tmp_path / "status.json").read_text())
    assert status["hostname"] == "blue-sky-words.trycloudflare.com"
    assert status["state"] == "connected"
    sup.config = {"mode": "token", "token": TOKEN, "rev": 2}
    sup.note(
        'INF Updated to new configuration config="{\\"ingress\\":[{\\"hostname\\":'
        '\\"eve.example.com\\",\\"service\\":\\"http://eve-web:8080\\"},'
        '{\\"service\\":\\"http_status:404\\"}]}" version=1'
    )
    assert json.loads((tmp_path / "status.json").read_text())["hostname"] == "eve.example.com"


@pytest.mark.skipif(os.name == "nt", reason="uses a shell script as a fake cloudflared")
def test_supervisor_starts_and_stops_cloudflared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = supervisor()
    fake = tmp_path / "cloudflared"
    fake.write_text(
        "#!/bin/sh\n"
        'echo "INF |  https://abc-def.trycloudflare.com  |"\n'
        'echo "INF Registered tunnel connection connIndex=0"\n'
        "exec sleep 30\n"
    )
    fake.chmod(0o755)
    monkeypatch.setattr(module, "BINARY", str(fake))
    folder = tmp_path / "share"
    folder.mkdir()
    sup = module.Supervisor(folder)
    sup.step()
    assert json.loads((folder / "status.json").read_text())["state"] == "off"
    (folder / "config.json").write_text(json.dumps({"mode": "quick", "rev": 7}))
    sup.step()
    deadline = time.monotonic() + 10
    status: dict[str, object] = {}
    while time.monotonic() < deadline:
        status = json.loads((folder / "status.json").read_text())
        if status.get("state") == "connected":
            break
        time.sleep(0.05)
    assert status["state"] == "connected"
    assert status["hostname"] == "abc-def.trycloudflare.com"
    assert status["rev"] == 7
    proc = sup.proc
    assert proc is not None
    (folder / "config.json").write_text(json.dumps({"mode": "off", "rev": 8}))
    sup.step()
    assert proc.poll() is not None
    status = json.loads((folder / "status.json").read_text())
    assert status == {**status, "state": "off", "rev": 8}
    assert sys.executable  # the container runs it with python -I


def test_an_install_without_a_tunnel_is_looked_at_once_a_minute(
    state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DEV1-01: twelve looks a minute for an address that cannot change."""
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)
        raise asyncio.CancelledError

    monkeypatch.setattr("eve.state.asyncio.sleep", sleep)
    for available in (False, True):
        monkeypatch.setattr(type(state.core.remote), "available", available)
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(state.core.remote_loop())
    assert waits == [60.0, 5.0]
