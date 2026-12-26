# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Sends the approved minutes to the people of the meeting, by Zalo, by e-mail or both (v0.1.30,
EVE-175).

Only the owner starts it, after seeing the message and who gets it. Every person and channel is a
row of its own (``meeting_deliveries``), sent one after the other by the server: closing the page
stops nothing, and one channel that fails is sent again alone. A row is marked before the request
leaves. When the answer never came nobody can tell whether the message arrived, so such a row ends
as ``unknown`` and is sent again only when the owner says so: never twice by itself.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.errors import MessageError
from email.headerregistry import Address
from email.message import EmailMessage
from typing import Literal, Protocol

from sqlalchemy import exists, func, select, update
from sqlalchemy.orm import Session, aliased

from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError
from eve.jobs.inbox import InboxKind, InboxService, Level
from eve.meetings.members import MemberStore, MemberView, ZaloFriend
from eve.meetings.minutes import MinutesDesk
from eve.meetings.models import Meeting, MeetingAttendee, MeetingDelivery, MeetingMailing
from eve.meetings.paper import Template
from eve.meetings.speech import clean
from eve.security.audit import AuditLog

logger = logging.getLogger("eve.meetings")

Channel = Literal["zalo", "email"]
CHANNELS: tuple[Channel, ...] = ("zalo", "email")
MAX_SUBJECT = 200
#: What Zalo takes next to a file.
MAX_MESSAGE = 2000
#: Not sent by then (the server was off): the owner decides again.
TOO_LATE = timedelta(hours=1)


class InvalidSendError(EveError):
    """Nothing can be sent like this. ``field`` names what is wrong."""

    status_code = 422
    code = "invalid_send"


class PostError(EveError):
    """A message did not go out. ``reason``: a short code the page has a text for; ``unsure``:
    it may have arrived all the same."""

    code = "not_sent"

    def __init__(self, reason: str, *, unsure: bool = False) -> None:
        super().__init__(f"the message was not sent: {reason}", reason=reason)
        self.reason = reason
        self.unsure = unsure


@dataclass(frozen=True)
class ZaloAccount:
    """A Zalo account of the owner."""

    id: str
    name: str
    ready: bool


class ZaloPost(Protocol):
    """The owner's Zalo accounts."""

    async def accounts(self) -> list[ZaloAccount]: ...

    async def friends(self, account_id: str, query: str) -> list[ZaloFriend]: ...

    async def send(self, friend: ZaloFriend, name: str, data: bytes, text: str) -> None:
        """Raises :class:`PostError`."""
        ...


class MailPost(Protocol):
    """The owner's mail accounts."""

    def accounts(self) -> list[str]: ...

    async def send(self, account: str, message: bytes) -> None:
        """Raises :class:`PostError`."""
        ...


@dataclass(frozen=True)
class Recipient:
    """Someone of the meeting and the ways to reach them."""

    member_id: str
    name: str
    role: str
    zalo: bool
    email: bool


@dataclass(frozen=True)
class DeliveryView:
    """One message to one person."""

    id: int
    member_id: str | None
    name: str
    channel: str
    #: waiting, sending, sent, failed, unknown.
    state: str
    error: str | None
    at: datetime


@dataclass(frozen=True)
class SendView:
    """What the page needs to send."""

    recipients: list[Recipient]
    zalo: list[ZaloAccount]
    #: Zalo cannot be asked now.
    zalo_error: bool
    mail: list[str]
    sent: list[DeliveryView]


@dataclass(frozen=True)
class _Letter:
    id: int
    mailing: str
    meeting: str
    member_id: str | None
    channel: str
    subject: str
    message: str
    template: Template
    sender: str


def letter(sender: str, to: str, subject: str, text: str, name: str, data: bytes) -> bytes:
    """One mail with the minutes. Raises ``ValueError`` for an address mail cannot go to."""
    from eve.meetings.paper_files import DOCX  # heavy: see paper_files

    mail = EmailMessage()
    mail["From"], mail["To"] = Address(addr_spec=sender), Address(addr_spec=to)
    mail["Subject"] = subject
    mail.set_content(text)
    kind, _, sub = DOCX.partition("/")
    mail.add_attachment(data, maintype=kind, subtype=sub, filename=name)
    return mail.as_bytes()  # an address with other letters than ASCII: UnicodeError


class Post:
    """The messages of one Brain."""

    def __init__(
        self,
        db: Database,
        audit: AuditLog,
        inbox: InboxService,
        members: MemberStore,
        minutes: MinutesDesk,
        *,
        get: Callable[[Session, str], Meeting],
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._db = db
        self._audit = audit
        self._inbox = inbox
        self._members = members
        self._minutes = minutes
        self._get = get
        self._clock = clock
        self.zalo: ZaloPost | None = None
        self.mail: MailPost | None = None
        self._lock = threading.Lock()
        self._settled = False

    # -------------------------------------------------------------------------- the page
    def _recipients(self, session: Session, meeting_id: str) -> list[Recipient]:
        """Who took part and is in the directory."""
        here = set(
            session.scalars(
                select(MeetingAttendee.member_id).where(MeetingAttendee.meeting_id == meeting_id)
            )
        )
        return [
            Recipient(m.id, m.name, m.role, m.zalo is not None, bool(m.email))
            for m in self._members.all()
            if m.id in here
        ]

    async def view(self, meeting_id: str) -> SendView:
        """Who can be reached how, and what was sent."""

        def read() -> tuple[list[Recipient], list[DeliveryView]]:
            with self._db.session() as session:
                self._get(session, meeting_id)
                rows = session.scalars(
                    select(MeetingDelivery)
                    .join(MeetingMailing, MeetingMailing.id == MeetingDelivery.mailing_id)
                    .where(MeetingMailing.meeting_id == meeting_id)
                    .order_by(MeetingDelivery.id)
                )
                sent = [
                    DeliveryView(r.id, r.member_id, r.name, r.channel, r.state, r.error, r.at)
                    for r in rows
                ]
                return self._recipients(session, meeting_id), sent

        recipients, sent = await asyncio.to_thread(read)
        accounts: list[ZaloAccount] = []
        failed = False
        if self.zalo is not None:
            try:
                accounts = await self.zalo.accounts()
            except EveError:
                failed = True
        mail = self.mail.accounts() if self.mail is not None else []
        return SendView(recipients, accounts, failed, mail, sent)

    # ----------------------------------------------------------------------- the owner
    def start(
        self,
        meeting_id: str,
        *,
        key: str,
        to: Mapping[str, Sequence[str]],
        subject: str,
        message: str,
        template: Template | None,
        sender: str,
        actor: str,
        last: int | None = None,
    ) -> None:
        """Queue the minutes for these people, each by their channels. ``key`` is made by the page
        for one press of the button: the same key a second time sends nothing more. ``last``: the
        newest message that page knew of; one more means another page was faster."""
        mailing = any("email" in channels for channels in to.values())
        subject = clean(subject, MAX_SUBJECT)
        message = "\n".join(clean(line) for line in message.splitlines()).strip()
        if len(message) > MAX_MESSAGE:
            raise InvalidSendError("the message is too long", field="message", limit=MAX_MESSAGE)
        if mailing:
            if not subject:
                raise InvalidSendError("a mail needs a subject", field="subject")
            if self.mail is None or sender not in self.mail.accounts():
                raise ConflictError("this mail account is not connected", reason="mail_off")
        now = self._clock()
        with self._lock, self._db.session() as session:
            row = self._get(session, meeting_id)
            if row.status != "approved":
                raise ConflictError("the draft is not approved yet", reason="not_approved")
            if session.get(MeetingMailing, key) is not None:
                return
            if last is not None and self._newest(session, meeting_id) > last:
                raise ConflictError("sent from another page meanwhile", reason="sent_meanwhile")
            letters = [
                (person, channel)
                for person in self._recipients(session, meeting_id)
                for channel in CHANNELS
                if channel in to.get(person.member_id, ())
                and (person.zalo if channel == "zalo" else person.email)
            ]
            if not letters:
                raise InvalidSendError("nobody can be reached like this", field="members")
            session.add(
                MeetingMailing(
                    id=key, meeting_id=meeting_id, subject=subject, message=message,
                    template=template or self._minutes.template_of(row),
                    sender=sender if mailing else "", created_at=now,
                )
            )  # fmt: skip
            session.flush()
            session.add_all(
                MeetingDelivery(
                    mailing_id=key, member_id=p.member_id, name=p.name, channel=c,
                    state="waiting", at=now,
                )
                for p, c in letters
            )  # fmt: skip
        self._audit.record(
            "meeting.send", "success", actor=actor, target=meeting_id,
            details={c: sum(1 for _, used in letters if used == c) for c in CHANNELS},
        )  # fmt: skip

    def _newest(self, session: Session, meeting_id: str) -> int:
        """The number of the last message of a meeting, 0 without one."""
        mine = select(MeetingMailing.id).where(MeetingMailing.meeting_id == meeting_id)
        found = select(func.max(MeetingDelivery.id)).where(MeetingDelivery.mailing_id.in_(mine))
        return session.scalar(found) or 0

    def again(self, meeting_id: str, ids: Sequence[int], *, actor: str) -> int:
        """Send these again; only what did not arrive, or may not have."""
        with self._lock, self._db.session() as session:
            if self._get(session, meeting_id).status != "approved":
                raise ConflictError("the draft is not approved yet", reason="not_approved")
            mine = select(MeetingMailing.id).where(MeetingMailing.meeting_id == meeting_id)
            # Sent anew from another page meanwhile: only the last try of a person and a
            # channel can be repeated.
            newer = aliased(MeetingDelivery)
            last = ~exists().where(
                newer.mailing_id.in_(mine),
                newer.member_id == MeetingDelivery.member_id,
                newer.channel == MeetingDelivery.channel,
                newer.id > MeetingDelivery.id,
            )
            again = session.scalars(
                select(MeetingDelivery)
                .where(
                    MeetingDelivery.id.in_(ids),
                    MeetingDelivery.mailing_id.in_(mine),
                    MeetingDelivery.state.in_(("failed", "unknown")),
                    last,
                )
                .order_by(MeetingDelivery.id)
            ).all()
            # With a newer number each: a page that still shows the failed one cannot send the
            # same once more (``last`` of :meth:`start`).
            number = session.scalar(select(func.max(MeetingDelivery.id))) or 0
            for row in again:
                number += 1
                row.id, row.state, row.error, row.at = number, "waiting", None, self._clock()
            count = len(again)
        if count:
            self._audit.record(
                "meeting.send", "success", actor=actor, target=meeting_id,
                details={"again": count},
            )  # fmt: skip
        return count

    # ---------------------------------------------------------------------- the worker
    def _pick(self) -> _Letter | None:
        job, unsent = self._next()
        for mailing_id, meeting_id in unsent.items():
            self._tell(mailing_id, meeting_id)
        return job

    def _next(self) -> tuple[_Letter | None, dict[str, str]]:
        """The next message, and the mailings (with their meetings) that lost one meanwhile."""
        now = self._clock()
        unsent: dict[str, str] = {}
        with self._lock, self._db.session() as session:
            if not self._settled:  # cut off by the end of the server
                cut = MeetingDelivery.state == "sending"
                for mailing in session.scalars(
                    select(MeetingMailing)
                    .join(MeetingDelivery, MeetingDelivery.mailing_id == MeetingMailing.id)
                    .where(cut)
                ):
                    unsent[mailing.id] = mailing.meeting_id
                session.execute(
                    update(MeetingDelivery).where(cut).values(state="unknown", error="interrupted")
                )
                self._settled = True
            for row, mailing in session.execute(
                select(MeetingDelivery, MeetingMailing)
                .join(MeetingMailing, MeetingMailing.id == MeetingDelivery.mailing_id)
                .where(MeetingDelivery.state == "waiting")
                .order_by(MeetingDelivery.at, MeetingDelivery.id)
            ).all():
                try:
                    self._get(session, mailing.meeting_id)
                except EveError:  # in the trash meanwhile
                    row.state, row.error = "failed", "stopped"
                    continue
                if row.at < now - TOO_LATE:
                    row.state, row.error = "failed", "late"
                    unsent[mailing.id] = mailing.meeting_id
                    continue
                row.state = "sending"
                job = _Letter(
                    row.id, mailing.id, mailing.meeting_id, row.member_id, row.channel,
                    mailing.subject, mailing.message,
                    "official" if mailing.template == "official" else "business", mailing.sender,
                )  # fmt: skip
                return job, unsent
        return None, unsent

    async def step(self) -> bool:
        """Send one message. False when none waits."""
        job = await asyncio.to_thread(self._pick)
        if job is None:
            return False
        state, error = "sent", None
        try:
            await self._send(job)
        except PostError as exc:
            state, error = "unknown" if exc.unsure else "failed", exc.reason
        except EveError as exc:
            logger.warning("minutes not sent: %s", exc.code)
            state, error = "failed", "error"
        except Exception:
            logger.exception("sending the minutes failed")
            state, error = "unknown", "error"
        await asyncio.to_thread(self._done, job, state, error)
        return True

    async def _send(self, job: _Letter) -> None:
        def prepare() -> tuple[MemberView | None, str, bytes]:
            from eve.meetings.paper_files import to_docx  # heavy: see paper_files

            minutes, template = self._minutes.read(job.meeting, job.template)
            person = next((m for m in self._members.all() if m.id == job.member_id), None)
            data = to_docx(minutes, template, self._clock())
            return person, self._minutes.file_name(minutes, "docx"), data

        try:
            person, name, data = await asyncio.to_thread(prepare)
        except EveError:
            raise
        except Exception as exc:  # nothing has left yet
            logger.exception("the minutes could not be written")
            raise PostError("error") from exc
        if job.channel == "zalo":
            if person is None or person.zalo is None:
                raise PostError("no_address")
            if self.zalo is None:
                raise PostError("zalo_off")
            await self.zalo.send(person.zalo, name, data, job.message)  # it keeps the pace
            return
        if person is None or not person.email:
            raise PostError("no_address")
        if self.mail is None:
            raise PostError("mail_off")
        try:
            mail = letter(job.sender, person.email, job.subject, job.message, name, data)
        except (ValueError, MessageError) as exc:
            raise PostError("no_address") from exc
        await self.mail.send(job.sender, mail)

    def _done(self, job: _Letter, state: str, error: str | None) -> None:
        with self._lock, self._db.session() as session:
            row = session.get(MeetingDelivery, job.id)
            if row is None:
                return
            row.state, row.error, row.at = state, error, self._clock()
        self._tell(job.mailing, job.meeting)

    def _tell(self, mailing_id: str, meeting_id: str) -> None:
        """Once a mailing is over: say how many of its messages did not arrive."""
        with self._db.session() as session:
            states = list(
                session.scalars(
                    select(MeetingDelivery.state).where(MeetingDelivery.mailing_id == mailing_id)
                )
            )
            meeting = session.get(Meeting, meeting_id)
            title = meeting.title if meeting is not None else ""
        if "waiting" in states or "sending" in states:
            return
        bad = sum(1 for s in states if s != "sent")
        if bad:
            self._inbox.add(
                InboxKind.SYSTEM,
                "Biên bản họp chưa gửi hết",
                f"{bad} tin gửi biên bản “{title}” chưa tới nơi. Mở cuộc họp > Biên bản > Gửi để "
                "xem lý do và gửi lại.",
                level=Level.WARNING,
                source_ref=f"meeting:{meeting_id}",
            )
