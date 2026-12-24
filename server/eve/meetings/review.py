# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""From the words of a meeting to a draft, and from the approved draft to tasks (v0.1.30).

Once every voice has its name, the Model that does Eve's background work reads the words in
short stretches (:mod:`eve.meetings.digest`). The queue is the table ``meeting_steps``, one row
per request, so a restarted server goes on where it was. When all are answered a last request
writes the summary; what it brings is a draft (status ``draft``).

Only the owner turns the draft into work: approving creates the cards on the task board, in the
same transaction that marks the meeting approved, so asking twice never gives a task twice.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from difflib import SequenceMatcher
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.jobs.inbox import InboxKind, InboxService, Level
from eve.jobs.kanban import Column, add_card
from eve.jobs.models import KanbanCard
from eve.meetings import digest
from eve.meetings.models import (
    Meeting,
    MeetingAttendee,
    MeetingChunk,
    MeetingLine,
    MeetingMember,
    MeetingMemberProject,
    MeetingNote,
    MeetingStep,
    MeetingTask,
    MeetingVoice,
)
from eve.meetings.paper import plain
from eve.meetings.speech import clean
from eve.meetings.terms import TermStore
from eve.projects.models import Project
from eve.security.audit import AuditLog

logger = logging.getLogger("eve.meetings")

KINDS = ("summary", "decision", "open")
MAX_NOTES = 60
MAX_TASKS = 300
#: What the deadlines of a task, or of tasks that may be the same, take together.
SAID = 420
#: Waits after the Model did not answer; a request is given up after as many bad answers.
PAUSES = tuple(timedelta(minutes=m) for m in (1, 5, 15, 60, 180))
#: A Model that is out of quota or away is asked again for about two days.
MAX_WAITS = 20
MAX_BAD = 3
#: A line written anew is the old one, and keeps what it stands on, when this much is the same.
_ALIKE = 0.5
#: Eve suggests a project when this many of its people were there, or its terms were said.
_SUGGEST_PEOPLE = 2
_SUGGEST_TERMS = 3


class InvalidReviewError(EveError):
    """The draft cannot be changed this way. ``field`` names what is wrong."""

    status_code = 422
    code = "invalid_review"


class ThinkError(EveError):
    """The Model gave no answer. ``reason``: ``wait`` (try later), ``refused`` (this request)
    or ``no_model``."""

    status_code = 409

    def __init__(self, reason: str) -> None:
        super().__init__(f"no answer about the meeting: {reason}", reason=reason)
        self.reason = reason


class Mind(Protocol):
    """Asks the Model for background work; one per Brain."""

    async def __call__(self, system: str, prompt: str, schema: dict[str, Any]) -> str:
        """The whole answer, or :class:`ThinkError`."""


@dataclass(frozen=True)
class NoteView:
    """A line of the summary, a decision or an open question."""

    id: int
    kind: str
    text: str
    lines: list[int]
    edited: bool


@dataclass(frozen=True)
class TaskView:
    """A task of the draft."""

    id: int
    text: str
    member_id: str | None
    name: str
    #: ``YYYY-MM-DD``, and the words it was read from.
    due: str | None
    due_said: str
    #: The meeting named these dates for it, so none was filled in.
    due_other: list[str]
    lines: list[int]
    chosen: bool
    minor: bool
    #: Eve thinks it is the same as this task.
    same_as: int | None
    by_hand: bool
    card_id: str | None


@dataclass(frozen=True)
class PlaceHint:
    """A project this meeting looks like."""

    project_id: str
    people: int
    terms: int


@dataclass(frozen=True)
class Seen:
    """A draft as a page shows it, to be sure that this is what gets approved."""

    #: The lines of each block that has some.
    notes: dict[str, list[str]]
    #: Text, person, date and whether it is chosen, by the number of the task.
    tasks: dict[int, tuple[str, str | None, str | None, bool]]


@dataclass(frozen=True)
class ReviewView:
    """The draft, or what was approved."""

    notes: list[NoteView]
    tasks: list[TaskView]
    #: Stretches the Model could not read, ``[start, end]`` in ms.
    missing: list[list[int]]
    #: Stretches whose words were never heard: nothing of them is in the draft.
    unheard: list[list[int]]
    #: A voice got another name, or the meeting another day, after the draft was written or,
    #: once it is approved, after that.
    stale: bool
    place: PlaceHint | None
    approved_at: datetime | None


@dataclass(frozen=True)
class _Job:
    step_id: int
    meeting_id: str
    prompt: str
    schema: dict[str, Any]


def _day(value: str | None) -> str | None:
    """A date the owner chose."""
    if not value:
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError as exc:
        raise InvalidReviewError("invalid date", field="due") from exc
    if not 2000 <= day.year <= 2200:
        raise InvalidReviewError("invalid date", field="due")
    return day.isoformat()


def unheard(session: Session, meeting_id: str) -> list[list[int]]:
    """Stretches the listening service would not hear, ``[start, end]`` in ms."""
    return [
        [c.keep_start_ms, c.keep_end_ms]
        for c in session.scalars(
            select(MeetingChunk)
            .where(MeetingChunk.meeting_id == meeting_id, MeetingChunk.state == "failed")
            .order_by(MeetingChunk.start_ms)
        )
    ]


def _iso(days: Sequence[date]) -> list[str]:
    """Dates that contradict each other, for the owner to choose; one alone does not."""
    return [d.isoformat() for d in days] if len(days) > 1 else []


class Reviews:
    """The drafts of the meetings of one Brain."""

    def __init__(
        self,
        db: Database,
        audit: AuditLog,
        inbox: InboxService,
        terms: TermStore,
        *,
        get: Callable[[Session, str], Meeting],
        lock: threading.Lock,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._db = db
        self._audit = audit
        self._inbox = inbox
        self._terms = terms
        self._get = get
        self._lock = lock
        self._clock = clock
        #: Whether any Model is connected, how to ask it, and the owner's time zone.
        self.ready: Callable[[], bool] = lambda: False
        self.ask: Mind | None = None
        self.zone: Callable[[], ZoneInfo] = lambda: ZoneInfo("UTC")
        #: Called with the meeting that was just approved, in the same transaction.
        self.on_approved: Callable[[Session, Meeting], None] = lambda _s, _r: None

    # -------------------------------------------------------------------------- starting
    @staticmethod
    def renamed(session: Session, row: Meeting) -> None:
        """A voice has another name now: answers that knew the old one are of no use, and a
        draft may name the wrong person."""
        if row.status == "text":
            session.execute(delete(MeetingStep).where(MeetingStep.meeting_id == row.id))
        else:
            row.review_stale = True

    def dated(self, session: Session, row: Meeting, before: datetime) -> None:
        """The meeting was held on another day: "thứ sáu" is another date now."""
        zone = self.zone()
        if row.started_at.astimezone(zone).date() != before.astimezone(zone).date():
            self.renamed(session, row)

    def plan(self, session: Session, row: Meeting) -> None:
        """The words are ready: queue the reading, forgetting an older draft."""
        self.forget(session, row.id)
        row.wait_until = row.wait_reason = None
        row.review_stale = False
        if not self.ready():
            row.status, row.review_error = "text", "no_model"
            return
        lengths = [
            len(text)
            for text in session.scalars(
                select(MeetingLine.text)
                .where(MeetingLine.meeting_id == row.id)
                .order_by(MeetingLine.start_ms, MeetingLine.id)
            )
        ]
        for kind in digest.WINDOWS:
            for first, end in digest.windows(kind, lengths):
                step = MeetingStep(meeting_id=row.id, kind=kind, first=first, end=end)
                session.add(step)
        row.status, row.review_error = "reading", None

    @staticmethod
    def forget(session: Session, meeting_id: str) -> None:
        """Remove the draft and everything asked for it."""
        for table in (MeetingStep, MeetingNote, MeetingTask):
            session.execute(delete(table).where(table.meeting_id == meeting_id))

    def start(self, meeting_id: str, *, actor: str) -> None:
        """The owner asks for a draft: the first one, a new one, or to go on after a stop."""
        if not self.ready():
            raise ConflictError("no Model is connected", reason="no_model")
        with self._lock, self._db.session() as session:
            row = self._get(session, meeting_id)
            if row.status not in ("text", "draft"):
                raise ConflictError("this meeting cannot be read now", status=row.status)
            mine = MeetingStep.meeting_id == meeting_id
            left = session.scalar(select(func.count()).select_from(MeetingStep).where(mine))
            if row.status == "text" and left:  # it was stopped half way: answers stay
                session.execute(
                    update(MeetingStep)
                    .where(mine, MeetingStep.state != "done")
                    .values(state="waiting", attempts=0, waits=0)
                )
                row.status, row.review_error = "reading", None
                row.wait_until = row.wait_reason = None
            else:
                self.plan(session, row)
            row.updated_at = self._clock()
        self._audit.record("meeting.read", "success", actor=actor, target=meeting_id)

    # ------------------------------------------------------------------------- the worker
    async def step(self) -> bool:
        """One request. False when nothing can be done now."""
        ask = self.ask
        if ask is None:
            return False
        job = await asyncio.to_thread(self._next)
        if job is None:
            return False
        try:
            answer = await ask(digest.SYSTEM, job.prompt, job.schema)
        except ThinkError as exc:
            await asyncio.to_thread(self._not_answered, job, exc.reason)
            return True
        try:
            await asyncio.to_thread(self._answered, job, answer)
        except Exception:  # an answer nobody thought of never holds up the other meetings
            logger.exception("the answer about a meeting could not be used")
            await asyncio.to_thread(self._spoilt, job)
        return True

    def _next(self) -> _Job | None:
        job, failed = self._pick()
        if failed is not None:
            self._stop(failed, "bad_answer")
        return job

    def _pick(self) -> tuple[_Job | None, str | None]:
        """The next request, or the meeting of which nothing at all could be read."""
        live = select(Project.id).where(Project.deleted_at.is_(None))
        with self._lock, self._db.session() as session:
            row = session.scalars(
                select(Meeting)
                .where(
                    Meeting.status == "reading",
                    Meeting.deleted_at.is_(None),
                    or_(Meeting.project_id.is_(None), Meeting.project_id.in_(live)),
                    or_(Meeting.wait_until.is_(None), Meeting.wait_until <= self._clock()),
                )
                .order_by(Meeting.started_at, Meeting.id)
                .limit(1)
            ).first()
            if row is None:
                return None, None
            row.wait_until = row.wait_reason = None
            step = session.scalars(
                select(MeetingStep)
                .where(MeetingStep.meeting_id == row.id, MeetingStep.state == "waiting")
                .order_by(MeetingStep.id)
                .limit(1)
            ).first()
            if step is None:  # every part has its answer: the whole comes last
                read = select(MeetingStep.id).where(
                    MeetingStep.meeting_id == row.id, MeetingStep.state == "done"
                )
                if session.scalars(read.limit(1)).first() is None:
                    return None, row.id
                step = MeetingStep(meeting_id=row.id, kind="whole", first=0, end=0)
                session.add(step)
                session.flush()
            spoken, lines = self._spoken(session, row.id)
            people = self._people(session, row)
            if step.kind != "whole":
                labels = [f"{m.name} ({m.role})" if m.role else m.name for m in people]
                step.people = json.dumps(
                    [[m.id, label] for m, label in zip(people, labels, strict=True)],
                    ensure_ascii=False,
                )
                end = min(step.end, len(spoken))
                marks = self._marks(row, lines)
                prompt = digest.part_prompt(step.kind, spoken, step.first, end, labels, marks)
                return _Job(step.id, row.id, prompt, digest.FORMS[step.kind]), None
            found = self._found(session, row.id, spoken, people)
            names = [m.name for m in people]
            prompt = digest.whole_prompt(found.points, found.tasks, names)
            return _Job(step.id, row.id, prompt, digest.FORMS["whole"]), None

    @staticmethod
    def _spoken(session: Session, meeting_id: str) -> tuple[list[digest.Spoken], list[MeetingLine]]:
        """The lines, each with the name of who said it."""
        names = {}
        for v in session.scalars(select(MeetingVoice).where(MeetingVoice.meeting_id == meeting_id)):
            names[v.id] = v.name or (f"Khách {v.number}" if v.state == "guest" else "Chưa rõ ai")
        lines = list(
            session.scalars(
                select(MeetingLine)
                .where(MeetingLine.meeting_id == meeting_id)
                .order_by(MeetingLine.start_ms, MeetingLine.id)
            )
        )
        return [
            digest.Spoken(names.get(n.voice_id or 0, "Chưa rõ ai"), n.text) for n in lines
        ], lines

    @staticmethod
    def _marks(row: Meeting, lines: Sequence[MeetingLine]) -> list[tuple[int, str]]:
        """The moments marked while recording, each at the line that was spoken then or had
        just been spoken."""
        starts = [n.start_ms for n in lines]
        found = []
        for mark in json.loads(row.marks):
            k = bisect_right(starts, mark["at_ms"]) - 1
            if k >= 0:
                found.append((k, str(mark["kind"])))
        return found

    @staticmethod
    def _people(session: Session, row: Meeting) -> list[MeetingMember]:
        """Who can be given a task by the words: those who took part, then the project's
        members. Never anybody else of the directory: another project's people stay there."""
        here = session.scalars(
            select(MeetingMember)
            .join(MeetingAttendee, MeetingAttendee.member_id == MeetingMember.id)
            .where(MeetingAttendee.meeting_id == row.id)
            .order_by(MeetingAttendee.id)
        )
        people = {m.id: m for m in here}
        if row.project_id is not None:
            for m in session.scalars(
                select(MeetingMember)
                .join(MeetingMemberProject, MeetingMemberProject.member_id == MeetingMember.id)
                .where(MeetingMemberProject.project_id == row.project_id)
                .order_by(MeetingMember.name, MeetingMember.id)
            ):
                people.setdefault(m.id, m)
        return list(people.values())

    @staticmethod
    def _found(
        session: Session,
        meeting_id: str,
        spoken: Sequence[digest.Spoken],
        people: Sequence[MeetingMember],
    ) -> digest.Found:
        """Everything the parts brought, in the order it was said."""
        out = digest.Found()
        now = {m.id: n for n, m in enumerate(people, 1)}
        for step in session.scalars(
            select(MeetingStep)
            .where(
                MeetingStep.meeting_id == meeting_id,
                MeetingStep.state == "done",
                MeetingStep.kind != "whole",
            )
            .order_by(MeetingStep.first)
        ):
            asked = json.loads(step.people)
            part = digest.read_part(
                step.kind, step.answer or "", spoken, step.first, step.end, [n for _, n in asked]
            )
            # Someone may have joined or left the meeting since the numbers were given.
            out.tasks += [
                replace(t, who=now.get(asked[t.who - 1][0])) if t.who else t for t in part.tasks
            ]
            out.points += part.points
        out.tasks = out.tasks[:MAX_TASKS]
        return out

    def _not_answered(self, job: _Job, reason: str) -> None:
        if reason == "refused":  # the same request would be refused again
            self._answered(job, "")
            return
        if reason != "wait":
            self._stop(job.meeting_id, "no_model")
            return
        with self._lock, self._db.session() as session:
            step = session.get(MeetingStep, job.step_id)
            row = session.get(Meeting, job.meeting_id)
            if step is None or row is None or row.status != "reading":
                return
            step.waits += 1
            waits = step.waits
            row.wait_reason = "model"
            row.wait_until = self._clock() + PAUSES[min(waits, len(PAUSES)) - 1]
        if waits > MAX_WAITS:
            self._stop(job.meeting_id, "model_down")

    def _answered(self, job: _Job, answer: str) -> None:
        failed = title = None
        with self._lock, self._db.session() as session:
            step = session.get(MeetingStep, job.step_id)
            row = session.get(Meeting, job.meeting_id)
            if step is None or row is None or row.status != "reading":
                return  # the meeting was removed, or it is read anew
            spoken, lines = self._spoken(session, row.id)
            people = self._people(session, row)
            strict = step.attempts < MAX_BAD - 1  # the last try takes words without accents too
            try:
                if step.kind != "whole":
                    asked = [name for _, name in json.loads(step.people)]
                    part = digest.read_part(step.kind, answer, spoken, step.first, step.end, asked)
                    if strict:
                        said = [n.text for n in spoken[step.first : step.end]]
                        digest.check_accents(
                            [*(t.text for t in part.tasks), *(p.text for p in part.points)], said
                        )
                    step.state, step.answer = "done", answer
                else:
                    self._write(session, row, answer, spoken, lines, people, strict)
                    title = row.title
            except digest.BadAnswerError as exc:
                step.attempts += 1
                logger.warning("a bad answer about a meeting", extra={"error": str(exc)})
                if step.attempts >= MAX_BAD:
                    step.state = "failed"
                    failed = "bad_answer" if step.kind == "whole" else None
        if failed:
            self._stop(job.meeting_id, failed)
        elif title is not None:
            self._inbox.add(
                InboxKind.SYSTEM,
                "Nội dung cuộc họp chờ duyệt",
                f"Eve đã rút tóm tắt, quyết định, việc cần làm của cuộc họp “{title}”. Mở cuộc "
                "họp để xem lại rồi duyệt.",
                source_ref=f"meeting:{job.meeting_id}",
            )

    def _spoilt(self, job: _Job) -> None:
        """Count a try that ended in a fault of ours; after a few the owner is told."""
        with self._lock, self._db.session() as session:
            step = session.get(MeetingStep, job.step_id)
            if step is None:
                return
            step.attempts += 1
            if step.attempts < MAX_BAD:
                return
            step.state = "failed"
        self._stop(job.meeting_id, "bad_answer")

    def _stop(self, meeting_id: str, code: str) -> None:
        """Back to the words alone, with the reason; the owner starts it again."""
        with self._lock, self._db.session() as session:
            row = session.get(Meeting, meeting_id)
            if row is None or row.status != "reading":
                return
            row.status, row.review_error = "text", code
            row.wait_until = row.wait_reason = None
            row.updated_at = self._clock()
            title = row.title
        self._inbox.add(
            InboxKind.SYSTEM,
            "Chưa rút được nội dung cuộc họp",
            f"Lời họp của “{title}” vẫn còn đủ. Mở cuộc họp để xem lý do và làm lại.",
            level=Level.WARNING,
            source_ref=f"meeting:{meeting_id}",
        )

    # --------------------------------------------------------------------- the draft
    def _write(
        self,
        session: Session,
        row: Meeting,
        answer: str,
        spoken: Sequence[digest.Spoken],
        lines: Sequence[MeetingLine],
        people: Sequence[MeetingMember],
        strict: bool,
    ) -> None:
        found = self._found(session, row.id, spoken, people)
        whole = digest.read_whole(answer, found.points, found.tasks)
        if strict:
            digest.check_accents(
                [text for text, _ in whole.summary], [p.text for p in found.points]
            )

        def ids(cited: Iterable[int]) -> str:
            return json.dumps([lines[k].id for k in sorted(set(cited))[: digest.MAX_CITED]])

        texts: dict[str, list[tuple[str, str]]] = {kind: [] for kind in KINDS}
        for text, based in whole.summary:
            texts["summary"].append((text, ids(n for k in based for n in found.points[k].lines)))
        joined = {k: group for group in whole.same_points for k in group}
        for k, point in enumerate(found.points):
            group = joined.get(k, (k,))
            if point.kind in texts and k == group[-1]:  # said again: the last words count
                cited = ids(n for i in group for n in found.points[i].lines)
                texts[point.kind].append((point.text, cited))
        for kind, items in texts.items():
            session.add_all(
                MeetingNote(meeting_id=row.id, kind=kind, position=k, text=text, lines=cited)
                for k, (text, cited) in enumerate(items[:MAX_NOTES])
            )
        self._write_tasks(session, row, found.tasks, whole.same_tasks, people, ids)
        # What could not be read stays and names the gap; the rest was only for the draft.
        session.execute(
            delete(MeetingStep).where(
                MeetingStep.meeting_id == row.id,
                or_(MeetingStep.state != "failed", MeetingStep.kind == "whole"),
            )
        )
        now = self._clock()
        row.status, row.review_error, row.review_at = "draft", None, now
        row.updated_at = now

    def _write_tasks(
        self,
        session: Session,
        row: Meeting,
        tasks: Sequence[digest.FoundTask],
        same: Sequence[tuple[int, ...]],
        people: Sequence[MeetingMember],
        ids: Callable[[Iterable[int]], str],
    ) -> None:
        day = row.started_at.astimezone(self.zone()).date()
        dates = [digest.due_dates(t.said, day) for t in tasks]

        def others(members: Iterable[int]) -> list[str]:
            """The dates to choose from, when what was said does not agree."""
            members = list(members)
            named = sorted({d for i in members for d in dates[i]})
            said = [words for i in members for words in tasks[i].said]
            if len(named) == 1 and digest.left_open(said, day, named):
                return [named[0].isoformat()]
            return _iso(named)

        groups = {k: group for group in same for k in group}
        order: list[tuple[int, int | None, list[str]]] = []
        for k in range(len(tasks)):
            group = groups.get(k)
            if group is None:
                order.append((k, None, others([k])))
            elif k == group[0]:
                # The one that says most comes first; the others stay below it, not ticked.
                best = max(group, key=lambda i: (tasks[i].who is not None, len(dates[i]) > 0))
                order.append((best, None, others(group)))
                order += [(i, best, others([i])) for i in group if i != best]
        rows: dict[int, MeetingTask] = {}
        for position, (k, main, other) in enumerate(order):
            task = tasks[k]
            person = people[task.who - 1] if task.who else None
            said = task.said
            if main is None and k in groups:  # the dates to choose from may be the others'
                said = tuple(dict.fromkeys(w for i in groups[k] for w in tasks[i].said))
            made = MeetingTask(
                meeting_id=row.id,
                position=position,
                text=task.text,
                member_id=person.id if person else None,
                name=person.name if person else "",
                due=dates[k][0].isoformat() if dates[k] and not other else None,
                due_said=" / ".join(said)[:SAID],
                due_other=json.dumps(other),
                lines=ids(task.lines),
                minor=task.minor,
                chosen=main is None and not task.minor,
                same_as=rows[main].id if main is not None else None,
            )
            session.add(made)
            session.flush()
            rows[k] = made

    # -------------------------------------------------------------------------- reading
    @staticmethod
    def progress(session: Session, meeting_ids: Iterable[str]) -> dict[str, tuple[int, int]]:
        """``(done, all)`` requests of the meetings that are being read."""
        counts: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
        for mid, state, whole, n in session.execute(
            select(
                MeetingStep.meeting_id, MeetingStep.state, MeetingStep.kind == "whole", func.count()
            )
            .where(MeetingStep.meeting_id.in_(list(meeting_ids)))
            .group_by(MeetingStep.meeting_id, MeetingStep.state, MeetingStep.kind == "whole")
        ):
            counts[mid][0] += n if state != "waiting" else 0
            counts[mid][1] += n
            counts[mid][2] += n if whole else 0
        # The last request is known before its row is.
        return {mid: (done, total + (not last)) for mid, (done, total, last) in counts.items()}

    @staticmethod
    def given(session: Session, meeting_ids: Iterable[str]) -> dict[str, int]:
        """How many tasks each meeting put on the board."""
        rows = session.execute(
            select(MeetingTask.meeting_id, func.count())
            .where(
                MeetingTask.meeting_id.in_(list(meeting_ids)),
                MeetingTask.card_id.is_not(None),
                MeetingTask.dropped.is_(False),
            )
            .group_by(MeetingTask.meeting_id)
        )
        return {row[0]: row[1] for row in rows}

    def view(self, meeting_id: str) -> ReviewView:
        """The draft."""
        with self._db.session() as session:
            row = self._get(session, meeting_id)
            if row.status not in ("draft", "approved"):
                raise ConflictError("this meeting has no draft yet", status=row.status)
            notes = session.scalars(
                select(MeetingNote)
                .where(MeetingNote.meeting_id == meeting_id)
                .order_by(MeetingNote.kind, MeetingNote.position, MeetingNote.id)
            )
            tasks = session.scalars(
                select(MeetingTask)
                .where(MeetingTask.meeting_id == meeting_id, MeetingTask.dropped.is_(False))
                .order_by(MeetingTask.position, MeetingTask.id)
            )
            return ReviewView(
                notes=[self._note_view(n) for n in notes],
                tasks=[self._task_view(t) for t in tasks],
                missing=self._missing(session, meeting_id),
                unheard=unheard(session, meeting_id),
                stale=row.review_stale,
                place=self._place(session, row),
                approved_at=row.approved_at,
            )

    @staticmethod
    def _missing(session: Session, meeting_id: str) -> list[list[int]]:
        steps = session.scalars(
            select(MeetingStep)
            .where(MeetingStep.meeting_id == meeting_id, MeetingStep.state == "failed")
            .order_by(MeetingStep.first)
        ).all()
        if not steps:
            return []
        times = session.execute(
            select(MeetingLine.start_ms, MeetingLine.end_ms)
            .where(MeetingLine.meeting_id == meeting_id)
            .order_by(MeetingLine.start_ms, MeetingLine.id)
        ).all()
        gaps: list[list[int]] = []
        for step in steps:
            if not 0 < step.end <= len(times):
                continue
            start, end = times[step.first][0], times[step.end - 1][1]
            if gaps and start <= gaps[-1][1]:  # asked for tasks and for points: one gap
                gaps[-1][1] = max(gaps[-1][1], end)
            else:
                gaps.append([start, end])
        return gaps

    @staticmethod
    def _note_view(row: MeetingNote) -> NoteView:
        return NoteView(row.id, row.kind, row.text, json.loads(row.lines), row.edited)

    @staticmethod
    def _task_view(row: MeetingTask) -> TaskView:
        return TaskView(
            id=row.id,
            text=row.text,
            member_id=row.member_id,
            name=row.name,
            due=row.due,
            due_said=row.due_said,
            due_other=json.loads(row.due_other),
            lines=json.loads(row.lines),
            chosen=row.chosen,
            minor=row.minor,
            same_as=row.same_as,
            by_hand=row.by_hand,
            card_id=row.card_id,
        )

    def _place(self, session: Session, row: Meeting) -> PlaceHint | None:
        """The one project a common meeting looks like, by its people and its terms."""
        if row.project_id is not None or row.place_ok or row.status != "draft":
            return None
        here = {
            mid
            for mid in session.scalars(
                select(MeetingAttendee.member_id).where(MeetingAttendee.meeting_id == row.id)
            )
            if mid is not None
        }
        live = select(Project.id).where(Project.deleted_at.is_(None))
        people: dict[str, int] = defaultdict(int)
        for project_id, member_id in session.execute(
            select(MeetingMemberProject.project_id, MeetingMemberProject.member_id).where(
                MeetingMemberProject.project_id.in_(live)
            )
        ):
            people[project_id] += member_id in here
        words = " ".join(
            session.scalars(select(MeetingLine.text).where(MeetingLine.meeting_id == row.id))
        ).casefold()
        terms: dict[str, int] = defaultdict(int)
        for term in self._terms.all():
            if term.project_id is not None:
                terms[term.project_id] += term.word.casefold() in words
        hints = sorted(
            (
                PlaceHint(pid, people.get(pid, 0), terms.get(pid, 0))
                for pid in people.keys() | terms.keys()
                if terms.get(pid, 0) >= _SUGGEST_TERMS
                or (people.get(pid, 0) >= _SUGGEST_PEOPLE and people[pid] * 2 >= len(here))
            ),
            key=lambda h: (h.terms, h.people),
            reverse=True,
        )
        if not hints or (
            len(hints) > 1
            and (hints[0].terms, hints[0].people) == (hints[1].terms, hints[1].people)
        ):
            return None  # two projects look alike: a guess would be a coin toss
        return hints[0]

    # ------------------------------------------------------------------------- changing
    def _draft(self, session: Session, meeting_id: str) -> Meeting:
        row = self._get(session, meeting_id)
        if row.status != "draft":
            raise ConflictError("this meeting has no open draft", status=row.status)
        row.updated_at = self._clock()
        return row

    def set_notes(
        self,
        meeting_id: str,
        kind: str,
        texts: Sequence[str],
        *,
        before: Sequence[str] | None = None,
        actor: str,
    ) -> list[NoteView]:
        """Write one block anew, line by line. A line that is still about the same as before
        keeps the place in the meeting it stands on. ``before``: the lines the page showed."""
        if kind not in KINDS:
            raise InvalidReviewError("unknown block", field="kind")
        wanted = [t for t in (clean(text) for text in texts) if t]
        if len(wanted) > MAX_NOTES or any(len(t) > digest.MAX_NOTE for t in wanted):
            raise InvalidReviewError("too much text", field="text", limit=digest.MAX_NOTE)
        with self._lock, self._db.session() as session:
            row = self._get(session, meeting_id)
            if row.status not in ("draft", "approved"):
                raise ConflictError("this meeting has no draft yet", status=row.status)
            row.updated_at = self._clock()
            old = list(
                session.scalars(
                    select(MeetingNote)
                    .where(MeetingNote.meeting_id == meeting_id, MeetingNote.kind == kind)
                    .order_by(MeetingNote.position, MeetingNote.id)
                )
            )
            if before is not None and list(before) != [note.text for note in old]:
                raise ConflictError("the block was changed", reason="changed_meanwhile")
            pairs = sorted(
                (
                    (score, n, o)
                    for n, text in enumerate(wanted)
                    for o, note in enumerate(old)
                    if (score := SequenceMatcher(None, text, note.text).ratio()) >= _ALIKE
                ),
                key=lambda p: (-p[0], abs(p[1] - p[2])),
            )
            of: dict[int, int] = {}
            for _, n, o in pairs:
                if n not in of and o not in of.values():
                    of[n] = o
            made = []
            for n, text in enumerate(wanted):
                note = old[of[n]] if n in of else None
                made.append(
                    MeetingNote(
                        meeting_id=meeting_id,
                        kind=kind,
                        position=n,
                        text=text,
                        lines=note.lines if note else "[]",
                        edited=note is None or note.edited or note.text != text,
                    )
                )
            for note in old:
                session.delete(note)
            session.add_all(made)
            session.flush()
            views = [self._note_view(n) for n in made]
        self._audit.record(
            "meeting.review_edit", "success", actor=actor, target=meeting_id,
            details={"block": kind},
        )  # fmt: skip
        return views

    def add_task(self, meeting_id: str, text: str) -> TaskView:
        """A task the owner adds by hand."""
        with self._lock, self._db.session() as session:
            self._draft(session, meeting_id)
            mine = MeetingTask.meeting_id == meeting_id
            count, last = session.execute(
                select(func.count(), func.max(MeetingTask.position)).where(mine)
            ).one()
            if count >= MAX_TASKS:
                raise InvalidReviewError(f"at most {MAX_TASKS} tasks", field="limit")
            row = MeetingTask(
                meeting_id=meeting_id,
                position=(last or 0) + 1,
                text=self._task_text(text),
                chosen=True,
                by_hand=True,
            )
            session.add(row)
            session.flush()
            return self._task_view(row)

    @staticmethod
    def _task_text(text: str) -> str:
        text = clean(text)
        if not text or len(text) > digest.MAX_TEXT:
            raise InvalidReviewError("a task needs words", field="text", limit=digest.MAX_TEXT)
        return text

    @staticmethod
    def _task(session: Session, meeting_id: str, task_id: int) -> MeetingTask:
        row = session.get(MeetingTask, task_id)
        if row is None or row.meeting_id != meeting_id:
            raise NotFoundError("task not found")
        return row

    def patch_task(self, meeting_id: str, task_id: int, changes: dict[str, Any]) -> TaskView:
        """Change ``text``, ``member_id``, ``due`` or ``chosen``; what is not named stays.
        ``dropped`` takes the task out of the draft, or puts it back where it was."""
        with self._lock, self._db.session() as session:
            self._draft(session, meeting_id)
            row = self._task(session, meeting_id, task_id)
            if "text" in changes:
                row.text = self._task_text(str(changes["text"] or ""))
            if "member_id" in changes:
                member = None
                if changes["member_id"] is not None:
                    member = session.get(MeetingMember, changes["member_id"])
                    if member is None:
                        raise NotFoundError("member not found")
                row.member_id = member.id if member else None
                row.name = member.name if member else ""
            if "due" in changes:
                row.due = _day(changes["due"])
                row.due_other = "[]"  # the owner settled it
            if changes.get("chosen") is not None:
                row.chosen = bool(changes["chosen"])
            if changes.get("dropped") is not None:
                row.dropped = bool(changes["dropped"])
            session.flush()
            return self._task_view(row)

    # ------------------------------------------------------------------------ approving
    def approve(self, meeting_id: str, *, seen: Seen | None = None, actor: str) -> None:
        """The draft is right: every chosen task becomes a card. Once only: a second call
        finds the meeting approved and changes nothing. ``seen``: what the page showed."""
        with self._lock, self._db.session() as session:
            row = self._get(session, meeting_id)
            if row.status == "approved":
                return
            row = self._draft(session, meeting_id)
            if seen is not None and seen != self._seen(session, meeting_id):
                raise ConflictError("the draft was changed", reason="changed_meanwhile")
            tasks = list(
                session.scalars(
                    select(MeetingTask)
                    .where(
                        MeetingTask.meeting_id == meeting_id,
                        MeetingTask.chosen.is_(True),
                        MeetingTask.dropped.is_(False),
                    )
                    .order_by(MeetingTask.position, MeetingTask.id)
                )
            )
            open_tasks = [t.id for t in tasks if t.member_id is None]
            if open_tasks:
                raise ConflictError(
                    "some tasks have no person", reason="no_person", tasks=open_tasks
                )
            quotes = self._quotes(session, meeting_id)
            for task in tasks:
                card = add_card(
                    session,
                    task.text,
                    description=self._about(row, task, quotes),
                    column=Column.TODO,
                    due_at=datetime.combine(date.fromisoformat(task.due), time(0), UTC)
                    if task.due
                    else None,
                    due_all_day=True,
                    source="meeting",
                    project_id=row.project_id,
                )
                card.meeting_id = row.id
                card.member_id, card.member_name = task.member_id, task.name
                task.card_id = card.id
            now = self._clock()
            row.status, row.approved_at, row.approved_by = "approved", now, actor[:64]
            row.review_stale = False  # from here on it means: changed after the approval
            self.on_approved(session, row)
            row.updated_at = now
            count = len(tasks)
        self._audit.record(
            "meeting.approve", "success", actor=actor, target=meeting_id, details={"tasks": count}
        )

    @staticmethod
    def _seen(session: Session, meeting_id: str) -> Seen:
        """What the owner approves, the way :attr:`Seen` names it."""
        notes: dict[str, list[str]] = {}
        for note in session.scalars(
            select(MeetingNote)
            .where(MeetingNote.meeting_id == meeting_id)
            .order_by(MeetingNote.position, MeetingNote.id)
        ):
            notes.setdefault(note.kind, []).append(note.text)
        tasks = session.scalars(
            select(MeetingTask).where(
                MeetingTask.meeting_id == meeting_id, MeetingTask.dropped.is_(False)
            )
        )
        return Seen(notes, {t.id: (t.text, t.member_id, t.due, t.chosen) for t in tasks})

    def _quotes(self, session: Session, meeting_id: str) -> dict[int, str]:
        spoken, lines = self._spoken(session, meeting_id)
        return {
            line.id: f"{line.start_ms // 60_000:02d}:{line.start_ms // 1000 % 60:02d} "
            f"{said.who}: {line.text[:500]}"
            for said, line in zip(spoken, lines, strict=True)
        }

    def _about(self, row: Meeting, task: MeetingTask, quotes: dict[int, str]) -> str:
        """Where the task comes from, for whoever opens the card."""
        day = row.started_at.astimezone(self.zone()).strftime("%d/%m/%Y")
        said = [quotes[n] for n in json.loads(task.lines) if n in quotes]
        title = plain(row.title)
        parts = [f"Từ cuộc họp “{title}” ngày {day}.", *(f"> {plain(q)}" for q in said[:3])]
        return "\n\n".join(parts)

    # ------------------------------------------------------------------- when things change
    @staticmethod
    def follow(session: Session, meeting_id: str, project_id: str | None) -> None:
        """The meeting moved: the tasks it gave go with it."""
        session.execute(
            update(KanbanCard)
            .where(KanbanCard.meeting_id == meeting_id)
            .values(project_id=project_id, version=KanbanCard.version + 1)
        )

    @staticmethod
    def let_go(session: Session, meeting_id: str) -> None:
        """The meeting is removed for good: its tasks stay, without the way back."""
        session.execute(
            update(KanbanCard).where(KanbanCard.meeting_id == meeting_id).values(meeting_id=None)
        )
