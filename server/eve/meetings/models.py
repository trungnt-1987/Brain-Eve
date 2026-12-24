# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tables of the meetings, their sound pieces and the member directory (v0.1.30).

The sound itself never enters the database: it lies encrypted under ``brains/<id>/meetings/``
(:mod:`eve.meetings.store`), outside the vault, so no backup, no Git sync and no Brain file
carries it. The database holds the key of each meeting, encrypted with the Brain's key.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint, false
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
    #: recording, uploading, processing, saved, failed (:mod:`eve.meetings.service`).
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
    #: Ways to reach the person (JSON: ``email``), encrypted with the Brain's key.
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
