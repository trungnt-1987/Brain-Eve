# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from eve.app import create_fastapi
from eve.core.errors import NotFoundError
from eve.state import AppState
from tests.conftest import login


def test_error_envelope(client: TestClient) -> None:
    response = client.get("/api/missing")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    bad = client.post("/api/auth/login", json={"username": "x"})
    assert bad.status_code == 422
    assert "body.password" in bad.json()["error"]["details"]["fields"]


def test_unexpected_errors_do_not_leak(state: AppState) -> None:
    app = create_fastapi(state.core)

    @app.get("/api/boom")
    def boom() -> None:
        raise RuntimeError("secret internal detail")

    @app.get("/api/gone")
    def gone() -> None:
        raise NotFoundError("thing not found")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/boom")
        assert response.status_code == 500
        assert "secret" not in response.text
        assert response.json()["error"]["code"] == "internal_error"
        assert client.get("/api/gone").json()["error"]["message"] == "thing not found"


def test_values_no_type_check_stops_are_refused_without_a_traceback(
    client: TestClient, owner_secret: str, caplog: pytest.LogCaptureFixture
) -> None:
    """QA2-08, QA3-13: a number over 64 bits; QA1-12: a NUL character in a path. About 60
    routes answered 500 with a traceback of 180 lines each."""
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    big = "99999999999999999999"
    for method, path in (
        ("GET", f"/api/learning/memories/{big}"),
        ("GET", f"/api/chat/conversations?offset={big}"),
        ("GET", f"/api/inbox?before_id={big}"),
        ("GET", f"/api/chatbot-inbox/{big}"),
        ("DELETE", f"/api/inbox/{big}"),
        ("GET", "/api/brain/notes?folder=%00"),
        ("GET", "/api/brain/mdindex?path=%00"),
    ):
        response = client.request(method, path, headers=headers)
        assert response.status_code == 422, (method, path, response.text)
        error = response.json()["error"]
        assert error["code"] == "validation_error"
        assert error["details"]["reason"] in {"number_too_large", "null_character"}
    assert "Traceback" not in caplog.text


@pytest.mark.skipif(os.name != "posix", reason="Windows counts characters, not bytes")
def test_names_the_disk_cannot_hold_are_refused(
    client: TestClient, owner_secret: str, caplog: pytest.LogCaptureFixture
) -> None:
    """RQA2-01: 120 letters pass the check of a name, 86 Japanese ones are over 255 bytes."""
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    name = "日" * 100
    for method, path, body in (
        ("POST", f"/api/files/upload?name={name}.txt&folder=", {"content": b"x"}),
        ("GET", f"/api/files/list?path={name}", {}),
        ("GET", f"/api/files/raw?path={name}.txt", {}),
        ("POST", "/api/files/create", {"json": {"folder": "", "name": name, "kind": "dir"}}),
        ("PUT", f"/api/brain/notes/notes/{name}.md", {"json": {"body": "x"}}),
        ("GET", f"/api/brain/notes/notes/{name}.md", {}),
        ("GET", f"/api/brain/mdindex?path={'a' * 300}", {}),
    ):
        response = client.request(method, path, headers=headers, **body)
        assert 400 <= response.status_code < 500, (method, path, response.text)
    assert "Traceback" not in caplog.text
    fits = "日" * 80
    url = f"/api/brain/notes/notes/{fits}.md"
    assert client.put(url, json={"body": "x"}, headers=headers).status_code == 200


def test_other_errors_of_the_same_kind_still_say_what_broke(state: AppState) -> None:
    app = create_fastapi(state.core)

    @app.get("/api/overflow")
    def overflow() -> None:
        raise OverflowError("date value out of range")

    @app.get("/api/value")
    def value() -> None:
        raise ValueError("a bug")

    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/api/overflow").status_code == 500
        assert client.get("/api/value").json()["error"]["code"] == "internal_error"
    with TestClient(app) as client, pytest.raises(ValueError, match="a bug"):
        client.get("/api/value")


def test_api_docs_are_served_only_when_switched_on(state: AppState) -> None:
    """SEC1-001: no API reference and no OpenAPI schema unless EVE_API_DOCS is set, in every
    environment (a default install runs with EVE_ENV=test)."""
    from eve.core.config import Environment

    paths = ("/api/docs", "/api/redoc", "/api/openapi.json")
    core = state.core
    assert core.settings.api_docs is False
    for env in Environment:
        core.settings = core.settings.model_copy(update={"env": env, "api_docs": False})
        with TestClient(create_fastapi(core)) as client:
            assert [client.get(p).status_code for p in paths] == [404, 404, 404], env
    core.settings = core.settings.model_copy(update={"env": Environment.TEST, "api_docs": True})
    app = create_fastapi(core)
    with TestClient(app) as client:
        assert [client.get(p).status_code for p in paths] == [200, 404, 200]
    # Scripts and tests that need the schema build it in-process, with the setting off too.
    core.settings = core.settings.model_copy(update={"api_docs": False})
    assert "/api/health" in create_fastapi(core).openapi()["paths"]
