# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Meetings of one Brain: recording, uploading, keeping and removing their sound (v0.1.30).

How a recording survives (ADR 0027): the browser sends a small numbered piece every few seconds
and keeps it until the server says it is on the disk. Sending the same piece again changes
nothing. A page that was closed starts a new *take*; the takes are joined at the end. Finishing
names how many pieces there should be, and the server answers which ones are missing.

States: ``recording`` or ``uploading`` while pieces arrive, ``processing`` while the worker joins
them (:mod:`eve.meetings.worker`), or ``failed`` with a reason. The pieces of a failed meeting
stay, so it can be tried again. A meeting whose sound is whole goes on to its words
(:mod:`eve.meetings.transcript`).
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import threading
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, DiskFullError, EveError, NotFoundError
from eve.jobs.inbox import InboxKind, InboxService, Level
from eve.meetings import audio
from eve.meetings.members import MemberStore
from eve.meetings.minutes import MinutesDesk
from eve.meetings.models import (
    Meeting,
    MeetingAttendee,
    MeetingChunk,
    MeetingMember,
    MeetingMemberProject,
    MeetingPart,
    MeetingTake,
    MeetingTerm,
)
from eve.meetings.post import Post
from eve.meetings.review import Reviews
from eve.meetings.speech import clean
from eve.meetings.store import (
    SEGMENT_SECONDS,
    SoundDamagedError,
    SoundStore,
    SoundWriter,
    new_key,
)
from eve.meetings.terms import TermStore
from eve.meetings.transcript import Progress, Transcripts
from eve.projects.models import Project
from eve.projects.service import clean_filename
from eve.security.audit import AuditLog
from eve.security.vault import Vault, VaultError

logger = logging.getLogger("eve.meetings")

KINDS = ("project", "standup", "customer", "other")
MARK_KINDS = ("important", "decision", "task")
#: One piece: the page sends about 8 MB of a file, a few seconds of a recording.
MAX_PART_BYTES = 32 * 1024 * 1024
MAX_SEQ = 20_000
MAX_TAKES = 200
MAX_MARKS = 500
MAX_ATTENDEES = 100
TRASH_DAYS = 30
#: No meeting was recorded before (a phone without a clock says 1970).
FIRST_DAY = datetime(2000, 1, 1, tzinfo=UTC)
SEGMENT_BYTES = SEGMENT_SECONDS * audio.BYTES_PER_SECOND
#: A recording nobody touched for this long is finished with what arrived.
FORGOTTEN = timedelta(hours=24)
#: A recording may run over a little: cutting it off would lose what people said.
OVERTIME_SECONDS = 1800
#: A meeting whose sound stops the server this many times is not tried again by itself.
MAX_ATTEMPTS = 3
_OPEN = ("recording", "uploading")
#: A page that records or uploads sends a piece every few seconds.
SILENT = timedelta(minutes=2)


class InvalidMeetingError(EveError):
    """A field of the meeting cannot be used. ``field`` names it."""

    status_code = 422
    code = "invalid_meeting"


class PartsMissingError(EveError):
    """Some pieces have not arrived: ``missing`` lists them as ``[take, piece]``."""

    status_code = 409
    code = "parts_missing"


class SoundGoneError(EveError):
    """The sound was removed, or never came with a restored backup."""

    status_code = 410
    code = "sound_gone"


@dataclass(frozen=True)
class Limits:
    """What the page has to know."""

    max_minutes: int = 180
    max_upload_bytes: int = 600 * 1024 * 1024
    max_part_bytes: int = MAX_PART_BYTES
    audio_days: int = 30
    trash_days: int = TRASH_DAYS


@dataclass(frozen=True)
class AttendeeView:
    """Someone who took part."""

    member_id: str | None
    name: str
    role: str


@dataclass(frozen=True)
class MeetingView:
    """One meeting for the page."""

    id: str
    title: str
    kind: str
    project_id: str | None
    source: str
    status: str
    error: str | None
    consent_at: datetime
    marks: list[dict[str, Any]]
    file_name: str | None
    file_bytes: int
    #: Length of the finished sound, or of what was recorded so far.
    duration_ms: int
    #: Whether the sound can be played now.
    has_audio: bool
    audio_bytes: int
    keep_audio: bool
    audio_delete_at: datetime | None
    deleted_at: datetime | None
    purge_at: datetime | None
    started_at: datetime
    ended_at: datetime | None
    #: The last sign of life; a recording under way changes it every few seconds.
    updated_at: datetime
    #: Why there are no words, until when the listening waits and why.
    words_error: str | None
    wait_until: datetime | None
    wait_reason: str | None
    progress: Progress | None = None
    #: Why there is no draft, and how many tasks were put on the board.
    review_error: str | None = None
    given: int = 0
    attendees: list[AttendeeView] = field(default_factory=list)
    #: Pieces of an upload that arrived (only while uploading): the page sends the others.
    received: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class Sound:
    """The finished sound, ready to be read from any place."""

    size: int
    read: Callable[[int, int], Iterator[bytes]]


class MeetingService:
    """Everything the routes and the worker do with meetings."""

    def __init__(
        self,
        db: Database,
        vault: Vault,
        audit: AuditLog,
        store: SoundStore,
        inbox: InboxService,
        *,
        limits: Limits | None = None,
        min_free_mb: int = 0,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._db = db
        self._vault = vault
        self._audit = audit
        self._store = store
        self._inbox = inbox
        self.limits = limits or Limits()
        self._min_free = min_free_mb * 1024 * 1024
        self._clock = clock
        self.members = MemberStore(db, vault, audit, clock)
        #: Called when a meeting is ready for the next step (the workers wake up).
        self.on_ready: Callable[[], None] = lambda: None
        #: One change of a meeting's pieces at a time: a piece never lands after "finish".
        self._lock = threading.Lock()
        #: The meeting whose sound is converted right now.
        self._converting: str | None = None
        self.terms = TermStore(db, audit, clock)
        self.transcripts = Transcripts(
            db, audit, inbox, self.terms,
            get=self._get, key=self._key, read=self._read, lock=self._lock, clock=clock,
        )  # fmt: skip
        self.reviews = Reviews(
            db, audit, inbox, self.terms, get=self._get, lock=self._lock, clock=clock
        )
        self.transcripts.on_text = self.reviews.plan
        self.transcripts.on_renamed = self.reviews.renamed
        self.transcripts.on_forget = self.reviews.forget
        self.minutes = MinutesDesk(db, audit, get=self._get, clock=clock)
        self.reviews.on_approved = self.minutes.settle
        self.post = Post(db, audit, inbox, self.members, self.minutes, get=self._get, clock=clock)

    # ------------------------------------------------------------------------- reading
    @staticmethod
    def _live_projects() -> Any:
        return select(Project.id).where(Project.deleted_at.is_(None))

    def _get(self, session: Session, meeting_id: str, *, deleted: bool = False) -> Meeting:
        """A meeting the owner can see: one of a project in the trash is hidden with it."""
        row = session.get(Meeting, meeting_id)
        if row is None or (row.deleted_at is not None) != deleted:
            raise NotFoundError("meeting not found")
        if row.project_id is not None:
            project = session.get(Project, row.project_id)
            if project is None or project.deleted_at is not None:
                raise NotFoundError("meeting not found")
        return row

    def _view(
        self,
        row: Meeting,
        attendees: list[AttendeeView],
        recorded_ms: int = 0,
        received: list[int] | None = None,
        progress: Progress | None = None,
        given: int = 0,
    ) -> MeetingView:
        marks = json.loads(row.marks)
        return MeetingView(
            id=row.id,
            title=row.title,
            kind=row.kind,
            project_id=row.project_id,
            source=row.source,
            status=row.status,
            error=row.error,
            consent_at=row.consent_at,
            marks=marks,
            file_name=row.file_name,
            file_bytes=row.file_bytes,
            duration_ms=row.duration_ms or recorded_ms,
            has_audio=row.audio_bytes > 0 and self._store.has_audio(row.id),
            audio_bytes=row.audio_bytes,
            keep_audio=row.keep_audio,
            audio_delete_at=None if row.keep_audio else row.audio_delete_at,
            deleted_at=row.deleted_at,
            purge_at=row.deleted_at + timedelta(days=TRASH_DAYS) if row.deleted_at else None,
            started_at=row.started_at,
            ended_at=row.ended_at,
            updated_at=row.updated_at,
            words_error=row.words_error,
            wait_until=row.wait_until,
            wait_reason=row.wait_reason,
            progress=progress,
            review_error=row.review_error,
            given=given,
            attendees=attendees,
            received=received or [],
        )

    def _views(self, session: Session, rows: list[Meeting]) -> list[MeetingView]:
        ids = [r.id for r in rows]
        people: dict[str, list[AttendeeView]] = {}
        for a in session.scalars(
            select(MeetingAttendee)
            .where(MeetingAttendee.meeting_id.in_(ids))
            .order_by(MeetingAttendee.id)
        ):
            people.setdefault(a.meeting_id, []).append(AttendeeView(a.member_id, a.name, a.role))
        recorded = {
            str(mid): int(ms or 0)
            for mid, ms in session.execute(
                select(MeetingPart.meeting_id, func.sum(MeetingPart.duration_ms))
                .where(MeetingPart.meeting_id.in_(ids))
                .group_by(MeetingPart.meeting_id)
            )
        }
        received: dict[str, list[int]] = {}
        waiting = [r.id for r in rows if r.status == "uploading"]
        if waiting:
            for mid, seq in session.execute(
                select(MeetingPart.meeting_id, MeetingPart.seq)
                .where(MeetingPart.meeting_id.in_(waiting))
                .order_by(MeetingPart.seq)
            ):
                received.setdefault(mid, []).append(seq)
        hearing = [r.id for r in rows if r.status == "listening"]
        progress = Transcripts.progress(session, hearing) if hearing else {}
        reading = [r.id for r in rows if r.status == "reading"]
        if reading:
            for mid, (done, total) in Reviews.progress(session, reading).items():
                progress[mid] = Progress(done=done, total=total, checking=False)
        given = Reviews.given(session, [r.id for r in rows if r.status == "approved"])
        return [
            self._view(
                r, people.get(r.id, []), recorded.get(r.id, 0), received.get(r.id),
                progress.get(r.id), given.get(r.id, 0),
            )
            for r in rows
        ]  # fmt: skip

    def all(self, *, deleted: bool = False) -> list[MeetingView]:
        """Newest first. Meetings of a project in the trash are left out."""
        with self._db.session() as session:
            rows = session.scalars(
                select(Meeting)
                .where(
                    Meeting.deleted_at.is_not(None) if deleted else Meeting.deleted_at.is_(None),
                    or_(
                        Meeting.project_id.is_(None), Meeting.project_id.in_(self._live_projects())
                    ),
                )
                .order_by(Meeting.started_at.desc(), Meeting.id)
            ).all()
            return self._views(session, list(rows))

    def get(self, meeting_id: str) -> MeetingView:
        """One meeting."""
        with self._db.session() as session:
            return self._views(session, [self._get(session, meeting_id)])[0]

    # ------------------------------------------------------------------------ making one
    def _check_room(self, needed: int = 0) -> None:
        folder = self._store.root
        while not folder.exists():
            folder = folder.parent
        if shutil.disk_usage(folder).free < self._min_free + needed:
            raise DiskFullError("too little free space on the data disk")

    @staticmethod
    def _title(value: str) -> str:
        title = clean(value, 200)
        if not title:
            raise InvalidMeetingError("a title is needed", field="title")
        return title

    @staticmethod
    def _check_kind(kind: str) -> None:
        if kind not in KINDS:
            raise InvalidMeetingError("unknown kind", field="kind")

    def _check_held(self, at: datetime) -> None:
        if not FIRST_DAY <= at <= self._clock() + timedelta(days=1):
            raise InvalidMeetingError("a meeting that has not been", field="started_at")

    def _check_project(self, session: Session, project_id: str | None) -> None:
        if project_id is None:
            return
        project = session.get(Project, project_id)
        if project is None or project.deleted_at is not None:
            raise NotFoundError("project not found")

    def _set_attendees(self, session: Session, meeting_id: str, member_ids: list[str]) -> None:
        """Choose who takes part. Whoever was listed already keeps the place, name and role of
        that day; someone removed from the directory meanwhile stays listed."""
        wanted = list(dict.fromkeys(member_ids))
        if len(wanted) > MAX_ATTENDEES:
            raise InvalidMeetingError(f"at most {MAX_ATTENDEES} people", field="attendees")
        found = {
            m.id: m
            for m in session.scalars(select(MeetingMember).where(MeetingMember.id.in_(wanted)))
        }
        if len(found) != len(wanted):
            raise NotFoundError("member not found")
        mine = MeetingAttendee.meeting_id == meeting_id
        session.execute(
            delete(MeetingAttendee).where(
                mine,
                MeetingAttendee.member_id.is_not(None),
                MeetingAttendee.member_id.not_in(wanted),
            )
        )
        listed = set(session.scalars(select(MeetingAttendee.member_id).where(mine)))
        for mid in wanted:
            if mid in listed:
                continue
            m = found[mid]
            session.add(
                MeetingAttendee(meeting_id=meeting_id, member_id=mid, name=m.name, role=m.role)
            )

    def create(
        self,
        *,
        title: str,
        kind: str,
        project_id: str | None,
        member_ids: list[str],
        consent: bool,
        file_name: str | None,
        file_bytes: int,
        actor: str,
        file_head: bytes | None = None,
        held_at: datetime | None = None,
    ) -> MeetingView:
        """Start a meeting: a recording, or an upload when a file name is given. ``held_at``:
        when the meeting of an uploaded file was; what was said about dates counts from there."""
        if not consent:
            raise InvalidMeetingError("everyone has to agree first", field="consent")
        self._check_kind(kind)
        upload = file_name is not None
        if upload and not 0 < file_bytes <= self.limits.max_upload_bytes:
            raise InvalidMeetingError(
                "the file is empty or too large", field="file", limit=self.limits.max_upload_bytes
            )
        if file_head is not None and audio.recognise(file_head) is None:
            raise InvalidMeetingError("not a recording Eve reads", field="format")
        if held_at is not None:
            self._check_held(held_at)
        # An upload takes its own size, then the finished sound next to it.
        self._check_room(file_bytes * 2 if upload else 0)
        now = self._clock()
        row = Meeting(
            id=uuid.uuid4().hex,
            project_id=project_id,
            title=self._title(title),
            kind=kind,
            source="upload" if upload else "record",
            status="uploading" if upload else "recording",
            consent_at=now,
            consent_by=actor[:64],
            file_name=clean_filename(file_name) if file_name is not None else None,
            file_bytes=file_bytes if upload else 0,
            audio_key_enc=self._vault.encrypt(new_key()),
            audio_delete_at=now + timedelta(days=self.limits.audio_days),
            started_at=held_at if upload and held_at is not None else now,
            created_at=now,
            updated_at=now,
        )
        with self._db.session() as session:
            self._check_project(session, project_id)
            session.add(row)
            session.flush()
            if upload:
                session.add(MeetingTake(meeting_id=row.id, number=1, created_at=now))
            self._set_attendees(session, row.id, member_ids)
        self._audit.record(
            "meeting.create", "success", actor=actor, target=row.id,
            details={"source": row.source, "project": project_id, "consent": True},
        )  # fmt: skip
        return self.get(row.id)

    # ---------------------------------------------------------------------------- pieces
    def new_take(self, meeting_id: str) -> int:
        """A page starts (or starts again) to record: its number for the pieces."""
        with self._lock, self._db.session() as session:
            row = self._get(session, meeting_id)
            if row.status != "recording":
                raise ConflictError("this meeting is not being recorded", status=row.status)
            last = session.scalar(
                select(func.max(MeetingTake.number)).where(MeetingTake.meeting_id == meeting_id)
            )
            number = (last or 0) + 1
            if number > MAX_TAKES:
                raise ConflictError("too many starts of one recording")
            session.add(MeetingTake(meeting_id=meeting_id, number=number, created_at=self._clock()))
            row.updated_at = self._clock()
            return number

    def add_part(
        self, meeting_id: str, take: int, seq: int, data: bytes, duration_ms: int = 0
    ) -> None:
        """Keep one piece. The same piece again is fine; another one under its number is not."""
        if not data or len(data) > MAX_PART_BYTES or not 0 <= seq <= MAX_SEQ:
            raise InvalidMeetingError("invalid piece", field="part")
        digest = hashlib.sha256(data).hexdigest()
        with self._lock:
            with self._db.session() as session:
                row = self._get(session, meeting_id)
                same = session.scalar(
                    select(MeetingPart.sha256).where(
                        MeetingPart.meeting_id == meeting_id,
                        MeetingPart.take == take,
                        MeetingPart.seq == seq,
                    )
                )
                if same is not None:
                    if same != digest:
                        raise ConflictError("another piece has this number", take=take, seq=seq)
                    return
                if row.status not in _OPEN:
                    raise ConflictError("this meeting takes no more sound", status=row.status)
                known = session.scalar(
                    select(MeetingTake.id).where(
                        MeetingTake.meeting_id == meeting_id, MeetingTake.number == take
                    )
                )
                if known is None:
                    raise NotFoundError("recording run not found")
                have = session.scalar(
                    select(func.sum(MeetingPart.size)).where(MeetingPart.meeting_id == meeting_id)
                )
                limit = row.file_bytes or self.limits.max_upload_bytes
                if (have or 0) + len(data) > limit:
                    raise InvalidMeetingError("too much sound", field="size", limit=limit)
                if seq == 0 and audio.recognise(data[: audio.HEAD_BYTES]) is None:
                    raise InvalidMeetingError("not a recording Eve reads", field="format")
                key = self._key(row)
            self._check_room(len(data))
            self._store.write_part(meeting_id, key, take, seq, data)
            try:
                with self._db.session() as session:
                    session.add(
                        MeetingPart(
                            meeting_id=meeting_id, take=take, seq=seq, size=len(data),
                            sha256=digest, duration_ms=max(0, min(duration_ms, 600_000)),
                            created_at=self._clock(),
                        )
                    )  # fmt: skip
                    session.execute(
                        update(Meeting)
                        .where(Meeting.id == meeting_id)
                        .values(updated_at=self._clock())
                    )
            except IntegrityError as exc:
                raise NotFoundError("meeting not found") from exc  # purged meanwhile

    def _key(self, row: Meeting) -> str:
        if row.audio_key_enc is None:
            raise SoundGoneError("the sound was removed")
        return self._vault.decrypt(row.audio_key_enc)

    def set_marks(self, meeting_id: str, marks: list[tuple[int, str]]) -> None:
        """Replace the marked moments (the page always sends all of them)."""
        if len(marks) > MAX_MARKS or any(k not in MARK_KINDS or at < 0 for at, k in marks):
            raise InvalidMeetingError("invalid marks", field="marks")
        items = [{"at_ms": at, "kind": kind} for at, kind in sorted(set(marks))]
        with self._db.session() as session:
            row = self._get(session, meeting_id)
            row.marks = json.dumps(items)
            row.updated_at = self._clock()

    def finish(
        self,
        meeting_id: str,
        counts: dict[int, int],
        *,
        accept_missing: bool = False,
        actor: str,
    ) -> MeetingView:
        """No more sound comes. ``counts`` is how many pieces each take of this page has.

        Pieces that did not arrive are named (409) and the page sends them again;
        ``accept_missing`` goes on without them. Calling it twice is fine.
        """
        with self._lock, self._db.session() as session:
            row = self._get(session, meeting_id)
            if row.status not in _OPEN:
                return self._views(session, [row])[0]
            have: dict[int, set[int]] = {}
            size = 0
            for part in session.scalars(
                select(MeetingPart).where(MeetingPart.meeting_id == meeting_id)
            ):
                have.setdefault(part.take, set()).add(part.seq)
                size += part.size
            missing = []
            for take in sorted(have.keys() | counts.keys()):
                got = have.get(take, set())
                expected = max(min(counts.get(take, 0), MAX_SEQ + 1), max(got, default=-1) + 1)
                missing += [[take, seq] for seq in range(expected) if seq not in got]
            complete = row.source != "upload" or size == row.file_bytes
            if (missing or not complete) and not (accept_missing and row.source == "record"):
                raise PartsMissingError("some pieces have not arrived", missing=missing[:500])
            now = self._clock()
            row.ended_at = now if row.source == "record" else row.started_at
            row.audio_delete_at = now + timedelta(days=self.limits.audio_days)
            row.updated_at = now
            row.attempts = 0
            row.error = None
            row.status = "processing"
            if not have:  # stopped before a single piece came
                row.status, row.error = "failed", "empty"
            view = self._views(session, [row])[0]
        self._audit.record(
            "meeting.finish", "success", actor=actor, target=meeting_id,
            details={"bytes": size, "takes": len(have), "missing": len(missing)},
        )  # fmt: skip
        self.on_ready()
        return view

    def retry(self, meeting_id: str, *, actor: str) -> MeetingView:
        """Try to read the sound of a failed meeting again."""
        with self._lock, self._db.session() as session:
            row = self._get(session, meeting_id)
            parts = session.scalar(
                select(func.count())
                .select_from(MeetingPart)
                .where(MeetingPart.meeting_id == meeting_id)
            )
            if row.status != "failed" or not parts:
                raise ConflictError("nothing to try again", status=row.status)
            row.status, row.error, row.attempts = "processing", None, 0
            row.updated_at = self._clock()
            view = self._views(session, [row])[0]
        self._audit.record("meeting.retry", "success", actor=actor, target=meeting_id)
        self.on_ready()
        return view

    # -------------------------------------------------------------------------- changing
    def update(
        self,
        meeting_id: str,
        *,
        title: str | None = None,
        kind: str | None = None,
        member_ids: list[str] | None = None,
        keep_audio: bool | None = None,
        project_id: str | None = None,
        move: bool = False,
        place_ok: bool = False,
        started_at: datetime | None = None,
        actor: str,
    ) -> MeetingView:
        """Change a meeting; what is None stays. ``move`` puts it in ``project_id`` (None:
        "Họp chung"); the tasks it gave and its note go with it. ``place_ok``: it stays where it
        is, no project need be suggested. ``started_at``: when it was held; the draft may have
        read a date like "thứ sáu" wrong then."""
        details: dict[str, Any] = {}
        after: Callable[[], None] | None = None
        if started_at is not None:
            self._check_held(started_at)
        with self._db.session() as session:
            row = self._get(session, meeting_id)
            if title is not None:
                row.title = self._title(title)
            if kind is not None:
                self._check_kind(kind)
                row.kind = kind
            if member_ids is not None:
                self._set_attendees(session, meeting_id, member_ids)
            if keep_audio is not None and keep_audio != row.keep_audio:
                row.keep_audio = details["keep_audio"] = keep_audio
                if not keep_audio and row.audio_delete_at is not None:
                    # Letting go of an old recording gives a full term again, never "tonight".
                    row.audio_delete_at = self._clock() + timedelta(days=self.limits.audio_days)
            if move and project_id != row.project_id:
                self._check_project(session, project_id)
                details["from"], details["to"] = row.project_id, project_id
                row.project_id = project_id
                self.reviews.follow(session, meeting_id, project_id)
                after = self.minutes.move_note(session, row, actor=actor)
            if started_at is not None and started_at != row.started_at:
                if row.status in _OPEN:
                    raise ConflictError("this meeting is not over", status=row.status)
                before, row.started_at = row.started_at, started_at
                if row.ended_at is not None:
                    row.ended_at += started_at - before
                self.reviews.dated(session, row, before)
            if move or place_ok:
                row.place_ok = True
            row.updated_at = self._clock()
        if after is not None:
            after()
        self._audit.record(
            "meeting.edit", "success", actor=actor, target=meeting_id, details=details
        )
        return self.get(meeting_id)

    def trash(self, meeting_id: str, *, actor: str) -> None:
        """Move a meeting to the trash; it is gone after 30 days."""
        with self._lock, self._db.session() as session:
            row = self._get(session, meeting_id)
            after = self.minutes.hide_note(row, actor=actor)
            row.deleted_at = row.updated_at = self._clock()
        after()
        self._audit.record("meeting.trash", "success", actor=actor, target=meeting_id)

    def restore(self, meeting_id: str, *, actor: str) -> MeetingView:
        """Take a meeting back from the trash."""
        with self._db.session() as session:
            row = self._get(session, meeting_id, deleted=True)
            row.deleted_at = None
            row.updated_at = self._clock()
            after = self.minutes.show_note(session, row, actor=actor)
        after()
        self._audit.record("meeting.restore", "success", actor=actor, target=meeting_id)
        self.on_ready()
        return self.get(meeting_id)

    def delete_now(self, meeting_id: str, *, actor: str) -> None:
        """The owner does not wait for the 30 days: a meeting in the trash goes for good."""
        self.purge(meeting_id, actor=actor, trashed=True)

    def sound(self, meeting_id: str) -> Sound:
        """The finished sound of a meeting."""
        with self._db.session() as session:
            row = self._get(session, meeting_id)
            if row.audio_bytes == 0 and row.audio_delete_at is not None:
                raise ConflictError("the sound is not ready", status=row.status)
            if row.audio_bytes == 0 or not self._store.has_audio(meeting_id):
                raise SoundGoneError("the sound was removed")
            size, key = row.audio_bytes, self._key(row)

        def read(start: int, end: int) -> Iterator[bytes]:
            return self._read(meeting_id, key, start, end)

        return Sound(size, read)

    def _read(self, meeting_id: str, key: str, start: int, end: int) -> Iterator[bytes]:
        return self._store.read_range(meeting_id, key, SEGMENT_BYTES, start, end)

    # ------------------------------------------------------------------------ the worker
    def process_next(self, converter: audio.Converter) -> bool:
        """Join and convert the sound of one meeting. False when none is waiting."""
        with self._lock, self._db.session() as session:
            row = session.scalars(
                select(Meeting)
                .where(Meeting.status == "processing", Meeting.deleted_at.is_(None))
                .order_by(Meeting.updated_at, Meeting.id)
                .limit(1)
            ).first()
            if row is None:
                return False
            meeting_id, title, source = row.id, row.title, row.source
            if row.attempts >= MAX_ATTEMPTS:
                row.status, row.error = "failed", "interrupted"
                failed = True
            else:
                row.attempts += 1
                self._converting = meeting_id
                failed = False
        if failed:
            self._tell_failed(meeting_id, title)
            return True
        try:
            size = self._convert(meeting_id, source, converter)
        except audio.StoppedError:
            self.give_back()
            raise
        except (audio.SoundError, SoundDamagedError, DiskFullError, VaultError) as exc:
            logger.warning("meeting sound not read: %s", exc.code, extra={"meeting": meeting_id})
            with self._db.session() as session:
                done = session.execute(
                    update(Meeting)
                    .where(Meeting.id == meeting_id, Meeting.status == "processing")
                    .values(status="failed", error=exc.code, updated_at=self._clock())
                )
                gone = session.get(Meeting, meeting_id) is None
            if gone:  # deleted for good meanwhile: nothing stays behind
                self._store.remove(meeting_id)
            if done.rowcount:  # type: ignore[attr-defined]
                lost = source == "upload" and exc.code in audio.FOR_GOOD
                if lost:  # the same file fails again: it only takes room, up to 600 MB
                    self._drop_parts(meeting_id)
                self._tell_failed(meeting_id, title, lost=lost)
            return True
        finally:
            self._converting = None
        self._saved(meeting_id, size)
        self.on_ready()  # now its words
        return True

    def give_back(self) -> None:
        """The server stops while a sound is converted: a clean stop is no failed attempt."""
        with self._lock:
            meeting_id, self._converting = self._converting, None
            if meeting_id is None:
                return
            with self._db.session() as session:
                session.execute(
                    update(Meeting)
                    .where(Meeting.id == meeting_id, Meeting.status == "processing")
                    .values(attempts=Meeting.attempts - 1)
                )

    def _convert(self, meeting_id: str, source: str, converter: audio.Converter) -> int:
        with self._db.session() as session:
            row = session.get(Meeting, meeting_id)
            if row is None:
                raise SoundDamagedError("the meeting is gone")
            key = self._key(row)
            takes: dict[int, list[tuple[int, int]]] = {}
            for part in session.scalars(
                select(MeetingPart)
                .where(MeetingPart.meeting_id == meeting_id)
                .order_by(MeetingPart.take, MeetingPart.seq)
            ):
                takes.setdefault(part.take, []).append((part.seq, part.size))
        limit = self.limits.max_minutes * 60
        # An upload more than a second too long is refused, a recording may run over. The MP3 is a
        # little longer than what it was made from.
        most = limit + (2 if source == "upload" else OVERTIME_SECONDS)
        self._check_room(most * audio.BYTES_PER_SECOND // 4)
        writer = self._store.writer(meeting_id, key, SEGMENT_BYTES)
        reason: audio.SoundError | None = None
        try:
            for take, parts in takes.items():
                left = most - writer.size // audio.BYTES_PER_SECOND
                if left <= 0:
                    break
                try:
                    self._convert_take(
                        converter, writer, meeting_id, key, take, parts, source == "record", left
                    )
                except audio.SoundError as exc:
                    # One unreadable run must not cost the others.
                    if source == "upload" or exc.code in ("no_program", "no_memory"):
                        raise
                    logger.warning("recording run not read", extra={"meeting": meeting_id})
                    reason = exc
            if writer.size < audio.MIN_BYTES:
                raise reason or audio.SoundError("unreadable")
            if source == "upload" and writer.size > (limit + 1) * audio.BYTES_PER_SECOND:
                raise audio.SoundError("too_long")
            writer.finish()
        except BaseException:
            writer.abort()
            raise
        # The pieces are removed only after the new sound was read back whole.
        read = sum(
            len(b) for b in self._store.read_range(meeting_id, key, SEGMENT_BYTES, 0, writer.size)
        )
        if read != writer.size:
            raise SoundDamagedError("the sound was not written whole")
        return writer.size

    def _convert_take(
        self,
        converter: audio.Converter,
        writer: SoundWriter,
        meeting_id: str,
        key: str,
        take: int,
        parts: list[tuple[int, int]],
        lenient: bool,
        seconds: int,
    ) -> None:
        head = self._store.read_part(meeting_id, key, take, parts[0][0])[: audio.HEAD_BYTES]
        kind = audio.recognise(head)
        if kind is None:
            raise audio.SoundError("unreadable")
        converter.convert(
            kind,
            (self._store.read_part(meeting_id, key, take, seq) for seq, _ in parts),
            sum(size for _, size in parts),
            writer.write,
            max_seconds=seconds,
            lenient=lenient,
        )

    def _saved(self, meeting_id: str, size: int) -> None:
        with self._lock:
            with self._db.session() as session:
                row = session.get(Meeting, meeting_id)
                if row is None or row.audio_key_enc is None:  # removed meanwhile: so is its sound
                    self._store.remove(meeting_id)
                    return
                row.error, row.attempts = None, 0
                row.audio_bytes = size
                row.duration_ms = size // audio.FRAME_BYTES * audio.FRAME_MS
                self.transcripts.plan(session, row)
                row.updated_at = self._clock()
                session.execute(delete(MeetingPart).where(MeetingPart.meeting_id == meeting_id))
                session.execute(delete(MeetingTake).where(MeetingTake.meeting_id == meeting_id))
            self._store.drop_parts(meeting_id)

    def _drop_parts(self, meeting_id: str) -> None:
        with self._lock:
            with self._db.session() as session:
                session.execute(delete(MeetingPart).where(MeetingPart.meeting_id == meeting_id))
                session.execute(delete(MeetingTake).where(MeetingTake.meeting_id == meeting_id))
            self._store.drop_parts(meeting_id)

    def _tell_failed(self, meeting_id: str, title: str, *, lost: bool = False) -> None:
        self._inbox.add(
            InboxKind.SYSTEM,
            "Chưa đọc được ghi âm cuộc họp",
            f"Ghi âm của cuộc họp “{title}” chưa xử lý được. "
            + (
                "Mở trang Cuộc họp để xem lý do rồi tải tệp khác lên."
                if lost
                else "Phần đã gửi lên vẫn còn trên máy chủ. Mở trang Cuộc họp để xem lý do và "
                "thử lại."
            ),
            level=Level.WARNING,
            source_ref=f"meeting:{meeting_id}",
        )

    def arriving(self, within: timedelta = SILENT) -> bool:
        """Whether sound is being recorded or uploaded: something came ``within`` this time."""
        with self._db.session() as session:
            found = session.scalar(
                select(Meeting.id)
                .where(
                    Meeting.status.in_(_OPEN),
                    Meeting.deleted_at.is_(None),
                    Meeting.updated_at > self._clock() - within,
                )
                .limit(1)
            )
        return found is not None

    # --------------------------------------------------------------------------- removing
    def sweep(self) -> int:
        """Remove sound whose time is over and meetings whose 30 days in the trash are over.

        Also finishes recordings nobody came back to. Returns how many meetings changed.
        """
        now = self._clock()
        with self._db.session() as session:
            forgotten = list(
                session.scalars(
                    select(Meeting.id).where(
                        Meeting.status == "recording",
                        Meeting.deleted_at.is_(None),
                        Meeting.updated_at <= now - FORGOTTEN,
                    )
                )
            )
            old = list(
                session.scalars(
                    select(Meeting.id).where(
                        Meeting.keep_audio.is_(False), Meeting.audio_delete_at <= now
                    )
                )
            )
            gone = list(
                session.scalars(
                    select(Meeting.id).where(Meeting.deleted_at <= now - timedelta(days=TRASH_DAYS))
                )
            )
        for meeting_id in forgotten:
            try:
                self.finish(meeting_id, {}, accept_missing=True, actor="eve")
            except EveError as exc:  # its project is in the trash, or it was deleted meanwhile
                logger.info("forgotten recording left alone: %s", exc.code)
        for meeting_id in gone:
            self._try(lambda one: self.purge(one, actor="eve"), meeting_id)
        for project_id in self._lost_projects():
            self._try(self.forget_project, project_id)
        old = [m for m in old if m not in gone]
        for meeting_id in old:
            self._try(self._drop_sound, meeting_id)
        self._remove_strays()
        return len(forgotten) + len(gone) + len(old)

    @staticmethod
    def _try(work: Callable[[str], None], meeting_id: str) -> None:
        """One meeting that cannot be removed never holds up the others."""
        try:
            work(meeting_id)
        except Exception:
            logger.exception("a meeting could not be removed")

    def _lost_projects(self) -> list[str]:
        """Projects that were purged while the server stopped before their meetings were."""
        there = select(Project.id)
        with self._db.session() as session:
            found = {
                project_id
                for column in (
                    Meeting.project_id,
                    MeetingMemberProject.project_id,
                    MeetingTerm.project_id,
                )
                for project_id in session.scalars(
                    select(column).where(column.is_not(None), column.not_in(there)).distinct()
                )
                if project_id is not None
            }
        return sorted(found)

    def _drop_sound(self, meeting_id: str) -> None:
        """The sound goes for good, its key first; the meeting stays."""
        with self._lock:
            with self._db.session() as session:
                row = session.get(Meeting, meeting_id)
                if row is None or row.keep_audio:
                    return
                row.audio_key_enc = None
                row.audio_delete_at = None
                row.audio_bytes = 0
                if row.status in (*_OPEN, "processing", "failed"):  # never became a whole sound
                    row.status, row.error = "failed", "expired"
                elif row.status == "listening":  # it waited too long for the service
                    row.words_error = "sound_gone"
                    row.wait_until = row.wait_reason = None
                    self.transcripts.settle(session, row)
                session.execute(delete(MeetingChunk).where(MeetingChunk.meeting_id == meeting_id))
                session.execute(delete(MeetingPart).where(MeetingPart.meeting_id == meeting_id))
                session.execute(delete(MeetingTake).where(MeetingTake.meeting_id == meeting_id))
            self._store.remove(meeting_id)
        self._audit.record("meeting.audio_delete", "success", actor="eve", target=meeting_id)

    def purge(self, meeting_id: str, *, actor: str, trashed: bool = False) -> None:
        """Delete a meeting for good, its sound included. ``trashed``: only one in the trash."""
        with self._lock:
            with self._db.session() as session:
                if trashed:
                    self._get(session, meeting_id, deleted=True)
                row = session.get(Meeting, meeting_id)
                if row is None:
                    return
                self.reviews.let_go(session, meeting_id)
                session.delete(row)
            self._store.remove(meeting_id)
        self._audit.record("meeting.purge", "success", actor=actor, target=meeting_id)

    def forget_project(self, project_id: str) -> None:
        """A project was purged: its meetings go with it."""
        with self._db.session() as session:
            ids = list(session.scalars(select(Meeting.id).where(Meeting.project_id == project_id)))
            session.execute(
                delete(MeetingMemberProject).where(MeetingMemberProject.project_id == project_id)
            )
        self.terms.forget_project(project_id)
        for meeting_id in ids:
            self._try(lambda one: self.purge(one, actor="eve"), meeting_id)

    def _remove_strays(self) -> None:
        """Folders without a meeting (a crash between two steps). Only old ones: after a
        restored backup the owner may still go back to the data that knows them."""
        with self._db.session() as session:
            known = set(session.scalars(select(Meeting.id)))
        for name, age in self._store.folders():
            if name not in known and age > timedelta(days=TRASH_DAYS).total_seconds():
                self._store.remove(name)
                logger.info("stray meeting sound removed", extra={"meeting": name})
