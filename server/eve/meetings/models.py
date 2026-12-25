# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tables of the meetings: sound pieces, the words that were heard, the draft made from them, the
member directory and the dictionary (v0.1.30).

The sound itself never enters the database: it lies encrypted under ``brains/<id>/meetings/``
(:mod:`eve.meetings.store`), outside the vault, so no backup, no Git sync and no Brain file
carries it. The database holds the key of each meeting, encrypted with the Brain's key.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint, false, true
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class Meeting(Base):
    """One meeting. ``project_id`` NULL is "Họp chung"."""

    __tablename__ = "meetings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    #: No foreign key: a project is purged by its own service, which tells the meetings.
    project_id: Mapped[str | None] = mapped_column(String(32), default=None, index=True)
    title: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(16), default="project")
    #: ``record`` (made in Eve) or ``upload`` (a file).
    source: Mapped[str] = mapped_column(String(8))
    #: recording, uploading, processing, failed (:mod:`eve.meetings.service`), then saved,
    #: listening, voices, text (:mod:`eve.meetings.transcript`), then reading, draft, approved
    #: (:mod:`eve.meetings.review`).
    status: Mapped[str] = mapped_column(String(16), index=True)
    #: Why the sound could not be read, a short code the page has a text for.
    error: Mapped[str | None] = mapped_column(String(40), default=None)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    #: Everyone was told and agreed: when it was ticked and by which account.
    consent_at: Mapped[datetime] = mapped_column()
    consent_by: Mapped[str] = mapped_column(String(64))
    #: Moments marked while recording, a JSON list of ``{"at_ms", "kind"}``.
    marks: Mapped[str] = mapped_column(Text, default="[]")
    #: An uploaded file: its name and size as the browser gave them.
    file_name: Mapped[str | None] = mapped_column(String(255), default=None)
    file_bytes: Mapped[int] = mapped_column(Integer, default=0)
    #: Key of this meeting's sound, encrypted with the Brain's key.
    audio_key_enc: Mapped[str | None] = mapped_column(Text, default=None)
    #: The finished sound (MP3), 0 until it is ready.
    audio_bytes: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    keep_audio: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: When the sound is removed unless ``keep_audio``; NULL once it is gone.
    audio_delete_at: Mapped[datetime | None] = mapped_column(default=None, index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(default=None, index=True)
    started_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    ended_at: Mapped[datetime | None] = mapped_column(default=None)
    #: Why there are no words, a short code; the sound itself is fine.
    words_error: Mapped[str | None] = mapped_column(String(40), default=None)
    words_at: Mapped[datetime | None] = mapped_column(default=None)
    words_model: Mapped[str] = mapped_column(String(100), default="")
    #: The listening or the reading goes on at this time, and why it waits (``quota``,
    #: ``busy``, ``down``, ``model``).
    wait_until: Mapped[datetime | None] = mapped_column(default=None)
    wait_reason: Mapped[str | None] = mapped_column(String(16), default=None)
    #: Why there is no draft, a short code; the words themselves are fine.
    review_error: Mapped[str | None] = mapped_column(String(40), default=None)
    review_at: Mapped[datetime | None] = mapped_column(default=None)
    #: A voice got another name, or the meeting another day, after the draft was written or
    #: approved.
    review_stale: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    approved_at: Mapped[datetime | None] = mapped_column(default=None)
    approved_by: Mapped[str] = mapped_column(String(64), default="")
    #: The owner settled where the meeting belongs: no project is suggested any more.
    place_ok: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: What the owner filled in for the minutes, JSON: ``template``, the fields of
    #: :class:`eve.meetings.paper.Info` and ``auto``, the number they got when approved.
    minutes: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    #: The note in the Second Brain: where it is, the hash of the file as Eve wrote it, the hash
    #: of the minutes in it, and its text while the meeting is in the trash.
    note_path: Mapped[str | None] = mapped_column(String(400), default=None)
    note_hash: Mapped[str | None] = mapped_column(String(64), default=None)
    note_body: Mapped[str | None] = mapped_column(String(64), default=None)
    note_kept: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class MeetingTake(Base):
    """One run of the recorder. A page opened again starts a new one: the sound of two runs are
    two files, each with its own header. An upload has exactly one."""

    __tablename__ = "meeting_takes"
    __table_args__ = (UniqueConstraint("meeting_id", "number", name="uq_meeting_takes_number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[str] = mapped_column(
        ForeignKey("meetings.id", ondelete="CASCADE"), index=True
    )
    number: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class MeetingPart(Base):
    """A numbered piece the browser sent; the row is written after its file is on disk."""

    __tablename__ = "meeting_parts"
    __table_args__ = (UniqueConstraint("meeting_id", "take", "seq", name="uq_meeting_parts_seq"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[str] = mapped_column(
        ForeignKey("meetings.id", ondelete="CASCADE"), index=True
    )
    take: Mapped[int] = mapped_column(Integer)
    seq: Mapped[int] = mapped_column(Integer)
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    #: How much recorded time the piece holds, as the recorder measured it (0 for an upload).
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class MeetingMember(Base):
    """Someone who takes part in meetings. Not an account: nobody signs in with it."""

    __tablename__ = "meeting_members"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(120), default="")
    #: Ways to reach the person (JSON: ``email``, ``zalo``), encrypted with the Brain's key.
    contact_enc: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class MeetingMemberProject(Base):
    """The members a project chose from the directory."""

    __tablename__ = "meeting_member_projects"

    member_id: Mapped[str] = mapped_column(
        ForeignKey("meeting_members.id", ondelete="CASCADE"), primary_key=True
    )
    project_id: Mapped[str] = mapped_column(String(32), primary_key=True, index=True)


class MeetingAttendee(Base):
    """Who took part. Name and role are copied: the minutes stay right when the directory
    changes or the person is removed from it."""

    __tablename__ = "meeting_attendees"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[str] = mapped_column(
        ForeignKey("meetings.id", ondelete="CASCADE"), index=True
    )
    member_id: Mapped[str | None] = mapped_column(
        ForeignKey("meeting_members.id", ondelete="SET NULL"), default=None
    )
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(120), default="")


class MeetingChunk(Base):
    """One request to the listening service (the queue, :mod:`eve.meetings.transcript`). Rows go
    once their words are written; one that was refused stays and names what is missing."""

    __tablename__ = "meeting_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[str] = mapped_column(
        ForeignKey("meetings.id", ondelete="CASCADE"), index=True
    )
    #: 0 for a stretch of the meeting, more for a silence heard again.
    depth: Mapped[int] = mapped_column(Integer, default=0)
    #: The sound that is sent, and the part of it whose words count.
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    keep_start_ms: Mapped[int] = mapped_column(Integer)
    keep_end_ms: Mapped[int] = mapped_column(Integer)
    #: waiting, done, failed.
    state: Mapped[str] = mapped_column(String(8), default="waiting")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(40), default=None)
    #: What was heard, JSON (:func:`eve.meetings.speech.dump`).
    turns: Mapped[str | None] = mapped_column(Text, default=None)


class MeetingVoice(Base):
    """One voice of a meeting and who it is. The name is copied, like that of an attendee."""

    __tablename__ = "meeting_voices"
    __table_args__ = (UniqueConstraint("meeting_id", "number", name="uq_meeting_voices_number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[str] = mapped_column(
        ForeignKey("meetings.id", ondelete="CASCADE"), index=True
    )
    number: Mapped[int] = mapped_column(Integer)
    #: "" until someone decided, then member, guest or unknown.
    state: Mapped[str] = mapped_column(String(8), default="")
    member_id: Mapped[str | None] = mapped_column(
        ForeignKey("meeting_members.id", ondelete="SET NULL"), default=None
    )
    name: Mapped[str] = mapped_column(String(120), default="")
    #: Whom Eve would guess, with the reasons; never filled in by itself.
    guess_member_id: Mapped[str | None] = mapped_column(
        ForeignKey("meeting_members.id", ondelete="SET NULL"), default=None
    )
    guess_answered: Mapped[int] = mapped_column(Integer, default=0)
    guess_introduced: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: Number of another voice this one may be.
    alike: Mapped[int | None] = mapped_column(Integer, default=None)


class MeetingLine(Base):
    """One line of what was said."""

    __tablename__ = "meeting_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[str] = mapped_column(
        ForeignKey("meetings.id", ondelete="CASCADE"), index=True
    )
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    #: NULL: nobody knows who spoke.
    voice_id: Mapped[int | None] = mapped_column(
        ForeignKey("meeting_voices.id", ondelete="SET NULL"), default=None
    )
    text: Mapped[str] = mapped_column(Text)
    edited: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class MeetingTerm(Base):
    """A name or term of the dictionary, for every meeting or for those of one project."""

    __tablename__ = "meeting_terms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[str | None] = mapped_column(String(32), default=None, index=True)
    word: Mapped[str] = mapped_column(String(80))
    #: Forms it is often misheard as, a JSON list.
    heard: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class MeetingStep(Base):
    """One request to the Model about the words (the queue, :mod:`eve.meetings.review`). Rows
    go once the draft is written; one that never got a usable answer stays and names the gap."""

    __tablename__ = "meeting_steps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[str] = mapped_column(
        ForeignKey("meetings.id", ondelete="CASCADE"), index=True
    )
    #: "tasks" and "points" read a stretch of the lines; "whole", the last, writes the summary.
    kind: Mapped[str] = mapped_column(String(8))
    #: The lines it reads, by their place in the meeting; both 0 for "whole".
    first: Mapped[int] = mapped_column(Integer)
    end: Mapped[int] = mapped_column(Integer)
    #: waiting, done, failed.
    state: Mapped[str] = mapped_column(String(8), default="waiting")
    #: Answers that could not be used, and times the Model gave none.
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    waits: Mapped[int] = mapped_column(Integer, default=0)
    #: The people the request listed, a JSON list of ``[id, name]``.
    people: Mapped[str] = mapped_column(Text, default="[]")
    answer: Mapped[str | None] = mapped_column(Text, default=None)


class MeetingNote(Base):
    """A line of the summary, a decision or an open question, with the lines it stands on."""

    __tablename__ = "meeting_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[str] = mapped_column(
        ForeignKey("meetings.id", ondelete="CASCADE"), index=True
    )
    #: summary, decision, open.
    kind: Mapped[str] = mapped_column(String(8))
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    #: Ids of ``meeting_lines``, a JSON list.
    lines: Mapped[str] = mapped_column(Text, default="[]")
    edited: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class MeetingTask(Base):
    """A task of the draft; once approved, ``card_id`` is its card on the task board."""

    __tablename__ = "meeting_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[str] = mapped_column(
        ForeignKey("meetings.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(String(300))
    member_id: Mapped[str | None] = mapped_column(
        ForeignKey("meeting_members.id", ondelete="SET NULL"), default=None
    )
    name: Mapped[str] = mapped_column(String(120), default="")
    #: ``YYYY-MM-DD``; the words it was read from; dates that contradict each other (JSON).
    due: Mapped[str | None] = mapped_column(String(10), default=None)
    due_said: Mapped[str] = mapped_column(String(420), default="")
    due_other: Mapped[str] = mapped_column(Text, default="[]")
    lines: Mapped[str] = mapped_column(Text, default="[]")
    chosen: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    minor: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    by_hand: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: The owner took it out of the draft; it can be put back.
    dropped: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: Eve thinks it is the same as this one; only the owner drops either.
    same_as: Mapped[int | None] = mapped_column(Integer, default=None)
    card_id: Mapped[str | None] = mapped_column(String(32), default=None)


class MeetingMailing(Base):
    """The minutes sent once, to several people (:mod:`eve.meetings.post`)."""

    __tablename__ = "meeting_mailings"

    #: Made by the page for one press of "Gửi": the same press never sends twice.
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    meeting_id: Mapped[str] = mapped_column(
        ForeignKey("meetings.id", ondelete="CASCADE"), index=True
    )
    subject: Mapped[str] = mapped_column(String(200), default="")
    message: Mapped[str] = mapped_column(Text, default="")
    template: Mapped[str] = mapped_column(String(16))
    #: The mail account of the owner it goes out from; empty without mail.
    sender: Mapped[str] = mapped_column(String(254), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class MeetingDelivery(Base):
    """One message to one person by one channel. The address is not here: it is read from the
    directory when the message leaves."""

    __tablename__ = "meeting_deliveries"
    __table_args__ = (
        UniqueConstraint("mailing_id", "member_id", "channel", name="uq_meeting_deliveries_who"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mailing_id: Mapped[str] = mapped_column(
        ForeignKey("meeting_mailings.id", ondelete="CASCADE"), index=True
    )
    member_id: Mapped[str | None] = mapped_column(
        ForeignKey("meeting_members.id", ondelete="SET NULL"), default=None
    )
    name: Mapped[str] = mapped_column(String(120))
    #: zalo, email.
    channel: Mapped[str] = mapped_column(String(8))
    #: waiting, sending, sent, failed, unknown.
    state: Mapped[str] = mapped_column(String(8), index=True)
    #: Why it did not go out, a short code the page has a text for.
    error: Mapped[str | None] = mapped_column(String(40), default=None)
    at: Mapped[datetime] = mapped_column(default=utcnow)
