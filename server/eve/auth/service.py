# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Login, lockout and session lifecycle (SEC-01, SEC-02, ISO 27001 A.8.5)."""

from __future__ import annotations

import hashlib
import hmac
import math
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, func, or_, select, update
from sqlalchemy.orm import Session

from eve.auth import passwords, totp
from eve.auth.models import AuthSession, User
from eve.auth.throttle import LoginThrottle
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
from eve.security.vault import Vault

MAX_LOCKOUT_EXPONENT = 5
TOUCH_INTERVAL = timedelta(seconds=60)
GENERIC_LOGIN_ERROR = "invalid username, password or code"


_USERNAME_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789._")


class AccountLockedError(PermissionDeniedError):
    """Too many failed logins; ``retry_after`` says when to try again."""

    code = "account_locked"


class WrongCodeError(EveError):
    """A TOTP code given to confirm an action is wrong or already used."""

    code = "wrong_code"


class TotpRequiredError(EveError):
    """The action widens what Eve may do, so it needs a fresh TOTP code (EVE-103, round 6).

    Raised before any code is checked, so asking for one never counts towards the lockout.
    """

    code = "totp_required"


class InvalidUsernameError(EveError):
    """Username does not meet the rules."""

    code = "invalid_username"


def hash_token(token: str) -> str:
    """Session id stored in the database: SHA-256 of the cookie value."""
    return hashlib.sha256(token.encode("ascii")).hexdigest()


@dataclass(frozen=True)
class OwnerEnrollment:
    """Returned once when the owner is created or TOTP is reset."""

    username: str
    totp_secret: str
    provisioning_uri: str


@dataclass(frozen=True)
class LoginResult:
    """A new session. ``token`` goes into the cookie and is never stored."""

    token: str
    csrf_token: str
    user_id: int
    username: str
    expires_at: datetime


@dataclass(frozen=True)
class SessionInfo:
    """A validated session."""

    session_id: str
    csrf_token: str
    user_id: int
    username: str
    role: str

    def csrf_matches(self, presented: str | None) -> bool:
        """Constant-time comparison of the ``X-CSRF-Token`` header."""
        # Bytes, not str: compare_digest raises TypeError on non-ASCII str (would be a 500).
        return bool(presented) and hmac.compare_digest(
            self.csrf_token.encode(), (presented or "").encode("utf-8", "replace")
        )


class AuthService:
    """All account and session operations."""

    def __init__(self, db: Database, vault: Vault, audit: AuditLog, settings: Settings) -> None:
        self._db = db
        self._vault = vault
        self._audit = audit
        self._settings = settings
        self.throttle = LoginThrottle(settings.login_max_failures, settings.login_lockout_minutes)

    # ---- owner management (CLI) -------------------------------------------------------

    def has_owner(self) -> bool:
        """True once the owner account exists."""
        with self._db.session() as session:
            count = session.scalar(select(func.count()).select_from(User))
            return bool(count)

    def create_owner(self, username: str, password: str) -> OwnerEnrollment:
        """Create the single owner account with mandatory TOTP."""
        username = username.strip().lower()
        if not 3 <= len(username) <= 64 or not set(username) <= _USERNAME_CHARS:
            raise InvalidUsernameError("username must be 3-64 of a-z, 0-9, '.' or '_'")
        passwords.check_policy(password, username)
        if self.has_owner():
            raise ConflictError("an owner account already exists")
        secret = totp.new_secret()
        with self._db.session() as session:
            session.add(
                User(
                    username=username,
                    password_hash=passwords.hash_password(password),
                    totp_secret_enc=self._vault.encrypt(secret),
                    role="owner",
                )
            )
        self._audit.record("user.create", "success", actor="cli", target=username)
        return OwnerEnrollment(username, secret, totp.provisioning_uri(secret, username))

    def reset_password(self, username: str, password: str) -> None:
        """Set a new password, unlock the account and end every session."""
        passwords.check_policy(password, username)
        with self._db.session() as session:
            user = self._user_by_name(session, username)
            user.password_hash = passwords.hash_password(password)
            user.failed_logins = 0
            user.locked_until = None
            self._revoke_all(session, user.id)
        self._audit.record("user.password_reset", "success", actor="cli", target=username)

    def reset_totp(self, username: str) -> OwnerEnrollment:
        """Issue a new TOTP secret and end every session."""
        secret = totp.new_secret()
        with self._db.session() as session:
            user = self._user_by_name(session, username)
            user.totp_secret_enc = self._vault.encrypt(secret)
            user.totp_last_step = None
            self._revoke_all(session, user.id)
            name = user.username
        self._audit.record("user.totp_reset", "success", actor="cli", target=name)
        return OwnerEnrollment(name, secret, totp.provisioning_uri(secret, name))

    def unlock(self, username: str) -> None:
        """Clear a lockout."""
        with self._db.session() as session:
            user = self._user_by_name(session, username)
            user.failed_logins = 0
            user.lockouts = 0
            user.locked_until = None
        self.throttle.reset()
        self._audit.record("user.unlock", "success", actor="cli", target=username)

    def reencrypt_totp(self) -> int:
        """Re-encrypt TOTP secrets under the newest master key."""
        count = 0
        with self._db.session() as session:
            for user in session.scalars(select(User).where(User.totp_secret_enc.is_not(None))):
                user.totp_secret_enc = self._vault.rotate(user.totp_secret_enc or "")
                count += 1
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
    ) -> LoginResult:
        """Check password and TOTP. Same error for every failure.

        Lockout has two levels: the client IP after ``login_max_failures`` failures, and the
        account after ``login_account_max_failures`` failures from all clients together.
        Counters are updated with single SQL statements so parallel requests cannot skip
        them, and the TOTP step is claimed atomically so a code works only once.
        """
        name = username.strip().lower()
        client = ip or "unknown"
        now = utcnow()
        wait = self.throttle.wait_seconds(client, now)
        if wait:
            passwords.burn_time(password)
            self._audit.record(
                "auth.login", "locked", target=name, ip=ip, details={"scope": "client"}
            )
            raise AccountLockedError("too many failed attempts", retry_after=wait)

        with self._db.session() as session:
            user = session.scalar(select(User).where(User.username == name))
            if user is not None:
                session.expunge(user)
        if user is None or not user.is_active:
            passwords.burn_time(password)
            self._fail(None, name, ip, "unknown_user", now)
            raise AuthenticationError(GENERIC_LOGIN_ERROR)
        if user.locked_until and user.locked_until > now:
            passwords.burn_time(password)
            wait = math.ceil((user.locked_until - now).total_seconds())
            self._audit.record(
                "auth.login", "locked", target=name, ip=ip, details={"scope": "account"}
            )
            raise AccountLockedError("account temporarily locked", retry_after=max(1, wait))

        password_ok = passwords.verify_password(user.password_hash, password)
        step = None
        if password_ok and user.totp_secret_enc:
            secret = self._vault.decrypt(user.totp_secret_enc)
            step = totp.verify(secret, code, user.totp_last_step)
        if not password_ok or step is None:
            self._fail(user.id, name, ip, "bad_password" if not password_ok else "bad_totp", now)
            raise AuthenticationError(GENERIC_LOGIN_ERROR)

        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(32)
        expires = now + timedelta(hours=self._settings.session_absolute_hours)
        values: dict[str, object] = {
            "totp_last_step": step,
            "failed_logins": 0,
            "lockouts": 0,
            "locked_until": None,
            "last_login_at": now,
        }
        if passwords.needs_rehash(user.password_hash):
            values["password_hash"] = passwords.hash_password(password)
        with self._db.session() as session:
            result = session.execute(
                update(User)
                .where(
                    User.id == user.id,
                    or_(User.totp_last_step.is_(None), User.totp_last_step < step),
                    or_(User.locked_until.is_(None), User.locked_until <= now),
                )
                .values(**values)
                .execution_options(synchronize_session=False)
            )
            claimed = cast("CursorResult[Any]", result).rowcount
            if claimed == 1:
                self._purge_user_sessions(session, user.id, now)
                session.add(
                    AuthSession(
                        id=hash_token(token),
                        user_id=user.id,
                        expires_at=expires,
                        csrf_token=csrf,
                        ip=ip,
                        user_agent=(user_agent or "")[:256] or None,
                    )
                )
        if claimed != 1:
            # Another request used this TOTP step first, or the account was just locked.
            self._fail(user.id, name, ip, "totp_replay", now)
            raise AuthenticationError(GENERIC_LOGIN_ERROR)
        self.throttle.success(client)
        self._audit.record("auth.login", "success", actor=name, ip=ip)
        return LoginResult(token, csrf, user.id, user.username, expires)

    def confirm_totp(self, user_id: int, code: str, *, ip: str | None = None) -> None:
        """Re-check the owner's TOTP before a destructive action (EVE-095: delete a project).

        The matched step is claimed atomically, so the same code cannot confirm twice or be
        reused for a login. A wrong code counts towards the login lockout and raises
        :class:`WrongCodeError` (400, not 401: the web app treats 401 as "signed out").
        """
        now = utcnow()
        with self._db.session() as session:
            user = session.get(User, user_id)
            if user is not None:
                session.expunge(user)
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

    def _fail(
        self, user_id: int | None, name: str, ip: str | None, reason: str, now: datetime
    ) -> None:
        client_locked = self.throttle.fail(ip or "unknown", now)
        account_locked = (
            self._register_account_failure(user_id, now) if user_id is not None else False
        )
        self._audit.record(
            "auth.login",
            "failure",
            target=name,
            ip=ip,
            details={
                "reason": reason,
                "client_locked": client_locked,
                "account_locked": account_locked,
            },
        )

    def _purge_user_sessions(self, session: Session, user_id: int, now: datetime) -> None:
        idle_cutoff = now - timedelta(minutes=self._settings.session_idle_minutes)
        for row in session.scalars(
            select(AuthSession).where(
                AuthSession.user_id == user_id,
                (AuthSession.expires_at <= now)
                | (AuthSession.revoked_at.is_not(None))
                | (AuthSession.last_seen_at <= idle_cutoff),
            )
        ):
            session.delete(row)

    def validate(self, token: str | None) -> SessionInfo:
        """Resolve a cookie value to a live session, enforcing idle and absolute timeouts."""
        if not token:
            raise AuthenticationError("not signed in")
        now = utcnow()
        idle = timedelta(minutes=self._settings.session_idle_minutes)
        with self._db.session() as session:
            row = session.get(AuthSession, hash_token(token))
            if (
                row is None
                or row.revoked_at is not None
                or row.expires_at <= now
                or row.last_seen_at + idle <= now
                or not row.user.is_active
            ):
                raise AuthenticationError("session expired")
            if now - row.last_seen_at >= TOUCH_INTERVAL:
                row.last_seen_at = now
            return SessionInfo(
                row.id, row.csrf_token, row.user.id, row.user.username, row.user.role
            )

    def logout(self, session_id: str, *, actor: str | None = None, ip: str | None = None) -> None:
        """Revoke one session."""
        with self._db.session() as session:
            row = session.get(AuthSession, session_id)
            if row is not None and row.revoked_at is None:
                row.revoked_at = utcnow()
        self._audit.record("auth.logout", "success", actor=actor, ip=ip)

    def purge_expired(self) -> int:
        """Delete sessions that can no longer be used. Login also purges the user's own."""
        cutoff = utcnow()
        with self._db.session() as session:
            rows = session.scalars(
                select(AuthSession).where(
                    (AuthSession.expires_at <= cutoff) | (AuthSession.revoked_at.is_not(None))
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
