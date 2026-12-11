# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Zalo personal without setup (v0.1.0, owner 10/12/2026, as in ma_nguon-mau): Eve makes the
sidecar secret itself and writes link.json for the sidecar when the channel is switched on."""

from __future__ import annotations

import asyncio
import json
import os
import re
import stat
from pathlib import Path
from typing import Any

import httpx
import pytest

from eve.channels.base import ChannelError
from eve.channels.service import ChannelService, RiskNotAcceptedError
from eve.channels.zalo_personal import ZaloPersonalAdapter, read_link, sign_eve, write_link
from eve.state import AppState
from eve.tools.zalo import ZaloTools

SECRET_NAME = "channel.zalo_personal.sidecar_secret"
HAND_SECRET = "h" * 64


def service(
    state: AppState, transport: httpx.AsyncBaseTransport | None = None, **update: Any
) -> ChannelService:
    settings = state.settings.model_copy(update=update)
    state.channels = ChannelService(
        state.db,
        state.secrets,
        state.audit,
        state.chat,
        settings,
        transport=transport,
        accounts=state.core.db,
    )
    return state.channels


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "zalo-link"
    path.mkdir()
    return path


def link_of(folder: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((folder / "link.json").read_text(encoding="utf-8"))
    return data


def test_switching_on_makes_the_secret_and_links_the_sidecar(state: AppState, folder: Path) -> None:
    channels = service(state, zalo_link_dir=folder)
    view = channels.get("zalo_personal")
    assert view.available
    assert view.missing_secrets == []  # nothing for the owner to set
    # The risk box is still needed, and nothing is linked before it is ticked.
    with pytest.raises(RiskNotAcceptedError):
        channels.set_enabled("zalo_personal", True, actor="t")
    assert not (folder / "link.json").exists()
    view = channels.set_enabled("zalo_personal", True, actor="t", accept_risk=True)
    assert view.enabled
    secret = state.secrets.get(SECRET_NAME)
    assert re.fullmatch(r"[0-9a-f]{64}", secret)
    assert link_of(folder) == {"schema": 1, "secret": secret, "webhook_path": view.webhook_path}
    if os.name == "posix":
        assert stat.S_IMODE((folder / "link.json").stat().st_mode) == 0o640
    assert not [p for p in folder.iterdir() if p.name != "link.json"]  # no temp file left
    assert "channel.zalo_link" in [e.action for e in state.audit.recent()]
    # The same link again: not rewritten, so the sidecar is not disturbed.
    assert channels.zalo_link() is False
    # A new webhook path reaches the sidecar; the secret stays (its logins stay readable).
    rotated = channels.rotate_path("zalo_personal", actor="t").webhook_path
    assert rotated != view.webhook_path
    assert link_of(folder) == {"schema": 1, "secret": secret, "webhook_path": rotated}


def test_a_secret_set_by_hand_or_in_the_link_is_kept(state: AppState, folder: Path) -> None:
    # Set up with the old script: the Brain's secret wins and is written to the link.
    state.secrets.set(SECRET_NAME, HAND_SECRET)
    channels = service(state, zalo_link_dir=folder)
    channels.set_enabled("zalo_personal", True, actor="t", accept_risk=True)
    assert link_of(folder)["secret"] == HAND_SECRET


def test_a_brain_without_a_secret_reuses_the_one_in_the_link(state: AppState, folder: Path) -> None:
    # Another Brain linked the sidecar before: same secret, so its encrypted logins still open.
    write_link(folder, HAND_SECRET, "/webhooks/b/ab12cd34/ch/zalo_personal/oldtoken123")
    channels = service(state, zalo_link_dir=folder)
    view = channels.set_enabled("zalo_personal", True, actor="t", accept_risk=True)
    assert state.secrets.get(SECRET_NAME) == HAND_SECRET
    assert link_of(folder)["webhook_path"] == view.webhook_path


def test_without_the_link_folder_the_secret_is_still_set_by_hand(state: AppState) -> None:
    channels = service(state)  # zalo_link_dir unset: outside Docker, as before v0.1.0
    assert channels.get("zalo_personal").missing_secrets == [SECRET_NAME]
    with pytest.raises(ChannelError, match="set these secrets first"):
        channels.set_enabled("zalo_personal", True, actor="t", accept_risk=True)
    assert channels.zalo_link() is False


def test_read_and_write_link_refuse_bad_content(folder: Path) -> None:
    assert read_link(folder) == {}
    (folder / "link.json").write_text("{broken", encoding="utf-8")
    assert read_link(folder) == {}
    (folder / "link.json").write_text(json.dumps({"secret": "short", "webhook_path": "/x"}))
    assert read_link(folder) == {}
    assert write_link(folder, HAND_SECRET, "/webhooks/ch/zalo_personal/abcdefgh") is True
    assert write_link(folder, HAND_SECRET, "/webhooks/ch/zalo_personal/abcdefgh") is False


def test_an_unwritable_folder_does_not_break_switching_on(state: AppState, tmp_path: Path) -> None:
    channels = service(state, zalo_link_dir=tmp_path / "missing")
    view = channels.set_enabled("zalo_personal", True, actor="t", accept_risk=True)
    assert view.enabled  # the secret exists; the link is written again at the next start
    assert state.secrets.get(SECRET_NAME)


def test_zalo_tools_appear_only_once_zalo_is_set_up(state: AppState, folder: Path) -> None:
    channels = service(state, zalo_link_dir=folder)
    adapter = channels.adapters["zalo_personal"]
    assert isinstance(adapter, ZaloPersonalAdapter)
    tools = ZaloTools(adapter, None)
    assert tools.tools() == []  # nobody set Zalo up here: no Zalo tools in the chats
    channels.set_enabled("zalo_personal", True, actor="t", accept_risk=True)
    assert tools.tools()


def test_adding_an_account_right_after_linking_waits_for_the_sidecar(
    state: AppState, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if len(calls) < 3:  # the sidecar is still reading the new link (or restarting)
            raise httpx.ConnectError("refused")
        secret = state.secrets.get(SECRET_NAME)
        stamp = int(request.headers["x-eve-timestamp"])
        assert request.headers["x-eve-signature"] == sign_eve(secret, stamp, request.content)
        return httpx.Response(
            200,
            json={
                "id": "ffffffffffff",
                "nickname": "Shop",
                "state": "logged_out",
                "login_running": True,
            },
        )

    slept: list[float] = []

    async def no_sleep(seconds: float) -> None:
        slept.append(seconds)

    channels = service(state, httpx.MockTransport(handle), zalo_link_dir=folder)
    monkeypatch.setattr("eve.channels.service.asyncio.sleep", no_sleep)
    view = asyncio.run(channels.zalo_add("Shop", accept_risk=True, actor="t"))
    assert view["id"] == "ffffffffffff"
    assert calls == ["/accounts/add"] * 3
    assert len(slept) == 2
    assert link_of(folder)["secret"] == state.secrets.get(SECRET_NAME)
