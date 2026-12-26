# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""HTTP API for jobs, Kanban, inbox, push and webhooks, including the signed receiver."""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from eve.jobs.webhooks import InvalidWebhookError, ReplayCache, sign_eve, sign_github
from eve.state import AppState
from tests.conftest import login


@pytest.fixture
def csrf(client: TestClient, owner_secret: str) -> dict[str, str]:
    return {"X-CSRF-Token": login(client, owner_secret)}


def test_everything_needs_a_session(client: TestClient) -> None:
    for path in ("/api/jobs", "/api/kanban", "/api/inbox", "/api/webhooks", "/api/push/key"):
        assert client.get(path).status_code == 401, path


def test_changes_need_csrf(client: TestClient, csrf: dict[str, str]) -> None:
    response = client.post("/api/kanban/cards", json={"title": "x"})
    assert response.status_code == 403


# -- jobs ------------------------------------------------------------------------------------


def test_job_lifecycle(client: TestClient, csrf: dict[str, str], state: AppState) -> None:
    meta = client.get("/api/jobs/meta").json()
    assert meta["timezone"] == "Asia/Ho_Chi_Minh"
    assert meta["now"].endswith("+07:00")
    body = {
        "name": "Kiểm tra backup",
        "schedule": {"kind": "cron", "cron": "0 8 * * 1"},
        "payload": "Xem báo cáo Active Backup",
    }
    created = client.post("/api/jobs", json=body, headers=csrf)
    assert created.status_code == 201, created.text
    job = created.json()
    assert job["timezone"] == "Asia/Ho_Chi_Minh"
    assert job["next_run_at"]
    job_id = job["id"]
    assert [j["id"] for j in client.get("/api/jobs").json()] == [job_id]
    assert client.get(f"/api/jobs/{job_id}").json()["name"] == "Kiểm tra backup"

    patched = client.patch(f"/api/jobs/{job_id}", json={"enabled": False}, headers=csrf).json()
    assert patched["enabled"] is False
    assert patched["next_run_at"] is None

    ran = client.post(f"/api/jobs/{job_id}/run", headers=csrf).json()
    assert ran["run_count"] == 1
    inbox = client.get("/api/inbox").json()
    assert inbox[0]["kind"] == "reminder"
    assert inbox[0]["body"] == "Xem báo cáo Active Backup"

    assert client.delete(f"/api/jobs/{job_id}", headers=csrf).status_code == 204
    assert client.get(f"/api/jobs/{job_id}").status_code == 404


def test_job_validation_errors(client: TestClient, csrf: dict[str, str]) -> None:
    """Each validation failure has its own stable code for the web UI to translate (N-2)."""
    past = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    bad: list[tuple[dict[str, object], str, dict[str, object] | None]] = [
        (
            {"name": "x", "schedule": {"kind": "cron", "cron": "bad"}, "payload": "p"},
            "invalid_cron",
            None,
        ),
        (
            {"name": "x", "schedule": {"kind": "once", "run_at": past}, "payload": "p"},
            "run_at_in_past",
            None,
        ),
        (
            {"name": "x", "schedule": {"kind": "once"}, "payload": "p"},
            "run_at_required",
            None,
        ),
        (
            {"name": "x", "schedule": {"kind": "interval", "interval_minutes": 1}, "payload": "p"},
            "interval_out_of_range",
            {"min": 5, "max": 44640},
        ),
        (
            {
                "name": "x",
                "schedule": {"kind": "cron", "cron": "* * * * *", "timezone": "X/Y"},
                "payload": "p",
            },
            "unknown_timezone",
            None,
        ),
        (
            {
                "name": "x",
                "schedule": {"kind": "cron", "cron": "0 8 * * *"},
                "action": "prompt",
                "provider": "nope",
                "payload": "p",
            },
            "unknown_provider",
            None,
        ),
    ]
    for body, code, details in bad:
        response = client.post("/api/jobs", json=body, headers=csrf)
        assert response.status_code == 400, body
        error = response.json()["error"]
        assert error["code"] == code, body
        assert error.get("details") == details, body
    assert client.get("/api/jobs").json() == []


# -- kanban ----------------------------------------------------------------------------------


def test_kanban_api(client: TestClient, csrf: dict[str, str]) -> None:
    card = client.post(
        "/api/kanban/cards", json={"title": "Cấu hình VLAN", "labels": ["mạng"]}, headers=csrf
    ).json()
    moved = client.post(
        f"/api/kanban/cards/{card['id']}/move",
        json={"version": card["version"], "column": "doing", "index": 0},
        headers=csrf,
    ).json()
    assert moved["column"] == "doing"
    stale = client.patch(
        f"/api/kanban/cards/{card['id']}",
        json={"version": card["version"], "title": "y"},
        headers=csrf,
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["details"]["current_version"] == moved["version"]
    edited = client.patch(
        f"/api/kanban/cards/{card['id']}",
        json={"version": moved["version"], "priority": "high"},
        headers=csrf,
    ).json()
    assert client.get("/api/kanban").json()["doing"][0]["priority"] == "high"
    gone = client.delete(
        f"/api/kanban/cards/{card['id']}", params={"version": edited["version"]}, headers=csrf
    )
    assert gone.status_code == 204
    bad = client.post("/api/kanban/cards", json={"title": "x", "column": "later"}, headers=csrf)
    assert bad.status_code == 422


# -- inbox and push --------------------------------------------------------------------------


def test_inbox_api(client: TestClient, csrf: dict[str, str], state: AppState) -> None:
    from eve.jobs.inbox import InboxKind

    first = state.jobs.inbox.add(InboxKind.SYSTEM, "một")
    state.jobs.inbox.add(InboxKind.SYSTEM, "hai")
    assert client.get("/api/inbox/unread-count").json() == {"count": 2}
    item = client.patch(f"/api/inbox/{first.id}", json={"read": True}, headers=csrf).json()
    assert item["read"] is True
    assert client.post("/api/inbox/read-all", headers=csrf).json() == {"count": 1}
    assert client.get("/api/inbox", params={"unread": True}).json() == []
    assert client.delete(f"/api/inbox/{first.id}", headers=csrf).status_code == 204
    assert client.patch("/api/inbox/9999", json={"read": True}, headers=csrf).status_code == 404


def test_push_api(client: TestClient, csrf: dict[str, str]) -> None:
    key = client.get("/api/push/key").json()
    assert key["show_body"] is False
    assert len(key["public_key"]) > 80
    rejected = client.post(
        "/api/push/subscriptions",
        json={
            "endpoint": "https://attacker.example/x",
            "keys": {"p256dh": "A" * 87, "auth": "A" * 22},
        },
        headers=csrf,
    )
    assert rejected.status_code == 400
    assert rejected.json()["error"]["code"] == "invalid_push_subscription"
    assert client.get("/api/push/subscriptions").json() == []
    assert client.post("/api/push/test", headers=csrf).json() == {"count": 0}
    assert (
        client.post(
            "/api/push/unsubscribe", json={"endpoint": "https://fcm.googleapis.com/x"}, headers=csrf
        ).status_code
        == 204
    )


# -- webhooks --------------------------------------------------------------------------------


def _make(client: TestClient, csrf: dict[str, str], **body: str) -> tuple[str, str]:
    response = client.post("/api/webhooks", json={"name": "Grafana", **body}, headers=csrf)
    assert response.status_code == 201, response.text
    data = response.json()
    # Shown with the Brain id (ADR 0012); without it the URL reaches the default Brain.
    assert re.fullmatch(
        rf"/webhooks/b/[a-z0-9]{{8}}/in/{data['endpoint']['id']}", data["endpoint"]["path"]
    )
    return data["endpoint"]["path"], data["secret"]


def _signed(secret: str, body: bytes, ts: int | None = None) -> dict[str, str]:
    stamp = int(time.time()) if ts is None else ts
    return {
        "X-Eve-Timestamp": str(stamp),
        "X-Eve-Signature": sign_eve(secret, stamp, body),
        "Content-Type": "application/json",
    }


def test_webhook_delivery_lands_as_untrusted_inbox_item(
    client: TestClient, csrf: dict[str, str], state: AppState
) -> None:
    path, secret = _make(client, csrf)
    body = json.dumps({"title": "CPU cao trên ESXi-01", "value": 97}).encode()
    anon = TestClient(client.app, base_url="http://localhost")  # no Origin, no cookie
    response = anon.post(path, content=body, headers=_signed(secret, body))
    assert response.status_code == 202, response.text
    [item] = state.jobs.inbox.items()
    assert item.kind == "webhook"
    assert item.untrusted
    assert item.title == "[Grafana] CPU cao trên ESXi-01"
    assert '"value": 97' in item.body
    listed = client.get("/api/webhooks").json()[0]
    assert listed["received_count"] == 1
    assert "secret" not in listed
    assert state.audit.recent(1)[0].action == "webhook.receive"


def test_webhook_rejections(client: TestClient, csrf: dict[str, str], state: AppState) -> None:
    path, secret = _make(client, csrf)
    body = b'{"text": "hello"}'
    anon = TestClient(client.app, base_url="http://localhost")

    wrong = _signed("not-the-secret", body)
    old = _signed(secret, body, ts=int(time.time()) - 3600)
    unknown = anon.post("/webhooks/in/nope", content=body, headers=_signed(secret, body))
    for headers in (wrong, old, {}):
        response = anon.post(path, content=body, headers=headers)
        assert response.status_code == 401
        assert response.json()["error"]["message"] == "invalid webhook signature"
    assert unknown.status_code == 401
    same = anon.post(path, content=body, headers=wrong).json()["error"]
    assert unknown.json()["error"]["code"] == same["code"]
    assert unknown.json()["error"]["message"] == same["message"]

    good = _signed(secret, body)
    assert anon.post(path, content=body, headers=good).status_code == 202
    assert anon.post(path, content=body, headers=good).status_code == 409  # replay

    tampered = anon.post(path, content=b'{"text": "evil"}', headers=_signed(secret, body))
    assert tampered.status_code == 401

    big = b"x" * (state.settings.webhook_max_body_bytes + 1)
    assert anon.post(path, content=big, headers=_signed(secret, big)).status_code == 413


def test_webhook_disable_rotate_delete(client: TestClient, csrf: dict[str, str]) -> None:
    path, secret = _make(client, csrf)
    endpoint_id = path.rsplit("/", 1)[1]
    anon = TestClient(client.app, base_url="http://localhost")
    client.patch(f"/api/webhooks/{endpoint_id}", json={"enabled": False}, headers=csrf)
    body = b"{}"
    assert anon.post(path, content=body, headers=_signed(secret, body)).status_code == 401
    client.patch(f"/api/webhooks/{endpoint_id}", json={"enabled": True}, headers=csrf)
    new_secret = client.post(f"/api/webhooks/{endpoint_id}/rotate", headers=csrf).json()["secret"]
    assert new_secret != secret
    assert anon.post(path, content=body, headers=_signed(secret, body)).status_code == 401
    assert anon.post(path, content=body, headers=_signed(new_secret, body)).status_code == 202
    assert client.delete(f"/api/webhooks/{endpoint_id}", headers=csrf).status_code == 204
    assert client.delete(f"/api/webhooks/{endpoint_id}", headers=csrf).status_code == 404


def test_github_scheme_and_kanban_action(
    client: TestClient, csrf: dict[str, str], state: AppState
) -> None:
    path, secret = _make(client, csrf, scheme="github", action="kanban")
    anon = TestClient(client.app, base_url="http://localhost")
    body = b'{"subject": "Issue #12 opened"}'
    delivery = str(uuid.uuid4())
    headers = {"X-Hub-Signature-256": sign_github(secret, body), "X-GitHub-Delivery": delivery}
    assert anon.post(path, content=body, headers=headers).status_code == 202
    assert anon.post(path, content=body, headers=headers).status_code == 409
    no_id = {"X-Hub-Signature-256": sign_github(secret, body)}
    assert anon.post(path, content=body, headers=no_id).status_code == 401
    [card] = state.jobs.kanban.board()["backlog"]
    assert card.title == "[Grafana] Issue #12 opened"
    assert card.source == "webhook"
    assert "chưa kiểm chứng" in card.description


def test_webhook_plain_text_and_rate_limit(
    client: TestClient, csrf: dict[str, str], state: AppState
) -> None:
    path, secret = _make(client, csrf)
    anon = TestClient(client.app, base_url="http://localhost")
    body = b"backup done"
    assert anon.post(path, content=body, headers=_signed(secret, body)).status_code == 202
    assert state.jobs.inbox.items()[0].body == "backup done"
    state.jobs.webhook_limiter.limit = 1
    state.jobs.webhook_limiter.reset()
    anon.post(path, content=b"1", headers=_signed(secret, b"1"))
    limited = anon.post(path, content=b"2", headers=_signed(secret, b"2"))
    assert limited.status_code == 429
    assert limited.headers["retry-after"]


def test_webhook_events_with_other_content_all_ring(
    client: TestClient, csrf: dict[str, str], state: AppState
) -> None:
    """QA3-07: only the number or the body differs; none is a repeat of the others."""
    path, secret = _make(client, csrf)
    anon = TestClient(client.app, base_url="http://localhost")
    for i in range(5):
        for body in (b'{"title": "server %d down"}' % i, b'{"order": %d}' % i):
            assert anon.post(path, content=body, headers=_signed(secret, body)).status_code == 202
    items = state.jobs.inbox.items()
    assert len(items) == 10
    assert not [i.title for i in items if i.read or i.filtered]


def test_webhook_name_of_control_characters_is_empty(state: AppState) -> None:
    with pytest.raises(InvalidWebhookError, match="name is required"):
        state.jobs.webhooks.create("\x00\x1f")
    assert state.jobs.webhooks.create("\x00Gra\x07fana").endpoint.name == "Gra fana"


def test_webhook_half_character_is_stored(
    client: TestClient, csrf: dict[str, str], state: AppState
) -> None:
    """QA3-08: valid JSON whose text was cut inside an emoji."""
    path, secret = _make(client, csrf)
    anon = TestClient(client.app, base_url="http://localhost", raise_server_exceptions=False)
    for body in (b'{"title": "a \\ud800 b", "x": "\\udc00"}', b'"\\ud800"', b"[" * 50_000):
        response = anon.post(path, content=body, headers=_signed(secret, body))
        assert response.status_code == 202, response.text
    assert state.jobs.inbox.items()[-1].title == "[Grafana] a ? b"


def test_webhook_retry_after_a_failure_is_not_a_replay(
    client: TestClient, csrf: dict[str, str], state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    path, secret = _make(client, csrf, scheme="github")
    anon = TestClient(client.app, base_url="http://localhost", raise_server_exceptions=False)
    body = b'{"subject": "x"}'
    headers = {"X-Hub-Signature-256": sign_github(secret, body), "X-GitHub-Delivery": "d-1"}

    def broken(*_: object, **__: object) -> str:
        raise RuntimeError("database is locked")

    with monkeypatch.context() as patch:
        patch.setattr(state.jobs.webhooks, "_handle", broken)
        assert anon.post(path, content=body, headers=headers).status_code == 500
    assert anon.post(path, content=body, headers=headers).status_code == 202
    assert anon.post(path, content=body, headers=headers).status_code == 409


def test_random_ids_share_one_limit_and_are_not_audited(
    client: TestClient, csrf: dict[str, str], state: AppState
) -> None:
    """SR-02: new ids per request must not bypass the limiter or flood the audit log."""
    anon = TestClient(client.app, base_url="http://localhost")
    state.jobs.webhook_limiter.limit = 5
    state.jobs.webhook_limiter.reset()
    before = len(state.audit.recent(1000))
    codes = [anon.post(f"/webhooks/in/rnd{i}", content=b"{}").status_code for i in range(12)]
    assert codes.count(401) == 5
    assert codes.count(429) == 7
    assert len(state.audit.recent(1000)) == before
    # A known endpoint with a bad signature is still audited, under its own budget.
    path, _ = _make(client, csrf)
    assert anon.post(path, content=b"{}", headers={}).status_code == 401
    assert state.audit.recent(1)[0].action == "webhook.receive"


@pytest.mark.parametrize("stamp", ["9" * 5000, "\u00b2", "\uff11\uff12\uff13"])
def test_malformed_timestamp_is_401_not_500(
    client: TestClient, csrf: dict[str, str], stamp: str
) -> None:
    """SR-03: odd digits in headers give the uniform 401."""
    path, _ = _make(client, csrf)
    anon = TestClient(client.app, base_url="http://localhost", raise_server_exceptions=False)
    headers = {b"X-Eve-Timestamp": stamp.encode(), b"X-Eve-Signature": "é".encode()}
    response = anon.post(path, content=b"{}", headers=headers)
    assert response.status_code == 401


def test_non_ascii_csrf_token_is_403_not_500(client: TestClient, csrf: dict[str, str]) -> None:
    bad = {k.encode(): v.encode() for k, v in csrf.items()} | {b"X-CSRF-Token": "é".encode()}
    plain = TestClient(client.app, base_url=str(client.base_url), raise_server_exceptions=False)
    plain.cookies = client.cookies
    response = plain.post("/api/kanban", json={"title": "x"}, headers=bad)
    assert response.status_code == 403


def test_replay_cache_expires_and_is_bounded() -> None:
    cache = ReplayCache(ttl=10, size=2)
    assert cache.check_and_add("a", now=0)
    assert not cache.check_and_add("a", now=5)
    assert cache.check_and_add("a", now=11)
    cache.check_and_add("b", now=11)
    cache.check_and_add("c", now=11)
    assert cache.check_and_add("a", now=11)  # evicted by size
