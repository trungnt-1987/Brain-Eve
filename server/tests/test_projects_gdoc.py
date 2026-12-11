# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A pasted Google Docs or Sheets link as a project document (v0.4.0, B9)."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from eve.mcp.types import ToolError
from eve.projects import gdoc
from eve.projects.gdoc import GoogleLinkError
from tests.conftest import login
from tests.test_projects import API, docx_bytes, new_project, xlsx_bytes

DOC_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"
DOC = f"https://docs.google.com/document/d/{DOC_ID}/edit?usp=sharing"
SHEET = f"https://docs.google.com/spreadsheets/d/{DOC_ID}/edit#gid=0"


@pytest.fixture
def api(client: TestClient, owner_secret: str) -> TestClient:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    return client


def fake_google(
    monkeypatch: pytest.MonkeyPatch,
    *,
    body: bytes = b"",
    ctype: str = "application/octet-stream",
    disposition: str = "",
    fail: str | None = None,
) -> list[str]:
    asked: list[str] = []

    class Fetcher:
        def __init__(self, **_: Any) -> None:
            pass

        async def fetch_full(self, url: str) -> tuple[str, str, bytes, httpx.Headers]:
            asked.append(url)
            if fail:
                raise ToolError(fail)
            return url, ctype, body, httpx.Headers({"content-disposition": disposition})

    monkeypatch.setattr(gdoc, "WebFetcher", Fetcher)
    return asked


def test_only_docs_and_sheets_links_are_taken() -> None:
    assert gdoc.parse(DOC).export_url == (
        f"https://docs.google.com/document/d/{DOC_ID}/export?format=docx"
    )
    assert gdoc.parse(SHEET).export_url.endswith("/export?format=xlsx")
    assert gdoc.parse(f"  https://docs.google.com/document/u/1/d/{DOC_ID}/edit ").doc_id == DOC_ID
    for bad in (
        "",
        "http://docs.google.com/document/d/" + DOC_ID,  # not https
        "https://evil.example/document/d/" + DOC_ID,
        "https://docs.google.com.evil.example/document/d/" + DOC_ID,
        "https://docs.google.com@evil.example/document/d/" + DOC_ID,
        "https://docs.google.com/document/d/short",
        "https://docs.google.com/presentation/d/" + DOC_ID,
        "https://drive.google.com/file/d/" + DOC_ID,
        "file:///etc/passwd",
    ):
        with pytest.raises(GoogleLinkError) as refused:
            gdoc.parse(bad)
        assert refused.value.reason == "google_link"


def test_the_file_name_is_the_documents_title() -> None:
    doc = gdoc.parse(DOC)
    assert gdoc.file_name(doc, "attachment; filename*=UTF-8''B%E1%BA%A3ng%20gi%C3%A1.docx") == (
        "Bảng giá.docx"
    )
    assert gdoc.file_name(doc, 'attachment; filename="Kế hoạch.docx"') == "Kế hoạch.docx"
    assert gdoc.file_name(doc, "") == f"google-docs-{DOC_ID[:8]}.docx"
    assert gdoc.file_name(gdoc.parse(SHEET), "") == f"google-sheets-{DOC_ID[:8]}.xlsx"


def test_a_shared_document_becomes_a_project_document(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid = new_project(api)["id"]
    asked = fake_google(
        monkeypatch,
        body=docx_bytes("Bảng giá tháng 12", "Gói A: 100.000đ"),
        disposition="attachment; filename*=UTF-8''B%E1%BA%A3ng%20gi%C3%A1.docx",
    )
    response = api.post(f"{API}/{pid}/documents/google", json={"url": DOC})
    assert response.status_code == 201, response.text
    assert response.json()["name"] == "Bảng giá.docx"
    assert response.json()["status"] == "ready"
    # Eve asked Google's export address for the id, never the pasted address.
    assert asked == [f"https://docs.google.com/document/d/{DOC_ID}/export?format=docx"]
    # The same text again is already there.
    again = api.post(f"{API}/{pid}/documents/google", json={"url": DOC})
    assert again.status_code == 409


def test_a_sheet_is_read_with_every_tab(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    pid = new_project(api)["id"]
    asked = fake_google(monkeypatch, body=xlsx_bytes())
    response = api.post(f"{API}/{pid}/documents/google", json={"url": SHEET})
    assert response.status_code == 201, response.text
    assert asked[0].endswith("/export?format=xlsx")
    assert response.json()["file_type"] == "xlsx"


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"body": b"<html>Sign in</html>", "ctype": "text/html"}, "google_private"),
        ({"fail": "HTTP 404"}, "google_private"),
        ({"fail": "HTTP 403"}, "google_private"),
        ({"fail": "HTTP 500"}, "google_unreachable"),
        ({"fail": "cannot resolve docs.google.com"}, "google_unreachable"),
        ({"body": b"%PDF-1.7", "ctype": "application/pdf"}, "google_unreachable"),
    ],
)
def test_a_document_eve_cannot_open_says_why(
    api: TestClient, monkeypatch: pytest.MonkeyPatch, kwargs: dict[str, Any], reason: str
) -> None:
    pid = new_project(api)["id"]
    fake_google(monkeypatch, **kwargs)
    response = api.post(f"{API}/{pid}/documents/google", json={"url": DOC})
    assert response.status_code == 422
    assert response.json()["error"]["details"]["reason"] == reason
    assert api.get(f"{API}/{pid}/documents").json() == []


def test_bad_links_never_reach_the_network(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid = new_project(api)["id"]
    asked = fake_google(monkeypatch, body=docx_bytes("x"))
    for url in ("https://evil.example/x", "http://169.254.169.254/", "nonsense"):
        response = api.post(f"{API}/{pid}/documents/google", json={"url": url})
        assert response.status_code == 422
        assert response.json()["error"]["details"]["reason"] == "google_link"
    assert asked == []


def test_a_document_over_the_limit_is_refused(
    api: TestClient, monkeypatch: pytest.MonkeyPatch, state: Any
) -> None:
    pid = new_project(api)["id"]
    state.projects.max_file_bytes = 100
    fake_google(monkeypatch, body=b"PK\x03\x04" + b"x" * 500)
    response = api.post(f"{API}/{pid}/documents/google", json={"url": DOC})
    assert response.status_code == 422
    assert response.json()["error"]["details"]["reason"] == "too_large"


def test_needs_a_session(client: TestClient) -> None:
    assert client.post(f"{API}/x/documents/google", json={"url": DOC}).status_code in (401, 403)
