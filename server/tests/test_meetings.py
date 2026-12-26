# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Meetings, part 1 (v0.1.30): recording in pieces, uploads, encrypted sound, retention."""

from __future__ import annotations

import asyncio
import errno
import hashlib
import os
import shutil
import sqlite3
import subprocess
import tarfile
import time
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from starlette.requests import ClientDisconnect

from eve.backup.archive import BrainSource, create_full_backup
from eve.brains import dbcheck
from eve.core import hostos
from eve.core.db import utcnow
from eve.core.errors import DiskFullError
from eve.meetings import audio, routes, store
from eve.meetings.models import Meeting
from eve.meetings.service import MeetingService
from eve.meetings.worker import MeetingWorker
from eve.projects.service import TRASH_DAYS
from eve.state import AppState
from tests.conftest import login
from tests.test_projects import new_project, next_code

API = "/api/meetings"
PEOPLE = "/api/meeting-members"

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")


def _tone(seconds: float, *out: str) -> bytes:
    source = f"sine=frequency=440:duration={seconds}"
    args = ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", source, *out]
    done = subprocess.run([*args, "pipe:1"], capture_output=True, check=True)  # noqa: S603
    return done.stdout


@pytest.fixture(scope="module")
def webm() -> bytes:
    """Six seconds as a browser records it: WebM with Opus, written without seeking."""
    return _tone(6, "-c:a", "libopus", "-f", "webm")


@pytest.fixture(scope="module")
def m4a(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    """A phone recorder's file: the index of an m4a stands at the end."""
    path = tmp_path_factory.mktemp("m4a") / "a.m4a"
    _tone(5, "-c:a", "aac", "-y", str(path), "-f", "null")
    data = path.read_bytes()
    assert data.index(b"mdat") < data.index(b"moov")
    return data


@pytest.fixture
def api(client: TestClient, owner_secret: str) -> TestClient:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    return client


@pytest.fixture
def meetings(state: AppState) -> MeetingService:
    return state.meetings


def pieces(data: bytes, count: int = 5) -> list[bytes]:
    step = len(data) // count + 1
    return [data[i : i + step] for i in range(0, len(data), step)]


def start(api: TestClient, **more: Any) -> str:
    body = {"title": "Họp giao ban", "consent": True, **more}
    made = api.post(API, json=body)
    assert made.status_code == 201, made.text
    return str(made.json()["id"])


def take(api: TestClient, mid: str) -> int:
    made = api.post(f"{API}/{mid}/takes")
    assert made.status_code == 201, made.text
    return int(made.json()["take"])


def put(api: TestClient, mid: str, number: int, seq: int, data: bytes, ms: int = 0) -> Any:
    url = f"{API}/{mid}/takes/{number}/parts/{seq}?ms={ms}"
    return api.put(url, content=data, headers={"Content-Type": "application/octet-stream"})


def finish(api: TestClient, mid: str, *counts: tuple[int, int], **more: Any) -> Any:
    takes = [{"take": t, "parts": n} for t, n in counts]
    return api.post(f"{API}/{mid}/finish", json={"takes": takes, **more})


def settled(api: TestClient, mid: str) -> dict[str, Any]:
    """The meeting once the worker is done with it."""
    for _ in range(300):
        view: dict[str, Any] = api.get(f"{API}/{mid}").json()
        if view["status"] in ("saved", "failed"):
            return view
        time.sleep(0.05)
    raise AssertionError("the worker did not finish")


def record(api: TestClient, data: bytes, **more: Any) -> str:
    mid = start(api, **more)
    number = take(api, mid)
    sent = pieces(data)
    for seq, piece in enumerate(sent):
        assert put(api, mid, number, seq, piece, 1200).status_code == 204
    assert finish(api, mid, (number, len(sent))).status_code == 200
    return mid


def files_of(state: AppState) -> list[Path]:
    return [p for p in state.paths.meetings.rglob("*") if p.is_file()]


# -- recording -------------------------------------------------------------------------------


def test_a_recording_becomes_one_encrypted_sound(
    api: TestClient, state: AppState, webm: bytes
) -> None:
    mid = record(api, webm)
    view = settled(api, mid)
    assert view["status"] == "saved", view
    assert view["has_audio"]
    assert 5900 <= view["duration_ms"] <= 6200
    whole = api.get(f"{API}/{mid}/audio")
    assert whole.status_code == 200
    assert whole.headers["content-type"] == "audio/mpeg"
    assert whole.headers["cache-control"] == "private, no-store"
    assert len(whole.content) == view["audio_bytes"]
    # Constant frames: a time is a place in the file, whatever Eve reads later.
    frames = range(0, len(whole.content), audio.FRAME_BYTES)
    assert {whole.content[i : i + 2] for i in frames} == {whole.content[:2]}
    assert view["duration_ms"] == len(frames) * audio.FRAME_MS
    # The pieces are gone and nothing readable lies on the disk.
    assert not (state.paths.meetings / mid / "parts").exists()
    for path in files_of(state):
        raw = path.read_bytes()
        assert audio.recognise(raw[12:]) is None
        assert whole.content[:400] not in raw
        assert hostos.WINDOWS or path.stat().st_mode & 0o077 == 0
        for folder in path.relative_to(state.paths.meetings).parents:
            assert hostos.WINDOWS or (state.paths.meetings / folder).stat().st_mode & 0o077 == 0


def test_the_same_piece_twice_changes_nothing(api: TestClient, webm: bytes) -> None:
    mid = start(api)
    number = take(api, mid)
    sent = pieces(webm)
    for _ in range(2):  # the answer to the first try got lost on the way
        assert put(api, mid, number, 0, sent[0], 1000).status_code == 204
    other = put(api, mid, number, 0, sent[1])
    assert other.status_code == 409
    assert api.get(f"{API}/{mid}").json()["duration_ms"] == 1000


def test_finishing_names_the_pieces_that_got_lost(api: TestClient, webm: bytes) -> None:
    mid = start(api)
    number = take(api, mid)
    sent = pieces(webm)
    for seq in (0, 1, 3):
        put(api, mid, number, seq, sent[seq])
    asked = finish(api, mid, (number, 5))
    assert asked.status_code == 409
    assert asked.json()["error"]["code"] == "parts_missing"
    assert asked.json()["error"]["details"]["missing"] == [[number, 2], [number, 4]]
    for seq in (2, 4):
        assert put(api, mid, number, seq, sent[seq]).status_code == 204
    assert finish(api, mid, (number, 5)).status_code == 200
    assert finish(api, mid, (number, 5)).status_code == 200  # pressed twice
    view = settled(api, mid)
    assert view["status"] == "saved"
    assert view["duration_ms"] > 5900
    # A piece that comes too late is refused, not silently lost.
    assert put(api, mid, number, 9, b"late").status_code in (404, 409)


def test_a_closed_page_goes_on_in_a_new_run(api: TestClient, webm: bytes) -> None:
    mid = start(api)
    first, sent = take(api, mid), pieces(webm)
    for seq in range(3):  # the page dies in the middle
        put(api, mid, first, seq, sent[seq], 1200)
    second = take(api, mid)
    assert second == first + 1
    assert api.get(f"{API}/{mid}").json()["duration_ms"] == 3600
    for seq, piece in enumerate(sent):
        put(api, mid, second, seq, piece)
    assert finish(api, mid, (second, len(sent))).status_code == 200
    view = settled(api, mid)
    assert view["status"] == "saved"
    assert 8000 < view["duration_ms"] < 11000  # what the first run had, then the second


def test_a_recording_with_a_hole_can_be_kept(api: TestClient, webm: bytes) -> None:
    mid = start(api)
    number, sent = take(api, mid), pieces(webm, 8)
    for seq, piece in enumerate(sent):
        if seq != 4:
            put(api, mid, number, seq, piece)
    assert finish(api, mid, (number, 8)).status_code == 409
    assert finish(api, mid, (number, 8), accept_missing=True).status_code == 200
    assert settled(api, mid)["status"] == "saved"


def test_an_unreadable_run_does_not_cost_the_others(api: TestClient, webm: bytes) -> None:
    mid = start(api)
    broken, good = take(api, mid), take(api, mid)
    put(api, mid, broken, 1, b"no header, piece 0 never came" * 50)
    for seq, piece in enumerate(pieces(webm)):
        put(api, mid, good, seq, piece)
    assert finish(api, mid, (good, 5), accept_missing=True).status_code == 200
    view = settled(api, mid)
    assert view["status"] == "saved"
    assert view["duration_ms"] > 5900


def test_the_sound_still_arrives_after_the_screen_locked(api: TestClient, webm: bytes) -> None:
    mid = start(api)
    number, sent = take(api, mid), pieces(webm)
    assert put(api, mid, number, 0, sent[0]).status_code == 204
    assert api.post("/api/auth/lock").status_code == 204
    assert put(api, mid, number, 1, sent[1]).status_code == 204
    # Nothing else opens for a locked session.
    assert api.get(f"{API}/{mid}").status_code == 423
    assert api.post(f"{API}/{mid}/takes").status_code == 423
    assert finish(api, mid, (number, 2)).status_code == 423


def test_eve_knows_when_sound_still_arrives(
    api: TestClient, state: AppState, meetings: MeetingService, webm: bytes
) -> None:
    """Closing Eve then would cut the meeting off."""
    assert not state.core.meetings.arriving()
    mid = start(api)
    put(api, mid, take(api, mid), 0, webm)
    assert state.core.meetings.arriving()
    now = meetings._clock
    meetings._clock = lambda: now() + timedelta(minutes=5)
    assert not meetings.arriving()  # its page was closed, or it is paused
    assert meetings.arriving(timedelta(hours=1))
    meetings._clock = now
    finish(api, mid, (1, 1))
    assert not state.core.meetings.arriving()


def test_nothing_recorded(api: TestClient) -> None:
    mid = start(api)
    view = finish(api, mid).json()
    assert (view["status"], view["error"]) == ("failed", "empty")
    assert api.post(f"{API}/{mid}/retry").status_code == 409


def test_consent_is_needed_and_kept(api: TestClient, state: AppState) -> None:
    refused = api.post(API, json={"title": "Họp", "consent": False})
    assert refused.status_code == 422
    assert refused.json()["error"]["details"]["field"] == "consent"
    mid = start(api)
    with state.db.session() as session:
        row = session.get(Meeting, mid)
        assert row is not None
        assert row.consent_by == "trung"
        assert row.consent_at is not None


def test_marks_are_replaced_as_a_whole(api: TestClient) -> None:
    mid = start(api)
    marks = [{"at_ms": 9000, "kind": "task"}, {"at_ms": 100, "kind": "decision"}]
    assert api.put(f"{API}/{mid}/marks", json={"marks": marks}).status_code == 204
    assert api.get(f"{API}/{mid}").json()["marks"] == marks[::-1]
    assert api.put(f"{API}/{mid}/marks", json={"marks": marks[:1]}).status_code == 204
    assert api.get(f"{API}/{mid}").json()["marks"] == marks[:1]
    bad = {"marks": [{"at_ms": 1, "kind": "x"}]}
    assert api.put(f"{API}/{mid}/marks", json=bad).status_code == 422


# -- uploading -------------------------------------------------------------------------------


def upload(api: TestClient, data: bytes, name: str = "hop.m4a", size: int | None = None) -> Any:
    size = len(data) if size is None else size
    mid = start(api, upload={"name": name, "size": size})
    sent = pieces(data, 3)
    for seq, piece in enumerate(sent):
        answer = put(api, mid, 1, seq, piece)
        if answer.status_code != 204:
            return answer
    assert api.get(f"{API}/{mid}").json()["received"] == [0, 1, 2]
    done = finish(api, mid, (1, 3))
    return done if done.status_code != 200 else settled(api, mid)


def test_upload_of_a_phone_recording(api: TestClient, state: AppState, m4a: bytes) -> None:
    view = upload(api, m4a)
    assert view["status"] == "saved", view
    assert view["source"] == "upload"
    assert view["file_name"] == "hop.m4a"
    assert 4900 <= view["duration_ms"] <= 5200
    seen = {p.suffix for p in files_of(state)}
    assert seen == {".enc"}


@pytest.mark.parametrize(
    "out",
    [
        ("-c:a", "libmp3lame", "-f", "mp3"),
        ("-c:a", "pcm_s16le", "-f", "wav"),
        ("-c:a", "libopus", "-f", "ogg"),
        ("-c:a", "aac", "-f", "adts"),
        ("-c:a", "flac", "-f", "flac"),
        ("-c:a", "aac", "-movflags", "frag_keyframe+empty_moov", "-f", "mp4"),
    ],
    ids=["mp3", "wav", "ogg", "aac", "flac", "fragmented mp4 (Safari)"],
)
def test_upload_formats(api: TestClient, out: tuple[str, ...]) -> None:
    view = upload(api, _tone(3, *out))
    assert view["status"] == "saved", view
    assert 2800 <= view["duration_ms"] <= 3300


def test_a_file_that_is_no_recording_is_refused_at_once(api: TestClient) -> None:
    answer = upload(api, b"%PDF-1.7 " + b"x" * 3000, "hop.pdf")
    assert answer.status_code == 422
    assert answer.json()["error"]["details"]["field"] == "format"


def test_a_damaged_file_says_so_and_leaves_nothing_on_the_disk(
    api: TestClient, state: AppState, m4a: bytes
) -> None:
    cut = m4a[: m4a.index(b"moov") - 4]  # copied only in part: the index is missing
    view = upload(api, cut)
    assert (view["status"], view["error"]) == ("failed", "unreadable")
    assert not (state.paths.meetings / view["id"] / "audio.new").exists()
    # The bell rings right after the meeting is marked, on the worker's own thread.
    until = time.monotonic() + 10
    while not any(i.source_ref == f"meeting:{view['id']}" for i in state.jobs.inbox.items()):
        assert time.monotonic() < until, "nobody was told"
        time.sleep(0.02)
    [said] = [i for i in state.jobs.inbox.items() if i.source_ref == f"meeting:{view['id']}"]
    assert "vẫn còn" not in said.body
    assert api.get(f"{API}/{view['id']}/audio").status_code == 409
    # The same bytes fail again: up to 600 MB would lie there for 30 days.
    assert files_of(state) == []
    assert api.post(f"{API}/{view['id']}/retry").status_code == 409


def test_what_may_work_later_keeps_the_file(
    api: TestClient, state: AppState, meetings: MeetingService, m4a: bytes
) -> None:
    class NoRoom(audio.Converter):
        def convert(self, *_: object, **__: object) -> int:
            raise audio.SoundError("no_memory")

    worker = state.core.meetings
    good, worker._converter = worker._converter, NoRoom()
    try:
        view = upload(api, m4a)
    finally:
        worker._converter = good
    assert (view["status"], view["error"]) == ("failed", "no_memory")
    assert files_of(state)
    assert api.post(f"{API}/{view['id']}/retry").status_code == 200
    assert settled(api, view["id"])["status"] == "saved"


def test_a_program_that_was_killed_says_nothing_of_the_file(monkeypatch: Any) -> None:
    killed = ["python3", "-c", "import os; os.kill(os.getpid(), 9)"]
    monkeypatch.setattr(audio.Converter, "_command", lambda *_: killed)
    with pytest.raises(audio.SoundError) as failed:
        audio.Converter().convert("mp3", [b""], 0, lambda _: None, max_seconds=5)
    assert failed.value.code == "interrupted"


def test_a_program_that_took_too_long_says_nothing_of_the_file(monkeypatch: Any) -> None:
    """RDEV-02: on Windows a program Eve ends leaves with code 1, and the upload was deleted."""
    slow = ["python3", "-c", "import time; time.sleep(60)"]
    monkeypatch.setattr(audio.Converter, "_command", lambda *_: slow)
    monkeypatch.setattr(audio, "WALL_SECONDS", 0.3)
    wait = subprocess.Popen.wait
    monkeypatch.setattr(subprocess.Popen, "wait", lambda *a, **k: abs(wait(*a, **k)) and 1)
    monkeypatch.setattr(hostos, "ended_by_limit", lambda code: code == 1816)
    with pytest.raises(audio.SoundError) as failed:
        audio.Converter().convert("mp3", [b""], 0, lambda _: None, max_seconds=5)
    assert failed.value.code == "interrupted"
    broken = ["python3", "-c", "raise SystemExit(1)"]  # by itself: the file cannot be read
    monkeypatch.setattr(audio.Converter, "_command", lambda *_: broken)
    monkeypatch.setattr(audio, "WALL_SECONDS", 60)
    with pytest.raises(audio.SoundError) as failed:
        audio.Converter().convert("mp3", [b""], 0, lambda _: None, max_seconds=5)
    assert failed.value.code == "unreadable"


def test_a_video_without_sound(api: TestClient, tmp_path: Path) -> None:
    path = tmp_path / "v.mp4"
    source = ["-f", "lavfi", "-i", "color=size=32x32:duration=1"]
    command = ["ffmpeg", "-nostdin", "-v", "error", *source, str(path)]
    subprocess.run(command, check=True)  # noqa: S603
    view = upload(api, path.read_bytes(), "v.mp4")
    assert (view["status"], view["error"]) == ("failed", "no_audio")


def test_a_file_that_is_no_recording_is_refused_before_it_is_sent(api: TestClient) -> None:
    body = {"title": "Họp", "consent": True}
    text = {"name": "a.mp3", "size": 40, "head": b"khong phai am th".hex()}
    refused = api.post(API, json={**body, "upload": text})
    assert refused.status_code == 422
    assert refused.json()["error"]["details"]["field"] == "format"
    assert api.get(API).json()["meetings"] == []
    sound = {"name": "a.mp3", "size": 40, "head": b"ID3\x04".hex()}
    assert api.post(API, json={**body, "upload": sound}).status_code == 201


def test_an_upload_stays_within_its_size(api: TestClient, webm: bytes) -> None:
    short = upload(api, webm, size=len(webm) + 5)
    assert short.status_code == 409
    assert short.json()["error"]["code"] == "parts_missing"
    long = upload(api, webm, size=len(webm) - 5)
    assert long.status_code == 422
    huge = {"title": "Họp", "consent": True, "upload": {"name": "a.mp3", "size": 10**12}}
    refused = api.post(API, json=huge)
    assert refused.status_code == 422
    assert refused.json()["error"]["details"]["limit"] == 600 * 1024 * 1024


def test_too_long(api: TestClient, meetings: MeetingService, webm: bytes) -> None:
    limits = meetings.limits
    object.__setattr__(limits, "max_minutes", 0.05)  # three seconds
    view = upload(api, webm, "hop.webm")
    assert (view["status"], view["error"]) == ("failed", "too_long")
    # A recording made in Eve is never thrown away for running over.
    assert settled(api, record(api, webm))["status"] == "saved"


def test_a_piece_has_a_size_limit(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("eve.meetings.routes.MAX_PART_BYTES", 1000)
    mid = start(api)
    number = take(api, mid)
    assert put(api, mid, number, 0, b"x" * 1001).status_code == 413
    assert put(api, mid, number, 0, b"").status_code == 422
    assert put(api, mid, 7, 0, b"OggS" + b"x" * 20).status_code == 404  # an unknown run


# -- trouble ---------------------------------------------------------------------------------


def test_a_full_disk_is_said_and_the_piece_can_come_again(
    api: TestClient, state: AppState, webm: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    mid = start(api)
    number, sent = take(api, mid), pieces(webm)

    def full(*_: Any) -> None:
        raise OSError(errno.ENOSPC, "no space")

    with monkeypatch.context() as patch:
        patch.setattr("eve.meetings.store.os.fsync", full)
        answer = put(api, mid, number, 0, sent[0])
    assert answer.status_code == 507
    assert answer.json()["error"]["code"] == "disk_full"
    assert not files_of(state)  # no half-written file stays behind
    for seq, piece in enumerate(sent):
        assert put(api, mid, number, seq, piece).status_code == 204
    finish(api, mid, (number, 5))
    assert settled(api, mid)["status"] == "saved"


def test_too_little_space_refuses_a_new_meeting(meetings: MeetingService) -> None:
    meetings._min_free = 1 << 60
    with pytest.raises(DiskFullError):
        meetings._check_room()


def test_a_changed_or_moved_sound_file_does_not_open(
    api: TestClient, state: AppState, webm: bytes
) -> None:
    one, two = record(api, webm), record(api, webm)
    settled(api, one)
    settled(api, two)
    first = state.paths.meetings / one / "audio" / "00000.enc"
    second = state.paths.meetings / two / "audio" / "00000.enc"
    second.write_bytes(first.read_bytes())
    sound = state.meetings.sound(two)
    with pytest.raises(store.SoundDamagedError):
        list(sound.read(0, 10))


def test_a_stop_in_the_middle_is_taken_up_again(
    meetings: MeetingService, state: AppState, webm: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    view = meetings.create(
        title="Họp", kind="project", project_id=None, member_ids=[], consent=True,
        file_name=None, file_bytes=0, actor="trung",
    )  # fmt: skip
    number = meetings.new_take(view.id)
    meetings.add_part(view.id, number, 0, webm)
    meetings.finish(view.id, {number: 1}, actor="trung")
    stopped = audio.Converter()
    stopped.stop()
    with pytest.raises(audio.StoppedError):
        meetings.process_next(stopped)
    assert meetings.get(view.id).status == "processing"
    # The server goes before the thread that converts can say so: the stop itself takes it back.
    worker = MeetingWorker(lambda: [meetings])
    seen: list[int] = []

    def attempts() -> int:
        with state.db.session() as session:
            return session.get_one(Meeting, view.id).attempts

    def convert(*_: Any) -> int:
        seen.append(attempts())
        worker.stop()
        seen.append(attempts())
        raise audio.StoppedError

    with monkeypatch.context() as patch:
        patch.setattr(meetings, "_convert", convert)
        with pytest.raises(audio.StoppedError):
            meetings.process_next(audio.Converter())
    assert (seen, attempts()) == ([1, 0], 0)
    assert meetings.process_next(audio.Converter())
    assert meetings.get(view.id).status == "saved"
    assert not meetings.process_next(audio.Converter())


def test_a_sound_that_kills_the_server_is_not_tried_for_ever(
    meetings: MeetingService, state: AppState, webm: bytes
) -> None:
    view = meetings.create(
        title="Họp", kind="project", project_id=None, member_ids=[], consent=True,
        file_name=None, file_bytes=0, actor="trung",
    )  # fmt: skip
    meetings.add_part(view.id, meetings.new_take(view.id), 0, webm)
    meetings.finish(view.id, {1: 1}, actor="trung")
    with state.db.session() as session:
        row = session.get(Meeting, view.id)
        assert row is not None
        row.attempts = 3  # the server died three times while converting
    assert meetings.process_next(audio.Converter())
    after = meetings.get(view.id)
    assert (after.status, after.error) == ("failed", "interrupted")


def test_missing_program(meetings: MeetingService, webm: bytes) -> None:
    view = meetings.create(
        title="Họp", kind="project", project_id=None, member_ids=[], consent=True,
        file_name=None, file_bytes=0, actor="trung",
    )  # fmt: skip
    meetings.add_part(view.id, meetings.new_take(view.id), 0, webm)
    meetings.finish(view.id, {1: 1}, actor="trung")
    assert meetings.process_next(audio.Converter("no-such-program"))
    assert meetings.get(view.id).error == "no_program"


@pytest.mark.skipif(hostos.WINDOWS, reason="a shell script; see test_windows_port")
def test_the_program_has_limits_and_no_secrets(tmp_path: Path) -> None:
    """The converter's process cannot write a file and sees none of Eve's environment."""
    script = tmp_path / "probe"
    script.write_text(
        "#!/bin/sh\nenv\nulimit -a\necho x > " + str(tmp_path / "out") + "\n", encoding="utf-8"
    )
    script.chmod(0o755)
    os.environ["EVE_PROBE_SECRET"] = "hidden"
    try:
        converter = audio.Converter(str(script))
        said: list[bytes] = []
        command = converter._command("ogg", "pipe:0", 5)
        process = converter._start(command, None)
        said.append(process.communicate(b"")[0])
    finally:
        del os.environ["EVE_PROBE_SECRET"]
    text = b"".join(said).decode()
    assert "hidden" not in text
    assert "EVE_" not in text
    assert "1048576" in text  # 1 GB of memory, in kB
    out = tmp_path / "out"
    assert not out.exists() or out.stat().st_size == 0


# -- playing ---------------------------------------------------------------------------------


def test_ranges(api: TestClient, webm: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("eve.meetings.service.SEGMENT_BYTES", audio.FRAME_BYTES * 20)
    mid = record(api, webm)
    size = settled(api, mid)["audio_bytes"]
    whole = api.get(f"{API}/{mid}/audio").content
    assert hashlib.sha256(whole).digest()
    assert len(whole) == size > 5 * audio.FRAME_BYTES * 20
    for asked, start_, end in (
        ("bytes=0-0", 0, 1),
        ("bytes=3800-7700", 3800, 7701),
        ("bytes=5000-", 5000, size),
        ("bytes=-100", size - 100, size),
        (f"bytes=10-{size * 2}", 10, size),
    ):
        part = api.get(f"{API}/{mid}/audio", headers={"Range": asked})
        assert part.status_code == 206, asked
        assert part.content == whole[start_:end], asked
        assert part.headers["content-range"] == f"bytes {start_}-{end - 1}/{size}"
    beyond = api.get(f"{API}/{mid}/audio", headers={"Range": f"bytes={size}-"})
    assert beyond.status_code == 416
    odd = api.get(f"{API}/{mid}/audio", headers={"Range": "bytes=0-1,5-6"})
    assert odd.status_code == 200  # several ranges: the whole sound, as the standard allows


def test_routes_need_a_session(client: TestClient, owner_secret: str) -> None:
    mid = "0" * 32
    for method, url in (
        ("GET", API), ("POST", API), ("GET", f"{API}/{mid}"), ("PATCH", f"{API}/{mid}"),
        ("DELETE", f"{API}/{mid}"), ("GET", f"{API}/{mid}/audio"),
        ("PUT", f"{API}/{mid}/takes/1/parts/0"), ("POST", f"{API}/{mid}/finish"),
        ("GET", PEOPLE), ("POST", PEOPLE), ("DELETE", f"{PEOPLE}/{mid}"),
    ):  # fmt: skip
        assert client.request(method, url).status_code == 401, (method, url)
    login(client, owner_secret)  # signed in, but no CSRF token
    assert client.post(API, json={"title": "x", "consent": True}).status_code == 403


# -- places, trash and time ------------------------------------------------------------------


def test_meetings_of_a_project_that_is_gone_are_swept(
    api: TestClient, state: AppState, webm: bytes
) -> None:
    pid = new_project(api)["id"]
    lost, kept = record(api, webm, project_id=pid), record(api, webm)
    state.projects.on_purged = lambda _: None  # the server stopped just then
    state.projects.trash(1, pid, actor="trung")
    state.projects.purge(pid, actor="trung")
    assert len(state.meetings._store.folders()) == 2
    state.meetings.sweep()
    assert [name for name, _ in state.meetings._store.folders()] == [kept]
    with state.db.session() as session:
        assert session.get(Meeting, lost) is None


def test_damaged_sound_is_an_error_from_the_start(
    api: TestClient, state: AppState, webm: bytes
) -> None:
    mid = record(api, webm)
    settled(api, mid)
    (sound,) = (state.meetings._store.folder(mid) / "audio").iterdir()
    data = bytearray(sound.read_bytes())
    data[len(data) // 2] ^= 1
    sound.write_bytes(data)
    assert api.get(f"{API}/{mid}/audio").status_code >= 400


def test_a_meeting_follows_its_project(api: TestClient, state: AppState, webm: bytes) -> None:
    pid = new_project(api)["id"]
    mid = record(api, webm, project_id=pid)
    common = start(api)
    settled(api, mid)
    assert {m["id"]: m["project_id"] for m in api.get(API).json()["meetings"]} == {
        mid: pid,
        common: None,
    }
    assert (
        api.post(API, json={"title": "x", "consent": True, "project_id": "f" * 32}).status_code
        == 404
    )
    state.projects.trash(1, pid, actor="trung")
    assert [m["id"] for m in api.get(API).json()["meetings"]] == [common]
    for url in (f"{API}/{mid}", f"{API}/{mid}/audio"):
        assert api.get(url).status_code == 404
    assert (state.paths.meetings / mid).exists()
    state.projects.restore(1, pid, actor="trung")
    assert api.get(f"{API}/{mid}/audio").status_code == 200
    state.projects.purge(pid, actor="eve")
    assert not (state.paths.meetings / mid).exists()
    with state.db.session() as session:
        assert session.get(Meeting, mid) is None


def test_move_rename_and_people(api: TestClient) -> None:
    pid = new_project(api)["id"]
    lan = api.post(PEOPLE, json={"name": "Lan", "role": "Kế toán"}).json()["id"]
    minh = api.post(PEOPLE, json={"name": "Minh"}).json()["id"]
    mid = start(api, member_ids=[lan])
    view = api.patch(f"{API}/{mid}", json={"title": " Họp  mới ", "kind": "customer"}).json()
    assert (view["title"], view["kind"], view["project_id"]) == ("Họp mới", "customer", None)
    assert api.patch(f"{API}/{mid}", json={"project_id": pid}).json()["project_id"] == pid
    assert api.patch(f"{API}/{mid}", json={"project_id": None}).json()["project_id"] is None
    both = api.patch(f"{API}/{mid}", json={"member_ids": [minh, lan]}).json()["attendees"]
    assert [a["name"] for a in both] == ["Lan", "Minh"]  # whoever was there keeps the place
    # Removed from the directory: the meeting still says who was there.
    assert api.delete(f"{PEOPLE}/{lan}").status_code == 204
    left = api.get(f"{API}/{mid}").json()["attendees"]
    assert {(a["name"], a["role"], a["member_id"]) for a in left} == {
        ("Minh", "", minh),
        ("Lan", "Kế toán", None),
    }
    assert api.patch(f"{API}/{mid}", json={"title": "  "}).status_code == 422
    assert api.patch(f"{API}/{mid}", json={"member_ids": [lan]}).status_code == 404


def test_trash_and_restore(api: TestClient, meetings: MeetingService, webm: bytes) -> None:
    mid = record(api, webm)
    settled(api, mid)
    assert api.delete(f"{API}/{mid}").status_code == 204
    assert api.get(f"{API}/{mid}").status_code == 404
    [gone] = api.get(API, params={"deleted": True}).json()["meetings"]
    assert gone["id"] == mid
    assert gone["purge_at"]
    assert api.post(f"{API}/{mid}/restore").json()["status"] == "saved"
    api.delete(f"{API}/{mid}")
    meetings._clock = lambda: utcnow() + timedelta(days=TRASH_DAYS, minutes=1)
    assert meetings.sweep() == 1
    assert api.get(API, params={"deleted": True}).json()["meetings"] == []
    assert not (meetings._store.root / mid).exists()


def test_a_meeting_of_the_trash_can_go_for_good_now(
    api: TestClient, state: AppState, meetings: MeetingService, webm: bytes
) -> None:
    mid = record(api, webm)
    settled(api, mid)
    # Only from the trash: one call never removes a meeting that is still in the list.
    assert api.delete(f"{API}/{mid}/trash").status_code == 404
    assert api.get(f"{API}/{mid}").status_code == 200
    api.delete(f"{API}/{mid}")
    assert api.delete(f"{API}/{mid}/trash").status_code == 204
    assert api.get(API, params={"deleted": True}).json()["meetings"] == []
    assert api.post(f"{API}/{mid}/restore").status_code == 404
    assert not (meetings._store.root / mid).exists()
    assert api.delete(f"{API}/{mid}/trash").status_code == 404


def test_deleted_for_good_while_it_is_converted(
    api: TestClient, state: AppState, meetings: MeetingService, m4a: bytes
) -> None:
    gone: list[str] = []

    class Meanwhile(audio.Converter):
        def convert(self, *_: object, **__: object) -> int:
            meetings.trash(mid, actor="trung")
            meetings.delete_now(mid, actor="trung")
            (meetings._store.root / mid / "audio.new").mkdir(parents=True)
            gone.append(mid)
            raise audio.SoundError("unreadable")

    state.core.meetings._converter = Meanwhile()
    mid = start(api, upload={"name": "hop.m4a", "size": len(m4a)})
    put(api, mid, 1, 0, m4a)
    finish(api, mid, (1, 1))
    until = time.monotonic() + 10
    while not gone or (meetings._store.root / mid).exists():
        assert time.monotonic() < until, "something stayed behind"
        time.sleep(0.02)
    assert not any(i.source_ref == f"meeting:{mid}" for i in state.jobs.inbox.items())


def test_sound_goes_after_30_days_unless_kept(
    api: TestClient, state: AppState, meetings: MeetingService, webm: bytes
) -> None:
    mid, kept = record(api, webm), record(api, webm)
    settled(api, mid)
    settled(api, kept)
    assert api.patch(f"{API}/{kept}", json={"keep_audio": True}).json()["audio_delete_at"] is None
    due = datetime.fromisoformat(api.get(f"{API}/{mid}").json()["audio_delete_at"])
    assert timedelta(days=29, hours=23) < due - utcnow() <= timedelta(days=30)
    assert meetings.sweep() == 0
    meetings._clock = lambda: utcnow() + timedelta(days=30, minutes=1)
    assert meetings.sweep() == 1
    view = api.get(f"{API}/{mid}").json()
    assert view["status"] == "saved"
    assert not view["has_audio"]
    assert view["duration_ms"] > 5900  # the meeting itself stays
    assert api.get(f"{API}/{mid}/audio").status_code == 410
    assert not (state.paths.meetings / mid).exists()
    with state.db.session() as session:
        row = session.get(Meeting, mid)
        assert row is not None
        assert row.audio_key_enc is None
    assert api.get(f"{API}/{kept}/audio").status_code == 200
    # No longer kept: a full term again, not deleted the same night.
    again = api.patch(f"{API}/{kept}", json={"keep_audio": False}).json()
    assert datetime.fromisoformat(again["audio_delete_at"]) > utcnow() + timedelta(days=59)
    assert meetings.sweep() == 0


def test_a_forgotten_recording_is_finished(
    api: TestClient, meetings: MeetingService, webm: bytes
) -> None:
    mid = start(api)
    number = take(api, mid)
    for seq, piece in enumerate(pieces(webm)):
        put(api, mid, number, seq, piece)
    assert meetings.sweep() == 0
    now = utcnow() + timedelta(hours=25)
    meetings._clock = lambda: now
    assert meetings.sweep() == 1
    assert settled(api, mid)["status"] == "saved"


def test_a_meeting_that_cannot_be_removed_holds_up_no_other(
    api: TestClient, meetings: MeetingService, webm: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad, good = record(api, webm), record(api, webm)
    for mid in (bad, good):
        settled(api, mid)
    works = meetings._drop_sound

    def drop(mid: str) -> None:
        if mid == bad:
            raise TypeError("a broken row")
        works(mid)

    monkeypatch.setattr(meetings, "_drop_sound", drop)
    meetings._clock = lambda: utcnow() + timedelta(days=30, minutes=1)
    meetings.sweep()
    assert [api.get(f"{API}/{mid}").json()["has_audio"] for mid in (bad, good)] == [True, False]
    # Nor does a whole Brain.
    broken, fine = Mock(), Mock()
    broken.sweep.side_effect = TypeError
    MeetingWorker(lambda: [broken, fine]).sweep()
    fine.sweep.assert_called_once()


def test_only_old_folders_without_a_meeting_are_removed(meetings: MeetingService) -> None:
    fresh, old = (meetings._store.root / (c * 32) for c in "ab")
    for folder in (fresh, old):
        folder.mkdir(parents=True)
    past = time.time() - 31 * 86400
    os.utime(old, (past, past))
    meetings.sweep()
    assert fresh.exists()
    assert not old.exists()


def test_backups_hold_no_sound(
    api: TestClient, state: AppState, webm: bytes, tmp_path: Path
) -> None:
    mid = record(api, webm)
    settled(api, mid)
    source = BrainSource(state.brain_id, state.paths.db_url, state.brain.root)
    made = create_full_backup(state.core.settings.resolved_database_url, [source], tmp_path)
    with tarfile.open(made.path) as archive:
        names = archive.getnames()
    assert any(n.endswith("brain.db") for n in names)
    assert not [n for n in names if "meetings" in n or n.endswith(".enc")]


# -- the directory ---------------------------------------------------------------------------


def test_directory(api: TestClient, state: AppState, owner_secret: str) -> None:
    pid = new_project(api)["id"]
    made = api.post(
        PEOPLE,
        json={"name": "Đỗ An", "role": "PM", "email": "an@example.com", "project_ids": [pid]},
    )
    assert made.status_code == 201, made.text
    person = made.json()
    assert person["project_ids"] == [pid]
    assert person["email"] == "an@example.com"
    raw = state.paths.db_file.read_bytes() + Path(f"{state.paths.db_file}-wal").read_bytes()
    assert b"an@example.com" not in raw
    api.post(PEOPLE, json={"name": "Bình"})
    assert [p["name"] for p in api.get(PEOPLE).json()] == ["Bình", "Đỗ An"]
    url = f"{PEOPLE}/{person['id']}"
    assert api.patch(url, json={"role": "Trưởng nhóm"}).json()["email"] == "an@example.com"
    assert api.patch(url, json={"email": ""}).json()["email"] == ""
    assert api.patch(url, json={"project_ids": []}).json()["project_ids"] == []
    # Changed while a project is in the trash: it has its people again when it comes back.
    api.patch(url, json={"project_ids": [pid]})
    code = {"code": next_code(owner_secret)}
    assert api.post(f"/api/projects/{pid}/trash", json=code).status_code == 200
    assert api.patch(url, json={"project_ids": [], "role": "Kho"}).json()["project_ids"] == []
    api.post(f"/api/projects/{pid}/restore")
    assert {p["id"]: p["project_ids"] for p in api.get(PEOPLE).json()}[person["id"]] == [pid]
    # Copied from a web page: nobody sees the mark in it.
    assert (
        api.patch(url, json={"email": "a\u200bn@example.com"}).json()["email"] == "an@example.com"
    )
    for bad in (
        {"name": " "},
        {"name": "\u200b\u202e"},
        *(
            {"name": "A", "email": e}
            for e in ("khong-phai", "a@b..co", "a@b.co\x1b[31m", "\uff41@b.co", "=?a@b.co")
        ),
    ):
        assert api.post(PEOPLE, json=bad).status_code == 422
    assert api.post(PEOPLE, json={"name": "A", "project_ids": ["f" * 32]}).status_code == 404
    assert api.delete(url).status_code == 204
    assert api.delete(url).status_code == 404


def test_a_piece_that_only_drips_gives_its_place_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(routes, "PIECE_IDLE_SECONDS", 0.3)
    sent = 0

    async def drip() -> AsyncIterator[bytes]:
        nonlocal sent
        while sent < 100:
            sent += 1
            await asyncio.sleep(0.05)
            yield b"x"

    request: Any = SimpleNamespace(headers={}, stream=drip)
    with pytest.raises(routes.PieceStalledError):
        asyncio.run(routes.put_part("a" * 32, 1, 0, request, cast(AppState, None), cast(Any, None)))
    assert sent < 20


def test_a_lost_network_in_the_middle_of_a_piece_is_no_error() -> None:
    async def cut() -> AsyncIterator[bytes]:
        yield b"x"
        raise ClientDisconnect

    request: Any = SimpleNamespace(headers={}, stream=cut)
    answer = asyncio.run(
        routes.put_part("a" * 32, 1, 0, request, cast(AppState, None), cast(Any, None))
    )
    assert answer is not None
    assert answer.status_code == 499


@pytest.mark.parametrize(
    "change",
    [
        "minutes = '['",
        "minutes = '[]'",
        "marks = '[1]'",
        "started_at = 'hôm qua'",
        "deleted_at = '9999-12-31 00:00:00'",
        "duration_ms = 'dài'",
        "title = x'00ff'",
        "title = printf('%.*c', 5000, 'a')",
        """minutes = '{"names":[1]}'""",
        """minutes = '{"names":{"org":"Kho"}}'""",
        """minutes = '{"names":{"at":{"org":null}}}'""",
        """minutes = '{"auto":"BB-2026-12-20-²"}'""",
        """minutes = '{"place":"\\ud83d"}'""",
    ],
)
def test_a_brain_file_with_a_meeting_nobody_can_read_is_refused(
    api: TestClient, state: AppState, change: str
) -> None:
    mid = start(api)
    with sqlite3.connect(state.paths.db_file) as con:
        con.execute("UPDATE meetings SET started_at = '1970-01-01 00:00:00'")
        dbcheck.check_values(con)
        con.execute(f"UPDATE meetings SET {change} WHERE id = ?", (mid,))  # noqa: S608
        with pytest.raises(dbcheck.UnsafeDatabaseError):
            dbcheck.check_values(con)
        con.rollback()
    con.close()


@pytest.mark.parametrize(
    ("row", "good", "bad"),
    [
        (
            "meeting_notes (meeting_id, kind, position, text, edited, lines) "
            "VALUES (?, 'point', 0, 'a', 0, ?)",
            "[1, 2]",
            '["x", null]',
        ),
        (
            "meeting_terms (word, created_at, heard) SELECT 'Eve', created_at, ?2 "
            "FROM meetings WHERE id = ?1",
            '["i vờ"]',
            '[1, {"a": 1}]',
        ),
        (
            "meeting_chunks (meeting_id, depth, start_ms, end_ms, keep_start_ms, keep_end_ms, "
            "state, attempts, turns) VALUES (?, 0, 0, 9, 0, 9, 'done', 0, ?)",
            '[["1", [[0, 9, "vâng"]]]]',
            '[["1", [[0, "9", "vâng"]]]]',
        ),
        (
            'meeting_steps (meeting_id, kind, first, "end", state, attempts, waits, people) '
            "VALUES (?, 'tasks', 0, 1, 'done', 0, 0, ?)",
            '[["a1", "Lan (PM)"]]',
            '[[1, "Lan"]]',
        ),
    ],
)
def test_the_lists_in_a_brain_file_hold_what_eve_puts_there(
    api: TestClient, state: AppState, row: str, good: str, bad: str
) -> None:
    mid = start(api)
    with sqlite3.connect(state.paths.db_file) as con:
        for value in (good, bad):
            con.execute(f"INSERT INTO {row}", (mid, value))
            if value == good:
                dbcheck.check_values(con)
                continue
            with pytest.raises(dbcheck.UnsafeDatabaseError):
                dbcheck.check_values(con)
        con.rollback()
    con.close()


def test_a_meeting_that_cannot_be_removed_does_not_stop_the_sweep(state: AppState) -> None:
    service = state.meetings
    service._lost_projects = lambda: ["a" * 32]  # type: ignore[method-assign]
    service.forget_project = Mock(side_effect=ValueError("a broken row"))  # type: ignore[method-assign]
    done = Mock()
    service._remove_strays = done  # type: ignore[method-assign]
    service.sweep()
    done.assert_called_once_with()
