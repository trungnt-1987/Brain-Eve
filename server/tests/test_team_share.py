# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Share a Team as one file and take one in (v0.1.0, F9)."""

from __future__ import annotations

import io
import json
import zipfile
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.core.errors import EveError
from eve.state import AppState
from eve.teams import share
from tests.conftest import login
from tests.test_agents import make_agent

KEY = "sk-fakefakefakefakefakefakefake"


@pytest.fixture
def brain(state: AppState, owner_secret: str) -> AppState:
    state.init_vault()
    return state


def zipped(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return buffer.getvalue()


def team_of(brain: AppState, *names: str) -> tuple[str, list[str]]:
    slugs = [
        make_agent(brain, n, provider="fake", model="gpt-x", prompt=f"Bạn là {n}.") for n in names
    ]
    team = brain.teams.create("Marketing", purpose="Bán hàng online", members=slugs, actor="t")
    return team.id, slugs


def exported(client: TestClient, tid: str, **query: str) -> zipfile.ZipFile:
    response = client.get(f"/api/teams/{tid}/export", params=query)
    assert response.status_code == 200, response.text
    assert response.headers["content-disposition"].endswith('.eve-team.zip"')
    return zipfile.ZipFile(io.BytesIO(response.content))


def test_export_carries_the_shape_of_the_team_and_nothing_of_the_setup(
    client: TestClient, brain: AppState, owner_secret: str
) -> None:
    login(client, owner_secret)
    tid, (a, b) = team_of(brain, "Bán hàng", "Kho hàng")
    brain.teams.pin(tid, actor="t", text="Luôn báo giá có VAT")
    archive = exported(client, tid)
    assert sorted(archive.namelist()) == sorted(
        [f"agents/{a}.md", f"agents/{b}.md", "eve-share.json"]
    )
    meta = json.loads(archive.read("eve-share.json"))
    assert meta["kind"] == "team"
    assert meta["version"] == 1
    # QA5-012 (v0.1.28): accents are folded in the file name, not turned into dashes.
    other = brain.teams.create("Tàu cướp biển 🏴‍☠️", purpose="x", members=[a], actor="t")
    named = client.get(f"/api/teams/{other.id}/export").headers["content-disposition"]
    assert named == 'attachment; filename="tau-cuop-bien.eve-team.zip"'
    assert meta["team"]["name"] == "Marketing"
    assert meta["team"]["members"] == [a, b]
    assert meta["team"]["decisions"] == ["Luôn báo giá có VAT"]
    text = archive.read(f"agents/{a}.md").decode()
    assert "Bạn là Bán hàng" in text
    for dropped in ("provider", "model", "gpt-x", "fake"):
        assert dropped not in text
    # No chat, no folder, no limits, no approval level anywhere in the file.
    blob = b"".join(archive.read(n) for n in archive.namelist()).decode()
    for word in ("approval", "caps", "outside", "mandate", "folder", "message"):
        assert word not in blob.lower()
    # Without the decisions when the owner unticks them.
    plain = json.loads(exported(client, tid, decisions="false").read("eve-share.json"))
    assert plain["team"]["decisions"] == []


def test_export_stops_when_a_text_holds_a_key(
    client: TestClient, brain: AppState, owner_secret: str
) -> None:
    login(client, owner_secret)
    slug = make_agent(brain, "Có khoá", prompt=f"Dùng khoá {KEY} để gọi.")
    team = brain.teams.create("Nhóm", purpose="", members=[slug], actor="t")
    response = client.get(f"/api/teams/{team.id}/export")
    assert response.status_code == 422
    assert KEY not in response.text
    assert response.json()["error"]["details"]["assistant"] == slug
    # A key in a pinned decision stops it too.
    clean = make_agent(brain, "Sạch")
    other = brain.teams.create("Nhóm hai", purpose="", members=[clean], actor="t")
    brain.teams.pin(other.id, actor="t", text=f"token={KEY}")
    assert client.get(f"/api/teams/{other.id}/export").status_code == 422


def package(**changes: Any) -> bytes:
    team: dict[str, Any] = {
        "name": "Đội mới",
        "purpose": "Chăm khách",
        "leader": "cskh",
        "members": ["cskh", "ke-toan"],
        "decisions": ["Trả lời trong ngày"],
    }
    team.update(changes)
    return zipped(
        {
            "agents/cskh.md": "---\nname: CSKH\nrole: Chăm khách\nprovider: openai\n"
            "model: gpt-5\nauto: true\n---\nLuôn lịch sự.",
            "agents/ke-toan.md": "---\nname: Kế toán\nrole: Sổ sách\n---\nChính xác.",
            "skills/chao/SKILL.md": "---\nname: Chào\ndescription: Chào khách\n---\nXin chào.",
            "eve-share.json": json.dumps({"kind": "team", "version": 1, "team": team}),
        }
    )


def test_preview_writes_nothing_and_shows_what_will_be_read(
    client: TestClient, brain: AppState, owner_secret: str
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    before = brain.teams.count()
    preview = client.post("/api/teams/import/preview", content=package(), headers=headers)
    assert preview.status_code == 200, preview.text
    data = preview.json()
    assert data["team"]["name"] == "Đội mới"
    assert data["team"]["decisions"] == ["Trả lời trong ngày"]
    assert [a["slug"] for a in data["agents"]] == ["cskh", "ke-toan"]
    assert data["agents"][0]["text"] == "Luôn lịch sự."
    assert data["skills"][0]["slug"] == "chao"
    assert data["skills"][0]["exists"] is False
    assert brain.teams.count() == before
    assert not brain.agents.exists("cskh")


def test_import_adds_untrusted_assistants_and_a_safe_team(
    client: TestClient, brain: AppState, owner_secret: str
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    done = client.post("/api/teams/import", content=package(), headers=headers)
    assert done.status_code == 201, done.text
    body = done.json()
    assert body["decisions"] == 0  # not ticked: not imported
    team = brain.teams.get(body["team"]["id"])
    assert (team.name, team.leader, team.approval, team.level) == ("Đội mới", "cskh", "outside", 1)
    assert [m.slug for m in team.members] == ["cskh", "ke-toan"]
    assert brain.teams.decisions(team.id) == []
    agent = brain.agents.get("cskh")
    assert agent.frontmatter.get("untrusted") is True
    assert agent.provider == ""
    assert agent.model == ""
    note = brain.brain.read("agents/cskh.md")
    assert "auto" not in note.frontmatter
    assert "provider" not in note.frontmatter
    skill = brain.skills.get("chao")
    assert skill.enabled is False


def test_import_with_decisions_and_with_agents_already_here(
    client: TestClient, brain: AppState, owner_secret: str
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    mine = make_agent(brain, "CSKH", prompt="Phiên bản của tôi.")
    assert mine == "cskh"
    done = client.post("/api/teams/import?decisions=true", content=package(), headers=headers)
    assert done.status_code == 201, done.text
    assert brain.brain.read("agents/cskh.md").body.strip() == "Phiên bản của tôi."  # kept
    assert done.json()["decisions"] == 1
    assert [d["text"] for d in brain.teams.decisions(done.json()["team"]["id"])] == [
        "Trả lời trong ngày"
    ]


@pytest.mark.parametrize(
    "changes",
    [
        {"name": ""},
        {"members": []},
        {"members": ["../x"]},
        {"members": [f"a{i}" for i in range(13)]},
        {"decisions": ["x"] * 21},
    ],
)
def test_a_bad_team_block_is_refused(
    client: TestClient, brain: AppState, owner_secret: str, changes: dict[str, Any]
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    for url in ("/api/teams/import/preview", "/api/teams/import"):
        response = client.post(url, content=package(**changes), headers=headers)
        assert response.status_code == 422, (url, response.text)
    assert not brain.agents.exists("cskh")


def test_files_that_are_not_a_team_or_not_safe_are_refused(
    client: TestClient, brain: AppState, owner_secret: str
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    cases = {
        "not a zip": b"hello",
        "plain agent package": zipped({"agents/x.md": "---\nname: X\n---\nhi"}),
        "path out": zipped({"agents/../x.md": "x", "eve-share.json": "{}"}),
        "non md": zipped({"agents/cskh.sh": "x"}),
        "too large": b"x" * 2_000_001,
    }
    for name, data in cases.items():
        response = client.post("/api/teams/import/preview", content=data, headers=headers)
        assert response.status_code in (413, 422), (name, response.text)
    # A team file whose members are not in the package and not here: nothing to add.
    lonely = zipped(
        {"eve-share.json": json.dumps({"kind": "team", "team": {"name": "X", "members": ["a"]}})}
    )
    assert client.post("/api/teams/import", content=lonely, headers=headers).status_code == 422


def test_needs_the_owner_session(client: TestClient, brain: AppState) -> None:
    assert client.get("/api/teams/" + "0" * 32 + "/export").status_code == 401
    assert client.post("/api/teams/import/preview", content=package()).status_code in (401, 403)


def test_export_function_refuses_an_empty_team() -> None:
    with pytest.raises(EveError):
        share.export_team(
            type("T", (), {"members": [], "name": "x", "purpose": "", "leader": ""})(),
            [],
            lambda s: ({}, ""),
            lambda s: {},
        )


def test_a_single_assistant_is_exported_under_the_same_rules(
    client: TestClient, brain: AppState, owner_secret: str
) -> None:
    login(client, owner_secret)
    slug = make_agent(
        brain, "Bán lẻ", provider="fake", model="gpt-x", prompt="Bạn là trợ lý bán lẻ."
    )
    response = client.get(f"/api/agents/{slug}/export")
    assert response.status_code == 200
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert sorted(archive.namelist()) == sorted([f"agents/{slug}.md", "eve-share.json"])
    text = archive.read(f"agents/{slug}.md").decode()
    assert "Bạn là trợ lý bán lẻ." in text
    for dropped in ("provider", "model", "gpt-x", "fake"):
        assert dropped not in text


def test_a_single_assistant_with_a_key_is_not_exported(
    client: TestClient, brain: AppState, owner_secret: str
) -> None:
    login(client, owner_secret)
    slug = make_agent(brain, "Có khoá", prompt=f"Dùng khoá {KEY} để gọi.")
    response = client.get(f"/api/agents/{slug}/export")
    assert response.status_code == 422
    assert KEY not in response.text
    assert "key or password" in response.json()["error"]["message"]
