# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Meetings, part 2 (v0.1.30): the words, the voices, the queue, the dictionary."""

from __future__ import annotations

import asyncio
import itertools
import json
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from eve.core.db import utcnow
from eve.meetings import audio, speech
from eve.meetings.listen import Heard, Listener, ListenError, next_quota_day
from eve.meetings.models import Meeting, MeetingChunk, MeetingLine, MeetingTerm, MeetingVoice
from eve.meetings.service import SEGMENT_BYTES, MeetingService
from eve.meetings.speech import Line, Turn, Word
from eve.meetings.store import new_key
from eve.meetings.transcript import MAX_AGAIN, OVERLAP_MS, PAUSES, STRETCH_MS, stretches
from eve.providers.failover import RestBook
from eve.state import AppState
from tests.conftest import login
from tests.test_projects import new_project

API = "/api/meetings"
TERMS = "/api/meeting-terms"
MINUTE = 60_000


# -- a made-up meeting and an ear that hears it ------------------------------------------------


def who(ms: int) -> int:
    """Three people take turns of ten seconds."""
    return ms // 10_000 % 3


class Ear:
    """Hears one word every half second. Like the real service it names the voices anew in
    every answer, and it can skip, repeat or refuse."""

    def __init__(self) -> None:
        self.asked: list[tuple[int, int, int]] = []
        self.words: list[list[str]] = []
        #: Stretches it skips in a long sound, and those with nothing in them at all.
        self.skips: list[tuple[int, int]] = []
        self.silent: list[tuple[int, int]] = []
        self.fail: Callable[[int, int], ListenError | None] = lambda *_: None
        self.say: Callable[[int], str] = lambda ms: f"w{ms // 500}."

    async def hear(self, mp3: bytes, offset: int, length: int, words: list[str]) -> Heard:
        problem = self.fail(offset, length)
        self.asked.append((offset, length, len(mp3)))
        self.words.append(words)
        if problem is not None:
            raise problem
        turns: list[Turn] = []
        shift = len(self.asked)
        for at in range(-(-offset // 500) * 500, offset + length - 400, 500):
            hidden = self.silent + (self.skips if length > 5 * MINUTE else [])
            if any(a <= at < b for a, b in hidden):
                continue
            label = f"spk:{(who(at) + shift) % 3}"
            word = Word(at, at + 400, self.say(at))
            if turns and turns[-1].voice == label:
                turns[-1] = Turn(label, (*turns[-1].words, word))
            else:
                turns.append(Turn(label, (word,)))
        return Heard(turns, "gemini-transcribe-1", 100, 20)


@pytest.fixture
def ear() -> Ear:
    return Ear()


@pytest.fixture
def meetings(state: AppState) -> MeetingService:
    """The service with a key connected; nothing runs in the background."""
    state.meetings.transcripts.ready = lambda: True
    return state.meetings


@pytest.fixture
def api(client: TestClient, state: AppState, owner_secret: str) -> TestClient:
    state.core.meetings.ear = None  # each test hears by itself
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    return client


def held(
    service: MeetingService, minutes: float, *, project: str | None = None, ago: int = 0
) -> str:
    """A meeting whose sound is saved, without converting anything."""
    size = round(minutes * MINUTE) // audio.FRAME_MS * audio.FRAME_BYTES
    mid, key, now = uuid.uuid4().hex, new_key(), utcnow()
    writer = service._store.writer(mid, key, SEGMENT_BYTES)
    writer.write(bytes(size))
    writer.finish()
    with service._db.session() as session:
        session.add(
            Meeting(
                id=mid, title="Họp", source="record", status="saved", project_id=project,
                consent_at=now, consent_by="trung", audio_key_enc=service._vault.encrypt(key),
                audio_bytes=size, duration_ms=size // audio.FRAME_BYTES * audio.FRAME_MS,
                audio_delete_at=now + timedelta(days=30), started_at=now - timedelta(minutes=ago),
            )
        )  # fmt: skip
    return mid


def hear(service: MeetingService, ear: Ear, most: int = 200) -> int:
    """Let the worker go on until nothing can be done now."""

    async def go() -> int:
        for n in range(most):
            if not await service.transcripts.step(ear):
                return n
        return most

    return asyncio.run(go())


def listen(service: MeetingService, mid: str, *, missing: bool = False) -> None:
    service.transcripts.listen(mid, missing=missing, actor="trung")


def said(service: MeetingService, mid: str) -> list[str]:
    return " ".join(n.text for n in service.transcripts.words(mid).lines).split()


def expected(minutes: float, *hidden: tuple[int, int]) -> list[str]:
    return [
        f"w{at // 500}."
        for at in range(0, round(minutes * MINUTE) - 400, 500)
        if not any(a <= at < b for a, b in hidden)
    ]


# -- the whole way ---------------------------------------------------------------------------


@pytest.mark.parametrize("minutes", [3, 12.5, 37, 180])
def test_no_word_is_lost_or_doubled_and_voices_stay_the_same(
    meetings: MeetingService, ear: Ear, minutes: float
) -> None:
    mid = held(meetings, minutes)
    listen(meetings, mid)
    hear(meetings, ear)
    assert said(meetings, mid) == expected(minutes)
    view = meetings.transcripts.words(mid)
    # The service named the voices anew each time; the overlap told who is who.
    assert [v.number for v in view.voices] == [1, 2, 3]
    for line in view.lines:
        assert line.voice == who(line.start_ms) + 1
        assert line.end_ms > line.start_ms
    assert meetings.get(mid).status == "voices"
    # What was sent is the sound of exactly that stretch, never longer than the service takes.
    for start, length, size in ear.asked:
        assert length <= STRETCH_MS + 2 * OVERLAP_MS < 15 * MINUTE
        assert abs(size - length * audio.BYTES_PER_SECOND // 1000) <= audio.FRAME_BYTES
        assert start % 1 == 0
    with meetings._db.session() as session:
        assert session.scalar(select(func.count()).select_from(MeetingChunk)) == 0


@pytest.mark.parametrize(
    "duration", [1, 60_000, 12 * MINUTE, 13 * MINUTE, 37 * MINUTE, 211 * MINUTE]
)
def test_stretches_cover_everything_once(duration: int) -> None:
    parts = stretches(duration)
    assert parts[0][2] == 0
    assert parts[-1][3] == duration
    for start, end, keep_start, keep_end in parts:
        assert 0 <= start <= keep_start < keep_end <= end <= duration
        assert end - start <= STRETCH_MS + 2 * OVERLAP_MS
    for before, after in itertools.pairwise(parts):
        assert before[3] == after[2]


@pytest.mark.parametrize("fails", [False, True])
def test_words_of_a_deleted_meeting_never_reach_another(
    meetings: MeetingService, ear: Ear, fails: bool
) -> None:
    """SQLite gives the number of a removed row again: the piece of the next meeting."""
    gone = held(meetings, 2)
    listen(meetings, gone)
    other: list[str] = []

    def meanwhile(*_: int) -> ListenError | None:
        if not other:
            meetings.trash(gone, actor="trung")
            meetings.delete_now(gone, actor="trung")
            other.append(held(meetings, 2))
            listen(meetings, other[0])
            return ListenError("refused_sound") if fails else None
        return None

    ear.fail = meanwhile
    ear.say = lambda ms: f"w{ms // 500}." if other and len(ear.asked) > 1 else "khác."
    hear(meetings, ear)
    assert len(ear.asked) == 2  # the other one was heard by itself
    assert said(meetings, other[0]) == expected(2)


def test_a_silence_is_heard_again_and_its_words_go_in_place(
    meetings: MeetingService, ear: Ear
) -> None:
    ear.skips = [(125_000, 146_000)]
    ear.silent = [(300_000, 330_000)]
    mid = held(meetings, 20)
    listen(meetings, mid)
    hear(meetings, ear)
    assert said(meetings, mid) == expected(20, (300_000, 330_000))
    again = [a for a in ear.asked if a[1] < 2 * MINUTE]
    assert len(again) == 2  # the skipped sentence and the real silence, each once
    view = meetings.transcripts.words(mid)
    # Whoever also speaks around the silence is known; the third one stays unknown, no guess.
    unsure = [n for n in view.lines if n.voice != who(n.start_ms) + 1]
    assert [(n.voice, who(n.start_ms)) for n in unsure] == [(None, 1)]
    assert len(view.voices) == 3


def test_a_long_silence_does_not_eat_the_quota(meetings: MeetingService, ear: Ear) -> None:
    """Someone forgot to stop: little speech with a pause every 20 seconds."""
    ear.silent = [(k * 20_000 + 5_000, (k + 1) * 20_000) for k in range(30 * 3)]
    mid = held(meetings, 30)
    listen(meetings, mid)
    hear(meetings, ear)
    assert len(ear.asked) == len(stretches(30 * MINUTE)) + MAX_AGAIN
    assert meetings.get(mid).status == "voices"


def test_nothing_was_said(meetings: MeetingService, ear: Ear) -> None:
    ear.silent = [(0, 60 * MINUTE)]
    mid = held(meetings, 2)
    listen(meetings, mid)
    hear(meetings, ear)
    view = meetings.get(mid)
    assert (view.status, view.words_error) == ("saved", "silent")
    assert len(ear.asked) == 2


# -- trouble ---------------------------------------------------------------------------------


def test_a_restart_goes_on_with_the_next_stretch(meetings: MeetingService, ear: Ear) -> None:
    mid = held(meetings, 37)
    listen(meetings, mid)
    assert hear(meetings, ear, 2) == 2
    progress = meetings.get(mid).progress
    assert progress is not None
    assert (progress.done, progress.total, progress.checking) == (2, 4, False)
    # A new process knows nothing but the database.
    other = Ear()
    hear(meetings, other)
    assert len(ear.asked) == 2
    assert [a[0] for a in other.asked] == [s[0] for s in stretches(37 * MINUTE)[2:]]
    assert said(meetings, mid) == expected(37)
    assert len(meetings.transcripts.words(mid).voices) == 3


def test_a_server_stopped_during_a_request_asks_again(meetings: MeetingService, ear: Ear) -> None:
    mid = held(meetings, 3)
    listen(meetings, mid)

    class Stuck(Ear):
        async def hear(self, *_: Any) -> Heard:
            await asyncio.sleep(60)
            raise AssertionError

    async def stopped() -> None:
        await asyncio.wait_for(meetings.transcripts.step(Stuck()), 0.3)

    with pytest.raises(TimeoutError):
        asyncio.run(stopped())
    assert meetings.get(mid).status == "listening"
    hear(meetings, ear)
    assert said(meetings, mid) == expected(3)


def test_out_of_quota_waits_until_the_next_day(meetings: MeetingService, ear: Ear) -> None:
    now = [utcnow()]
    meetings.transcripts._clock = lambda: now[0]
    tomorrow = now[0] + timedelta(hours=9)
    mid = held(meetings, 37)
    listen(meetings, mid)
    ear.fail = lambda *_: (
        ListenError("quota", tomorrow.timestamp()) if len(ear.asked) >= 1 else None
    )
    assert hear(meetings, ear) == 2
    view = meetings.get(mid)
    assert (view.status, view.wait_reason, view.words_error) == ("listening", "quota", None)
    assert view.wait_until is not None
    assert abs((view.wait_until - tomorrow).total_seconds()) < 1
    assert hear(meetings, ear) == 0  # it does not knock again and again
    now[0] = tomorrow + timedelta(minutes=1)
    ear.fail = lambda *_: None
    hear(meetings, ear)
    assert said(meetings, mid) == expected(37)
    assert meetings.get(mid).wait_until is None


def test_a_new_key_ends_the_waiting(meetings: MeetingService, ear: Ear) -> None:
    mid = held(meetings, 3)
    listen(meetings, mid)
    later = utcnow() + timedelta(hours=9)
    ear.fail = lambda *_: ListenError("quota", later.timestamp())
    hear(meetings, ear)
    ear.fail = lambda *_: None
    assert hear(meetings, ear) == 0
    meetings.transcripts.free = lambda: True
    hear(meetings, ear)
    assert said(meetings, mid) == expected(3)


def test_a_limit_per_minute_is_not_that_of_the_day(meetings: MeetingService, ear: Ear) -> None:
    mid = held(meetings, 3)
    listen(meetings, mid)
    ear.fail = lambda *_: ListenError("quota", (utcnow() + timedelta(seconds=20)).timestamp())
    hear(meetings, ear)
    assert meetings.get(mid).wait_reason == "busy"


def test_nobody_answered_is_not_refused_sound(meetings: MeetingService, ear: Ear) -> None:
    now = [utcnow()]
    meetings.transcripts._clock = lambda: now[0]
    mid = held(meetings, 3)
    listen(meetings, mid)
    ear.fail = lambda *_: ListenError("down")
    for _ in range(len(PAUSES) + 1):
        hear(meetings, ear)
        now[0] += PAUSES[-1] + timedelta(seconds=1)
    view = meetings.get(mid)
    assert (view.status, view.words_error) == ("saved", "down")
    ear.fail = lambda *_: None  # and it can be tried again
    listen(meetings, mid)
    hear(meetings, ear)
    assert said(meetings, mid) == expected(3)


def test_a_sound_that_cannot_be_opened_holds_up_nobody(meetings: MeetingService, ear: Ear) -> None:
    lost, fine = held(meetings, 1, ago=5), held(meetings, 1)
    with meetings._db.session() as session:
        session.get_one(Meeting, lost).audio_key_enc = "of-another-key"
    listen(meetings, lost)
    listen(meetings, fine)
    hear(meetings, ear)
    view = meetings.get(lost)
    assert (view.status, view.words_error) == ("saved", "sound_gone")
    assert said(meetings, fine) == expected(1)


def test_a_service_that_is_down_is_tried_later_then_the_stretch_is_named(
    meetings: MeetingService, ear: Ear
) -> None:
    now = [utcnow()]
    meetings.transcripts._clock = lambda: now[0]
    mid = held(meetings, 37)
    listen(meetings, mid)
    second = stretches(37 * MINUTE)[1]
    ear.fail = lambda offset, _: ListenError("down") if offset == second[0] else None
    for pause in PAUSES:
        hear(meetings, ear)
        assert meetings.get(mid).wait_reason == "down"
        now[0] += pause + timedelta(seconds=1)
    hear(meetings, ear)
    assert meetings.get(mid).status == "voices"  # the rest is not held back
    view = meetings.transcripts.words(mid)
    assert view.missing == [[second[2], second[3]]]
    assert said(meetings, mid) == expected(37, (second[2], second[3]))

    # Later only that stretch is heard again. Names given meanwhile and corrections stay.
    for voice in view.voices:
        meetings.transcripts.set_voice(mid, voice.number, "guest", None, actor="trung")
    meetings.transcripts.confirm(mid, actor="trung")
    meetings.transcripts.edit_line(mid, view.lines[0].id, "sửa tay", actor="trung")
    ear.fail = lambda *_: None
    before = len(ear.asked)
    listen(meetings, mid, missing=True)
    hear(meetings, ear)
    assert len(ear.asked) == before + 1
    after = meetings.transcripts.words(mid)
    assert after.missing == []
    assert after.lines[0].text == "sửa tay"
    assert after.lines[0].edited
    first = len(view.lines[0].text.split())
    assert said(meetings, mid)[2:] == expected(37)[first:]
    assert {v.state for v in after.voices} == {"guest"}
    for line in after.lines:
        if second[2] <= line.start_ms < second[3]:
            assert line.voice == who(line.start_ms) + 1
    assert meetings.get(mid).status == "text"  # nobody new spoke, nothing to ask


def test_refused_sound_is_not_sent_over_and_over(meetings: MeetingService, ear: Ear) -> None:
    ear.fail = lambda *_: ListenError("refused_sound")
    mid = held(meetings, 3)
    listen(meetings, mid)
    hear(meetings, ear)
    assert len(ear.asked) == 1
    view = meetings.get(mid)
    assert (view.status, view.words_error) == ("saved", "refused_sound")


@pytest.mark.parametrize("code", ["no_key", "key_refused", "no_model"])
def test_what_only_the_owner_can_settle_stops_and_keeps_what_was_heard(
    meetings: MeetingService, ear: Ear, code: str
) -> None:
    mid = held(meetings, 37)
    listen(meetings, mid)
    ear.fail = lambda *_: ListenError(code) if len(ear.asked) == 2 else None
    hear(meetings, ear)
    view = meetings.get(mid)
    assert (view.status, view.words_error) == ("saved", code)
    assert any("thành văn bản" in i.title for i in meetings._inbox.items())
    ear.fail = lambda *_: None
    listen(meetings, mid)
    hear(meetings, ear)
    assert len(ear.asked) == 5  # four stretches, one of them asked twice
    assert said(meetings, mid) == expected(37)


def test_meetings_wait_their_turn(meetings: MeetingService, ear: Ear) -> None:
    late, early = held(meetings, 25, ago=5), held(meetings, 14, ago=60)
    for mid in (late, early):
        listen(meetings, mid)
    hear(meetings, ear, 1)
    assert meetings.get(early).progress is not None
    progress = meetings.get(early).progress
    assert progress is not None
    assert progress.done == 1
    hear(meetings, ear)
    assert said(meetings, early) == expected(14)
    assert said(meetings, late) == expected(25)


def test_a_meeting_deleted_meanwhile_is_left_alone(meetings: MeetingService, ear: Ear) -> None:
    mid = held(meetings, 37)
    listen(meetings, mid)
    hear(meetings, ear, 1)
    meetings.trash(mid, actor="trung")
    assert hear(meetings, ear) == 0
    meetings.restore(mid, actor="trung")
    hear(meetings, ear)
    assert said(meetings, mid) == expected(37)
    meetings.purge(mid, actor="trung")
    with meetings._db.session() as session:
        for table in (MeetingChunk, MeetingLine, MeetingVoice):
            assert session.scalar(select(func.count()).select_from(table)) == 0


def test_the_sound_goes_the_words_stay(meetings: MeetingService, ear: Ear) -> None:
    done, waiting = held(meetings, 3, ago=9), held(meetings, 3)
    listen(meetings, done)
    hear(meetings, ear)
    listen(meetings, waiting)
    with meetings._db.session() as session:
        for row in session.scalars(select(Meeting)):
            row.audio_delete_at = utcnow() - timedelta(days=1)
    meetings.sweep()
    assert meetings.get(done).status == "voices"
    assert said(meetings, done) == expected(3)
    view = meetings.get(waiting)
    assert (view.status, view.words_error) == ("saved", "sound_gone")
    assert hear(meetings, ear) == 0


def test_a_restored_backup_has_no_sound_to_hear(meetings: MeetingService, ear: Ear) -> None:
    mid = held(meetings, 3)
    listen(meetings, mid)
    meetings._store.remove(mid)
    hear(meetings, ear)
    view = meetings.get(mid)
    assert (view.status, view.words_error) == ("saved", "sound_damaged")


def test_a_voice_heard_for_a_moment_need_not_be_named(meetings: MeetingService, ear: Ear) -> None:
    ear.silent = [
        (k * 10_000, (k + 1) * 10_000) for k in range(18) if who(k * 10_000) == 1 and k > 1
    ]
    ear.silent.append((10_000, 15_000))
    mid = held(meetings, 3)
    listen(meetings, mid)
    hear(meetings, ear)
    voices = meetings.transcripts.words(mid).voices
    assert [(v.state, v.talk_ms < 10_000) for v in voices] == [
        ("", False), ("unknown", True), ("", False),
    ]  # fmt: skip


# -- voices, lines, routes -------------------------------------------------------------------


def person(api: TestClient, name: str, projects: list[str] | None = None) -> str:
    made = api.post("/api/meeting-members", json={"name": name, "project_ids": projects or []})
    assert made.status_code == 201, made.text
    return str(made.json()["id"])


def test_voices_are_named_then_confirmed(
    api: TestClient, meetings: MeetingService, ear: Ear
) -> None:
    lines = {0: "Mời Hùng nói", 1: "Dạ vâng", 2: "Tiếp tục nhé"}
    ear.say = lambda ms: lines[who(ms)] if ms % 10_000 == 0 else f"ừ{ms}"
    minh, hung = person(api, "Trần Văn Minh"), person(api, "Hùng")
    mid = held(meetings, 3)
    api.patch(f"{API}/{mid}", json={"member_ids": [hung]})
    assert api.post(f"{API}/{mid}/listen", json={}).json()["status"] == "listening"
    assert api.post(f"{API}/{mid}/listen", json={}).status_code == 409
    hear(meetings, ear)
    words = api.get(f"{API}/{mid}/words").json()
    by = {v["number"]: v for v in words["voices"]}
    # A guess, with its reason, and never filled in by itself.
    assert by[2]["guess_member_id"] == hung
    assert by[2]["guess_answered"] == 6
    assert [v["state"] for v in words["voices"]] == ["", "", ""]
    assert by[1]["turns"] == 6
    sample = next(n for n in words["lines"] if n["id"] == by[1]["sample"])
    assert sample["voice"] == 1

    voice = f"{API}/{mid}/voices"
    assert api.post(f"{voice}/confirm").json()["error"]["code"] == "conflict"
    assert api.put(f"{voice}/1", json={"state": "member"}).status_code == 422
    assert api.put(f"{voice}/9", json={"state": "guest"}).status_code == 404
    assert api.put(f"{voice}/1", json={"state": "member", "member_id": "0" * 32}).status_code == 404
    assert api.put(f"{voice}/1", json={"state": "member", "member_id": minh}).status_code == 204
    assert api.put(f"{voice}/2", json={"state": "member", "member_id": hung}).status_code == 204
    # Two voices may be one person: that is how voices are joined.
    assert api.put(f"{voice}/3", json={"state": "member", "member_id": hung}).status_code == 204
    done = api.post(f"{voice}/confirm").json()
    assert done["status"] == "text"
    assert [a["name"] for a in done["attendees"]] == ["Hùng", "Trần Văn Minh"]
    # Still open to correction, but no way back to "nobody said".
    assert api.put(f"{voice}/3", json={"state": "unknown"}).status_code == 204
    assert api.put(f"{voice}/3", json={"state": ""}).status_code == 422
    # Someone leaves the directory: the name stays in the meeting.
    api.delete(f"/api/meeting-members/{minh}")
    kept = api.get(f"{API}/{mid}/words").json()["voices"][0]
    assert (kept["name"], kept["state"], kept["member_id"]) == ("Trần Văn Minh", "member", None)

    line = words["lines"][0]["id"]
    url = f"{API}/{mid}/lines/{line}"
    assert api.put(url, json={"text": "  Câu đã \u202e sửa\n lại "}).status_code == 204
    assert api.put(url, json={"text": " \u200b "}).status_code == 422
    first = api.get(f"{API}/{mid}/words").json()["lines"][0]
    assert (first["text"], first["edited"]) == ("Câu đã sửa lại", True)
    other = held(meetings, 1)
    assert api.put(f"{API}/{other}/lines/{line}", json={"text": "x"}).status_code == 409
    listen(meetings, other)
    hear(meetings, ear)
    assert api.put(f"{API}/{other}/lines/{line}", json={"text": "x"}).status_code == 404

    # Hearing it anew replaces everything.
    assert api.post(f"{API}/{mid}/listen", json={}).status_code == 200
    hear(meetings, ear)
    fresh = api.get(f"{API}/{mid}/words").json()
    assert not any(n["edited"] for n in fresh["lines"])
    assert {v["state"] for v in fresh["voices"]} == {""}


def test_words_need_a_session(client: TestClient, owner_secret: str) -> None:
    mid = "0" * 32
    for method, path in (
        ("GET", f"{API}/{mid}/words"),
        ("POST", f"{API}/{mid}/listen"),
        ("PUT", f"{API}/{mid}/voices/1"),
        ("POST", f"{API}/{mid}/voices/confirm"),
        ("PUT", f"{API}/{mid}/lines/1"),
        ("GET", TERMS),
        ("POST", TERMS),
        ("DELETE", f"{TERMS}/1"),
    ):
        assert client.request(method, path, json={}).status_code == 401, path


def test_without_a_key_the_sound_is_kept_and_the_reason_said(
    api: TestClient, meetings: MeetingService
) -> None:
    meetings.transcripts.ready = lambda: False
    mid = held(meetings, 1)
    refused = api.post(f"{API}/{mid}/listen", json={})
    assert refused.status_code == 409
    assert refused.json()["error"]["details"]["reason"] == "no_key"
    with meetings._db.session() as session:
        row = session.get(Meeting, mid)
        assert row is not None
        meetings.transcripts.plan(session, row)
    assert api.get(f"{API}/{mid}").json()["words_error"] == "no_key"


def test_a_missing_part_needs_one(api: TestClient, meetings: MeetingService, ear: Ear) -> None:
    mid = held(meetings, 1)
    listen(meetings, mid)
    hear(meetings, ear)
    assert api.post(f"{API}/{mid}/listen", json={"missing": True}).status_code == 409


# -- the dictionary --------------------------------------------------------------------------


def test_the_dictionary_helps_and_corrects_within_its_project(
    api: TestClient, state: AppState, meetings: MeetingService, ear: Ear
) -> None:
    mine, other = new_project(api, "A")["id"], new_project(api, "B")["id"]
    hoa = person(api, "Hoa", [mine])
    person(api, "Kha", [other])
    for body in (
        {"word": "FortiGate", "heard": ["pho ti ghết", "forti gate", "fortigate"]},
        {"word": "Trạm Long Thành", "heard": ["trạm lông thành"], "project_id": mine},
        {"word": "Mã bí mật B", "heard": ["ừ ừ"], "project_id": other},
    ):
        assert api.post(TERMS, json=body).status_code == 201, body
    listed = api.get(TERMS).json()
    assert listed[0]["heard"] == ["pho ti ghết", "forti gate"]  # its own spelling is no mistake
    same = api.post(TERMS, json={"word": "fortigate"})
    assert same.status_code == 409
    for bad in ({"word": " \u200b "}, {"word": "X", "heard": ["a"]}, {"word": "a" * 81}):
        assert api.post(TERMS, json=bad).status_code == 422
    assert api.post(TERMS, json={"word": "Y", "project_id": "0" * 32}).status_code == 404

    ear.say = lambda ms: {0: "Pho  ti ghết ở Trạm lông thành,"}.get(ms, "ừ")
    mid = held(meetings, 1, project=mine)
    listen(meetings, mid)
    hear(meetings, ear)
    assert ear.words[0] == ["Hoa", "Trạm Long Thành", "FortiGate"]  # nothing of project B
    text = " ".join(said(meetings, mid))
    assert text.startswith("FortiGate ở Trạm Long Thành, ừ ừ")

    # In "Họp chung" no project's words are sent.
    common = held(meetings, 1)
    listen(meetings, common)
    hear(meetings, ear)
    assert ear.words[-1] == ["FortiGate"]
    assert hoa

    # A project in the trash hides its words; deleted for good, they are gone.
    state.projects.trash(1, mine, actor="trung")
    assert {t["word"] for t in api.get(TERMS).json()} == {"FortiGate", "Mã bí mật B"}
    meetings.forget_project(mine)
    with meetings._db.session() as session:
        left = set(session.scalars(select(MeetingTerm.word)))
    assert left == {"FortiGate", "Mã bí mật B"}
    first = next(t for t in api.get(TERMS).json() if t["word"] == "FortiGate")
    assert api.delete(f"{TERMS}/{first['id']}").status_code == 204
    assert api.delete(f"{TERMS}/{first['id']}").status_code == 404


def test_only_whole_words_are_corrected() -> None:
    terms = [("LAN", ["lan"]), ("Zabbix", ["da bích", "da"])]
    assert speech.correct("lan man, Da  bích. da", terms) == "LAN man, Zabbix. Zabbix"
    assert speech.correct("Đan lát (da)", terms) == "Đan lát (Zabbix)"
    assert speech.correct("a.b", [("X", ["a.b"]), ("Y", ["a+"])]) == "X"
    assert speech.correct("axb", [("X", ["a.b"])]) == "axb"


# -- reading what came back ------------------------------------------------------------------


def answer(*parts: tuple[str, list[tuple[str | None, str, str]]]) -> dict[str, Any]:
    def word(start: str | None, end: str, text: str) -> dict[str, str]:
        out = {"word": text, "endOffset": end}
        return out if start is None else {**out, "startOffset": start}

    heard = [
        {"audioTranscription": {"speakerLabel": v, "words": [word(*w) for w in ws]}}
        for v, ws in parts
    ]
    return {
        "candidates": [{"content": {"parts": heard}}],
        "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 3},
    }


def test_an_answer_is_read_carefully() -> None:
    turns = speech.read_answer(
        answer(
            ("spk:1", [("2s", "2.5s", "sau"), ("99s", "99.5s", "ngoài")]),
            (
                "spk:0",
                [(None, "0.4s", "Chào"), ("0.5s", "1.120s", "\u202eanh.\n"), ("x", "1s", "?")],
            ),
        ),
        10_000,
        5_000,
    )
    assert turns == [
        Turn("spk:0", (Word(10_000, 10_400, "Chào"), Word(10_500, 11_120, "anh."))),
        Turn("spk:1", (Word(12_000, 12_500, "sau"),)),
    ]
    assert speech.load(json.loads(json.dumps(speech.dump(turns)))) == turns
    junk: Any
    for junk in (
        None,
        [],
        {},
        {"candidates": [None]},
        {"candidates": [{"content": {"parts": [1]}}]},
    ):
        assert speech.read_answer(junk, 0, 1000) == []


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("\U0001f469\u200d\U0001f4bb Lan", "\U0001f469\u200d\U0001f4bb Lan"),
        # a skin tone or the emoji style before the joiner
        ("\U0001f9d4\U0001f3fd\u200d\u2642\ufe0f", "\U0001f9d4\U0001f3fd\u200d\u2642\ufe0f"),
        ("\u2764\ufe0f\u200d\U0001f525", "\u2764\ufe0f\u200d\U0001f525"),
        ("\U0001f642\u200d\u2194\ufe0f", "\U0001f642\u200d\u2194\ufe0f"),
        # anywhere else it is a mark nobody sees
        ("Nguy\u200dễn", "Nguyễn"),
        ("\u200dLan\u200d", "Lan"),
        ("\U0001f469\u200d Lan", "\U0001f469 Lan"),
        ("\U0001f469\u200d\u200d\u200d\U0001f4bb", "\U0001f469\u200d\U0001f4bb"),
        ("Lan\u200b\u202e\x01\ufffe", "Lan"),
    ],
)
def test_only_emoji_keep_their_joiner(text: str, kept: str) -> None:
    assert speech.clean(text) == kept
    assert speech.clean(kept) == kept


def test_a_cut_leaves_no_loose_joiner() -> None:
    team = "\U0001f469\u200d\U0001f4bb" * 2
    assert [len(speech.clean(team, n)) for n in range(1, 7)] == [1, 1, 3, 4, 4, 6]
    assert speech.clean("Lan Anh", 4) == "Lan"


def test_times_and_amounts_no_sound_can_have() -> None:
    odd = answer(("a", [("Infinity", "1s", "x"), ("nan", "1s", "y"), ("1s", "1e400s", "z")]))
    assert speech.read_answer(odd, 0, 5_000) == []
    flood = answer(("a", [("1s", "2s", "ừ")] * 40_000), ("b", [("1s", "2s", "ừ")] * 40_000))
    (only,) = speech.read_answer(flood, 0, 720_000)
    assert len(only.words) == 7_300  # ten in a second and some more


def test_the_voices_of_an_answer_are_few_and_can_be_kept() -> None:
    one: list[tuple[str | None, str, str]] = [("1s", "2s", "vâng")]
    (turn,) = speech.read_answer(answer(("\ud83d", one)), 0, 5_000)
    json.dumps(speech.dump([turn]), ensure_ascii=False).encode()  # as the database takes it
    many = speech.read_answer(answer(*((f"spk:{k}", one) for k in range(500))), 0, 60_000)
    assert len(many) == 500
    assert len({t.voice for t in many}) == 21  # nobody's voice from the 21st on


def spoken(text: str, voice: str = "a") -> list[Turn]:
    words = [Word(k * 500, k * 500 + 400, w) for k, w in enumerate(text.split())]
    return [Turn(voice, tuple(words))]


def text_of(turns: list[Turn]) -> str:
    return " ".join(w.text for t in turns for w in t.words)


def test_a_service_that_repeats_itself_is_cut_short() -> None:
    phrase = "chúng ta sẽ họp vào thứ hai."
    looped = spoken("Mở đầu cuộc họp. " + f"{phrase} " * 40 + "Hết rồi nhé.")
    once = speech.without_loops(looped)
    assert text_of(once) == f"Mở đầu cuộc họp. {phrase} Hết rồi nhé."
    # What is dropped becomes a silence, so it is heard again.
    assert len(speech.gaps(once, 0, 150_000)) == 1
    long = " ".join(f"từ{k}" for k in range(60))
    assert text_of(speech.without_loops(spoken(f"{long} {long}"))) == long
    # People do say things twice.
    for real in ("vâng " * 12, "được rồi, " * 5, f"{phrase} {phrase} {phrase}"):
        assert text_of(speech.without_loops(spoken(real))) == " ".join(real.split())


def test_long_talk_is_cut_into_lines_at_sentences() -> None:
    talk = " ".join(f"một câu ngắn số {k}." for k in range(30))
    joined = speech.join([speech.Stretch(0, 10**6, 0, 10**6, tuple(spoken(talk)))])
    assert " ".join(n.text for n in joined.lines) == talk
    assert len(joined.lines) == 5
    assert all(n.text.endswith(".") for n in joined.lines)
    flat = " ".join(f"t{k}" for k in range(200))
    joined = speech.join([speech.Stretch(0, 10**6, 0, 10**6, tuple(spoken(flat)))])
    assert [len(n.text.split()) for n in joined.lines] == [80, 80, 40]


def test_a_voice_heard_too_briefly_is_only_offered_as_alike() -> None:
    first = speech.Stretch(0, 20_000, 0, 15_500, (Turn("x", (Word(14_000, 16_000, "một"),)),))
    brief = Turn("y", (Word(15_500, 16_000, "một"), Word(17_000, 21_000, "hai")))
    second = speech.Stretch(10_000, 40_000, 15_500, 40_000, (brief,))
    joined = speech.join([first, second])
    assert [n.voice for n in joined.lines] == [1, 2]
    assert joined.alike == {2: 1}


def test_names_are_only_guessed_with_good_reason() -> None:
    people = [("h", "Nguyễn Văn Hùng"), ("l", "Lan"), ("t1", "Thảo"), ("t2", "Lê Thảo")]

    def lines(*items: tuple[int, str]) -> list[Line]:
        return [Line(k * 1000, k * 1000 + 900, v, text) for k, (v, text) in enumerate(items)]

    call = (1, "Mời Hùng báo cáo.")
    assert speech.guess(lines(call, (2, "Dạ.")), people) == {}  # once may be chance
    twice = speech.guess(lines(call, (2, "Dạ."), call, (2, "Vâng.")), people)
    assert (twice[2].person, twice[2].answered, twice[2].introduced) == ("h", 2, False)
    # Two names at once, a network called LAN, two people of one name: no guess.
    both = (1, "Hùng với Lan xem nhé.")
    assert speech.guess(lines(both, (2, "Dạ."), both, (2, "Dạ.")), people) == {}
    assert speech.guess(lines((1, "Mạng LAN"), (2, "Dạ."), (1, "LAN"), (2, "Dạ.")), people) == {}
    assert speech.guess(lines((1, "Thảo ơi"), (2, "Dạ."), (1, "Thảo"), (2, "Dạ.")), people) == {}
    own = speech.guess(lines((1, "Chào mọi người, em là Lan phòng kế toán.")), people)
    assert (own[1].person, own[1].introduced) == ("l", True)
    # Two rivals for one voice.
    mixed = lines(call, (2, "Dạ."), call, (2, "Dạ."), (1, "Lan"), (2, "Dạ."))
    assert speech.guess(mixed, people) == {}


# -- Gemini ----------------------------------------------------------------------------------


class Models:
    """The part of the Models page the listener uses."""

    def __init__(self, clock: Callable[[], float], **keys: str) -> None:
        self.keys = keys
        self.rest = RestBook(clock)

    def usable(self, card: str, *, model: str) -> list[tuple[str | None, float]]:
        assert card == "gemini"
        rests = {a: self.rest.resting(card, a, model) for a in self.keys}
        return [(a, r.until if r else 0.0) for a, r in rests.items()]

    def credential(self, _: str, account: str) -> str:
        return self.keys[account]


NOW = datetime.fromisoformat("2026-12-24T10:00:00+07:00").timestamp()
DAY_QUOTA = {
    "error": {
        "code": 429,
        "message": "You exceeded your current quota",
        "details": [
            {
                "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}],
            },
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "31s"},
        ],
    }
}


def ask(handler: Callable[[httpx.Request], httpx.Response], **keys: str) -> tuple[Any, Models]:
    models = Models(lambda: NOW, **(keys or {"main": "k1"}))
    listener = Listener(
        models,  # type: ignore[arg-type]
        "gemini-transcribe-1",
        transport=httpx.MockTransport(handler),
        clock=lambda: NOW,
    )
    try:
        return asyncio.run(listener.hear(b"\xff\xf3", 60_000, 9_000, ["FortiGate"])), models
    except ListenError as exc:
        return exc, models


def test_what_is_sent_to_gemini() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=answer(("spk:0", [("1s", "2s", "Chào")])))

    heard, _ = ask(handler)
    assert heard == Heard(
        [Turn("spk:0", (Word(61_000, 62_000, "Chào"),))], "gemini-transcribe-1", 7, 3
    )
    request = seen[0]
    assert request.url.host == "generativelanguage.googleapis.com"
    assert request.url.path.endswith("/models/gemini-transcribe-1:generateContent")
    assert not request.url.query  # the key never stands in an address
    assert request.headers["x-goog-api-key"] == "k1"
    body = json.loads(request.content)
    assert body["contents"][0]["parts"] == [
        {"inlineData": {"mimeType": "audio/mpeg", "data": "//M="}}
    ]
    assert body["generationConfig"]["audioTranscriptionConfig"] == {
        "mode": "VERBATIM",
        "diarization": True,
        "wordTimestamp": True,
        "customVocabulary": ["FortiGate"],
    }


def test_the_next_key_takes_over_and_a_used_up_one_rests_until_tomorrow() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers["x-goog-api-key"] == "k1":
            return httpx.Response(429, json=DAY_QUOTA)
        return httpx.Response(200, json=answer(("spk:0", [("1s", "2s", "Chào")])))

    heard, models = ask(handler, main="k1", two="k2")
    assert isinstance(heard, Heard)
    assert models.rest.resting("gemini", "main", "gemini-transcribe-1") is not None
    # Every meeting that waits is told the same hour, the later ones too (QA14-01).
    assert models.rest.resting("gemini", "main", "gemini-transcribe-1").until == (  # type: ignore[union-attr]
        next_quota_day(NOW)
    )
    alone, _ = ask(handler)
    assert alone.code == "quota"
    # Midnight in California is 15:00 in Vietnam in winter.
    assert alone.again_at == datetime.fromisoformat("2026-12-24T15:05:00+07:00").timestamp()
    assert next_quota_day(alone.again_at) - alone.again_at == 86_400


@pytest.mark.parametrize(
    ("status", "body", "code", "wait"),
    [
        (429, {"error": {"details": [{"retryDelay": "31.5s"}]}}, "quota", 31.5),
        (429, {"error": {"message": "slow down"}}, "quota", 300),
        (429, ["odd"], "quota", 300),
        (401, {}, "key_refused", None),
        (403, {}, "key_refused", None),
        (404, {}, "no_model", None),
        (400, {}, "refused_sound", None),
        (400, {"error": {"details": [{"reason": "API_KEY_INVALID"}]}}, "key_refused", None),
        (503, {}, "down", 60),
        (200, ["odd"], "down", 60),
        (200, {"promptFeedback": {"blockReason": "OTHER"}}, "refused_sound", None),
    ],
)
def test_each_failure_says_what_it_needs(
    status: int, body: Any, code: str, wait: float | None
) -> None:
    problem, _ = ask(lambda _: httpx.Response(status, json=body))
    assert isinstance(problem, ListenError)
    assert problem.code == code
    assert problem.again_at == (None if wait is None else NOW + wait)


@pytest.mark.parametrize("other", [400, 403, 404, 503])
def test_a_key_that_just_failed_does_not_cut_the_waiting_short(other: int) -> None:
    now = [NOW]
    models = Models(lambda: now[0], main="k1", two="k2")
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.headers["x-goog-api-key"])
        bad = {"error": {"details": [{"reason": "API_KEY_INVALID"}]}}
        if asked[-1] == "k1":
            return httpx.Response(429, json=DAY_QUOTA)
        return httpx.Response(other, json=bad if other == 400 else {})

    listener = Listener(
        models,  # type: ignore[arg-type]
        "gemini-transcribe-1",
        transport=httpx.MockTransport(handler),
        clock=lambda: now[0],
    )
    assert listener.free()
    with pytest.raises(ListenError) as problem:
        asyncio.run(listener.hear(b"", 0, 9_000, []))
    assert asked == ["k1", "k2"]  # a wrong key is no reason to give up on the sound
    assert problem.value.again_at is not None
    assert not listener.free()
    models.keys["new"] = "k3"  # one that nobody tried yet
    assert listener.free()
    del models.keys["new"]
    now[0] += 601
    assert listener.free()


def test_a_lost_connection_is_tried_again() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    problem, _ = ask(handler)
    assert (problem.code, problem.again_at) == ("down", NOW + 60)
