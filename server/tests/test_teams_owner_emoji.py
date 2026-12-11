# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The owner's own emoji on an assistant's message in a Team chat (v0.4.0, F5)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from eve.core.errors import EveError
from eve.resonance.models import PulseSignal
from eve.state import AppState
from eve.teams.models import Team, TeamMessage, TeamReaction
from tests.conftest import login
from tests.test_chat import owner_id
from tests.test_teams import Play, brain, drain
from tests.test_teams_4d import team_with

__all__ = ["brain", "owner_id"]


def agent_message(brain: AppState, tid: str, slug: str) -> int:
    with brain.db.session() as session:
        row = TeamMessage(team_id=tid, author=f"agent:{slug}", text="Kết quả đây.", kind="chat")
        session.add(row)
        session.flush()
        return int(row.id)


def signals(brain: AppState) -> list[tuple[str, float]]:
    with brain.db.session() as session:
        return [
            (s.agent, s.value)
            for s in session.query(PulseSignal).filter(PulseSignal.source_ref.like("teamrx:%"))
        ]


def test_owner_emoji_is_one_per_message_and_teaches_the_author(brain: AppState) -> None:
    tid, (a, _b) = team_with(brain, Play(["Ok."] * 3), "Bán hàng", "Kho hàng")
    mid = agent_message(brain, tid, a)
    judge = brain.teams.judge
    rows = judge.owner_react(tid, mid, "love")
    assert [(r["reactor"], r["value"], r["source"]) for r in rows] == [("owner", "love", "owner")]
    assert signals(brain) == [(a, 0.8)]
    # The same again changes nothing; another one replaces it, still one row and one signal.
    judge.owner_react(tid, mid, "love")
    rows = judge.owner_react(tid, mid, "sad")
    assert [r["value"] for r in rows] == ["sad"]
    assert signals(brain) == [(a, -0.2)]
    # Taking it away removes both.
    assert judge.owner_react(tid, mid, None) == []
    assert signals(brain) == []
    assert judge.owner_react(tid, mid, None) == []  # nothing there: no error


def test_owner_emoji_is_refused_where_it_makes_no_sense(brain: AppState) -> None:
    tid, (a, _b) = team_with(brain, Play(["Ok."] * 3), "Bán hàng", "Kho hàng")
    judge = brain.teams.judge
    with brain.db.session() as session:
        system = TeamMessage(team_id=tid, author="system", text="x", kind="system")
        mine = TeamMessage(team_id=tid, author="owner", text="Tôi nói", kind="chat")
        session.add_all([system, mine])
        session.flush()
        system_id, mine_id = int(system.id), int(mine.id)
    mid = agent_message(brain, tid, a)
    for bad in (system_id, mine_id, 9999):
        try:
            judge.owner_react(tid, bad, "like")
        except EveError as error:
            assert error.status_code in (404, 409)
        else:
            raise AssertionError("refused expected")
    try:
        judge.owner_react(tid, mid, "thumbs")
    except EveError:
        pass
    else:
        raise AssertionError("unknown emoji refused")
    other, _ = team_with(brain, Play(["Ok."]), "Kế toán")
    try:
        judge.owner_react(other, mid, "like")  # a message of another team
    except EveError as error:
        assert error.status_code == 404
    with brain.db.session() as session:
        session.get(Team, tid).status = "archived"  # type: ignore[union-attr]
    try:
        judge.owner_react(tid, mid, "like")
    except EveError as error:
        assert error.status_code == 409
    assert signals(brain) == []


def test_the_owner_emoji_takes_no_slot_from_the_assistants(brain: AppState) -> None:
    tid, (a, _b) = team_with(brain, Play(["Ok."] * 3), "Bán hàng", "Kho hàng")
    mid = agent_message(brain, tid, a)
    brain.teams.judge.owner_react(tid, mid, "like")
    with brain.db.session() as session:
        have = session.query(TeamReaction).filter_by(message_id=mid).count()
    assert have == 1
    # reactions(after=) always carries the owner's rows, even older than ``after``.
    rows = brain.teams.judge.reactions(tid, after=10_000)
    assert [r["reactor"] for r in rows] == ["owner"]
    drain(brain)


def test_owner_emoji_api(client: TestClient, state: AppState, owner_secret: str) -> None:
    state.init_vault()
    h = {"X-CSRF-Token": login(client, owner_secret)}
    tid, (a, _b) = team_with(state, Play(["Ok."] * 3), "Bán hàng", "Kho hàng")
    mid = agent_message(state, tid, a)
    url = f"/api/teams/{tid}/messages/{mid}/reaction"
    assert client.put(url, json={"emoji": "wow"}).status_code in (401, 403)  # no CSRF header
    ok = client.put(url, json={"emoji": "wow"}, headers=h)
    assert ok.status_code == 200
    assert [(r["reactor"], r["emoji"]) for r in ok.json()] == [("owner", "😮")]
    assert client.get(f"/api/teams/{tid}/reactions", params={"after": 99999}).json()[0]["reactor"] == "owner"
    assert client.put(url, json={"emoji": "nope"}, headers=h).status_code == 400
    assert client.put(url, json={"emoji": None}, headers=h).json() == []
    assert client.put(f"/api/teams/{tid}/messages/999999/reaction", json={"emoji": "like"}, headers=h).status_code == 404
    audit = [e.action for e in state.core.audit.recent()]
    assert audit.count("team.owner_react") == 2
