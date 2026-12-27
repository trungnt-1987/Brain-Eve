# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Google Docs made by Eve (v0.1.35). No network: Google Drive is a mock transport."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest

from eve.core.errors import EveError
from eve.gworkspace import service as svc
from eve.gworkspace.service import CreatedDoc
from eve.mcp.types import ToolError
from eve.state import AppState
from tests.fake_drive import Drive
from tests.test_gworkspace import Google, connect


def make(state: AppState, **kw: Any) -> CreatedDoc:
    args: dict[str, Any] = {"title": "Thư mời", "html": "<p>Xin chào</p>"} | kw
    return asyncio.run(state.google.create_doc("chu@example.com", **args))


def test_a_doc_is_made_in_the_eve_folder_and_shared(state: AppState, drive: Drive) -> None:
    connect(state.google)
    doc = make(state)
    assert doc.url == f"https://docs.google.com/document/d/{'D' * 30}/edit?usp=sharing"
    assert doc.shared
    assert doc.folder == "Eve"
    assert not doc.note
    kinds = [(r.method, r.url.path) for r in drive.requests]
    assert kinds[0] == ("GET", "/drive/v3/files")
    assert ("POST", "/upload/drive/v3/files") in kinds
    upload = next(r for r in drive.requests if r.url.path.startswith("/upload/"))
    body = upload.content.decode()
    assert upload.headers["content-type"].startswith("multipart/related; boundary=")
    assert '"mimeType": "application/vnd.google-apps.document"' in body
    assert "Content-Type: text/html; charset=UTF-8" in body
    assert "Thư mời" in body
    assert "Xin chào" in body
    share = next(r for r in drive.requests if r.url.path.endswith("/permissions"))
    perm = json.loads(share.content)
    assert perm == {"role": "reader", "type": "anyone", "allowFileDiscovery": False}


def test_the_folder_is_found_by_eves_mark_and_reused(state: AppState, drive: Drive) -> None:
    connect(state.google)
    make(state)
    drive.requests.clear()
    make(state)
    find = drive.requests[0]
    query = dict(find.url.params)["q"]
    assert "appProperties has { key='eve' and value='docs' }" in query
    assert not [r for r in drive.requests if r.url.path == "/drive/v3/files" and r.method == "POST"]


def test_a_folder_name_cannot_break_the_query(state: AppState, drive: Drive) -> None:
    connect(state.google)
    make(state, folder="A' or name contains '")
    query = dict(drive.requests[0].url.params)["q"]
    assert "name = 'A\\' or name contains \\''" in query


def test_a_private_doc_is_not_shared(state: AppState, drive: Drive) -> None:
    connect(state.google)
    doc = make(state, share=False)
    assert not doc.shared
    assert not [r for r in drive.requests if r.url.path.endswith("/permissions")]


def test_a_refused_share_leaves_the_doc_private_with_a_note(state: AppState, drive: Drive) -> None:
    connect(state.google)
    drive.fail["share"] = (403, "sharingRateLimitExceeded")
    doc = make(state)
    assert not doc.shared
    assert "riêng tư" in doc.note
    assert doc.url.startswith("https://docs.google.com/document/d/")


@pytest.mark.parametrize(
    ("code", "text", "word"),
    [
        (403, '{"error":{"errors":[{"reason":"accessNotConfigured"}]}}', "Drive API"),
        (403, "ACCESS_TOKEN_SCOPE_INSUFFICIENT", "quyền"),
        (403, "storageQuotaExceeded", "đã đầy"),
        (429, "slow down", "giới hạn"),
        (503, "", "Thử lại"),
        (400, "bad", "mã 400"),
    ],
)
def test_google_refusals_say_what_to_do(
    state: AppState, drive: Drive, code: int, text: str, word: str
) -> None:
    connect(state.google)
    drive.fail["upload"] = (code, text)
    with pytest.raises(ToolError) as caught:
        make(state)
    assert word in caught.value.message
    assert "Bearer" not in caught.value.message


def test_a_stale_token_is_renewed_once(state: AppState, drive: Drive) -> None:
    connect(state.google)
    drive.stale_once = True
    assert make(state).shared
    drive.requests.clear()
    for _ in range(5):
        drive.fail["folder_find"] = (401, "stale")
    with pytest.raises(ToolError):
        make(state)


def test_an_account_without_drive_cannot_make_a_doc(state: AppState, drive: Drive) -> None:
    connect(state.google, services=["gmail"])
    assert state.google.doc_accounts() == []
    with pytest.raises(ToolError) as caught:
        make(state)
    assert "Google Drive" in caught.value.message
    assert not drive.requests


def test_empty_and_huge_content_are_refused(state: AppState, drive: Drive) -> None:
    connect(state.google)
    for html in ("", "x" * (svc.MAX_DOC_BYTES + 1)):
        with pytest.raises(ToolError):
            make(state, html=html)
    assert not [r for r in drive.requests if r.url.path.startswith("/upload/")]


def test_a_odd_id_from_google_is_never_put_in_a_link(state: AppState, drive: Drive) -> None:
    connect(state.google)

    def odd(request: httpx.Request) -> httpx.Response:
        if request.url.host != "www.googleapis.com":
            return Google.handle(drive, request)
        if request.method == "GET":
            return httpx.Response(200, json={"files": []})
        if request.url.path.startswith("/upload/"):
            return httpx.Response(200, json={"id": "../evil?x=1"})
        return httpx.Response(200, json={"id": "F" * 20})

    state.google._transport = httpx.MockTransport(odd)
    with pytest.raises(EveError):
        make(state)


def test_titles_are_cleaned(state: AppState, drive: Drive) -> None:
    connect(state.google)
    make(state, title="Dòng 1\n\u202eđảo\x00  chữ " + "x" * 300)
    upload = next(r for r in drive.requests if r.url.path.startswith("/upload/"))
    name = json.loads(upload.content.decode().split("\r\n\r\n")[1].split("\r\n--")[0])["name"]
    assert "\n" not in name
    assert "\x00" not in name
    assert len(name) <= 150
