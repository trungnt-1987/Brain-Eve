# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/meetings``, ``/api/meeting-members`` and ``/api/meeting-terms`` (v0.1.30).

Every route needs the owner's session (and the CSRF token for changes). A piece of sound is the
raw request body, at most 32 MB: small enough for the proxies in front of Eve, and a lost
connection costs one piece, not the whole recording.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Iterator
from dataclasses import asdict
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from eve.auth.routes import AnySessionDep, SessionDep, StateDep
from eve.core.errors import EveError
from eve.meetings.digest import MAX_NOTE, MAX_TEXT
from eve.meetings.members import MemberView
from eve.meetings.review import MAX_NOTES
from eve.meetings.service import MAX_PART_BYTES, MAX_SEQ, MAX_TAKES, MeetingView

router = APIRouter(prefix="/api/meetings", tags=["meetings"])
members_router = APIRouter(prefix="/api/meeting-members", tags=["meetings"])
terms_router = APIRouter(prefix="/api/meeting-terms", tags=["meetings"])

#: Pieces held in memory at the same time; others wait their turn instead of being refused.
_PIECES = asyncio.Semaphore(4)
_RANGE = re.compile(r"^bytes=(\d{0,15})-(\d{0,15})$")

MeetingId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
RowId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
Kind = Literal["project", "standup", "customer", "other"]


class PieceTooLargeError(EveError):
    """One piece is bigger than 32 MB."""

    status_code = 413
    code = "too_large"


class AttendeeOut(BaseModel):
    """Someone who took part."""

    member_id: str | None
    name: str
    role: str


class MarkIO(BaseModel):
    """A moment marked while recording."""

    at_ms: int = Field(ge=0, le=86_400_000)
    kind: Literal["important", "decision", "task"]


class ProgressOut(BaseModel):
    """How many stretches were heard; ``checking``: silences are heard once more."""

    done: int
    total: int
    checking: bool


class MeetingOut(BaseModel):
    """A meeting."""

    id: str
    title: str
    kind: str
    project_id: str | None
    source: str
    status: str
    error: str | None
    consent_at: datetime
    marks: list[MarkIO]
    file_name: str | None
    file_bytes: int
    duration_ms: int
    has_audio: bool
    audio_bytes: int
    keep_audio: bool
    audio_delete_at: datetime | None
    deleted_at: datetime | None
    purge_at: datetime | None
    started_at: datetime
    ended_at: datetime | None
    updated_at: datetime
    words_error: str | None
    wait_until: datetime | None
    wait_reason: str | None
    progress: ProgressOut | None
    review_error: str | None
    given: int
    attendees: list[AttendeeOut]
    received: list[int]

    @classmethod
    def of(cls, view: MeetingView) -> MeetingOut:
        """Build from a service view."""
        return cls(**asdict(view))


class LimitsOut(BaseModel):
    """What the page checks before it sends anything."""

    max_minutes: int
    max_upload_bytes: int
    max_part_bytes: int
    audio_days: int


class MeetingListOut(BaseModel):
    """Every meeting, newest first."""

    meetings: list[MeetingOut]
    limits: LimitsOut


class UploadIn(BaseModel):
    """The file that will be sent in pieces."""

    name: str = Field(min_length=1, max_length=400)
    size: int = Field(ge=1)
    head: str | None = Field(
        default=None,
        pattern=r"^([0-9a-f]{2}){1,16}$",
        description="The first bytes as hex: another kind of file is refused before it is sent.",
    )


class MeetingCreate(BaseModel):
    """New meeting. ``consent``: everyone was told and agreed to be recorded."""

    title: str = Field(min_length=1, max_length=200)
    kind: Kind = "project"
    project_id: RowId | None = None
    member_ids: list[RowId] = Field(default_factory=list, max_length=100)
    consent: bool
    upload: UploadIn | None = None


class MeetingPatch(BaseModel):
    """Change a meeting. Omitted fields stay; ``project_id: null`` moves it to "Họp chung"."""

    title: str | None = Field(default=None, max_length=200)
    kind: Kind | None = None
    member_ids: list[RowId] | None = Field(default=None, max_length=100)
    keep_audio: bool | None = None
    project_id: RowId | None = None
    place_ok: bool = Field(default=False, description="It stays here: suggest no project.")


class TakeOut(BaseModel):
    """Number of a new recording run."""

    take: int


class MarksIn(BaseModel):
    """All marked moments."""

    marks: list[MarkIO] = Field(max_length=500)


class TakeCount(BaseModel):
    """How many pieces the page made in one run."""

    take: int = Field(ge=1, le=MAX_TAKES)
    parts: int = Field(ge=0, le=MAX_SEQ + 1)


class FinishIn(BaseModel):
    """The recording or the upload is complete."""

    takes: list[TakeCount] = Field(default_factory=list, max_length=MAX_TAKES)
    accept_missing: bool = False


class ListenIn(BaseModel):
    """Hear the sound. ``missing``: only the stretches that were refused."""

    missing: bool = False


class LineOut(BaseModel):
    """One line of what was said."""

    id: int
    start_ms: int
    end_ms: int
    voice: int | None
    text: str
    edited: bool


class VoiceOut(BaseModel):
    """One voice, who it is and whom Eve would guess."""

    number: int
    state: str
    member_id: str | None
    name: str
    guess_member_id: str | None
    guess_answered: int
    guess_introduced: bool
    alike: int | None
    turns: int
    talk_ms: int
    sample: int | None


class WordsOut(BaseModel):
    """Everything said in a meeting."""

    voices: list[VoiceOut]
    lines: list[LineOut]
    missing: list[list[int]]


class VoiceIn(BaseModel):
    """Who a voice is. ``state`` empty: not decided."""

    state: Literal["", "member", "guest", "unknown"]
    member_id: RowId | None = None


class LineIn(BaseModel):
    """The corrected words of a line."""

    text: str = Field(min_length=1, max_length=5000)


class NoteOut(BaseModel):
    """A line of the summary, a decision or an open question; ``lines`` it stands on."""

    id: int
    kind: str
    text: str
    lines: list[int]
    edited: bool


class TaskOut(BaseModel):
    """A task of the draft."""

    id: int
    text: str
    member_id: str | None
    name: str
    due: date | None
    due_said: str
    due_other: list[date]
    lines: list[int]
    chosen: bool
    minor: bool
    same_as: int | None
    by_hand: bool
    card_id: str | None


class PlaceOut(BaseModel):
    """A project the meeting looks like, by how many people and terms."""

    project_id: str
    people: int
    terms: int


class ReviewOut(BaseModel):
    """The draft, or what was approved."""

    notes: list[NoteOut]
    tasks: list[TaskOut]
    missing: list[list[int]]
    stale: bool
    place: PlaceOut | None
    approved_at: datetime | None


class NotesIn(BaseModel):
    """One block, line by line."""

    texts: list[Annotated[str, Field(max_length=MAX_NOTE)]] = Field(max_length=MAX_NOTES)


class TaskCreate(BaseModel):
    """A task added by hand."""

    text: str = Field(min_length=1, max_length=MAX_TEXT)


class TaskPatch(BaseModel):
    """Change a task. Omitted fields stay; null clears the person or the date."""

    text: str | None = Field(default=None, min_length=1, max_length=MAX_TEXT)
    member_id: RowId | None = None
    due: date | None = None
    chosen: bool | None = None
    dropped: bool | None = Field(default=None, description="Out of the draft, or back in it.")


class TermOut(BaseModel):
    """One term of the dictionary."""

    id: int
    word: str
    heard: list[str]
    project_id: str | None


class TermIn(BaseModel):
    """New term. Without a project it serves every meeting."""

    word: str = Field(min_length=1, max_length=80)
    heard: list[Annotated[str, Field(max_length=80)]] = Field(default_factory=list, max_length=10)
    project_id: RowId | None = None


class MemberOut(BaseModel):
    """One person of the directory."""

    id: str
    name: str
    role: str
    email: str
    project_ids: list[str]

    @classmethod
    def of(cls, view: MemberView) -> MemberOut:
        """Build from a service view."""
        return cls(**asdict(view))


class MemberCreate(BaseModel):
    """New person."""

    name: str = Field(min_length=1, max_length=120)
    role: str = Field(default="", max_length=120)
    email: str = Field(default="", max_length=254)
    project_ids: list[RowId] = Field(default_factory=list, max_length=200)


class MemberPatch(BaseModel):
    """Change a person. Omitted fields stay."""

    name: str | None = Field(default=None, max_length=120)
    role: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=254)
    project_ids: list[RowId] | None = Field(default=None, max_length=200)


# ------------------------------------------------------------------------------- meetings
@router.get("")
def list_meetings(state: StateDep, _: SessionDep, deleted: bool = False) -> MeetingListOut:
    """All meetings (or the trash) and the limits of this server."""
    service = state.meetings
    return MeetingListOut(
        meetings=[MeetingOut.of(v) for v in service.all(deleted=deleted)],
        limits=LimitsOut(**asdict(service.limits)),
    )


@router.post("", status_code=201)
def create_meeting(body: MeetingCreate, state: StateDep, info: SessionDep) -> MeetingOut:
    """Start a recording, or announce a file with ``upload``."""
    view = state.meetings.create(
        title=body.title,
        kind=body.kind,
        project_id=body.project_id,
        member_ids=body.member_ids,
        consent=body.consent,
        file_name=body.upload.name if body.upload else None,
        file_bytes=body.upload.size if body.upload else 0,
        file_head=bytes.fromhex(body.upload.head) if body.upload and body.upload.head else None,
        actor=info.username,
    )
    return MeetingOut.of(view)


@router.get("/{meeting_id}")
def get_meeting(meeting_id: MeetingId, state: StateDep, _: SessionDep) -> MeetingOut:
    """One meeting."""
    return MeetingOut.of(state.meetings.get(meeting_id))


@router.patch("/{meeting_id}")
def patch_meeting(
    meeting_id: MeetingId, body: MeetingPatch, state: StateDep, info: SessionDep
) -> MeetingOut:
    """Change name, kind, people, place, or whether the sound is kept."""
    view = state.meetings.update(
        meeting_id,
        title=body.title,
        kind=body.kind,
        member_ids=body.member_ids,
        keep_audio=body.keep_audio,
        project_id=body.project_id,
        move="project_id" in body.model_fields_set,
        place_ok=body.place_ok,
        actor=info.username,
    )
    return MeetingOut.of(view)


@router.delete("/{meeting_id}", status_code=204)
def delete_meeting(meeting_id: MeetingId, state: StateDep, info: SessionDep) -> None:
    """Move to the trash (30 days)."""
    state.meetings.trash(meeting_id, actor=info.username)


@router.post("/{meeting_id}/restore")
def restore_meeting(meeting_id: MeetingId, state: StateDep, info: SessionDep) -> MeetingOut:
    """Take back from the trash."""
    return MeetingOut.of(state.meetings.restore(meeting_id, actor=info.username))


@router.post("/{meeting_id}/takes", status_code=201)
def start_take(meeting_id: MeetingId, state: StateDep, _: SessionDep) -> TakeOut:
    """The recorder starts, or starts again after the page was closed."""
    return TakeOut(take=state.meetings.new_take(meeting_id))


@router.put("/{meeting_id}/takes/{take}/parts/{seq}", status_code=204)
async def put_part(
    meeting_id: MeetingId,
    take: Annotated[int, Path(ge=1, le=MAX_TAKES)],
    seq: Annotated[int, Path(ge=0, le=MAX_SEQ)],
    request: Request,
    state: StateDep,
    _: AnySessionDep,
    ms: Annotated[int, Query(ge=0, le=600_000)] = 0,
) -> None:
    """One piece of sound as the raw body. Answers only once it is on the disk; sending it
    again is safe.

    A locked session may still send: the screen locks by itself during a long meeting and the
    recording has to go on. It can only add to a recording that is already open, never read one.
    """
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_PART_BYTES:
        raise PieceTooLargeError("the piece is too large", limit=MAX_PART_BYTES)
    async with _PIECES:
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > MAX_PART_BYTES:
                raise PieceTooLargeError("the piece is too large", limit=MAX_PART_BYTES)
        await asyncio.to_thread(state.meetings.add_part, meeting_id, take, seq, bytes(data), ms)


@router.put("/{meeting_id}/marks", status_code=204)
def put_marks(meeting_id: MeetingId, body: MarksIn, state: StateDep, _: SessionDep) -> None:
    """All marked moments, replacing the ones before."""
    state.meetings.set_marks(meeting_id, [(m.at_ms, m.kind) for m in body.marks])


@router.post("/{meeting_id}/finish")
def finish_meeting(
    meeting_id: MeetingId, body: FinishIn, state: StateDep, info: SessionDep
) -> MeetingOut:
    """No more sound. Missing pieces are answered with 409 ``parts_missing``."""
    view = state.meetings.finish(
        meeting_id,
        {t.take: t.parts for t in body.takes},
        accept_missing=body.accept_missing,
        actor=info.username,
    )
    return MeetingOut.of(view)


@router.post("/{meeting_id}/retry")
def retry_meeting(meeting_id: MeetingId, state: StateDep, info: SessionDep) -> MeetingOut:
    """Read the sound of a failed meeting again."""
    return MeetingOut.of(state.meetings.retry(meeting_id, actor=info.username))


@router.get("/{meeting_id}/audio")
def get_audio(meeting_id: MeetingId, request: Request, state: StateDep, _: SessionDep) -> Response:
    """The sound (MP3). One byte range is served, which is what players ask for."""
    sound = state.meetings.sound(meeting_id)
    headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }
    start, end, status = 0, sound.size, 200
    asked = _RANGE.match(request.headers.get("range", ""))
    if asked and (asked[1] or asked[2]):
        if asked[1]:
            start = int(asked[1])
            end = min(int(asked[2]) + 1, sound.size) if asked[2] else sound.size
        else:
            start = max(0, sound.size - int(asked[2]))
        if start >= end:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{sound.size}"})
        status = 206
        headers["Content-Range"] = f"bytes {start}-{end - 1}/{sound.size}"
    headers["Content-Length"] = str(end - start)
    body: Iterator[bytes] = sound.read(start, end)
    return StreamingResponse(body, status_code=status, media_type="audio/mpeg", headers=headers)


@router.post("/{meeting_id}/listen")
def listen_meeting(
    meeting_id: MeetingId, body: ListenIn, state: StateDep, info: SessionDep
) -> MeetingOut:
    """Turn the sound into words, again if there are some already (they are replaced)."""
    service = state.meetings
    service.transcripts.listen(meeting_id, missing=body.missing, actor=info.username)
    service.on_ready()
    return MeetingOut.of(service.get(meeting_id))


@router.get("/{meeting_id}/words")
def get_words(meeting_id: MeetingId, state: StateDep, _: SessionDep) -> WordsOut:
    """Voices and lines."""
    return WordsOut(**asdict(state.meetings.transcripts.words(meeting_id)))


@router.put("/{meeting_id}/voices/{number}", status_code=204)
def put_voice(
    meeting_id: MeetingId,
    number: Annotated[int, Path(ge=1, le=100_000)],
    body: VoiceIn,
    state: StateDep,
    _: SessionDep,
) -> None:
    """Say who a voice is."""
    state.meetings.transcripts.set_voice(meeting_id, number, body.state, body.member_id)


@router.post("/{meeting_id}/voices/confirm")
def confirm_voices(meeting_id: MeetingId, state: StateDep, info: SessionDep) -> MeetingOut:
    """Every voice is named: the words are ready."""
    service = state.meetings
    service.transcripts.confirm(meeting_id, actor=info.username)
    service.on_ready()
    return MeetingOut.of(service.get(meeting_id))


@router.put("/{meeting_id}/lines/{line_id}", status_code=204)
def put_line(
    meeting_id: MeetingId,
    line_id: Annotated[int, Path(ge=1)],
    body: LineIn,
    state: StateDep,
    _: SessionDep,
) -> None:
    """Correct a line."""
    state.meetings.transcripts.edit_line(meeting_id, line_id, body.text)


# ---------------------------------------------------------------------------- the draft
@router.post("/{meeting_id}/review")
def read_meeting(meeting_id: MeetingId, state: StateDep, info: SessionDep) -> MeetingOut:
    """Write the draft from the words, anew if there is one (it is replaced)."""
    service = state.meetings
    service.reviews.start(meeting_id, actor=info.username)
    service.on_ready()
    return MeetingOut.of(service.get(meeting_id))


@router.get("/{meeting_id}/review")
def get_review(meeting_id: MeetingId, state: StateDep, _: SessionDep) -> ReviewOut:
    """Summary, decisions, open questions and tasks."""
    return ReviewOut(**asdict(state.meetings.reviews.view(meeting_id)))


@router.put("/{meeting_id}/review/notes/{kind}")
def put_notes(
    meeting_id: MeetingId,
    kind: Literal["summary", "decision", "open"],
    body: NotesIn,
    state: StateDep,
    _: SessionDep,
) -> list[NoteOut]:
    """Write one block anew."""
    notes = state.meetings.reviews.set_notes(meeting_id, kind, body.texts)
    return [NoteOut(**asdict(n)) for n in notes]


@router.post("/{meeting_id}/review/tasks", status_code=201)
def add_task(meeting_id: MeetingId, body: TaskCreate, state: StateDep, _: SessionDep) -> TaskOut:
    """Add a task by hand."""
    return TaskOut(**asdict(state.meetings.reviews.add_task(meeting_id, body.text)))


@router.patch("/{meeting_id}/review/tasks/{task_id}")
def patch_task(
    meeting_id: MeetingId,
    task_id: Annotated[int, Path(ge=1)],
    body: TaskPatch,
    state: StateDep,
    _: SessionDep,
) -> TaskOut:
    """Change a task of the draft."""
    changes = body.model_dump(include=body.model_fields_set, mode="json")
    return TaskOut(**asdict(state.meetings.reviews.patch_task(meeting_id, task_id, changes)))


@router.post("/{meeting_id}/review/approve")
def approve_meeting(meeting_id: MeetingId, state: StateDep, info: SessionDep) -> MeetingOut:
    """Approve the draft: the chosen tasks go to the task board. Safe to repeat."""
    state.meetings.reviews.approve(meeting_id, actor=info.username)
    return MeetingOut.of(state.meetings.get(meeting_id))


# ------------------------------------------------------------------------------ dictionary
@terms_router.get("")
def list_terms(state: StateDep, _: SessionDep) -> list[TermOut]:
    """The dictionary."""
    return [TermOut(**asdict(t)) for t in state.meetings.terms.all()]


@terms_router.post("", status_code=201)
def create_term(body: TermIn, state: StateDep, info: SessionDep) -> TermOut:
    """Add a term."""
    view = state.meetings.terms.add(**body.model_dump(), actor=info.username)
    return TermOut(**asdict(view))


@terms_router.delete("/{term_id}", status_code=204)
def delete_term(term_id: Annotated[int, Path(ge=1)], state: StateDep, info: SessionDep) -> None:
    """Remove a term."""
    state.meetings.terms.remove(term_id, actor=info.username)


# -------------------------------------------------------------------------------- members
@members_router.get("")
def list_members(state: StateDep, _: SessionDep) -> list[MemberOut]:
    """The directory."""
    return [MemberOut.of(m) for m in state.meetings.members.all()]


@members_router.post("", status_code=201)
def create_member(body: MemberCreate, state: StateDep, info: SessionDep) -> MemberOut:
    """Add a person."""
    view = state.meetings.members.create(**body.model_dump(), actor=info.username)
    return MemberOut.of(view)


@members_router.patch("/{member_id}")
def patch_member(
    member_id: MeetingId, body: MemberPatch, state: StateDep, info: SessionDep
) -> MemberOut:
    """Change a person."""
    view = state.meetings.members.update(member_id, **body.model_dump(), actor=info.username)
    return MemberOut.of(view)


@members_router.delete("/{member_id}", status_code=204)
def delete_member(member_id: MeetingId, state: StateDep, info: SessionDep) -> None:
    """Remove a person."""
    state.meetings.members.delete(member_id, actor=info.username)
