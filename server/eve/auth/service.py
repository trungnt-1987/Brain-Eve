# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Login, lockout and session lifecycle (SEC-01, SEC-02, ISO 27001 A.8.5).

A session that sits idle is locked on the server, not ended (M9 PR2). While locked it
answers only the session, unlock, lock and logout endpoints; everything else gets
``423 session_locked``. It opens again with the owner's 6-digit PIN while the session is
younger than ``session_quick_unlock_days``, or with password and TOTP at any time.
"""

from __future__ import annotations

import hashlib
import hmac
import itertools
import json
import logging
import math
import re
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

from sqlalchemy import ColumnElement, CursorResult, delete, func, or_, select, update
from sqlalchemy.orm import Session

from eve.auth import devices, passwords, totp
from eve.auth import display as ui_display
from eve.auth import layout as ui_layout
from eve.auth.about import clean_about, read_profile, write_profile
from eve.auth.avatar import AvatarStore, clean_name
from eve.auth.models import AuthSession, User
from eve.auth.throttle import LoginThrottle
from eve.core import notify
from eve.core.config import Settings
from eve.core.db import Database, utcnow
from eve.core.errors import (
    AuthenticationError,
    ConflictError,
    EveError,
    NotFoundError,
    PermissionDeniedError,
)
from eve.security.audit import AuditLog
from eve.security.audit_view import mask
from eve.security.models import AuditEvent
from eve.security.vault import Vault, VaultError

logger = logging.getLogger(__name__)

MAX_LOCKOUT_EXPONENT = 5
#: A secret from "Bật xác thực 2 lớp" must be confirmed with a code within this time.
TWO_FACTOR_PENDING = timedelta(minutes=15)
#: "Để sau" on the reminder to turn two-factor on hides it for this long.
#: Fewer unused recovery codes than this, and the account page suggests a new set.
RECOVERY_LOW = 3
TOUCH_INTERVAL = timedelta(seconds=60)
GENERIC_LOGIN_ERROR = "invalid username, password or code"


_USERNAME_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789._")


class AccountLockedError(PermissionDeniedError):
    """Too many failed logins; ``retry_after`` says when to try again."""

    code = "account_locked"


class RecoveryResetError(EveError):
    """The user name or the recovery code is not valid (one answer for both, so the page does
    not say which accounts exist or have two-factor sign-in)."""

    status_code = 400
    code = "recovery_invalid"


class SessionLockedError(EveError):
    """The session is locked; unlock it with the PIN or with password and TOTP."""

    status_code = 423
    code = "session_locked"


class WrongPinError(EveError):
    """The PIN did not match. ``remaining`` says how many tries are left."""

    status_code = 401
    code = "wrong_pin"


class PinUnavailableError(ConflictError):
    """No PIN is set, or PIN unlock is switched off on this server."""

    code = "pin_unavailable"


class WrongCodeError(EveError):
    """A TOTP code given to confirm an action is wrong or already used.

    Not 401: the session itself is fine, and the web app treats 401 as "signed out".
    """

    code = "wrong_code"


class TotpRequiredError(EveError):
    """The action widens what Eve may do, so it needs a fresh TOTP code (EVE-103, round 6).

    Raised before any code is checked, so asking for one never counts towards the lockout.
    """

    code = "totp_required"


class SecretRequiredError(EveError):
    """The action needs the owner's password or PIN (M12, owner 03/12: in place of TOTP).

    Raised before anything is checked, so asking never counts towards the lockout.
    """

    code = "secret_required"


class TwoFactorStateError(ConflictError):
    """Two-factor sign-in is already on (to turn on) or off (to turn off or renew codes)."""

    code = "two_factor_state"


class TwoFactorExpiredError(EveError):
    """The secret shown by "Bật xác thực 2 lớp" was not confirmed in time: start again."""

    code = "two_factor_expired"


class WrongSecretError(EveError):
    """The password or PIN given to confirm an action is wrong (400, not 401)."""

    code = "wrong_secret"


class WeakPinError(EveError):
    """The PIN is not 6 digits, or is too easy to guess."""

    code = "weak_pin"


class InvalidUsernameError(EveError):
    """Username does not meet the rules."""

    code = "invalid_username"


class WrongPasswordError(EveError):
    """The current password or the TOTP code is wrong (one answer for both, like login).

    Not 401: the session itself is fine, and the web app treats 401 as "signed out".
    """

    code = "wrong_password"


class CurrentSessionError(ConflictError):
    """The device list cannot end the session it is shown in; use Đăng xuất for that."""

    code = "current_session"


def _ghost_key(name: str) -> str:
    """What the lockout of a name nobody has is kept under: never the name itself, which may be
    a password typed into the wrong box."""
    return hashlib.sha256(name.encode("utf-8", "replace")).hexdigest()


def hash_token(token: str) -> str:
    """Session id stored in the database: SHA-256 of the cookie value."""
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _signed_in(row: Any) -> datetime:
    """Last sign-in with password and TOTP (PIN unlocks keep it); old rows lack it."""
    return cast(datetime, row.authenticated_at or row.created_at)


def _signed_in_at() -> ColumnElement[datetime]:
    """:func:`_signed_in` in SQL."""
    return func.coalesce(AuthSession.authenticated_at, AuthSession.created_at)


def session_ref(session_id: str) -> str:
    """The name the device list gives a session: derived from, never equal to, its id.

    The id is what the cookie hashes to, so it is not shown even to the owner. A session
    gets a new id (and so a new ref) every time it is unlocked.
    """
    return hashlib.sha256(f"eve-session-ref:{session_id}".encode("ascii")).hexdigest()[:24]


@dataclass(frozen=True)
class OwnerEnrollment:
    """Returned once when the owner is created or TOTP is reset. Without two-factor sign-in
    (v0.0.3 Đợt 5, 5B: optional) the secret, URI and codes are empty."""

    username: str
    totp_secret: str | None = None
    provisioning_uri: str | None = None
    #: One-time codes for when the phone is lost, shown once (never stored in clear).
    recovery_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Proof:
    """What passed the second step of a sign-in: a TOTP step, a recovery code (with the
    stored codes before and after it was used), or nothing because two-factor is off."""

    step: int | None = None
    recovery_before: str | None = None
    recovery_after: str | None = None

    @property
    def by(self) -> str:
        if self.step is not None:
            return "totp"
        return "recovery" if self.recovery_after is not None else "password"


def account_flags(raw: str | None) -> dict[str, Any]:
    """``users.account_flags`` as a dict; anything malformed counts as no flags."""
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _dump_flags(flags: dict[str, Any]) -> str | None:
    kept = {k: v for k, v in flags.items() if v not in (None, False, "")}
    return json.dumps(kept, separators=(",", ":"), sort_keys=True) if kept else None


@dataclass(frozen=True)
class LoginResult:
    """A new session. ``token`` goes into the cookie and is never stored."""

    token: str
    csrf_token: str
    user_id: int
    username: str
    expires_at: datetime


@dataclass(frozen=True)
class UnlockResult:
    """An unlocked session. Unlocking issues a new cookie value and CSRF token (ASVS 3.2.1)."""

    info: SessionInfo
    token: str
    expires_at: datetime


@dataclass(frozen=True)
class SessionInfo:
    """A validated session."""

    session_id: str
    csrf_token: str
    user_id: int
    username: str
    role: str
    locked: bool = False
    pin_set: bool = False
    lock_minutes: int = 15
    pin_unlock: bool = False
    quick_unlock_days: int = 0
    #: Name shown for the account; empty means "show the sign-in name" (M12 D2-31).
    display_name: str = ""
    #: File name of the profile picture, empty when the letter avatar is shown.
    avatar: str = ""
    #: Sign-in asks for a code from the authenticator app (optional since 5B).
    two_factor: bool = False
    #: Unused recovery codes; 0 when two-factor is off.
    recovery_left: int = 0
    #: The welcome screen has not been finished or skipped yet (new accounts only).
    welcome: bool = False
    #: The password was made by the installer and shown once: suggest changing it.
    generated_password: bool = False
    #: The window of Eve for Windows, signed in by the Windows account (ADR 0029).
    desktop: bool = False
    #: Neither a password nor a PIN was chosen yet (Eve for Windows only).
    no_secret: bool = False
    #: The two steps of the first start on Windows are not finished yet.
    first_run: bool = False
    #: Show the "turn two-factor on" reminder (off, and not put off with "Để sau").

    def csrf_matches(self, presented: str | None) -> bool:
        """Constant-time comparison of the ``X-CSRF-Token`` header."""
        # Bytes, not str: compare_digest raises TypeError on non-ASCII str (would be a 500).
        return bool(presented) and hmac.compare_digest(
            self.csrf_token.encode(), (presented or "").encode("utf-8", "replace")
        )


@dataclass(frozen=True)
class SessionView:
    """One signed-in device as Cài đặt > Tài khoản và bảo mật lists it (round 12 S4)."""

    ref: str
    current: bool
    device: devices.Device
    ip: str | None
    #: The first sign-in of this session, and the last one with password and TOTP.
    created_at: datetime
    authenticated_at: datetime | None
    last_seen_at: datetime
    expires_at: datetime
    locked: bool
    #: Signed in (password and TOTP) at the same time as this device or later, so signing it
    #: out from here needs a fresh TOTP code (Trung 28/11, A10). Always false for this device.
    needs_code: bool


PIN_PATTERN = re.compile(r"\d{6}")
#: ``AuthSession.user_agent`` of the window of Eve for Windows (ADR 0029). Only
#: :meth:`AuthService.desktop_sign_in` writes it: a sign-in that sends it is stored without.
DESKTOP_AGENT = "EveBrain-Windows/"
LOCK_MINUTES_RANGE = (5, 60)


def _minutes(after: timedelta | None) -> int:
    """Lock time as whole minutes for the web app; 0 means auto-lock is off."""
    return 0 if after is None else int(after.total_seconds() // 60)


def check_pin(pin: str) -> None:
    """Six digits, not one digit repeated, not a run like 123456, not a short pattern."""
    if not PIN_PATTERN.fullmatch(pin):
        raise WeakPinError("the PIN must be exactly 6 digits")
    steps = {(int(b) - int(a)) % 10 for a, b in itertools.pairwise(pin)}
    if len(steps) == 1:  # 000000, 123456, 654321, 901234 ...
        raise WeakPinError("the PIN is too easy to guess")
    if pin[:2] * 3 == pin or pin[:3] * 2 == pin:  # 121212, 123123
        raise WeakPinError("the PIN is too easy to guess")


class AuthService:
    """All account and session operations."""

    def __init__(self, db: Database, vault: Vault, audit: AuditLog, settings: Settings) -> None:
        self._db = db
        self._vault = vault
        self._audit = audit
        self._settings = settings
        self.throttle = LoginThrottle(settings.login_max_failures, settings.login_lockout_minutes)
        #: Sign-in names nobody has get the account-wide lockout of a real account, so the
        #: "account temporarily locked" answer does not tell which names exist (SEC1-005).
        self._ghosts = LoginThrottle(
            settings.login_account_max_failures, settings.login_lockout_minutes
        )
        #: Puts a security notice on the bell: (title, body, warning). Set by the core state.
        self.alert: Callable[[str, str, bool], None] | None = None

    def _alert(self, title: str, body: str, *, warn: bool = False) -> None:
        if self.alert is None:
            return
        try:
            self.alert(title, body, warn)
        except Exception:  # a notice must never undo the change it reports
            logger.warning("security notice not shown", exc_info=True)

    # ---- owner management (CLI) -------------------------------------------------------

    def has_owner(self) -> bool:
        """True once the owner account exists."""
        with self._db.session() as session:
            count = session.scalar(select(func.count()).select_from(User))
            return bool(count)

    @staticmethod
    def clean_username(username: str) -> str:
        """The sign-in name as stored, or :class:`InvalidUsernameError`."""
        username = username.strip().lower()
        if not 3 <= len(username) <= 64 or not set(username) <= _USERNAME_CHARS:
            raise InvalidUsernameError("username must be 3-64 of a-z, 0-9, '.' or '_'")
        return username

    def create_owner(
        self,
        username: str,
        password: str,
        *,
        secret: str | None = None,
        totp_step: int | None = None,
        actor: str = "cli",
        two_factor: bool = True,
        generated: bool = False,
        desktop: bool = False,
    ) -> OwnerEnrollment:
        """Create the single owner account. Two-factor sign-in is optional (v0.0.3 Đợt 5,
        5B): ``two_factor=False`` and no ``secret`` makes a password-only account that can turn
        it on later in Cài đặt. ``secret`` is given by the first setup in the browser (setup
        code, D2), which has already checked a code from it at ``totp_step``: that code cannot
        be used again to sign in. ``generated``: the installer made the password and showed it
        once, so the account page suggests changing it. ``desktop``: Eve for Windows made
        a password nobody knows, because the Windows account signs in (ADR 0029)."""
        username = self.clean_username(username)
        passwords.check_policy(password, username)
        if self.has_owner():
            raise ConflictError("an owner account already exists")
        if secret is None and two_factor:
            secret = totp.new_secret()
        codes = totp.new_recovery_codes() if secret else []
        flags = _dump_flags(
            {"first_run": True, "no_password": True}  # nosec B105  # a flag, not a password
            if desktop
            else {"welcome": True, "generated_password": generated}
        )
        with self._db.session() as session:
            session.add(
                User(
                    username=username,
                    password_hash=passwords.hash_password(password),
                    totp_secret_enc=self._vault.encrypt(secret) if secret else None,
                    totp_last_step=totp_step if secret else None,
                    totp_recovery=totp.store_recovery(codes) if codes else None,
                    account_flags=flags,
                    # Nobody could open an idle lock without a password or a PIN.
                    lock_minutes=0 if desktop else None,
                    role="owner",
                )
            )
        self._audit.record(
            "user.create",
            "success",
            actor=actor,
            target=username,
            details={"two_factor": bool(secret), "generated_password": generated},
        )
        if not secret:
            return OwnerEnrollment(username)
        return OwnerEnrollment(
            username, secret, totp.provisioning_uri(secret, username), tuple(codes)
        )

    def reset_password(self, username: str, password: str) -> None:
        """Set a new password, unlock the account and end every session."""
        passwords.check_policy(password, username)
        with self._db.session() as session:
            user = self._user_by_name(session, username)
            user.password_hash = passwords.hash_password(password)
            user.account_flags = _dump_flags(
                {**account_flags(user.account_flags), "no_password": False}  # nosec B105
            )
            user.failed_logins = 0
            user.locked_until = None
            self._revoke_all(session, user.id)
        self._audit.record("user.password_reset", "success", actor="cli", target=username)

    def reset_totp(self, username: str) -> OwnerEnrollment:
        """Issue a new TOTP secret and recovery codes, and end every session."""
        secret = totp.new_secret()
        codes = totp.new_recovery_codes()
        with self._db.session() as session:
            user = self._user_by_name(session, username)
            user.totp_secret_enc = self._vault.encrypt(secret)
            user.totp_last_step = None
            user.totp_recovery = totp.store_recovery(codes)
            user.totp_pending_enc = None
            user.totp_pending_at = None
            self._revoke_all(session, user.id)
            name = user.username
        self._audit.record("user.totp_reset", "success", actor="cli", target=name)
        return OwnerEnrollment(name, secret, totp.provisioning_uri(secret, name), tuple(codes))

    def remove_totp(self, username: str) -> None:
        """Turn two-factor sign-in off from the server's command line (phone and recovery
        codes both lost), and end every session."""
        with self._db.session() as session:
            user = self._user_by_name(session, username)
            user.totp_secret_enc = None
            user.totp_last_step = None
            user.totp_recovery = None
            user.totp_pending_enc = None
            user.totp_pending_at = None
            self._revoke_all(session, user.id)
            name = user.username
        self._audit.record(
            "user.totp_reset", "success", actor="cli", target=name, details={"off": True}
        )
        self._alert(
            "Xác thực 2 lớp vừa bị tắt trên máy chạy Eve",
            f"Tài khoản {name}: lệnh trên máy chạy Eve đã tắt xác thực 2 lớp và đăng xuất mọi "
            "thiết bị. Nếu không phải bạn làm, đổi mật khẩu và bật lại ngay.",
            warn=True,
        )

    def unlock(self, username: str) -> None:
        """Clear a lockout: the account's (database) and every client's.

        The client locks live in the memory of the running server, and this command runs in
        another process: the server sees the ``user.unlock`` event written here the next time
        a locked client tries, and lets it in (QA1-001, :meth:`_reserve_try`)."""
        with self._db.session() as session:
            user = self._user_by_name(session, username)
            user.failed_logins = 0
            user.lockouts = 0
            user.locked_until = None
        self.throttle.reset()
        self._audit.record("user.unlock", "success", actor="cli", target=username)

    def mask_unknown_names(self) -> int:
        """Clean-up at every start (SEC1-004): versions up to v0.1.27 stored the name of a
        failed sign-in as typed, also when no account has it. Such a name may be a password
        typed into the wrong box, so only its first character and length stay. Returns how
        many events were changed."""
        changed = 0
        with self._db.session() as session:
            names = set(session.scalars(select(User.username)))
            rows = session.scalars(
                select(AuditEvent).where(
                    AuditEvent.action.in_(("auth.login", "auth.password_recovery")),
                    AuditEvent.outcome != "success",
                    AuditEvent.target.is_not(None),
                    AuditEvent.target.not_like("%…(%)"),
                )
            )
            for row in rows:
                if row.target and row.target not in names:
                    row.target = mask(row.target)
                    changed += 1
        return changed

    def reencrypt_totp(self) -> int:
        """Re-encrypt TOTP secrets under the newest master key."""
        count = 0
        with self._db.session() as session:
            for user in session.scalars(select(User).where(User.totp_secret_enc.is_not(None))):
                user.totp_secret_enc = self._vault.rotate(user.totp_secret_enc or "")
                count += 1
            # A secret waiting for its first code is simply dropped: start again.
            session.execute(
                update(User)
                .where(User.totp_pending_enc.is_not(None))
                .values(totp_pending_enc=None, totp_pending_at=None)
                .execution_options(synchronize_session=False)
            )
        return count

    # ---- login and sessions -----------------------------------------------------------

    def login(
        self,
        username: str,
        password: str,
        code: str,
        *,
        ip: str | None = None,
        user_agent: str | None = None,
        replaces: str | None = None,
    ) -> LoginResult:
        """Check password and TOTP. Same error for every failure.

        ``replaces`` is the session id of the cookie the browser still sends, if any. Its row
        is ended with the sign-in, because the new cookie overwrites it: otherwise it would
        keep one of the ``session_max_per_user`` places that nobody can use.

        Lockout has two levels: the client IP after ``login_max_failures`` failures, and the
        account after ``login_account_max_failures`` failures from all clients together.
        Counters are updated with single SQL statements so parallel requests cannot skip
        them, and the TOTP step is claimed atomically so a code works only once.
        """
        name = username.strip().lower()
        client = ip or "unknown"
        now = utcnow()
        user, proof = self._authenticate(name, password, code, ip, now)
        if (user_agent or "").startswith(DESKTOP_AGENT):
            user_agent = None  # the name of the Windows app's own session, never of a browser
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(32)
        expires = now + self.session_lifetime
        evicted: list[Any] = []
        with self._db.session() as session:
            claimed = self._claim_step(session, user, proof, password, now)
            if claimed:
                self._purge_user_sessions(session, user.id, now)
                if replaces:
                    self._end_replaced(session, user.id, replaces, now)
                evicted = self._make_room(session, user.id, now)
                session.add(
                    AuthSession(
                        id=hash_token(token),
                        user_id=user.id,
                        created_at=now,
                        authenticated_at=self._next_sign_in(session, user.id, now),
                        last_seen_at=now,
                        expires_at=expires,
                        csrf_token=csrf,
                        ip=ip,
                        user_agent=(user_agent or "")[:256] or None,
                    )
                )
        if not claimed:
            # Another request used this TOTP step first, or the account was just locked.
            self._fail(user.id, name, ip, "totp_replay", now)
            raise AuthenticationError(GENERIC_LOGIN_ERROR)
        self.throttle.success(client)
        device = devices.describe(user_agent)
        self._audit.record(
            "auth.login",
            "success",
            actor=name,
            ip=ip,
            details={
                "browser": device.browser,
                "os": device.os,
                "kind": device.kind,
                "new_device": self._is_new_device(name, device, now),
                "by": proof.by,
            },
        )
        if proof.recovery_after is not None:
            left = len(totp.recovery_rows(proof.recovery_after))
            self._audit.record(
                "auth.recovery_code", "success", actor=name, ip=ip, details={"left": left}
            )
            self._alert(
                "Có người đăng nhập bằng mã khôi phục",
                f"Tài khoản {name} vừa đăng nhập bằng một mã khôi phục, còn {left} mã. Nếu "
                "không phải bạn, đổi mật khẩu và tạo bộ mã khôi phục mới ngay.",
                warn=True,
            )
        for row in evicted:
            # ``ip`` is where the new sign-in came from; the device that was signed out is
            # named by its ref, its own address and the time it had signed in.
            gone = devices.describe(row.user_agent)
            self._audit.record(
                "account.session_limit",
                "success",
                actor=name,
                target=session_ref(row.id),
                ip=ip,
                details={
                    "browser": gone.browser,
                    "os": gone.os,
                    "device_ip": row.ip,
                    "signed_in": _signed_in(row).isoformat(),
                    "limit": self._settings.session_max_per_user,
                },
            )
        return LoginResult(token, csrf, user.id, user.username, expires)

    def forget_desktop_cookies(self) -> None:
        """The window's session stays, with its lock, but no cookie opens it any more: the
        window asks for a new one each time the server starts."""
        with self._db.session() as session:
            session.execute(
                update(AuthSession)
                .where(AuthSession.user_agent.startswith(DESKTOP_AGENT, autoescape=True))
                .values(id=func.lower(func.hex(func.randomblob(32))))
            )

    def owner_has_pin(self) -> bool:
        with self._db.session() as session:
            return bool(
                session.scalar(
                    select(User.pin_hash)
                    .where(User.role == "owner", User.is_active.is_(True))
                    .limit(1)
                )
            )

    def desktop_sign_in(
        self, agent: str, *, ip: str | None = None, opening: bool = False
    ) -> LoginResult:
        """A session for the window of Eve for Windows, without a password: Windows already
        signed this person in, and only the app that started the server can ask (ADR 0029).

        It replaces the window's earlier session. A window that was locked opens locked again,
        and so does one whose session was ended (wrong PINs, or signed out from another device):
        closing and opening the app is no way around the lock. ``opening``: the program just
        started, so an owner with a PIN is asked for it.
        """
        now = utcnow()
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(32)
        with self._db.session() as session:
            user = session.scalar(
                select(User).where(User.role == "owner", User.is_active.is_(True)).limit(1)
            )
            if user is None:
                raise AuthenticationError("no owner account yet")
            earlier = session.scalars(
                select(AuthSession)
                .where(
                    AuthSession.user_id == user.id,
                    AuthSession.user_agent.startswith(DESKTOP_AGENT, autoescape=True),
                )
                .order_by(AuthSession.created_at.desc(), AuthSession.last_seen_at.desc())
            ).all()
            can_open = self._has_secret(user)
            locked = (opening and bool(user.pin_hash)) or (
                bool(earlier)
                and can_open
                and (
                    earlier[0].locked_at is not None
                    or earlier[0].revoked_at is not None
                    or self._idle_locked(earlier[0], now)
                )
            )
            signed_in = _signed_in(earlier[0]) if locked and earlier else None
            for row in earlier:
                session.delete(row)
            session.flush()
            fresh = AuthSession(
                id=hash_token(token),
                user_id=user.id,
                created_at=now,
                # A locked window keeps its PIN window: opening the app is no full sign-in.
                authenticated_at=signed_in or self._next_sign_in(session, user.id, now),
                last_seen_at=now,
                expires_at=now + self.session_lifetime,
                locked_at=now if locked else None,
                csrf_token=csrf,
                ip=ip,
                user_agent=f"{DESKTOP_AGENT}{agent}"[:256],
            )
            session.add(fresh)
            result = LoginResult(token, csrf, user.id, user.username, fresh.expires_at)
        self._audit.record(
            "auth.login",
            "success",
            actor=result.username,
            ip=ip,
            details={"by": "windows", "locked": locked},
        )
        return result

    def lock_desktop(self, *, reason: str = "user") -> bool:
        """Lock the window of Eve for Windows (tray menu, or Windows locked its screen).

        Returns False, and locks nothing, while there is no PIN and no password to open it."""
        now = utcnow()
        with self._db.session() as session:
            rows = session.scalars(
                select(AuthSession).where(
                    AuthSession.user_agent.startswith(DESKTOP_AGENT, autoescape=True),
                    AuthSession.revoked_at.is_(None),
                )
            ).all()
            if not rows or not self._has_secret(rows[0].user):
                return False
            name = rows[0].user.username
            open_rows = [row for row in rows if row.locked_at is None]
            for row in open_rows:
                row.locked_at = now
        if open_rows:
            self._audit.record("auth.lock", "success", actor=name, details={"reason": reason})
        return True

    def desktop_locked(self) -> bool:
        """The window of Eve for Windows shows the lock screen now."""
        now = utcnow()
        with self._db.session() as session:
            row = session.scalar(
                select(AuthSession)
                .where(
                    AuthSession.user_agent.startswith(DESKTOP_AGENT, autoescape=True),
                    AuthSession.revoked_at.is_(None),
                )
                .limit(1)
            )
            return row is not None and (row.locked_at is not None or self._idle_locked(row, now))

    @staticmethod
    def _not_desktop() -> ColumnElement[bool]:
        """Every session but the Windows app's own: the next one looks at how it ended."""
        return func.coalesce(AuthSession.user_agent, "").not_like(f"{DESKTOP_AGENT}%")

    @staticmethod
    def _has_secret(user: User) -> bool:
        """The owner knows a password or a PIN. Only an account made by Eve for Windows starts
        without: it has a random password that was never shown."""
        return bool(user.pin_hash) or not account_flags(user.account_flags).get("no_password")

    def protect(self, user_id: int, pin: str, password: str, *, ip: str | None = None) -> None:
        """The first PIN and the first password of an account that has neither (ADR 0029). The
        password opens Eve when the PIN is forgotten, and signs in from other devices."""
        user = self._load(user_id)
        if self._has_secret(user):
            raise ConflictError("this account already has a password or a PIN")
        check_pin(pin)
        passwords.check_policy(password, user.username)
        with self._db.session() as session:
            row = session.get(User, user_id)
            if row is None or self._has_secret(row):
                raise ConflictError("this account already has a password or a PIN")
            row.pin_hash = passwords.hash_password(pin)
            row.pin_failed = 0
            row.password_hash = passwords.hash_password(password)
            row.account_flags = _dump_flags(
                {**account_flags(row.account_flags), "no_password": False}  # nosec B105
            )
        self._audit.record("account.password", "success", actor=user.username, ip=ip)
        self._audit.record("auth.pin_set", "success", actor=user.username, ip=ip)

    def finish_first_run(self, user_id: int) -> None:
        """The two steps of the first start on Windows are done: not shown again."""
        self._update_flags(user_id, first_run=False)

    @property
    def session_lifetime(self) -> timedelta:
        """How long a session lives after a full sign-in, locked or not."""
        return max(
            timedelta(hours=self._settings.session_absolute_hours),
            timedelta(days=self._settings.session_quick_unlock_days),
        )

    def _authenticate(
        self,
        name: str,
        password: str,
        code: str,
        ip: str | None,
        now: datetime,
        action: str = "auth.login",
    ) -> tuple[User, _Proof]:
        """Check lockouts, password and, when two-factor is on, a TOTP or recovery code.
        Returns the user and what to claim.

        With two-factor on, a right password without any code raises
        :class:`TotpRequiredError` (the sign-in page then asks for the code). That is not
        counted as a failure: nothing wrong was typed yet (as ma_nguon-mau ``needs_2fa``).
        """
        client = ip or "unknown"
        with self._db.session() as session:
            user = session.scalar(select(User).where(User.username == name))
            if user is not None:
                session.expunge(user)
        known = user is not None and user.is_active
        wait = self._reserve_try(client, now)
        if wait:
            passwords.burn_time(password)
            self._audit.record(
                action,
                "locked",
                target=name if known else mask(name),
                ip=ip,
                details={"scope": "client"},
            )
            raise AccountLockedError("too many failed attempts", retry_after=wait)
        if user is None or not user.is_active:
            passwords.burn_time(password)
            self._ghost_locked(name, client, now, action, ip)
            self._fail(None, name, ip, "unknown_user", now, action)
            raise AuthenticationError(GENERIC_LOGIN_ERROR)
        if user.locked_until and user.locked_until > now:
            passwords.burn_time(password)
            self.throttle.release(client)
            wait = math.ceil((user.locked_until - now).total_seconds())
            self._audit.record(action, "locked", target=name, ip=ip, details={"scope": "account"})
            raise AccountLockedError("account temporarily locked", retry_after=max(1, wait))

        password_ok = passwords.verify_password(user.password_hash, password)
        if not password_ok:
            self._fail(user.id, name, ip, "bad_password", now, action)
            raise AuthenticationError(GENERIC_LOGIN_ERROR)
        if not user.totp_secret_enc:
            return user, _Proof()
        given = (code or "").strip()
        if not given:
            self.throttle.release(client)
            raise TotpRequiredError("this account signs in with a code from the authenticator app")
        proof = self._second_factor(user, given)
        if proof is None:
            self._fail(user.id, name, ip, "bad_totp", now, action)
            raise AuthenticationError(GENERIC_LOGIN_ERROR)
        return user, proof

    def _second_factor(self, user: User, code: str) -> _Proof | None:
        """A TOTP code, or else one of the recovery codes. Nothing is claimed here.

        A secret that no longer decrypts (master key changed) still asks for a code: only a
        recovery code gets in then, never the password alone (fail closed, as ma_nguon-mau).
        """
        try:
            secret: str | None = self._vault.decrypt(user.totp_secret_enc or "")
        except VaultError:
            secret = None
        step = totp.verify(secret, code, user.totp_last_step) if secret else None
        if step is not None:
            return _Proof(step=step)
        after = totp.use_recovery(user.totp_recovery, code)
        if after is None:
            return None
        return _Proof(recovery_before=user.totp_recovery, recovery_after=after)

    def _claim_step(
        self, session: Session, user: User, proof: _Proof, password: str | None, now: datetime
    ) -> bool:
        """Use the TOTP step or the recovery code once. With the password too, it is a full
        sign-in: counters reset.

        ``password=None`` is a check without a sign-in (password change), which claims the
        proof and leaves the login counters alone. Without two-factor the claim only checks
        that two-factor is still off, so turning it on meanwhile is never skipped.
        """
        values: dict[str, object] = {}
        if proof.step is not None:
            values["totp_last_step"] = proof.step
            second: ColumnElement[bool] = or_(
                User.totp_last_step.is_(None), User.totp_last_step < proof.step
            )
        elif proof.recovery_after is not None:
            values["totp_recovery"] = proof.recovery_after
            second = User.totp_recovery == proof.recovery_before
        else:
            values["updated_at"] = now
            second = User.totp_secret_enc.is_(None)
        if password is not None:
            values.update(
                failed_logins=0, lockouts=0, locked_until=None, last_login_at=now, pin_failed=0
            )
            if passwords.needs_rehash(user.password_hash):
                values["password_hash"] = passwords.hash_password(password)
        result = session.execute(
            update(User)
            .where(
                User.id == user.id,
                second,
                or_(User.locked_until.is_(None), User.locked_until <= now),
            )
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        return cast("CursorResult[Any]", result).rowcount == 1

    def confirm_totp(self, user_id: int, code: str, *, ip: str | None = None) -> None:
        """Re-check the owner's TOTP before a destructive action (EVE-095: delete a project).
        With two-factor off (5B) the value is the password or PIN, checked by
        :meth:`confirm_secret` (400 ``wrong_secret``).

        The matched step is claimed atomically, so the same code cannot confirm twice or be
        reused for a login. A wrong code counts towards the login lockout and raises
        :class:`WrongCodeError` (400, not 401: the web app treats 401 as "signed out").
        """
        now = utcnow()
        with self._db.session() as session:
            user = session.get(User, user_id)
            if user is not None:
                session.expunge(user)
        if user is not None and user.is_active and not user.totp_secret_enc:
            # Two-factor is off (5B): the password or PIN confirms instead.
            self.confirm_secret(user_id, code, ip=ip)
            return
        if user is None or not user.is_active or not user.totp_secret_enc:
            raise WrongCodeError("the code is not valid")
        if user.locked_until and user.locked_until > now:
            wait = math.ceil((user.locked_until - now).total_seconds())
            raise AccountLockedError("account temporarily locked", retry_after=max(1, wait))
        secret = self._vault.decrypt(user.totp_secret_enc)
        step = totp.verify(secret, code, user.totp_last_step)
        claimed = 0
        if step is not None:
            with self._db.session() as session:
                result = session.execute(
                    update(User)
                    .where(
                        User.id == user.id,
                        or_(User.totp_last_step.is_(None), User.totp_last_step < step),
                    )
                    .values(totp_last_step=step)
                    .execution_options(synchronize_session=False)
                )
                claimed = cast("CursorResult[Any]", result).rowcount
        if claimed != 1:
            locked = self._register_account_failure(user.id, now)
            self._audit.record(
                "auth.totp_confirm",
                "failure",
                actor=user.username,
                ip=ip,
                details={"account_locked": locked},
            )
            raise WrongCodeError("the code is not valid")
        self._audit.record("auth.totp_confirm", "success", actor=user.username, ip=ip)

    def confirm_secret(self, user_id: int, secret: str, *, ip: str | None = None) -> None:
        """Re-check the owner before an action that widens what Eve may do: the account
        password, or the PIN when one is set (M12, owner 03/12: replaces TOTP for these).

        A wrong value counts towards the login lockout like a wrong TOTP code, so the PIN's
        million values cannot be walked through here.
        """
        now = utcnow()
        with self._db.session() as session:
            user = session.get(User, user_id)
            if user is not None:
                session.expunge(user)
        if user is None or not user.is_active:
            passwords.burn_time(secret)
            raise WrongSecretError("the password or PIN is not valid")
        if user.locked_until and user.locked_until > now:
            passwords.burn_time(secret)
            wait = math.ceil((user.locked_until - now).total_seconds())
            raise AccountLockedError("account temporarily locked", retry_after=max(1, wait))
        if not self._has_secret(user):
            # Eve for Windows before a PIN is set: the only way in is the window that Windows
            # itself signed in, so there is nothing more to ask (ADR 0029).
            self._audit.record(
                "auth.secret_confirm",
                "success",
                actor=user.username,
                ip=ip,
                details={"by": "windows"},
            )
            return
        by_pin = bool(user.pin_hash) and len(secret) == 6 and secret.isdigit()
        ok = (by_pin and passwords.verify_password(user.pin_hash or "", secret)) or (
            passwords.verify_password(user.password_hash, secret)
        )
        if not ok:
            locked = self._register_account_failure(user.id, now)
            self._audit.record(
                "auth.secret_confirm",
                "failure",
                actor=user.username,
                ip=ip,
                details={"account_locked": locked},
            )
            raise WrongSecretError("the password or PIN is not valid")
        self._audit.record("auth.secret_confirm", "success", actor=user.username, ip=ip)

    def _register_account_failure(self, user_id: int, now: datetime) -> bool:
        """Atomically count an account-wide failure. Returns True if the account got locked."""
        limit = self._settings.login_account_max_failures
        with self._db.session() as session:
            failed, lockouts = session.execute(
                update(User)
                .where(User.id == user_id)
                .values(failed_logins=User.failed_logins + 1)
                .returning(User.failed_logins, User.lockouts)
                .execution_options(synchronize_session=False)
            ).one()
            if failed < limit:
                return False
            factor = 2 ** min(lockouts, MAX_LOCKOUT_EXPONENT)
            session.execute(
                update(User)
                .where(User.id == user_id)
                .values(
                    failed_logins=0,
                    lockouts=User.lockouts + 1,
                    locked_until=now
                    + timedelta(minutes=self._settings.login_lockout_minutes * factor),
                )
                .execution_options(synchronize_session=False)
            )
            return True

    def _reserve_try(self, client: str, now: datetime) -> int:
        """Take one of the client's tries before anything is checked (SEC1-003). Returns 0, or
        the seconds to wait. Every path after a 0 settles the try: :meth:`_fail`,
        ``throttle.success`` or ``throttle.release``.

        A client that is locked gets in again once the administrator ran ``eve owner unlock``
        (or ``reset-password``) after the lock was made: the command runs in another process
        and leaves an audit event, which is looked up only here, for a client that would
        otherwise be turned away (QA1-001)."""
        wait = self.throttle.reserve(client, now)
        if not wait:
            return 0
        with self._db.session() as session:
            unlocked = session.scalar(
                select(AuditEvent.ts)
                .where(
                    # A password set from the command line unlocks too (``reset_password``).
                    AuditEvent.action.in_(("user.unlock", "user.password_reset")),
                    AuditEvent.outcome == "success",
                )
                .order_by(AuditEvent.id.desc())
                .limit(1)
            )
        if unlocked is None:
            return wait
        if unlocked.tzinfo is None:
            unlocked = unlocked.replace(tzinfo=UTC)
        self.throttle.forgive(unlocked)
        return self.throttle.reserve(client, now)

    def _ghost_locked(
        self, name: str, client: str, now: datetime, action: str, ip: str | None
    ) -> None:
        """Raise the answer of a locked account for a name nobody has that failed as often as
        locks a real account (SEC1-005). The reserved try goes back, as for a real account."""
        wait = self._ghosts.wait_seconds(_ghost_key(name), now)
        if not wait:
            return
        self.throttle.release(client)
        self._audit.record(action, "locked", target=mask(name), ip=ip, details={"scope": "account"})
        raise AccountLockedError("account temporarily locked", retry_after=wait)

    def _fail(
        self,
        user_id: int | None,
        name: str,
        ip: str | None,
        reason: str,
        now: datetime,
        action: str = "auth.login",
    ) -> None:
        client_locked = self.throttle.fail(ip or "unknown", now)
        if user_id is not None:
            account_locked = self._register_account_failure(user_id, now)
        else:
            account_locked = self._ghosts.fail(_ghost_key(name), now)
        self._audit.record(
            action,
            "failure",
            # A name nobody has may be a password typed into the wrong box: only its first
            # character and its length reach the database, the backups and the server log
            # (SEC1-004).
            target=name if user_id is not None else mask(name),
            ip=ip,
            details={
                "reason": reason,
                "client_locked": client_locked,
                "account_locked": account_locked,
            },
        )

    def _purge_user_sessions(self, session: Session, user_id: int, now: datetime) -> None:
        """Drop the user's sessions that can no longer be used. Locked ones stay."""
        for row in session.scalars(
            select(AuthSession).where(
                AuthSession.user_id == user_id,
                (AuthSession.expires_at <= now) | (AuthSession.revoked_at.is_not(None)),
                self._not_desktop(),
            )
        ):
            session.delete(row)

    def _is_new_device(self, name: str, device: devices.Device, now: datetime) -> bool:
        """Whether no sign-in of the last 90 days came from this kind of browser and system
        ("Đăng nhập trên thiết bị lạ" in the security log, Trung 28/11). Before any sign-in
        recorded the device (first sign-in, or the first after this update) nothing is new."""
        since = now - timedelta(days=90)
        with self._db.session() as session:
            earlier: Sequence[Any] = session.scalars(
                select(AuditEvent.details).where(
                    AuditEvent.action == "auth.login",
                    AuditEvent.outcome == "success",
                    AuditEvent.actor == name,
                    AuditEvent.ts >= since,
                )
            ).all()
        seen = {
            (d.get("browser"), d.get("os"), d.get("kind"))
            for d in earlier
            if isinstance(d, dict) and "kind" in d
        }
        return bool(seen) and (device.browser, device.os, device.kind) not in seen

    def _make_room(self, session: Session, user_id: int, now: datetime) -> list[Any]:
        """End the sessions signed in longest ago, so that the sign-in about to be added keeps
        the user within ``session_max_per_user`` devices (Trung 28/11). Locked sessions count:
        they still open with the PIN. "Signed in" is the last sign-in with password and TOTP,
        the time the device list shows; a PIN unlock keeps it, a password unlock renews it.

        Runs after the TOTP step was claimed, which updates the user's row, so two sign-ins of
        the same user cannot both count the same sessions. Returns the rows the UPDATE really
        ended (RETURNING): a session unlocked meanwhile has a new id, is not ended and is not
        reported as signed out.
        """
        live = session.scalars(
            select(AuthSession.id)
            .where(
                AuthSession.user_id == user_id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
            )
            .order_by(_signed_in_at().desc(), AuthSession.created_at.desc(), AuthSession.id.desc())
        ).all()
        oldest = live[max(self._settings.session_max_per_user - 1, 0) :]
        if not oldest:
            return []
        return list(
            session.execute(
                update(AuthSession)
                .where(AuthSession.id.in_(oldest), AuthSession.revoked_at.is_(None))
                .values(revoked_at=now)
                .returning(
                    AuthSession.id,
                    AuthSession.user_agent,
                    AuthSession.ip,
                    AuthSession.authenticated_at,
                    AuthSession.created_at,
                )
                .execution_options(synchronize_session=False)
            ).all()
        )

    @staticmethod
    def _end_replaced(session: Session, user_id: int, session_id: str, now: datetime) -> None:
        """End the session whose cookie a new sign-in overwrites (same user only)."""
        session.execute(
            update(AuthSession)
            .where(
                AuthSession.id == session_id,
                AuthSession.user_id == user_id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
            .execution_options(synchronize_session=False)
        )

    @staticmethod
    def _next_sign_in(session: Session, user_id: int, now: datetime) -> datetime:
        """Time stamp of a new sign-in with password and TOTP: ``now``, but always later than
        every live sign-in of the user. The device list asks for a code only to end a device
        signed in at the same time or later, so if the server clock stepped back (NTP, a VM
        snapshot restored) a stolen older session must still not look newer (review L2)."""
        newest = session.scalar(
            select(func.max(_signed_in_at())).where(
                AuthSession.user_id == user_id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
            )
        )
        if newest is None or newest < now:
            return now
        return newest + timedelta(microseconds=1)

    def lock_after(self, user: User) -> timedelta | None:
        """Idle time before a session locks: the owner's choice, capped by the server.

        ``None`` when the owner switched auto-lock off (``lock_minutes`` 0, M12): the session
        then stays open until it expires or the owner locks it.
        """
        if user.lock_minutes == 0:
            return None
        minutes = user.lock_minutes or self._settings.session_lock_minutes_default
        return timedelta(minutes=min(minutes, self._settings.session_idle_minutes))

    def _idle_locked(self, row: AuthSession, now: datetime) -> bool:
        """The session has been idle for longer than its owner's lock time."""
        after = self.lock_after(row.user) if self._has_secret(row.user) else None
        return after is not None and now - row.last_seen_at >= after

    def _pin_unlock(self, row: AuthSession, now: datetime) -> bool:
        """The PIN opens this session: set, switched on, and the last full sign-in is recent."""
        days = self._settings.session_quick_unlock_days
        since = row.authenticated_at or row.created_at
        return bool(row.user.pin_hash) and days > 0 and now - since < timedelta(days=days)

    def _info(self, row: AuthSession) -> SessionInfo:
        user = row.user
        flags = account_flags(user.account_flags)
        on = bool(user.totp_secret_enc)
        welcome = bool(flags.get("welcome"))
        return SessionInfo(
            row.id,
            row.csrf_token,
            user.id,
            user.username,
            user.role,
            locked=row.locked_at is not None,
            pin_set=bool(user.pin_hash),
            lock_minutes=_minutes(self.lock_after(user)),
            pin_unlock=self._pin_unlock(row, utcnow()),
            quick_unlock_days=self._settings.session_quick_unlock_days,
            display_name=user.display_name or "",
            avatar=user.avatar or "",
            two_factor=on,
            recovery_left=len(totp.recovery_rows(user.totp_recovery)),
            welcome=welcome,
            generated_password=bool(flags.get("generated_password")),
            desktop=(row.user_agent or "").startswith(DESKTOP_AGENT),
            no_secret=not self._has_secret(user),
            first_run=bool(flags.get("first_run")),
        )

    def _live_row(self, session: Session, token: str | None, now: datetime) -> AuthSession:
        if not token:
            raise AuthenticationError("not signed in")
        row = session.get(AuthSession, hash_token(token))
        if (
            row is None
            or row.revoked_at is not None
            or row.expires_at <= now
            or not row.user.is_active
        ):
            raise AuthenticationError("session expired")
        return row

    def validate(
        self, token: str | None, *, allow_locked: bool = False, touch: bool = True
    ) -> SessionInfo:
        """Resolve a cookie value to a live session.

        A session idle for longer than :meth:`lock_after` is locked here, on the server.
        Locked sessions raise :class:`SessionLockedError` unless ``allow_locked`` is set
        (the session, unlock, lock and logout endpoints). ``touch=False`` is for background
        requests such as the live inbox stream, which must not count as the owner using Eve.
        """
        now = utcnow()
        with self._db.session() as session:
            row = self._live_row(session, token, now)
            newly_locked = False
            if row.locked_at is None and self._idle_locked(row, now):
                row.locked_at = now
                newly_locked = True
            elif row.locked_at is None and touch and now - row.last_seen_at >= TOUCH_INTERVAL:
                row.last_seen_at = now
            info = self._info(row)
        if newly_locked:
            self._audit.record(
                "auth.lock", "success", actor=info.username, details={"reason": "idle"}
            )
        if info.locked and not allow_locked:
            raise SessionLockedError("session locked")
        return info

    def lock(self, session_id: str, *, actor: str | None = None, ip: str | None = None) -> None:
        """Lock one session now (the Khoá button, or the web app's own idle timer)."""
        with self._db.session() as session:
            row = session.get(AuthSession, session_id)
            if row is None or row.revoked_at is not None or row.locked_at is not None:
                return
            if not self._has_secret(row.user):
                return  # nothing could open it again
            row.locked_at = utcnow()
        self._audit.record("auth.lock", "success", actor=actor, ip=ip, details={"reason": "user"})

    def _reissue(
        self, session: Session, row: AuthSession, now: datetime, ip: str | None, *, full: bool
    ) -> tuple[str, AuthSession]:
        """Replace an unlocked session with a new cookie value and CSRF token.

        ``full`` (password and TOTP) also starts a new lifetime and PIN window.
        """
        token = secrets.token_urlsafe(32)
        fresh = AuthSession(
            id=hash_token(token),
            user_id=row.user_id,
            created_at=row.created_at,
            authenticated_at=(
                self._next_sign_in(session, row.user_id, now) if full else _signed_in(row)
            ),
            last_seen_at=now,
            expires_at=now + self.session_lifetime if full else row.expires_at,
            csrf_token=secrets.token_urlsafe(32),
            ip=ip or row.ip,
            user_agent=row.user_agent,
        )
        # Only a session nobody revoked meanwhile is replaced: a sign-out from another device
        # that lands between reading the row and this point must not be undone.
        gone = session.execute(
            delete(AuthSession)
            .where(AuthSession.id == row.id, AuthSession.revoked_at.is_(None))
            .execution_options(synchronize_session=False)
        )
        if cast("CursorResult[Any]", gone).rowcount != 1:
            raise AuthenticationError("session expired")
        session.expunge(row)
        session.add(fresh)
        session.flush()
        return token, fresh

    def unlock_with_pin(
        self, session_id: str, pin: str, *, ip: str | None = None
    ) -> UnlockResult | SessionInfo:
        """Open a locked session with the PIN.

        Each try is counted before the PIN is checked, with one SQL statement per counter,
        so parallel requests cannot get more tries than the limits allow. After
        ``pin_max_failures`` wrong PINs the session ends; after ``pin_account_max_failures``
        across all sessions the PIN is switched off and only password and TOTP work.
        """
        now = utcnow()
        with self._db.session() as session:
            row = session.get(AuthSession, session_id)
            if row is None or row.revoked_at is not None or row.expires_at <= now:
                raise AuthenticationError("session expired")
            user = row.user
            name = user.username
            if row.locked_at is None:
                return self._info(row)
            if not self._pin_unlock(row, now):
                raise PinUnavailableError("PIN unlock is not available; use password and code")
            pin_hash = user.pin_hash or ""
            user_id = user.id
        with self._db.session() as session:
            tries = session.execute(
                update(AuthSession)
                .where(AuthSession.id == session_id)
                .values(pin_failed=AuthSession.pin_failed + 1)
                .returning(AuthSession.pin_failed)
                .execution_options(synchronize_session=False)
            ).scalar_one()
            account_tries = session.execute(
                update(User)
                .where(User.id == user_id)
                .values(pin_failed=User.pin_failed + 1)
                .returning(User.pin_failed)
                .execution_options(synchronize_session=False)
            ).scalar_one()
        session_limit = self._settings.pin_max_failures
        account_limit = self._settings.pin_account_max_failures
        ok = (
            tries <= session_limit
            and account_tries <= account_limit
            and passwords.verify_password(pin_hash, pin)
        )
        if ok:
            # The account-wide counter is left alone: only a full sign-in clears it, so
            # someone who keeps coming back to a locked device cannot guess forever.
            with self._db.session() as session:
                row = session.get(AuthSession, session_id)
                if row is None or row.revoked_at is not None:
                    raise AuthenticationError("session expired")
                token, fresh = self._reissue(session, row, now, ip, full=False)
                result = UnlockResult(self._info(fresh), token, fresh.expires_at)
            self._audit.record("auth.unlock", "success", actor=name, ip=ip, details={"by": "pin"})
            return result
        ended = tries >= session_limit
        pin_off = account_tries >= account_limit
        with self._db.session() as session:
            if ended:
                session.execute(
                    update(AuthSession)
                    .where(AuthSession.id == session_id, AuthSession.revoked_at.is_(None))
                    .values(revoked_at=now)
                    .execution_options(synchronize_session=False)
                )
            if pin_off:
                session.execute(
                    update(User)
                    .where(User.id == user_id)
                    .values(pin_hash=None, pin_failed=0)
                    .execution_options(synchronize_session=False)
                )
        self._audit.record(
            "auth.unlock",
            "failure",
            actor=name,
            ip=ip,
            details={"by": "pin", "session_ended": ended, "pin_disabled": pin_off},
        )
        if pin_off:
            self._audit.record("auth.pin_disabled", "success", actor=name, ip=ip)
        if ended:
            raise AuthenticationError("too many wrong PINs; sign in again")
        if pin_off:
            raise PinUnavailableError("PIN switched off after too many wrong tries")
        raise WrongPinError("wrong PIN", remaining=session_limit - tries)

    def unlock_with_password(
        self, session_id: str, password: str, *, ip: str | None = None
    ) -> UnlockResult:
        """Open a locked session with the password alone, under the same lockout as login
        (M12, owner 03/12: no TOTP code here).

        Not a full sign-in: the session keeps its lifetime and PIN window, so a session that
        ends still needs password and TOTP at the next sign-in. The counters reset.
        """
        now = utcnow()
        with self._db.session() as session:
            row = session.get(AuthSession, session_id)
            if row is None or row.revoked_at is not None or row.expires_at <= now:
                raise AuthenticationError("session expired")
            name = row.user.username
        client = ip or "unknown"
        wait = self._reserve_try(client, now)
        if wait:
            passwords.burn_time(password)
            raise AccountLockedError("too many failed attempts", retry_after=wait)
        with self._db.session() as session:
            user = session.scalar(select(User).where(User.username == name))
            if user is not None:
                session.expunge(user)
        if user is None or not user.is_active:
            passwords.burn_time(password)
            self.throttle.release(client)
            raise AuthenticationError("session expired")
        if user.locked_until and user.locked_until > now:
            passwords.burn_time(password)
            self.throttle.release(client)
            wait = math.ceil((user.locked_until - now).total_seconds())
            raise AccountLockedError("account temporarily locked", retry_after=max(1, wait))
        if not passwords.verify_password(user.password_hash, password):
            self._fail(user.id, name, ip, "bad_password", now, "auth.unlock")
            raise AuthenticationError(GENERIC_LOGIN_ERROR)
        result: UnlockResult | None = None
        with self._db.session() as session:
            session.execute(
                update(User)
                .where(User.id == user.id)
                .values(failed_logins=0, lockouts=0, locked_until=None, pin_failed=0)
                .execution_options(synchronize_session=False)
            )
            row = session.get(AuthSession, session_id)
            if row is not None and row.revoked_at is None:
                token, fresh = self._reissue(session, row, now, ip, full=False)
                result = UnlockResult(self._info(fresh), token, fresh.expires_at)
        if result is None:
            self.throttle.release(client)
            raise AuthenticationError("session expired")
        self.throttle.success(client)
        self._audit.record("auth.unlock", "success", actor=name, ip=ip, details={"by": "password"})
        return result

    def set_pin(self, user_id: int, pin: str, code: str, *, ip: str | None = None) -> None:
        """Set or change the one PIN used on every device. Needs a fresh TOTP code."""
        check_pin(pin)
        if not self._has_secret(self._load(user_id)):
            # A PIN alone could be forgotten, with nothing left to open Eve: see protect().
            raise ConflictError("choose a password together with the first PIN")
        self.confirm_totp(user_id, code, ip=ip)
        with self._db.session() as session:
            user = session.get(User, user_id)
            if user is None:
                raise AuthenticationError("not signed in")
            had_pin = bool(user.pin_hash)
            user.pin_hash = passwords.hash_password(pin)
            user.pin_failed = 0
            name = user.username
        self._audit.record(
            "auth.pin_change" if had_pin else "auth.pin_set", "success", actor=name, ip=ip
        )

    def remove_pin(self, user_id: int, *, ip: str | None = None) -> None:
        """Switch PIN unlock off. No code (M12, owner 03/12): it only removes a way in."""
        with self._db.session() as session:
            user = session.get(User, user_id)
            if user is None:
                raise AuthenticationError("not signed in")
            user.pin_hash = None
            user.pin_failed = 0
            name = user.username
        self._audit.record("auth.pin_remove", "success", actor=name, ip=ip)

    def set_lock_minutes(self, user_id: int, minutes: int, *, ip: str | None = None) -> None:
        """Owner's auto-lock time, 5 to 60 minutes, or 0 to switch auto-lock off (M12; owner
        03/12 kept it without a TOTP code or a server switch, keep/remove B1 and B5)."""
        low, high = LOCK_MINUTES_RANGE
        if minutes != 0 and not low <= minutes <= high:
            raise EveError(f"lock time must be {low} to {high} minutes")
        with self._db.session() as session:
            user = session.get(User, user_id)
            if user is None:
                raise AuthenticationError("not signed in")
            user.lock_minutes = minutes
            name = user.username
        self._audit.record(
            "auth.lock_minutes", "success", actor=name, ip=ip, details={"minutes": minutes}
        )

    # ---- two-factor sign-in, optional (v0.0.3 Đợt 5, 5B; as ma_nguon-mau /auth/2fa/*) --------

    def _load(self, user_id: int) -> User:
        with self._db.session() as session:
            user = session.get(User, user_id)
            if user is not None:
                session.expunge(user)
        if user is None or not user.is_active:
            raise AuthenticationError("not signed in")
        return user

    def _check_password(self, user: User, password: str, ip: str | None, action: str) -> None:
        """The account password, under the account lockout. Wrong: :class:`WrongPasswordError`
        (400, the session stays), counted like a failed sign-in."""
        now = utcnow()
        if user.locked_until and user.locked_until > now:
            passwords.burn_time(password)
            wait = math.ceil((user.locked_until - now).total_seconds())
            raise AccountLockedError("account temporarily locked", retry_after=max(1, wait))
        if not passwords.verify_password(user.password_hash, password):
            locked = self._register_account_failure(user.id, now)
            self._audit.record(
                action,
                "failure",
                actor=user.username,
                ip=ip,
                details={"reason": "bad_password", "account_locked": locked},
            )
            raise WrongPasswordError("the password is not valid")

    def start_two_factor(
        self, user_id: int, password: str, *, ip: str | None = None
    ) -> OwnerEnrollment:
        """Step 1 of "Bật xác thực 2 lớp": after the password, a NEW secret to scan. It is
        kept encrypted for :data:`TWO_FACTOR_PENDING` and only works once a code from it is
        confirmed; asking again replaces it."""
        user = self._load(user_id)
        if user.totp_secret_enc:
            raise TwoFactorStateError("two-factor sign-in is already on")
        self._check_password(user, password, ip, "account.two_factor")
        secret = totp.new_secret()
        with self._db.session() as session:
            session.execute(
                update(User)
                .where(User.id == user.id)
                .values(totp_pending_enc=self._vault.encrypt(secret), totp_pending_at=utcnow())
                .execution_options(synchronize_session=False)
            )
        return OwnerEnrollment(user.username, secret, totp.provisioning_uri(secret, user.username))

    def enable_two_factor(self, user_id: int, code: str, *, ip: str | None = None) -> list[str]:
        """Step 2: a code from the new secret turns two-factor on. Returns the recovery codes,
        shown once. Other devices stay signed in: this only adds a lock."""
        user = self._load(user_id)
        if user.totp_secret_enc:
            raise TwoFactorStateError("two-factor sign-in is already on")
        now = utcnow()
        pending = user.totp_pending_enc
        if (
            not pending
            or user.totp_pending_at is None
            or now - user.totp_pending_at > TWO_FACTOR_PENDING
        ):
            raise TwoFactorExpiredError("start again: the secret was not confirmed in time")
        try:
            secret = self._vault.decrypt(pending)
        except VaultError:
            raise TwoFactorExpiredError("start again: the secret cannot be read") from None
        step = totp.verify(secret, code, None)
        if step is None:
            locked = self._register_account_failure(user.id, now)
            self._audit.record(
                "account.two_factor",
                "failure",
                actor=user.username,
                ip=ip,
                details={"reason": "bad_totp", "account_locked": locked},
            )
            raise WrongCodeError("the code is not valid")
        codes = totp.new_recovery_codes()
        with self._db.session() as session:
            result = session.execute(
                update(User)
                .where(
                    User.id == user.id,
                    User.totp_secret_enc.is_(None),
                    User.totp_pending_enc == pending,
                )
                .values(
                    totp_secret_enc=pending,
                    totp_last_step=step,
                    totp_recovery=totp.store_recovery(codes),
                    totp_pending_enc=None,
                    totp_pending_at=None,
                    failed_logins=0,
                )
                .execution_options(synchronize_session=False)
            )
            if cast("CursorResult[Any]", result).rowcount != 1:
                raise TwoFactorExpiredError("start again: the secret changed meanwhile")
        self._audit.record(
            "account.two_factor", "success", actor=user.username, ip=ip, details={"on": True}
        )
        self._alert(
            "Xác thực 2 lớp vừa được bật",
            f"Tài khoản {user.username}: từ giờ mỗi lần đăng nhập sẽ hỏi thêm mã 6 số từ ứng "
            "dụng xác thực. Nếu không phải bạn làm, đăng nhập và kiểm tra ngay.",
        )
        return codes

    def disable_two_factor(
        self, user_id: int, password: str, code: str, *, ip: str | None = None
    ) -> None:
        """Turn two-factor off: the password AND a current code or a recovery code, because
        this lowers protection (a borrowed open session alone must not do it). The owner may
        turn it on and off as they please; the recovery codes stay (they reset the password
        with or without two-factor sign-in)."""
        user = self._load(user_id)
        if not user.totp_secret_enc:
            raise TwoFactorStateError("two-factor sign-in is already off")
        self._check_password(user, password, ip, "account.two_factor")
        now = utcnow()
        proof = self._second_factor(user, code.strip())
        done = False
        if proof is not None:
            with self._db.session() as session:
                done = self._claim_step(session, user, proof, None, now)
                if done:
                    session.execute(
                        update(User)
                        .where(User.id == user.id)
                        .values(
                            totp_secret_enc=None,
                            totp_last_step=None,
                            totp_pending_enc=None,
                            totp_pending_at=None,
                        )
                        .execution_options(synchronize_session=False)
                    )
        if not done:
            locked = self._register_account_failure(user.id, now)
            self._audit.record(
                "account.two_factor",
                "failure",
                actor=user.username,
                ip=ip,
                details={"reason": "bad_totp", "account_locked": locked},
            )
            raise WrongCodeError("the code is not valid")
        self._audit.record(
            "account.two_factor",
            "success",
            actor=user.username,
            ip=ip,
            details={"on": False, "by": proof.by if proof else ""},
        )

    def renew_recovery_codes(
        self, user_id: int, password: str, *, ip: str | None = None
    ) -> list[str]:
        """A new set of recovery codes after the password (as ma_nguon-mau); the old set
        stops working at once. Works with two-factor sign-in on or off: the codes are what
        resets a forgotten password."""
        user = self._load(user_id)
        self._check_password(user, password, ip, "account.recovery_codes")
        codes = totp.new_recovery_codes()
        with self._db.session() as session:
            session.execute(
                update(User)
                .where(User.id == user.id)
                .values(totp_recovery=totp.store_recovery(codes))
                .execution_options(synchronize_session=False)
            )
        self._audit.record("account.recovery_codes", "success", actor=user.username, ip=ip)
        self._alert(
            "Bộ mã khôi phục vừa được tạo lại",
            f"Tài khoản {user.username}: bộ mã khôi phục cũ đã hết hiệu lực. Nếu không phải bạn "
            "làm, đổi mật khẩu ngay.",
        )
        return codes

    def _update_flags(self, user_id: int, **changes: Any) -> None:
        with self._db.session() as session:
            user = session.get(User, user_id)
            if user is None:
                raise AuthenticationError("not signed in")
            user.account_flags = _dump_flags({**account_flags(user.account_flags), **changes})

    def finish_welcome(self, user_id: int) -> None:
        """The welcome screen was finished or skipped: it is not shown again."""
        self._update_flags(user_id, welcome=False)

    # ---- profile: display name and picture (M12 D2-31) ---------------------------------

    @property
    def avatars(self) -> AvatarStore:
        """The folder of profile pictures, ``<data_dir>/avatars``."""
        return AvatarStore(self._settings.data_dir / "avatars")

    def set_display_name(self, user_id: int, value: str | None, *, ip: str | None = None) -> None:
        """Save the name shown for the account; empty goes back to the sign-in name."""
        name = clean_name(value)
        with self._db.session() as session:
            user = session.get(User, user_id)
            if user is None:
                raise AuthenticationError("not signed in")
            user.display_name = name
            actor = user.username
        self._audit.record(
            "account.display_name", "success", actor=actor, ip=ip, details={"set": name is not None}
        )

    def about(self, user_id: int | None = None) -> str:
        """The user profile every Brain reads (H16), or empty. One for the whole server, as in
        ma_nguon-mau (5F table, F1); ``user_id`` is kept for the callers."""
        return read_profile(self._settings.data_dir)

    def set_about(
        self, user_id: int, text: str | None, *, ip: str | None = None, via: str = "settings"
    ) -> str:
        """Save the profile (at most :data:`ABOUT_MAX` characters); empty removes it."""
        clean = clean_about(text)
        with self._db.session() as session:
            user = session.get(User, user_id)
            if user is None:
                raise AuthenticationError("not signed in")
            actor = user.username
        write_profile(self._settings.data_dir, clean)
        self._audit.record(
            "account.about",
            "success",
            actor=actor,
            ip=ip,
            details={"set": bool(clean), "chars": len(clean), "via": via},
        )
        return clean

    def set_avatar(self, user_id: int, data: bytes | None, *, ip: str | None = None) -> None:
        """Store a new profile picture (``None`` removes it) and delete the old file."""
        store = self.avatars
        new = store.save(user_id, data) if data is not None else None
        try:
            with self._db.session() as session:
                user = session.get(User, user_id)
                if user is None:
                    raise AuthenticationError("not signed in")
                old, user.avatar = user.avatar, new
                actor = user.username
        except BaseException:
            store.remove(new)
            raise
        if old != new:
            store.remove(old)
        with self._db.session() as session:
            used = {n for n in session.scalars(select(User.avatar)) if n}
        store.sweep(used)
        self._audit.record(
            "account.avatar",
            "success",
            actor=actor,
            ip=ip,
            details={"action": "set" if new else "remove", "bytes": len(data) if data else 0},
        )

    def avatar_file(self, name: str) -> Path | None:
        """The picture file ``name`` when it is the current picture of a local account.

        v0 has one owner, so any signed-in session may see it (the sidebar of every device)."""
        with self._db.session() as session:
            owner = session.scalar(select(User.id).where(User.avatar == name).limit(1))
        return self.avatars.path(name) if owner is not None else None

    def get_layout(self, user_id: int) -> ui_layout.UiLayout:
        """The owner's saved screen layout (M9 PR3)."""
        with self._db.session() as session:
            user = session.get(User, user_id)
            if user is None:
                raise AuthenticationError("not signed in")
            return ui_layout.load(user.ui_layout)

    def set_layout(self, user_id: int, layout: ui_layout.UiLayout) -> ui_layout.UiLayout:
        """Save the screen layout. Not a security setting, so it is not audited."""
        with self._db.session() as session:
            user = session.get(User, user_id)
            if user is None:
                raise AuthenticationError("not signed in")
            user.ui_layout = ui_layout.dump(layout)
        return layout

    def get_display(self, user_id: int) -> ui_display.DisplayPrefs:
        """The owner's display choices shared by every device (M9.2)."""
        with self._db.session() as session:
            user = session.get(User, user_id)
            if user is None:
                raise AuthenticationError("not signed in")
            return ui_display.load(user.ui_prefs)

    def owner_timezone(self) -> str | None:
        """The time zone the owner chose in Settings > Hiển thị, or None (v0 has one owner).
        Task cards place their dates and reminders in it (M9 PR6)."""
        with self._db.session() as session:
            user = session.scalars(select(User).order_by(User.id).limit(1)).first()
            return ui_display.load(user.ui_prefs).timezone if user is not None else None

    def update_display(
        self, user_id: int, change: ui_display.DisplayPrefs
    ) -> ui_display.DisplayPrefs:
        """Save the fields ``change`` names and keep the rest. Not a security setting, so it
        is not audited."""
        with self._db.session() as session:
            user = session.get(User, user_id)
            if user is None:
                raise AuthenticationError("not signed in")
            prefs = ui_display.merge(ui_display.load(user.ui_prefs), change)
            user.ui_prefs = ui_display.dump(prefs)
        return prefs

    def get_notify(self, user_id: int) -> notify.NotifyPrefs:
        """Where each kind of notice goes and how long old ones stay (M9 PR8)."""
        with self._db.session() as session:
            user = session.get(User, user_id)
            if user is None:
                raise AuthenticationError("not signed in")
            return notify.load(user.notify_prefs)

    def owner_notify(self) -> notify.NotifyPrefs:
        """The owner's notification choices (v0 has one owner); the defaults when there is
        no owner yet. Every Brain's inbox reads them for each new item."""
        with self._db.session() as session:
            user = session.scalars(select(User).order_by(User.id).limit(1)).first()
            return notify.load(user.notify_prefs if user is not None else None)

    def owner_notify_state(self) -> str | None:
        """The stored notification filter of the owner (2E), or None."""
        with self._db.session() as session:
            user = session.scalars(select(User).order_by(User.id).limit(1)).first()
            return user.notify_state if user is not None else None

    def save_owner_notify_state(self, raw: str) -> None:
        """Store the notification filter on the owner's row (no owner yet: kept in memory)."""
        with self._db.session() as session:
            user = session.scalars(select(User).order_by(User.id).limit(1)).first()
            if user is not None:
                user.notify_state = raw

    def update_notify(
        self,
        user_id: int,
        change: notify.NotifyChange,
        *,
        actor: str | None = None,
        ip: str | None = None,
    ) -> notify.NotifyPrefs:
        """Save the parts ``change`` names and keep the rest. Audited: the choices decide what
        leaves the server for the phone and the messaging channels."""
        with self._db.session() as session:
            user = session.get(User, user_id)
            if user is None:
                raise AuthenticationError("not signed in")
            before = notify.load(user.notify_prefs)
            prefs = notify.merge(before, change)
            user.notify_prefs = notify.dump(prefs)
        self._audit.record(
            "account.notify",
            "success",
            actor=actor,
            ip=ip,
            details={"changed": notify.diff(before, prefs)},
        )
        return prefs

    def logout(self, session_id: str, *, actor: str | None = None, ip: str | None = None) -> None:
        """Revoke one session."""
        with self._db.session() as session:
            row = session.get(AuthSession, session_id)
            if row is not None and row.revoked_at is None:
                row.revoked_at = utcnow()
        self._audit.record("auth.logout", "success", actor=actor, ip=ip)

    # ---- password and devices from the web (M9 PR9, round 12 S3 and S4) ---------------

    def reset_password_with_recovery(
        self, username: str, code: str, new: str, *, ip: str | None = None
    ) -> None:
        """Forgot password on the sign-in page (v0.1.0, B10): one unused recovery code of the
        account sets a new password, whether two-factor sign-in is on or off (the owner decides
        that; the codes are made in Cài đặt > Tài khoản và bảo mật).

        * The code is used up for good, atomically, so it cannot be tried twice or in parallel.
        * A wrong name, an account with no recovery codes and a wrong code give the same
          answer after the same work; failures count towards the same client and account
          lockouts as a sign-in (``auth.password_recovery`` in the security log).
        * The new password meets the policy first, so a weak one does not use up the code.
        * Every session ends. With two-factor sign-in on, the new password alone does not sign
          anyone in: the next sign-in still asks for a code from the phone or another recovery
          code. With it off, the new password is enough, as for any sign-in.
        * The owner gets a notice. With no recovery code left, only the server's command line
          (``eve owner reset-password``) can reset it.
        """
        now = utcnow()
        username = username.strip().lower()
        action = "auth.password_recovery"
        client = ip or "unknown"
        with self._db.session() as session:
            user = session.scalar(select(User).where(User.username == username))
            if user is not None:
                session.expunge(user)
        known = user is not None and user.is_active
        wait = self._reserve_try(client, now)
        if wait:
            passwords.burn_time(new)
            self._audit.record(
                action,
                "locked",
                target=username if known else mask(username),
                ip=ip,
                details={"scope": "client"},
            )
            raise AccountLockedError("too many failed attempts", retry_after=wait)
        try:
            passwords.check_policy(new, username)
        except passwords.WeakPasswordError:
            self.throttle.release(client)
            raise
        if user is None or not user.is_active:
            passwords.burn_time(new)
            self._ghost_locked(username, client, now, action, ip)
            self._fail(None, username, ip, "unknown_or_no_codes", now, action)
            raise RecoveryResetError(GENERIC_LOGIN_ERROR)
        if user.locked_until and user.locked_until > now:
            passwords.burn_time(new)
            self.throttle.release(client)
            wait = math.ceil((user.locked_until - now).total_seconds())
            self._audit.record(
                action, "locked", target=username, ip=ip, details={"scope": "account"}
            )
            raise AccountLockedError("account temporarily locked", retry_after=max(1, wait))
        if not user.totp_recovery:
            # Counted on the account like a wrong code, so that an account without codes and
            # a name nobody has lock after the same number of tries (SEC1-005).
            passwords.burn_time(new)
            self._fail(user.id, username, ip, "unknown_or_no_codes", now, action)
            raise RecoveryResetError(GENERIC_LOGIN_ERROR)
        after = totp.use_recovery(user.totp_recovery, (code or "").strip())
        if after is None:
            passwords.burn_time(new)
            self._fail(user.id, username, ip, "bad_recovery", now, action)
            raise RecoveryResetError(GENERIC_LOGIN_ERROR)
        new_hash = passwords.hash_password(new)
        with self._db.session() as session:
            result = session.execute(
                update(User)
                .where(
                    User.id == user.id,
                    User.is_active.is_(True),
                    User.totp_recovery == user.totp_recovery,
                    or_(User.locked_until.is_(None), User.locked_until <= now),
                )
                .values(
                    password_hash=new_hash,
                    totp_recovery=after,
                    failed_logins=0,
                    lockouts=0,
                    locked_until=None,
                    pin_failed=0,
                    account_flags=_dump_flags(
                        {**account_flags(user.account_flags), "generated_password": False}  # nosec B105
                    ),
                )
                .execution_options(synchronize_session=False)
            )
            claimed = cast("CursorResult[Any]", result).rowcount == 1
            if claimed:
                self._revoke_all(session, user.id)
        if not claimed:  # the same code was used at the same moment
            self._fail(user.id, username, ip, "recovery_replay", now, action)
            raise RecoveryResetError(GENERIC_LOGIN_ERROR)
        self.throttle.success(ip or "unknown")
        left = len(totp.recovery_rows(after))
        self._audit.record(
            action,
            "success",
            actor=user.username,
            target=user.username,
            ip=ip,
            details={"left": left},
        )
        self._alert(
            "Mật khẩu vừa được đặt lại bằng mã khôi phục",
            f"Tài khoản {user.username}: mật khẩu mới đã được đặt từ trang đăng nhập bằng một mã "
            f"khôi phục (còn {left} mã) và mọi thiết bị đã bị đăng xuất. Nếu không phải bạn làm, "
            "tạo lại bộ mã khôi phục ngay khi đăng nhập được, hoặc tắt xác thực 2 lớp trên máy "
            "chạy Eve.",
            warn=True,
        )

    def change_password(
        self,
        session_id: str,
        current: str,
        new: str,
        code: str,
        *,
        ip: str | None = None,
    ) -> tuple[UnlockResult, int]:
        """Change the password with the current password and a fresh TOTP code.

        The new password meets the policy before anything is checked, so a weak one does not
        use up the code. A wrong password or code counts towards the same lockouts as a login
        and gets one answer for both. On success every other session ends and this one gets a
        new cookie value, CSRF token and lifetime, like a full sign-in. Returns the session
        and how many other sessions ended.
        """
        now = utcnow()
        with self._db.session() as session:
            row = session.get(AuthSession, session_id)
            if row is None or row.revoked_at is not None or row.expires_at <= now:
                raise AuthenticationError("session expired")
            name = row.user.username
        passwords.check_policy(new, name)
        if new == current:
            raise passwords.WeakPasswordError("the new password is the current one", reason="same")
        try:
            user, proof = self._authenticate(name, current, code, ip, now, "account.password")
        except AuthenticationError:
            raise WrongPasswordError("the password or code is not valid") from None
        new_hash = passwords.hash_password(new)
        result: UnlockResult | None = None
        ended = 0
        with self._db.session() as session:
            if self._claim_step(session, user, proof, None, now):
                row = session.get(AuthSession, session_id)
                if row is None or row.revoked_at is not None:
                    # Signed out meanwhile: roll back, the password stays as it was.
                    raise AuthenticationError("session expired")
                session.execute(
                    update(User)
                    .where(User.id == user.id)
                    .values(
                        password_hash=new_hash,
                        failed_logins=0,
                        lockouts=0,
                        locked_until=None,
                        account_flags=_dump_flags(
                            {**account_flags(user.account_flags), "generated_password": False}  # nosec B105
                        ),
                    )
                    .execution_options(synchronize_session=False)
                )
                ended = self._revoke_others(session, user.id, session_id, now)
                token, fresh = self._reissue(session, row, now, ip, full=True)
                result = UnlockResult(self._info(fresh), token, fresh.expires_at)
        if result is None:
            self._fail(user.id, name, ip, "totp_replay", now, "account.password")
            raise WrongPasswordError("the password or code is not valid")
        self.throttle.success(ip or "unknown")
        self._audit.record(
            "account.password",
            "success",
            actor=name,
            ip=ip,
            details={"sessions_ended": ended},
        )
        return result, ended

    def list_sessions(self, user_id: int, current_id: str) -> list[SessionView]:
        """The owner's sessions that can still be used: this one first, then the most
        recently used."""
        now = utcnow()
        with self._db.session() as session:
            rows = session.scalars(
                select(AuthSession).where(
                    AuthSession.user_id == user_id,
                    AuthSession.revoked_at.is_(None),
                    AuthSession.expires_at > now,
                )
            ).all()
            mine = next((_signed_in(row) for row in rows if row.id == current_id), None)
            views = [
                SessionView(
                    ref=session_ref(row.id),
                    current=row.id == current_id,
                    device=devices.describe(row.user_agent),
                    ip=row.ip,
                    created_at=row.created_at,
                    authenticated_at=row.authenticated_at,
                    last_seen_at=row.last_seen_at,
                    expires_at=row.expires_at,
                    locked=row.locked_at is not None or self._idle_locked(row, now),
                    needs_code=row.id != current_id and (mine is None or _signed_in(row) >= mine),
                )
                for row in rows
            ]
        return sorted(views, key=lambda v: (not v.current, -v.last_seen_at.timestamp()))

    def end_session(
        self,
        user_id: int,
        current_id: str,
        ref: str,
        code: str | None,
        *,
        actor: str,
        ip: str | None = None,
    ) -> None:
        """Sign one other device out (the device list's Đăng xuất button).

        A device signed in (password and TOTP) before this one goes without a code. One signed
        in at the same time or later needs a fresh TOTP code: otherwise someone holding a
        stolen session could keep signing the owner out of every new sign-in (independent
        review of PR9, M1; Trung's choice 28/11). A code given when none is needed is ignored.
        """
        now = utcnow()
        with self._db.session() as session:
            rows = session.execute(
                select(
                    AuthSession.id,
                    AuthSession.authenticated_at,
                    AuthSession.created_at,
                    AuthSession.user_agent,
                ).where(
                    AuthSession.user_id == user_id,
                    AuthSession.revoked_at.is_(None),
                    AuthSession.expires_at > now,
                )
            ).all()
            found = next((r for r in rows if hmac.compare_digest(session_ref(r.id), ref)), None)
            if found is None:
                raise NotFoundError("no such session")
            if found.id == current_id:
                raise CurrentSessionError("this is the session in use; sign out instead")
            mine = next((r for r in rows if r.id == current_id), None)
            if mine is None:
                raise AuthenticationError("session expired")
        with_code = _signed_in(found) >= _signed_in(mine)
        device = devices.describe(found.user_agent)
        if with_code:
            if code is None:
                # Recorded: a session trying to sign a newer device out is the clearest sign
                # that it was stolen (review L1). No failure counts toward lockout.
                self._audit.record(
                    "account.session_end",
                    "denied",
                    actor=actor,
                    target=ref,
                    ip=ip,
                    details={"browser": device.browser, "os": device.os, "reason": "code_needed"},
                )
                raise TotpRequiredError("that device signed in after this one: confirm with a code")
            self.confirm_totp(user_id, code, ip=ip)
        with self._db.session() as session:
            result = session.execute(
                update(AuthSession)
                .where(AuthSession.id == found.id, AuthSession.revoked_at.is_(None))
                .values(revoked_at=utcnow())
                .execution_options(synchronize_session=False)
            )
            if cast("CursorResult[Any]", result).rowcount != 1:
                # Signed out or unlocked (new id) meanwhile: list again and retry.
                raise NotFoundError("no such session")
        self._audit.record(
            "account.session_end",
            "success",
            actor=actor,
            target=ref,
            ip=ip,
            details={"browser": device.browser, "os": device.os, "with_code": with_code},
        )

    def end_other_sessions(
        self,
        user_id: int,
        current_id: str,
        code: str | None,
        *,
        actor: str,
        ip: str | None = None,
    ) -> int:
        """Sign every other device out. Returns how many ended.

        Needs a fresh TOTP code when one of them signed in at the same time as this device or
        later (see :meth:`end_session`). Without a code only older sessions end, so a sign-in
        that lands meanwhile is left alone.
        """
        now = utcnow()
        with self._db.session() as session:
            rows = session.execute(
                select(AuthSession.id, AuthSession.authenticated_at, AuthSession.created_at).where(
                    AuthSession.user_id == user_id,
                    AuthSession.revoked_at.is_(None),
                    AuthSession.expires_at > now,
                )
            ).all()
        mine = next((r for r in rows if r.id == current_id), None)
        if mine is None:
            raise AuthenticationError("session expired")
        mine_at = _signed_in(mine)
        with_code = any(r.id != current_id and _signed_in(r) >= mine_at for r in rows)
        if with_code:
            if code is None:
                self._audit.record(
                    "account.sessions_end_others",
                    "denied",
                    actor=actor,
                    ip=ip,
                    details={"reason": "code_needed"},
                )
                raise TotpRequiredError("a device signed in after this one: confirm with a code")
            self.confirm_totp(user_id, code, ip=ip)
        with self._db.session() as session:
            ended = self._revoke_others(
                session, user_id, current_id, utcnow(), older_than=None if with_code else mine_at
            )
        self._audit.record(
            "account.sessions_end_others",
            "success",
            actor=actor,
            ip=ip,
            details={"count": ended, "with_code": with_code},
        )
        return ended

    @staticmethod
    def _revoke_others(
        session: Session,
        user_id: int,
        keep_id: str,
        now: datetime,
        *,
        older_than: datetime | None = None,
    ) -> int:
        query = (
            update(AuthSession)
            .where(
                AuthSession.user_id == user_id,
                AuthSession.id != keep_id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
            )
            .values(revoked_at=now)
            .execution_options(synchronize_session=False)
        )
        if older_than is not None:
            query = query.where(_signed_in_at() < older_than)
        result = session.execute(query)
        return int(cast("CursorResult[Any]", result).rowcount)

    def purge_expired(self) -> int:
        """Delete sessions that can no longer be used. Login also purges the user's own."""
        cutoff = utcnow()
        with self._db.session() as session:
            rows = session.scalars(
                select(AuthSession).where(
                    (AuthSession.expires_at <= cutoff) | (AuthSession.revoked_at.is_not(None)),
                    self._not_desktop(),
                )
            ).all()
            for row in rows:
                session.delete(row)
            return len(rows)

    # ---- helpers ----------------------------------------------------------------------

    @staticmethod
    def _user_by_name(session: Session, username: str) -> User:
        user = session.scalar(select(User).where(User.username == username.strip().lower()))
        if user is None:
            raise NotFoundError(f"user {username!r} not found")
        return user

    @staticmethod
    def _revoke_all(session: Session, user_id: int) -> None:
        session.execute(
            update(AuthSession)
            .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=utcnow())
        )
