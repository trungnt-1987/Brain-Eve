# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
from __future__ import annotations

from fastapi.testclient import TestClient

from eve.app import create_fastapi
from eve.core.errors import NotFoundError
from eve.state import AppState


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


def test_docs_hidden_in_prod(state: AppState) -> None:
    from eve.core.config import Environment

    state.settings = state.settings.model_copy(update={"env": Environment.PROD})
    app = create_fastapi(state.core)
    with TestClient(app) as client:
        assert client.get("/api/docs").status_code == 404
