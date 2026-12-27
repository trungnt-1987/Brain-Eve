# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The words of a meeting: hearing the sound in stretches, voices, lines (v0.1.30).

The queue is the table ``meeting_chunks``, one row per request to the listening service, so a
restarted server goes on with the first row that has no answer yet and a stretch is never sent
twice. A stretch in which nothing was heard for a while is heard again on its own, because the
trial with a real meeting showed that such a silence can hold a sentence.

A meeting is ``listening`` until every row has an answer, then ``voices`` while someone has to
say who is who, then ``text``, and :mod:`eve.meetings.review` goes on from there. When it has to
wait (no free requests left today, Google does not answer) it keeps its place and says until
when. What only the owner can settle (no key, a refused key) puts it back to ``saved`` with the
reason; what was heard already is kept.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Protocol

from sqlalchemy import ColumnElement, delete, func, or_, select, update
from sqlalchemy.orm import Session

from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.jobs.inbox import InboxKind, InboxService, Level
from eve.meetings import audio, speech
from eve.meetings.models import (
    Meeting,
    MeetingAttendee,
    MeetingChunk,
    MeetingLine,
    MeetingMember,
    MeetingMemberProject,
    MeetingVoice,
)
from eve.meetings.review import unheard
from eve.meetings.terms import TermStore
from eve.projects.models import Project
from eve.security.audit import AuditLog

if TYPE_CHECKING:
    from eve.meetings.listen import Heard, ListenError

logger = logging.getLogger("eve.meetings")

#: One request holds at most this much sound; neighbours share a minute to know the voices.
STRETCH_MS = 12 * 60 * 1000
OVERLAP_MS = 60 * 1000
#: Silences heard again: at most this many in one meeting, and at most this deep.
MAX_AGAIN = 40
_DEEPER_MS = 60_000
#: Waits after the service did not answer; then the stretch is given up and named.
PAUSES = tuple(timedelta(minutes=m) for m in (1, 5, 15, 60, 180))
#: A shorter wait for free requests is the limit per minute, not that of the day.
_SOON = timedelta(minutes=30)
MAX_LINE = 5000
#: Someone who spoke for less than this in the whole meeting need not be named.
BRIEF_MS = 10_000
#: Reasons only the owner can settle.
_OWNER = ("no_key", "key_refused", "no_model")
#: The meeting has words; from "text" on every voice has its name.
NAMED = ("text", "reading", "draft", "approved")
#: The voice nobody can name, and someone who is not in the directory.
DECIDED = ("member", "guest", "unknown")


class InvalidWordsError(EveError):
    """A line or a voice cannot be changed this way. ``field`` names what is wrong."""

    status_code = 422
    code = "invalid_words"


class Ear(Protocol):
    """What :class:`eve.meetings.listen.Listener` does."""

    async def hear(self, mp3: bytes, offset: int, length: int, words: list[str]) -> Heard:
        """Hear one stretch."""


@dataclass(frozen=True)
class Progress:
    """How far the listening is."""

    done: int
    total: int
    #: Silences are being heard again.
    checking: bool


@dataclass(frozen=True)
class LineView:
    """One line."""

    id: int
    start_ms: int
    end_ms: int
    #: Number of the voice, None when nobody knows who spoke.
    voice: int | None
    text: str
    edited: bool


@dataclass(frozen=True)
class VoiceView:
    """One voice and who it is."""

    number: int
    #: "" while undecided, else member, guest or unknown.
    state: str
    member_id: str | None
    name: str
    guess_member_id: str | None
    guess_answered: int
    guess_introduced: bool
    #: Another voice this one may be.
    alike: int | None
    turns: int
    talk_ms: int
    #: A line to recognise the voice by.
    sample: int | None


@dataclass(frozen=True)
class WordsView:
    """Everything said in a meeting."""

    voices: list[VoiceView]
    lines: list[LineView]
    #: Stretches the service would not hear, ``[start, end]`` in ms.
    missing: list[list[int]]


@dataclass(frozen=True)
class _Task:
    meeting_id: str
    chunk_id: int
    start: int
    end: int
    size: int
    key: str
    words: list[str] = field(default_factory=list)


def stretches(duration: int) -> list[tuple[int, int, int, int]]:
    """``(start, end, keep_start, keep_end)`` of the requests for a sound of ``duration`` ms.

    All about as long as each other: a short rest at the end would have too little speech to
    tell the voices apart.
    """
    if duration <= STRETCH_MS + 2 * OVERLAP_MS:
        return [(0, duration, 0, duration)]
    count = -(-(duration - OVERLAP_MS) // (STRETCH_MS - OVERLAP_MS))
    step = (duration - OVERLAP_MS) / count
    out = []
    for k in range(count):
        start, end = round(k * step), min(duration, round((k + 1) * step) + OVERLAP_MS)
        keep_start = 0 if k == 0 else start + OVERLAP_MS // 2
        keep_end = duration if k == count - 1 else end - OVERLAP_MS // 2
        out.append((start, end, keep_start, keep_end))
    return out


class Transcripts:
    """The words of the meetings of one Brain."""

    def __init__(
        self,
        db: Database,
        audit: AuditLog,
        inbox: InboxService,
        terms: TermStore,
        *,
        get: Callable[[Session, str], Meeting],
        key: Callable[[Meeting], str],
        read: Callable[[str, str, int, int], Iterator[bytes]],
        lock: threading.Lock,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._db = db
        self._audit = audit
        self._inbox = inbox
        self._terms = terms
        self._get = get
        self._key = key
        self._read = read
        self._lock = lock
        self._clock = clock
        #: Whether a key for the listening service is connected.
        self.ready: Callable[[], bool] = lambda: False
        #: Whether one of the keys has requests left now.
        self.free: Callable[[], bool] = lambda: False
        #: Every voice has its name; one of them got another name after that; the words are
        #: removed. In the transaction that does it.
        self.on_text: Callable[[Session, Meeting], None] = lambda *_: None
        self.on_renamed: Callable[[Session, Meeting], None] = lambda *_: None
        self.on_forget: Callable[[Session, str], None] = lambda *_: None
        #: Counts the tokens of one request.
        self.count: Callable[[str, int, int], None] = lambda *_: None

    # -------------------------------------------------------------------------- starting
    def plan(self, session: Session, row: Meeting) -> None:
        """Queue the whole sound, forgetting what was heard before."""
        self.forget(session, row.id)
        if not self.ready():
            row.status, row.words_error = "saved", "no_key"
            return
        for start, end, keep_start, keep_end in stretches(row.duration_ms):
            session.add(
                MeetingChunk(
                    meeting_id=row.id, depth=0, start_ms=start, end_ms=end,
                    keep_start_ms=keep_start, keep_end_ms=keep_end, state="waiting",
                )
            )  # fmt: skip
        self._go(row)

    def forget(self, session: Session, meeting_id: str) -> None:
        """Remove every word of a meeting."""
        self.on_forget(session, meeting_id)
        for table in (MeetingLine, MeetingVoice, MeetingChunk):
            session.execute(delete(table).where(table.meeting_id == meeting_id))

    @staticmethod
    def _go(row: Meeting) -> None:
        row.status = "listening"
        row.words_error = row.wait_reason = row.wait_until = None

    def listen(self, meeting_id: str, *, missing: bool, actor: str) -> None:
        """The owner asks for the words: the first time, once more, or only what is missing."""
        if not self.ready():
            raise ConflictError("no Gemini key is connected", reason="no_key")
        with self._lock, self._db.session() as session:
            row = self._get(session, meeting_id)
            # Not once it is approved: its tasks were given from these words.
            if row.status not in ("saved", "voices", "text", "draft") or row.audio_bytes == 0:
                raise ConflictError("this meeting cannot be heard now", status=row.status)
            mine = MeetingChunk.meeting_id == meeting_id
            open_rows = session.scalar(select(func.count()).select_from(MeetingChunk).where(mine))
            if missing:
                changed = session.execute(
                    update(MeetingChunk)
                    .where(mine, MeetingChunk.state == "failed")
                    .values(state="waiting", attempts=0, error=None)
                )
                if not changed.rowcount:  # type: ignore[attr-defined]
                    raise ConflictError("nothing is missing")
                self.on_forget(session, meeting_id)  # a draft without them is out of date
                self._go(row)
            elif row.status == "saved" and open_rows:
                # It was stopped half way, or nobody answered: what was heard stays.
                session.execute(
                    update(MeetingChunk)
                    .where(mine, MeetingChunk.state == "failed")
                    .values(state="waiting", attempts=0, error=None)
                )
                self._go(row)
            else:
                self.plan(session, row)
            row.updated_at = self._clock()
        self._audit.record(
            "meeting.listen", "success", actor=actor, target=meeting_id,
            details={"missing": missing},
        )  # fmt: skip

    # ------------------------------------------------------------------------- the worker
    async def step(self, ear: Ear) -> bool:
        """One request, or joining what is complete. False when nothing can be done now."""
        task = await asyncio.to_thread(self._next)
        if task is None:
            return False
        if isinstance(task, str):
            await asyncio.to_thread(self._join, task)
            return True
        from eve.meetings.listen import ListenError

        try:
            mp3 = await asyncio.to_thread(self._sound, task)
            heard = await ear.hear(mp3, task.start, task.end - task.start, task.words)
        except ListenError as exc:
            await asyncio.to_thread(self._not_heard, task, exc)
        except EveError as exc:  # the sound was removed or cannot be read
            await asyncio.to_thread(self._stop, task.meeting_id, exc.code)
        else:
            await asyncio.to_thread(self._heard, task, heard)
        return True

    def _next(self) -> _Task | str | None:
        """The next stretch to hear, or the id of a meeting whose stretches are all heard."""
        # A key added meanwhile has free requests, whatever the others are waiting for.
        over: list[ColumnElement[bool]] = [Meeting.wait_until <= self._clock()]
        if self.free():
            over.append(Meeting.wait_reason.in_(("quota", "busy")))
        while True:
            found, broken = self._pick(over)
            if broken is None:
                return found
            self._stop(broken, "sound_gone")

    def _pick(self, over: list[ColumnElement[bool]]) -> tuple[_Task | str | None, str | None]:
        """What :meth:`_next` returns, or the meeting whose sound cannot be opened."""
        live = select(Project.id).where(Project.deleted_at.is_(None))
        with self._lock, self._db.session() as session:
            row = session.scalars(
                select(Meeting)
                .where(
                    Meeting.status == "listening",
                    Meeting.deleted_at.is_(None),
                    or_(Meeting.project_id.is_(None), Meeting.project_id.in_(live)),
                    or_(Meeting.wait_until.is_(None), *over),
                )
                .order_by(Meeting.started_at, Meeting.id)
                .limit(1)
            ).first()
            if row is None:
                return None, None
            chunk = session.scalars(
                select(MeetingChunk)
                .where(MeetingChunk.meeting_id == row.id, MeetingChunk.state == "waiting")
                .order_by(MeetingChunk.depth, MeetingChunk.start_ms)
                .limit(1)
            ).first()
            if chunk is None:
                return row.id, None
            try:
                key = self._key(row)
            except EveError:  # one meeting never holds up the others
                logger.warning("the sound of a meeting cannot be opened", extra={"meeting": row.id})
                return None, row.id
            row.wait_until = row.wait_reason = None
            task = _Task(row.id, chunk.id, chunk.start_ms, chunk.end_ms, row.audio_bytes, key)
            words = self._vocabulary(session, row)
        task.words.extend(words)
        return task, None

    def _people(self, session: Session, row: Meeting) -> list[tuple[str, str]]:
        """Who may have spoken: those who took part, then the members of the project."""
        here = session.scalars(
            select(MeetingAttendee)
            .where(MeetingAttendee.meeting_id == row.id)
            .order_by(MeetingAttendee.id)
        )
        people = {a.member_id: a.name for a in here if a.member_id is not None}
        if row.project_id is not None:
            others = session.scalars(
                select(MeetingMember)
                .join(MeetingMemberProject, MeetingMemberProject.member_id == MeetingMember.id)
                .where(MeetingMemberProject.project_id == row.project_id)
                .order_by(MeetingMember.name)
            )
            for m in others:
                people.setdefault(m.id, m.name)
        return list(people.items())

    def _vocabulary(self, session: Session, row: Meeting) -> list[str]:
        names = [name for _, name in self._people(session, row)]
        terms = [t.word for t in self._terms.for_meeting(row.project_id)]
        return list(dict.fromkeys(names + terms))

    def _sound(self, task: _Task) -> bytes:
        def at(ms: int) -> int:
            return min(task.size, ms // audio.FRAME_MS * audio.FRAME_BYTES)

        return b"".join(self._read(task.meeting_id, task.key, at(task.start), at(task.end)))

    def _heard(self, task: _Task, heard: Heard) -> None:
        turns = speech.without_loops(heard.turns)
        self.count(heard.model, heard.tokens_in, heard.tokens_out)
        with self._lock, self._db.session() as session:
            chunk = session.get(MeetingChunk, task.chunk_id)
            # The meeting was removed, or it is heard anew. SQLite gives the number of a removed
            # row again: it may be a piece of another meeting by now.
            if chunk is None or chunk.meeting_id != task.meeting_id:
                return
            chunk.state, chunk.error = "done", None
            chunk.turns = json.dumps(speech.dump(turns), ensure_ascii=False)
            session.execute(
                update(Meeting)
                .where(Meeting.id == task.meeting_id)
                .values(words_model=heard.model[:100])
            )
            said = any(t.words for t in turns)
            if chunk.depth >= 2 or (chunk.depth == 1 and not said):
                return
            room = MAX_AGAIN - (
                session.scalar(
                    select(func.count())
                    .select_from(MeetingChunk)
                    .where(MeetingChunk.meeting_id == task.meeting_id, MeetingChunk.depth > 0)
                )
                or 0
            )
            least = speech.GAP_MS if chunk.depth == 0 else _DEEPER_MS
            silent = speech.gaps(turns, chunk.keep_start_ms, chunk.keep_end_ms, least)
            silent = sorted(sorted(silent, key=lambda g: g[0] - g[1])[: max(0, room)])
            for start, end in silent:
                session.add(
                    MeetingChunk(
                        meeting_id=task.meeting_id,
                        depth=chunk.depth + 1,
                        start_ms=max(0, start - speech.GAP_CONTEXT_MS),
                        end_ms=end + speech.GAP_CONTEXT_MS,
                        keep_start_ms=start,
                        keep_end_ms=end,
                        state="waiting",
                    )
                )

    def _not_heard(self, task: _Task, problem: ListenError) -> None:
        if problem.code in _OWNER:
            self._stop(task.meeting_id, problem.code)
            return
        with self._lock, self._db.session() as session:
            chunk = session.get(MeetingChunk, task.chunk_id)
            row = session.get(Meeting, task.meeting_id)
            if chunk is None or chunk.meeting_id != task.meeting_id or row is None:
                return
            if problem.code == "quota" and problem.again_at is not None:
                row.wait_until = datetime.fromtimestamp(problem.again_at, UTC)
                # Too many requests in one minute, or none left today.
                soon = row.wait_until - self._clock() < _SOON
                row.wait_reason = "busy" if soon else "quota"
                return
            chunk.attempts += 1
            if problem.code == "refused_sound" or chunk.attempts > len(PAUSES):
                chunk.state, chunk.error = "failed", problem.code
                return
            row.wait_reason = "down"
            row.wait_until = self._clock() + PAUSES[chunk.attempts - 1]

    def _stop(self, meeting_id: str, code: str) -> None:
        """Back to the sound alone, with the reason; the owner starts it again."""
        with self._lock, self._db.session() as session:
            row = session.get(Meeting, meeting_id)
            if row is None or row.status != "listening":
                return
            row.words_error = code
            row.wait_until = row.wait_reason = None
            row.updated_at = self._clock()
            if self.settle(session, row):
                session.execute(
                    update(MeetingChunk)
                    .where(MeetingChunk.meeting_id == row.id, MeetingChunk.state == "waiting")
                    .values(state="failed", error=code)
                )
            title = row.title
        kept = code not in ("sound_gone", "sound_damaged")
        self._inbox.add(
            InboxKind.SYSTEM,
            "Chưa chuyển được cuộc họp thành văn bản",
            f"Cuộc họp “{title}” chưa chuyển được thành văn bản. "
            + ("Ghi âm vẫn còn trong Eve. " if kept else "Ghi âm không còn trong Eve. ")
            + ("Mở cuộc họp để xem lý do" + (" và làm lại." if kept else ".")),
            level=Level.WARNING,
            source_ref=f"meeting:{meeting_id}",
        )

    def settle(self, session: Session, row: Meeting) -> bool:
        """The listening ends before its time. True when the meeting goes back to the words it
        had already (only something missing was heard again), else the sound is all there is."""
        lines = session.scalar(
            select(func.count()).select_from(MeetingLine).where(MeetingLine.meeting_id == row.id)
        )
        if not lines:
            row.status = "saved"
            return False
        row.status = "voices" if self._undecided(session, row.id) else "text"
        if row.status == "text":
            self.on_text(session, row)
        return True

    # -------------------------------------------------------------------------- joining
    def _join(self, meeting_id: str) -> None:
        """Everything is heard: write the lines and the voices."""
        with self._lock, self._db.session() as session:
            row = session.get(Meeting, meeting_id)
            if row is None or row.status != "listening":
                return
            chunks = list(
                session.scalars(
                    select(MeetingChunk).where(
                        MeetingChunk.meeting_id == meeting_id, MeetingChunk.state == "done"
                    )
                )
            )
            before = list(
                session.scalars(select(MeetingLine).where(MeetingLine.meeting_id == meeting_id))
            )
            self._write(session, row, chunks, before)
            for chunk in chunks:
                session.delete(chunk)
            session.flush()
            lines = session.scalar(
                select(func.count())
                .select_from(MeetingLine)
                .where(MeetingLine.meeting_id == meeting_id)
            )
            now = self._clock()
            row.wait_until = row.wait_reason = None
            row.updated_at = now
            title = row.title
            if not lines:
                why = set(
                    session.scalars(
                        select(MeetingChunk.error).where(MeetingChunk.meeting_id == meeting_id)
                    )
                )
                row.status = "saved"
                row.words_error = (
                    "refused_sound" if "refused_sound" in why else "down" if why else "silent"
                )
            else:
                row.words_error, row.words_at = None, now
                row.status = "voices" if self._undecided(session, meeting_id) else "text"
                if row.status == "text":
                    self.on_text(session, row)
            status = row.status
        if status == "saved":
            body = f"Không nghe được lời nào trong ghi âm của cuộc họp “{title}”."
        elif status == "voices":
            body = f"Mở cuộc họp “{title}” để chọn tên cho từng giọng nói."
        else:
            body = f"Lời họp của “{title}” đã đủ."
        self._inbox.add(
            InboxKind.SYSTEM,
            "Đã nghe xong cuộc họp",
            body,
            source_ref=f"meeting:{meeting_id}",
        )

    def _write(
        self,
        session: Session,
        row: Meeting,
        chunks: list[MeetingChunk],
        before: list[MeetingLine],
    ) -> None:
        voices = {
            v.id: v.number
            for v in session.scalars(select(MeetingVoice).where(MeetingVoice.meeting_id == row.id))
        }
        joiner = speech.Joiner(
            (
                speech.Line(b.start_ms, b.end_ms, voices.get(b.voice_id or 0), b.text)
                for b in before
            ),
            max(voices.values(), default=0) + 1,
        )
        for chunk in sorted(chunks, key=lambda c: (min(c.depth, 1), c.start_ms)):
            joiner.add(
                speech.Stretch(
                    chunk.start_ms, chunk.end_ms, chunk.keep_start_ms, chunk.keep_end_ms,
                    tuple(speech.load(json.loads(chunk.turns or "[]"))),
                ),
                new_voices=chunk.depth == 0,
            )  # fmt: skip
        terms = [(t.word, t.heard) for t in self._terms.for_meeting(row.project_id)]
        lines = [
            speech.Line(n.start, n.end, n.voice, speech.correct(n.text, terms)[:MAX_LINE])
            for n in joiner.lines()
        ]
        rows = {number: vid for vid, number in voices.items()}
        guesses = speech.guess(lines, self._people(session, row)) if not before else {}
        talk: dict[int, int] = defaultdict(int)
        for n in lines:
            if n.voice is not None:
                talk[n.voice] += n.end - n.start
        for number in sorted(talk.keys() - rows.keys()):
            found = guesses.get(number)
            # A cough or a "vâng" the service took for one more person: half of the voices of a
            # real meeting. They start as "unknown", so only the others have to be named.
            brief = found is None and talk[number] < BRIEF_MS and max(talk.values()) >= BRIEF_MS
            voice = MeetingVoice(
                meeting_id=row.id, number=number, state="unknown" if brief else "", name="",
                guess_member_id=found.person if found else None,
                guess_answered=found.answered if found else 0,
                guess_introduced=bool(found and found.introduced),
                alike=joiner.alike.get(number),
            )  # fmt: skip
            session.add(voice)
            session.flush()
            rows[number] = voice.id
        session.add_all(
            MeetingLine(
                meeting_id=row.id, start_ms=n.start, end_ms=n.end, text=n.text,
                voice_id=rows[n.voice] if n.voice is not None else None,
            )
            for n in lines
        )  # fmt: skip

    @staticmethod
    def _undecided(session: Session, meeting_id: str) -> int:
        return (
            session.scalar(
                select(func.count())
                .select_from(MeetingVoice)
                .where(MeetingVoice.meeting_id == meeting_id, MeetingVoice.state == "")
            )
            or 0
        )

    # -------------------------------------------------------------------------- reading
    @staticmethod
    def progress(session: Session, meeting_ids: Iterable[str]) -> dict[str, Progress]:
        """How far each of these meetings is."""
        counts: dict[str, dict[tuple[bool, bool], int]] = defaultdict(lambda: defaultdict(int))
        for mid, depth, state, n in session.execute(
            select(MeetingChunk.meeting_id, MeetingChunk.depth, MeetingChunk.state, func.count())
            .where(MeetingChunk.meeting_id.in_(list(meeting_ids)))
            .group_by(MeetingChunk.meeting_id, MeetingChunk.depth, MeetingChunk.state)
        ):
            counts[mid][depth > 0, state != "waiting"] += n
        return {
            mid: Progress(
                done=c[False, True],
                total=c[False, True] + c[False, False],
                checking=not c[False, False] and c[True, False] > 0,
            )
            for mid, c in counts.items()
        }

    def words(self, meeting_id: str) -> WordsView:
        """Voices and lines of a meeting."""
        with self._db.session() as session:
            self._get(session, meeting_id)
            voices = session.scalars(
                select(MeetingVoice)
                .where(MeetingVoice.meeting_id == meeting_id)
                .order_by(MeetingVoice.number)
            ).all()
            numbers = {v.id: v.number for v in voices}
            lines = [
                LineView(
                    r.id, r.start_ms, r.end_ms,
                    numbers.get(r.voice_id) if r.voice_id is not None else None,
                    r.text, r.edited,
                )
                for r in session.scalars(
                    select(MeetingLine)
                    .where(MeetingLine.meeting_id == meeting_id)
                    .order_by(MeetingLine.start_ms, MeetingLine.id)
                )
            ]  # fmt: skip
            missing = unheard(session, meeting_id)
            of: dict[int | None, list[LineView]] = defaultdict(list)
            for line in lines:
                of[line.voice].append(line)
            views = [self._voice_view(v, of[v.number]) for v in voices]
        return WordsView(views, lines, missing)

    @staticmethod
    def _voice_view(row: MeetingVoice, lines: list[LineView]) -> VoiceView:
        # Long enough to recognise someone, short enough to listen to.
        best = max(
            lines,
            key=lambda n: (3_000 <= n.end_ms - n.start_ms <= 15_000, n.end_ms - n.start_ms),
            default=None,
        )
        return VoiceView(
            number=row.number,
            state=row.state,
            member_id=row.member_id,
            name=row.name,
            guess_member_id=row.guess_member_id,
            guess_answered=row.guess_answered,
            guess_introduced=row.guess_introduced,
            alike=row.alike,
            turns=len(lines),
            talk_ms=sum(n.end_ms - n.start_ms for n in lines),
            sample=best.id if best else None,
        )

    # ------------------------------------------------------------------------- changing
    def _with_words(self, session: Session, meeting_id: str) -> Meeting:
        row = self._get(session, meeting_id)
        if row.status not in ("voices", *NAMED):
            raise ConflictError("this meeting has no words yet", status=row.status)
        return row

    def set_voice(
        self, meeting_id: str, number: int, state: str, member_id: str | None, *, actor: str
    ) -> None:
        """Say who a voice is. The name is copied, like that of someone who took part."""
        if state not in ("", *DECIDED) or (state == "member") != (member_id is not None):
            raise InvalidWordsError("invalid voice", field="state")
        with self._lock, self._db.session() as session:
            row = self._with_words(session, meeting_id)
            voice = session.scalars(
                select(MeetingVoice).where(
                    MeetingVoice.meeting_id == meeting_id, MeetingVoice.number == number
                )
            ).first()
            if voice is None:
                raise NotFoundError("voice not found")
            if not state and row.status in NAMED:
                raise InvalidWordsError("a confirmed voice needs a name", field="state")
            name = ""
            if member_id is not None:
                member = session.get(MeetingMember, member_id)
                if member is None:
                    raise NotFoundError("member not found")
                name = member.name
                if row.status in NAMED:
                    self._attend(session, meeting_id, [member])
            if (voice.state, voice.member_id) != (state, member_id) and row.status in NAMED:
                self.on_renamed(session, row)
            voice.state, voice.member_id, voice.name = state, member_id, name
            row.updated_at = self._clock()
        self._audit.record(
            "meeting.words_edit", "success", actor=actor, target=meeting_id,
            details={"voice": number},
        )  # fmt: skip

    @staticmethod
    def _attend(session: Session, meeting_id: str, members: Iterable[MeetingMember]) -> None:
        """Whoever spoke took part."""
        there = set(
            session.scalars(
                select(MeetingAttendee.member_id).where(MeetingAttendee.meeting_id == meeting_id)
            )
        )
        for m in members:
            if m.id not in there:
                there.add(m.id)
                session.add(
                    MeetingAttendee(meeting_id=meeting_id, member_id=m.id, name=m.name, role=m.role)
                )

    def confirm(self, meeting_id: str, *, actor: str) -> None:
        """Every voice has its name."""
        with self._lock, self._db.session() as session:
            row = self._with_words(session, meeting_id)
            if self._undecided(session, meeting_id):
                raise ConflictError("some voices have no name yet", reason="voices_open")
            members = session.scalars(
                select(MeetingMember)
                .join(MeetingVoice, MeetingVoice.member_id == MeetingMember.id)
                .where(MeetingVoice.meeting_id == meeting_id)
                .order_by(MeetingVoice.number)
            )
            self._attend(session, meeting_id, list(members))
            if row.status == "voices":
                row.status = "text"
                self.on_text(session, row)
            row.updated_at = self._clock()
        self._audit.record("meeting.voices", "success", actor=actor, target=meeting_id)

    def edit_line(self, meeting_id: str, line_id: int, text: str, *, actor: str) -> None:
        """Correct what was heard."""
        text = speech.clean(text)
        if not text or len(text) > MAX_LINE:
            raise InvalidWordsError("a line needs words", field="text", limit=MAX_LINE)
        with self._db.session() as session:
            row = self._with_words(session, meeting_id)
            line = session.get(MeetingLine, line_id)
            if line is None or line.meeting_id != meeting_id:
                raise NotFoundError("line not found")
            if line.text == text:
                return
            line.text, line.edited = text, True
            row.updated_at = self._clock()
        self._audit.record(
            "meeting.words_edit", "success", actor=actor, target=meeting_id,
            details={"line": line_id},
        )  # fmt: skip
