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
