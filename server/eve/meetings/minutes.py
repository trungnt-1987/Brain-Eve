# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The minutes of the meetings of one Brain (v0.1.30, EVE-173): what the owner fills in, the files
and the note in the Second Brain.

The note is how chats get to know a meeting. It lies in the folder of the meeting's project, where
the rule of :mod:`eve.projects.scope` hides it from every other project, or in ``notes/`` for "Họp
chung". It goes where the meeting goes: moved with it, taken away with it when it is put in the
trash and written back when it is restored, with what the owner changed in it.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, fields
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from eve.brain.notes import Note, content_hash, render_note
from eve.brain.store import BrainStore
from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError
from eve.jobs.kanban import DUE_MAX_YEAR, DUE_MIN_YEAR
from eve.jobs.models import KanbanCard
from eve.learning.extract import slugify
from eve.meetings.models import (
    Meeting,
    MeetingAttendee,
    MeetingMember,
    MeetingNote,
    MeetingTask,
)
from eve.meetings.paper import TEMPLATES, Block, Duty, Info, Minutes, Template, blocks, markdown
from eve.meetings.speech import clean
from eve.projects.models import Project
from eve.projects.scope import PROJECTS_DIR
from eve.security.audit import AuditLog
from eve.tools.brain import UNTRUSTED_KEY

logger = logging.getLogger("eve.meetings")

FOLDER = "cuoc-hop"
#: Longest value of one field of :class:`Info`.
MAX_FIELD = 160
#: Fields that are the same at every meeting: taken from the last one of the same place.
_KEPT = ("org", "unit")


class Documents(Protocol):
    """The documents of the projects (:class:`eve.projects.service.ProjectService`)."""

    def keep_note(self, project_id: str, note_path: str, name: str) -> None: ...

    def drop_note(self, note_path: str) -> None: ...


@dataclass(frozen=True)
class NoteState:
    """The note in the Second Brain. ``changed``: someone edited it since Eve wrote it;
    ``stale``: the minutes are different now."""

    path: str
    changed: bool
    stale: bool


@dataclass(frozen=True)
class MinutesView:
    """The minutes for the page."""

    template: Template
    info: Info
    #: The number Eve gives them.
    auto: str
    file_name: str
    blocks: list[Block]
    #: Tasks that are different on the board now: moved to someone else, to another day, removed.
    board: int
    #: The PDF has no letters for some of the words (Chinese, Japanese, Korean...).
    pdf_gaps: bool
    note: NoteState | None


class MinutesDesk:
    """Reads and writes the minutes."""

    def __init__(
        self,
        db: Database,
        audit: AuditLog,
        *,
        get: Callable[[Session, str], Meeting],
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._db = db
        self._audit = audit
        self._get = get
        self._clock = clock
        self.zone: Callable[[], ZoneInfo] = lambda: ZoneInfo("UTC")
        #: The vault and the project documents; without them no note can be kept.
        self.brain: BrainStore | None = None
        self.documents: Documents | None = None
        self._saving = threading.Lock()

    # ------------------------------------------------------------------------- reading
    def _open(self, session: Session, meeting_id: str) -> Meeting:
        row = self._get(session, meeting_id)
        if row.status not in ("draft", "approved"):
            raise ConflictError("this meeting has no minutes yet", status=row.status)
        return row

    @staticmethod
    def _own(row: Meeting) -> dict[str, Any]:
        return dict(json.loads(row.minutes))

    def _info(self, session: Session, row: Meeting) -> Info:
        """What the owner filled in; the name of the company comes from a meeting made before
        this one in the same place, never from a later one."""
        own = self._own(row)
        names = own.get("names") or self._names_before(session, row)
        return Info(**{f.name: str({**own, **names}.get(f.name, "")) for f in fields(Info)})

    def _names_before(self, session: Session, row: Meeting) -> dict[str, Any]:
        before = session.scalars(
            select(Meeting)
            .where(
                Meeting.id != row.id,
                Meeting.created_at <= row.created_at,
                Meeting.minutes != "{}",
                Meeting.project_id.is_(None)
                if row.project_id is None
                else Meeting.project_id == row.project_id,
            )
            .order_by(Meeting.created_at.desc())
        )
        found: dict[str, Any] = {}
        for other in before:
            names = self._own(other).get("names") or {"at": {}}
            # Names given in another place stay behind when a meeting moves.
            given = {n: names[n] for n, at in names["at"].items() if at == other.project_id}
            if any(given.values()):
                found = {**given, **found}
            if len(found) == len(_KEPT):
                break
        return found

    def template_of(self, row: Meeting) -> Template:
        """The one that was chosen, or the one that goes with the kind of meeting."""
        chosen = self._own(row).get("template")
        if chosen in TEMPLATES:
            return "official" if chosen == "official" else "business"
        return "official" if row.kind == "other" else "business"

    def _day_of(self, row: Meeting) -> date:
        return row.started_at.astimezone(self.zone()).date()

    def _number(self, session: Session, row: Meeting) -> str:
        """``BB-2026-12-23-01``: the day and a number that no other minutes of that day have."""
        own = self._own(row).get("auto")
        if own:
            return str(own)
        day = self._day_of(row)
        stem = f"BB-{day:%Y-%m-%d}-"
        taken = set()
        # Wherever it is now: a meeting keeps its number when its day is corrected.
        given = session.scalars(
            select(Meeting.minutes).where(Meeting.id != row.id, Meeting.minutes.contains(stem))
        )
        for text in given:
            auto = str(json.loads(text).get("auto", ""))
            if auto.startswith(stem) and re.fullmatch("[0-9]{1,9}", auto[len(stem) :]):
                taken.add(int(auto[len(stem) :]))
        return f"{stem}{max(taken, default=0) + 1:02d}"

    @staticmethod
    def _places(row: Meeting, names: dict[str, Any]) -> dict[str, str | None]:
        """Names taken over in a place count as given there; one nobody ever gave does not."""
        return {n: row.project_id for n in _KEPT if names[n]}

    def settle(self, session: Session, row: Meeting) -> None:
        """The minutes are approved: their number and their company change only by hand."""
        info = self._info(session, row)
        number = self._number(session, row)
        names = {n: getattr(info, n) for n in _KEPT}
        names["at"] = self._places(row, names)
        row.minutes = json.dumps({"names": names, **self._own(row), "auto": number})

    def _minutes(self, session: Session, row: Meeting) -> Minutes:
        zone = self.zone()
        start = row.started_at.astimezone(zone)
        end = (row.ended_at or row.started_at).astimezone(zone)
        if row.source == "upload" or end < start:
            end = start + timedelta(milliseconds=row.duration_ms)
        people = session.scalars(
            select(MeetingAttendee)
            .where(MeetingAttendee.meeting_id == row.id)
            .order_by(MeetingAttendee.id)
        ).all()
        notes: dict[str, list[str]] = {"summary": [], "decision": [], "open": []}
        for note in session.scalars(
            select(MeetingNote)
            .where(MeetingNote.meeting_id == row.id)
            .order_by(MeetingNote.position, MeetingNote.id)
        ):
            notes.setdefault(note.kind, []).append(note.text)
        approved = row.status == "approved"
        wanted = MeetingTask.card_id.is_not(None) if approved else MeetingTask.chosen.is_(True)
        tasks = session.scalars(
            select(MeetingTask)
            .where(MeetingTask.meeting_id == row.id, MeetingTask.dropped.is_(False), wanted)
            .order_by(MeetingTask.position, MeetingTask.id)
        ).all()
        called = self._called(session, people, tasks)
        return Minutes(
            title=row.title,
            start=start,
            end=end,
            people=[f"{p.name} ({p.role})" if p.role else p.name for p in people],
            summary=notes["summary"],
            decisions=notes["decision"],
            open=notes["open"],
            duties=[
                Duty(
                    t.text,
                    called.get(t.member_id, t.name),
                    date.fromisoformat(t.due) if t.due else None,
                )
                for t in tasks
            ],
            info=self._info(session, row),
            number=self._number(session, row),
            approved=approved,
        )

    @staticmethod
    def _called(
        session: Session, people: Sequence[MeetingAttendee], tasks: Sequence[MeetingTask]
    ) -> dict[str | None, str]:
        """Who has the name of someone else in these minutes, by id: with what the person does."""
        who = {p.member_id: (p.name, p.role) for p in people if p.member_id}
        for task in tasks:
            if task.member_id and task.member_id not in who:
                member = session.get(MeetingMember, task.member_id)
                who[task.member_id] = (task.name, member.role if member else "")
        names = Counter(name for name, _ in who.values())
        return {k: f"{n} ({role})" for k, (n, role) in who.items() if role and names[n] > 1}

    def read(self, meeting_id: str, template: Template | None = None) -> tuple[Minutes, Template]:
        """The minutes and the template to write them with."""
        with self._db.session() as session:
            row = self._open(session, meeting_id)
            return self._minutes(session, row), template or self.template_of(row)

    def view(self, meeting_id: str, template: Template | None = None) -> MinutesView:
        """What the page shows."""
        from eve.meetings.paper_files import pdf_gaps  # heavy: see paper_files

        with self._db.session() as session:
            row = self._open(session, meeting_id)
            minutes = self._minutes(session, row)
            chosen = template or self.template_of(row)
            return MinutesView(
                template=chosen,
                info=minutes.info,
                auto=minutes.number,
                file_name=self.file_name(minutes, "docx"),
                blocks=blocks(minutes, chosen),
                board=len(self._apart(session, row)),
                pdf_gaps=pdf_gaps(blocks(minutes, chosen)),
                note=self._note_state(row, minutes),
            )

    def file_name(self, minutes: Minutes, suffix: str) -> str:
        """``Bien-ban-hop-2026-12-23.docx``: the title stays out of names that travel."""
        return f"Bien-ban-hop-{minutes.start:%Y-%m-%d}.{suffix}"

    # ----------------------------------------------------------------------- the board
    @staticmethod
    def _titled(card: KanbanCard, task: MeetingTask) -> str:
        """The title of a card without what cannot be seen; one of nothing else says nothing."""
        return clean(card.title) or task.text

    def _apart(
        self, session: Session, row: Meeting
    ) -> list[tuple[MeetingTask, KanbanCard | None, str | None]]:
        """The approved tasks that are not on the board as they were given, each with its card
        (None: removed) and the day it is due there."""
        if row.status != "approved":
            return []
        found: list[tuple[MeetingTask, KanbanCard | None, str | None]] = []
        for task, card in session.execute(
            select(MeetingTask, KanbanCard)
            .outerjoin(KanbanCard, KanbanCard.id == MeetingTask.card_id)
            .where(
                MeetingTask.meeting_id == row.id,
                MeetingTask.card_id.is_not(None),
                MeetingTask.dropped.is_(False),
            )
            .order_by(MeetingTask.position, MeetingTask.id)
        ).all():
            due = None
            if card is not None and card.due_at is not None:
                # A day without a time is kept as midnight UTC of that day.
                zone = UTC if card.due_all_day else self.zone()
                day = card.due_at.astimezone(zone).date()
                due = day.isoformat() if DUE_MIN_YEAR <= day.year <= DUE_MAX_YEAR else None
            if card is None or (
                _parts(self._titled(card, task)), _parts(clean(card.member_name)), due
            ) != (_parts(task.text), _parts(task.name), task.due):  # fmt: skip
                found.append((task, card, due))
        return found

    def follow_board(self, meeting_id: str, *, actor: str) -> MinutesView:
        """The minutes were approved with these tasks; from now on they say what the board says."""
        with self._db.session() as session:
            row = self._open(session, meeting_id)
            apart = self._apart(session, row)
            for task, card, due in apart:
                if card is None:
                    task.dropped = True
                    continue
                # The board keeps a title as it was pasted, with characters no paper can hold.
                task.text, task.name = self._titled(card, task), clean(card.member_name)
                task.due = due
                task.member_id = card.member_id
                task.due_other = "[]"
            if apart:
                row.updated_at = self._clock()
        self._audit.record(
            "meeting.minutes_edit", "success", actor=actor, target=meeting_id,
            details={"tasks": len(apart)},
        )  # fmt: skip
        return self.view(meeting_id)

    # ------------------------------------------------------------------------- writing
    def fill(self, meeting_id: str, changes: dict[str, str], *, actor: str) -> MinutesView:
        """Change the template or what the owner fills in; what is not named stays."""
        with self._db.session() as session:
            row = self._open(session, meeting_id)
            own = self._own(row)
            shown = {n: getattr(self._info(session, row), n) for n in _KEPT}
            names = dict(shown)
            for name, value in changes.items():
                to = names if name in _KEPT else own
                to[name] = value if name == "template" else clean(value, MAX_FIELD)
            if names != shown:  # what was only taken over is not filled in by saving the box
                # A name nobody touched keeps the place it was given in.
                at = own["names"]["at"] if "names" in own else self._places(row, shown)
                changed = {n: row.project_id for n in _KEPT if names[n] != shown[n]}
                own["names"] = {**names, "at": {**at, **changed}}
            row.minutes = json.dumps(own, ensure_ascii=False)
            row.updated_at = self._clock()
        self._audit.record(
            "meeting.minutes_edit", "success", actor=actor, target=meeting_id,
            details={"fields": sorted(changes)},
        )  # fmt: skip
        return self.view(meeting_id)

    # ------------------------------------------------------------------------ the note
    def _note(self, path: str | None) -> Note | None:
        if path is None or self.brain is None:
            return None
        try:
            return self.brain.read(path)
        except EveError:  # the owner removed or renamed it
            return None

    def _note_state(self, row: Meeting, minutes: Minutes) -> NoteState | None:
        note = self._note(row.note_path)
        if note is None or row.note_path is None:
            return None
        return NoteState(
            path=row.note_path,
            changed=note.content_hash != row.note_hash,
            stale=content_hash(markdown(minutes)) != row.note_body,
        )

    def _folder(self, session: Session, project_id: str | None) -> str:
        if project_id is None:
            return f"notes/{FOLDER}"
        folder = session.scalar(select(Project.folder).where(Project.id == project_id))
        return f"{PROJECTS_DIR}/{folder}/{FOLDER}"

    def _free_path(self, folder: str, name: str) -> str:
        assert self.brain is not None  # noqa: S101  # nosec B101 - callers checked it
        path, k = f"{folder}/{name}.md", 2
        while self.brain.exists(path):
            path, k = f"{folder}/{name}-{k}.md", k + 1
        return path

    def save_note(self, meeting_id: str, *, overwrite: bool = False, actor: str) -> MinutesView:
        """Write the approved minutes as a note, or write it again. A note the owner changed is
        replaced only with ``overwrite``."""
        if self.brain is None:
            raise ConflictError("no Brain is open", reason="no_brain")
        # Two pages at once must not make two notes, one of which nobody would know of.
        with self._saving, self._db.session() as session:
            row = self._open(session, meeting_id)
            if row.status != "approved":
                raise ConflictError("the draft is not approved yet", reason="not_approved")
            minutes = self._minutes(session, row)
            old = self._note(row.note_path)
            if old is not None and old.content_hash != row.note_hash and not overwrite:
                raise ConflictError("the note was changed", reason="note_changed")
            body = markdown(minutes)
            day = minutes.start.date()
            stem = re.sub(r"[^a-z0-9]+", "-", slugify(row.title, 60).lower()).strip("-")
            path = row.note_path if old is not None and row.note_path else None
            fresh = path is None
            if path is None:
                path = self._free_path(
                    self._folder(session, row.project_id), f"{day:%Y-%m-%d}-{stem or 'hop'}"
                )
            front = {
                "title": _name(row.title),
                "date": day.isoformat(),
                "tags": [FOLDER],
                "created_by": "eve",
                # What people said in a room is not the owner's own word: a chat that read it
                # asks before it sends anything out (as with a file or a web page).
                UNTRUSTED_KEY: True,
            }
            written = self.brain.write(path, body, front, actor=actor, create_only=fresh)
            row.note_path, row.note_hash = path, written.note.content_hash
            row.note_body = content_hash(body)
            row.updated_at = self._clock()
            listed = self._listed(None, path, row)
        listed()
        self._audit.record("meeting.note_save", "success", actor=actor, target=meeting_id)
        return self.view(meeting_id)

    def _put(self, session: Session, row: Meeting, text: str, *, actor: str, why: str) -> str:
        """Write the note into the folder of the place the meeting is in now."""
        assert self.brain is not None  # noqa: S101  # nosec B101 - callers checked both
        assert row.note_path is not None  # noqa: S101  # nosec B101
        old = row.note_path
        stem = old.rsplit("/", 1)[-1].removesuffix(".md")
        path = self._free_path(self._folder(session, row.project_id), stem)
        files: dict[str, str | None] = {path: text}
        if row.note_kept is None:
            files[old] = None
        self.brain.apply(files, message=f"eve: {why} meeting note ({actor})")
        row.note_path = path
        return path

    # Each of the following returns what is left to do once the change is stored: the documents
    # of the projects have a transaction of their own.
    def move_note(self, session: Session, row: Meeting, *, actor: str) -> Callable[[], None]:
        """The meeting is in another place now, so is its note, as it is."""
        old, note = row.note_path, self._note(row.note_path)
        if old is None or note is None:
            return lambda: None
        text = render_note(note.frontmatter, note.body)
        if note.content_hash == row.note_hash:
            row.note_hash = content_hash(text)
        path = self._put(session, row, text, actor=actor, why="move")
        return self._listed(old, path, row)

    def hide_note(self, row: Meeting, *, actor: str) -> Callable[[], None]:
        """The meeting goes to the trash: no chat reads its note any more. The text waits with
        the meeting, as the owner left it."""
        old, note = row.note_path, self._note(row.note_path)
        if old is None or note is None or self.brain is None:
            return lambda: None
        row.note_kept = render_note(note.frontmatter, note.body)
        if note.content_hash == row.note_hash:
            row.note_hash = content_hash(row.note_kept)
        self.brain.apply({old: None}, message=f"eve: remove meeting note ({actor})")
        return self._listed(old, None, row)

    def show_note(self, session: Session, row: Meeting, *, actor: str) -> Callable[[], None]:
        """The meeting came back from the trash, its note too."""
        if row.note_kept is None or row.note_path is None or self.brain is None:
            return lambda: None
        path = self._put(session, row, row.note_kept, actor=actor, why="restore")
        row.note_kept = None
        return self._listed(None, path, row)

    def _listed(self, old: str | None, new: str | None, row: Meeting) -> Callable[[], None]:
        project, name, documents = row.project_id, _name(row.title), self.documents

        def after() -> None:
            if documents is None:
                return
            if old is not None:
                documents.drop_note(old)
            if new is not None and project is not None:
                documents.keep_note(project, new, name)

        return after


def _parts(text: str) -> str:
    """Text to compare: v0.1.30 kept a joined emoji as its parts, which is no change."""
    return text.replace("\u200d", "")


def _name(title: str) -> str:
    return f"Biên bản họp: {title}"
