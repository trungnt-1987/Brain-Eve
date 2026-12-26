# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/meetings``, ``/api/meeting-members`` and ``/api/meeting-terms`` (v0.1.30).

Every route needs the owner's session (and the CSRF token for changes). A piece of sound is the
raw request body, at most 32 MB: small enough for the proxies in front of Eve, and a lost
connection costs one piece, not the whole recording.
"""

from __future__ import annotations

import asyncio
import itertools
import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import asdict
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import AwareDatetime, BaseModel, Field
from starlette.requests import ClientDisconnect

from eve.auth.routes import AnySessionDep, SessionDep, StateDep
from eve.core.db import utcnow
from eve.core.errors import EveError
from eve.meetings.digest import MAX_NOTE, MAX_TEXT
from eve.meetings.members import MemberView, ZaloFriend
from eve.meetings.minutes import MAX_FIELD, MinutesView
from eve.meetings.paper import Template
from eve.meetings.post import MAX_MESSAGE, MAX_SUBJECT, Channel
from eve.meetings.review import MAX_NOTES, MAX_TASKS, Seen
from eve.meetings.service import MAX_PART_BYTES, MAX_SEQ, MAX_TAKES, MeetingView

router = APIRouter(prefix="/api/meetings", tags=["meetings"])
members_router = APIRouter(prefix="/api/meeting-members", tags=["meetings"])
terms_router = APIRouter(prefix="/api/meeting-terms", tags=["meetings"])

#: Pieces held in memory at the same time; others wait their turn instead of being refused.
_PIECES = asyncio.Semaphore(4)
#: One that sends nothing for this long gives its place to the others.
PIECE_IDLE_SECONDS = 15.0
#: Over the whole piece; slower than this it only keeps the others waiting.
PIECE_BYTES_PER_SECOND = 1024
_RANGE = re.compile(r"^bytes=(\d{0,15})-(\d{0,15})$")

MeetingId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
RowId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
#: The largest number the database holds.
MAX_ID = 2**63 - 1
Kind = Literal["project", "standup", "customer", "other"]


class PieceStalledError(EveError):
    """Nothing more of a piece came for a while; the page sends it again."""

    status_code = 408
    code = "timeout"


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
    trash_days: int


class MeetingListOut(BaseModel):
    """Every meeting, newest first."""

    meetings: list[MeetingOut]
    limits: LimitsOut


class UploadIn(BaseModel):
    """The file that will be sent in pieces."""

    name: str = Field(min_length=1, max_length=400)
    size: int = Field(ge=1)
    held_at: AwareDatetime | None = Field(
        default=None, description="When the meeting was; without it, now."
    )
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
    started_at: AwareDatetime | None = Field(default=None, description="When it was held.")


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
    unheard: list[list[int]]
    stale: bool
    place: PlaceOut | None
    approved_at: datetime | None


class NotesIn(BaseModel):
    """One block, line by line."""

    texts: list[Annotated[str, Field(max_length=MAX_NOTE)]] = Field(max_length=MAX_NOTES)
    before: list[str] | None = Field(
        default=None,
        max_length=MAX_NOTES,
        description="The lines on the page: 409 ``changed_meanwhile`` when there are others now.",
    )


class TaskCreate(BaseModel):
    """A task added by hand."""

    text: str = Field(min_length=1, max_length=MAX_TEXT)


class SeenTask(BaseModel):
    """A task as the page shows it."""

    id: int
    text: str
    member_id: str | None
    due: date | None
    chosen: bool


class ApproveIn(BaseModel):
    """The draft as the page shows it: 409 ``changed_meanwhile`` when it is another one now."""

    notes: dict[Literal["summary", "decision", "open"], list[str]]
    tasks: list[SeenTask] = Field(max_length=MAX_TASKS)


class TaskPatch(BaseModel):
    """Change a task. Omitted fields stay; null clears the person or the date."""

    text: str | None = Field(default=None, min_length=1, max_length=MAX_TEXT)
    member_id: RowId | None = None
    due: date | None = None
    chosen: bool | None = None
    dropped: bool | None = Field(default=None, description="Out of the draft, or back in it.")


Field160 = Annotated[str | None, Field(max_length=MAX_FIELD)]


class InfoOut(BaseModel):
    """What the owner filled in for the minutes."""

    org: str
    unit: str
    number: str
    place: str
    chair: str
    secretary: str


class BlockOut(BaseModel):
    """One piece of the paper (``eve.meetings.paper.Block``)."""

    kind: Literal["pair", "title", "fact", "head", "items", "table", "text", "sign"]
    text: str
    label: str
    left: list[str]
    right: list[str]
    items: list[str]
    rows: list[list[str]]


class NoteStateOut(BaseModel):
    """The note in the Second Brain. ``changed``: someone edited it; ``stale``: the minutes are
    different now."""

    path: str
    changed: bool
    stale: bool


class MinutesOut(BaseModel):
    """The minutes as they would be written now. ``auto``: the number Eve gives."""

    template: Template
    info: InfoOut
    auto: str
    file_name: str
    blocks: list[BlockOut]
    pdf_gaps: bool
    board: int = Field(description="How many tasks are different on the board since the approval.")
    note: NoteStateOut | None

    @classmethod
    def of(cls, view: MinutesView) -> MinutesOut:
        """Build from a service view."""
        return cls(**asdict(view))


class MinutesPatch(BaseModel):
    """Change what the minutes say besides the meeting. Omitted fields stay."""

    template: Template | None = None
    org: Field160 = None
    unit: Field160 = None
    number: Field160 = None
    place: Field160 = None
    chair: Field160 = None
    secretary: Field160 = None


class NoteIn(BaseModel):
    """Keep the minutes in the Second Brain."""

    overwrite: bool = Field(default=False, description="Replace a note that was changed by hand.")


class RecipientOut(BaseModel):
    """Someone who took part, and the ways to reach them."""

    member_id: str
    name: str
    role: str
    zalo: bool
    email: bool


class ZaloAccountOut(BaseModel):
    """A Zalo account of the owner."""

    id: str
    name: str
    ready: bool


class DeliveryOut(BaseModel):
    """One message to one person."""

    id: int
    member_id: str | None
    name: str
    channel: str
    state: str
    error: str | None
    at: datetime


class SendOut(BaseModel):
    """Who can be reached, from which accounts, and what was sent."""

    recipients: list[RecipientOut]
    zalo: list[ZaloAccountOut]
    zalo_error: bool
    mail: list[str]
    sent: list[DeliveryOut]


class SendTo(BaseModel):
    """One person and the ways to send to them."""

    member_id: RowId
    channels: list[Literal["zalo", "email"]] = Field(min_length=1, max_length=2)


class SendIn(BaseModel):
    """Send the approved minutes. ``key``: made by the page for one press of the button."""

    key: RowId
    to: list[SendTo] = Field(min_length=1, max_length=100)
    subject: str = Field(default="", max_length=MAX_SUBJECT)
    message: str = Field(default="", max_length=MAX_MESSAGE)
    template: Template | None = None
    sender: str = Field(default="", max_length=254, description="The mail account to send from.")
    last: int | None = Field(
        default=None, ge=0, le=MAX_ID,
        description="The newest message the page knows of; a newer one refuses the request.",
    )  # fmt: skip


class RetryIn(BaseModel):
    """Messages that did not arrive."""

    ids: list[Annotated[int, Field(ge=1, le=MAX_ID)]] = Field(min_length=1, max_length=200)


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


class ZaloIO(BaseModel):
    """A person as one of the owner's Zalo accounts knows them."""

    account: str = Field(pattern=r"^[a-f0-9]{12}$")
    id: str = Field(pattern=r"^[0-9]{1,40}$")
    name: str = Field(max_length=100)


class ZaloFind(BaseModel):
    """Whom to look for."""

    account: str = Field("", pattern=r"^([a-f0-9]{12})?$")
    query: str = Field("", max_length=100)


class ZaloOut(BaseModel):
    """The owner's Zalo accounts and who one of them knows."""

    accounts: list[ZaloAccountOut]
    friends: list[ZaloIO]


class MemberOut(BaseModel):
    """One person of the directory."""

    id: str
    name: str
    role: str
    email: str
    project_ids: list[str]
    zalo: ZaloIO | None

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
    zalo: ZaloIO | None = None


class MemberPatch(BaseModel):
    """Change a person. Omitted fields stay; ``zalo: null`` takes it away."""

    name: str | None = Field(default=None, max_length=120)
    role: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=254)
    project_ids: list[RowId] | None = Field(default=None, max_length=200)
    zalo: ZaloIO | None = None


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
        held_at=body.upload.held_at if body.upload else None,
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
        started_at=body.started_at,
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


@router.delete("/{meeting_id}/trash", status_code=204)
def delete_meeting_for_good(meeting_id: MeetingId, state: StateDep, info: SessionDep) -> None:
    """Delete a meeting of the trash for good now, its sound included."""
    state.meetings.delete_now(meeting_id, actor=info.username)


@router.post("/{meeting_id}/takes", status_code=201)
def start_take(meeting_id: MeetingId, state: StateDep, _: SessionDep) -> TakeOut:
    """The recorder starts, or starts again after the page was closed."""
    return TakeOut(take=state.meetings.new_take(meeting_id))


@router.put("/{meeting_id}/takes/{take}/parts/{seq}", status_code=204, response_model=None)
async def put_part(
    meeting_id: MeetingId,
    take: Annotated[int, Path(ge=1, le=MAX_TAKES)],
    seq: Annotated[int, Path(ge=0, le=MAX_SEQ)],
    request: Request,
    state: StateDep,
    _: AnySessionDep,
    ms: Annotated[int, Query(ge=0, le=600_000)] = 0,
) -> Response | None:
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
        try:
            async with asyncio.timeout(PIECE_IDLE_SECONDS) as patience:
                clock = asyncio.get_running_loop().time
                begun = clock()
                async for chunk in request.stream():
                    data += chunk
                    behind = begun + len(data) / PIECE_BYTES_PER_SECOND
                    patience.reschedule(min(clock(), behind) + PIECE_IDLE_SECONDS)
                    if len(data) > MAX_PART_BYTES:
                        raise PieceTooLargeError("the piece is too large", limit=MAX_PART_BYTES)
        except TimeoutError as exc:
            raise PieceStalledError("the piece stopped arriving") from exc
        except ClientDisconnect:  # no network: it comes again, nobody waits for an answer
            return Response(status_code=499)
        await asyncio.to_thread(state.meetings.add_part, meeting_id, take, seq, bytes(data), ms)
    return None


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
    first = next(body)  # damaged sound is an error, not a broken answer that began well
    return StreamingResponse(
        itertools.chain((first,), body),
        status_code=status,
        media_type="audio/mpeg",
        headers=headers,
    )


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
    info: SessionDep,
) -> None:
    """Say who a voice is."""
    state.meetings.transcripts.set_voice(
        meeting_id, number, body.state, body.member_id, actor=info.username
    )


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
    line_id: Annotated[int, Path(ge=1, le=MAX_ID)],
    body: LineIn,
    state: StateDep,
    info: SessionDep,
) -> None:
    """Correct a line."""
    state.meetings.transcripts.edit_line(meeting_id, line_id, body.text, actor=info.username)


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
    info: SessionDep,
) -> list[NoteOut]:
    """Write one block anew."""
    notes = state.meetings.reviews.set_notes(
        meeting_id, kind, body.texts, before=body.before, actor=info.username
    )
    return [NoteOut(**asdict(n)) for n in notes]


@router.post("/{meeting_id}/review/tasks", status_code=201)
def add_task(meeting_id: MeetingId, body: TaskCreate, state: StateDep, _: SessionDep) -> TaskOut:
    """Add a task by hand."""
    return TaskOut(**asdict(state.meetings.reviews.add_task(meeting_id, body.text)))


@router.patch("/{meeting_id}/review/tasks/{task_id}")
def patch_task(
    meeting_id: MeetingId,
    task_id: Annotated[int, Path(ge=1, le=MAX_ID)],
    body: TaskPatch,
    state: StateDep,
    _: SessionDep,
) -> TaskOut:
    """Change a task of the draft."""
    changes = body.model_dump(include=body.model_fields_set, mode="json")
    return TaskOut(**asdict(state.meetings.reviews.patch_task(meeting_id, task_id, changes)))


@router.post("/{meeting_id}/review/approve")
def approve_meeting(
    meeting_id: MeetingId, state: StateDep, info: SessionDep, body: ApproveIn | None = None
) -> MeetingOut:
    """Approve the draft: the chosen tasks go to the task board. Safe to repeat."""
    seen = None
    if body is not None:
        seen = Seen(
            {kind: texts for kind, texts in body.notes.items() if texts},
            {
                t.id: (t.text, t.member_id, t.due.isoformat() if t.due else None, t.chosen)
                for t in body.tasks
            },
        )
    state.meetings.reviews.approve(meeting_id, seen=seen, actor=info.username)
    return MeetingOut.of(state.meetings.get(meeting_id))


# -------------------------------------------------------------------------- the minutes
@router.get("/{meeting_id}/minutes")
def get_minutes(
    meeting_id: MeetingId, state: StateDep, _: SessionDep, template: Template | None = None
) -> MinutesOut:
    """The minutes in the chosen template, or in another one to look at."""
    return MinutesOut.of(state.meetings.minutes.view(meeting_id, template))


@router.patch("/{meeting_id}/minutes")
def patch_minutes(
    meeting_id: MeetingId, body: MinutesPatch, state: StateDep, info: SessionDep
) -> MinutesOut:
    """Choose the template or fill in what the words do not tell."""
    changes = {k: v for k, v in body.model_dump().items() if v is not None}
    return MinutesOut.of(state.meetings.minutes.fill(meeting_id, changes, actor=info.username))


@router.get("/{meeting_id}/minutes/file")
def get_minutes_file(
    meeting_id: MeetingId,
    state: StateDep,
    _: SessionDep,
    kind: Annotated[Literal["docx", "pdf"], Query(alias="format")],
    template: Template | None = None,
) -> Response:
    """The minutes as a file. A draft says on the paper that it is one."""
    from eve.meetings.paper_files import DOCX, to_docx, to_pdf  # heavy: see paper_files

    desk = state.meetings.minutes
    minutes, chosen = desk.read(meeting_id, template)
    data = to_docx(minutes, chosen, utcnow()) if kind == "docx" else to_pdf(minutes, chosen)
    return Response(
        data,
        media_type=DOCX if kind == "docx" else "application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{desk.file_name(minutes, kind)}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/{meeting_id}/minutes/board")
def follow_board(meeting_id: MeetingId, state: StateDep, info: SessionDep) -> MinutesOut:
    """Take the tasks of the approved minutes over from the board, as they are there now."""
    return MinutesOut.of(state.meetings.minutes.follow_board(meeting_id, actor=info.username))


@router.post("/{meeting_id}/minutes/note")
def save_note(meeting_id: MeetingId, body: NoteIn, state: StateDep, info: SessionDep) -> MinutesOut:
    """Write the approved minutes into the Second Brain, in the place of the meeting."""
    view = state.meetings.minutes.save_note(
        meeting_id, overwrite=body.overwrite, actor=info.username
    )
    return MinutesOut.of(view)


@router.get("/{meeting_id}/send")
async def get_send(meeting_id: MeetingId, state: StateDep, _: SessionDep) -> SendOut:
    """Who can be reached how, and what was sent."""
    return SendOut(**asdict(await state.meetings.post.view(meeting_id)))


@router.post("/{meeting_id}/send", status_code=202)
def send_minutes(meeting_id: MeetingId, body: SendIn, state: StateDep, info: SessionDep) -> None:
    """Send the approved minutes to these people. The same ``key`` sends nothing twice."""
    to: dict[str, list[Channel]] = defaultdict(list)
    for one in body.to:
        to[one.member_id] += one.channels
    state.meetings.post.start(
        meeting_id,
        **body.model_dump(exclude={"to"}),
        to=to,
        actor=info.username,
    )
    state.meetings.on_ready()


@router.post("/{meeting_id}/send/retry", status_code=202)
def send_again(meeting_id: MeetingId, body: RetryIn, state: StateDep, info: SessionDep) -> None:
    """Send again what failed, and only that."""
    state.meetings.post.again(meeting_id, body.ids, actor=info.username)
    state.meetings.on_ready()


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
def delete_term(
    term_id: Annotated[int, Path(ge=1, le=MAX_ID)], state: StateDep, info: SessionDep
) -> None:
    """Remove a term."""
    state.meetings.terms.remove(term_id, actor=info.username)


# -------------------------------------------------------------------------------- members
@members_router.get("")
def list_members(state: StateDep, _: SessionDep) -> list[MemberOut]:
    """The directory."""
    return [MemberOut.of(m) for m in state.meetings.members.all()]


@members_router.post("/zalo")
async def find_on_zalo(body: ZaloFind, state: StateDep, _: SessionDep) -> ZaloOut:
    """The owner's Zalo accounts and, with ``account``, the people it knows by this name. A POST
    because a name in the address would end up in the web server's log."""
    zalo = state.meetings.post.zalo
    if zalo is None:
        return ZaloOut(accounts=[], friends=[])
    accounts = await zalo.accounts()
    friends = await zalo.friends(body.account, body.query) if body.account else []
    return ZaloOut(
        accounts=[ZaloAccountOut(**asdict(a)) for a in accounts],
        friends=[ZaloIO(**asdict(f)) for f in friends],
    )


def _friend(body: ZaloIO | None) -> ZaloFriend | None:
    return ZaloFriend(**body.model_dump()) if body is not None else None


@members_router.post("", status_code=201)
def create_member(body: MemberCreate, state: StateDep, info: SessionDep) -> MemberOut:
    """Add a person."""
    view = state.meetings.members.create(
        **body.model_dump(exclude={"zalo"}), zalo=_friend(body.zalo), actor=info.username
    )
    return MemberOut.of(view)


@members_router.patch("/{member_id}")
def patch_member(
    member_id: MeetingId, body: MemberPatch, state: StateDep, info: SessionDep
) -> MemberOut:
    """Change a person."""
    view = state.meetings.members.update(
        member_id,
        **body.model_dump(exclude={"zalo"}),
        zalo=_friend(body.zalo),
        set_zalo="zalo" in body.model_fields_set,
        actor=info.username,
    )
    return MemberOut.of(view)


@members_router.delete("/{member_id}", status_code=204)
def delete_member(member_id: MeetingId, state: StateDep, info: SessionDep) -> None:
    """Remove a person."""
    state.meetings.members.delete(member_id, actor=info.username)
