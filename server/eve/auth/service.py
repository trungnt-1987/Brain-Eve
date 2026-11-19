# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Login, lockout and session lifecycle (SEC-01, SEC-02, ISO 27001 A.8.5)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from eve.auth import passwords, totp
from eve.auth.models import AuthSession, User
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
        return bool(presented) and hmac.compare_digest(self.csrf_token, presented or "")


class AuthService:
    """All account and session operations."""

    def __init__(self, db: Database, vault: Vault, audit: AuditLog, settings: Settings) -> None:
        self._db = db
        self._vault = vault
        self._audit = audit
        self._settings = settings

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
        """Check password and TOTP. Same error for every failure; lockout after N failures."""
        name = username.strip().lower()
        now = utcnow()
        with self._db.session() as session:
            user = session.scalar(select(User).where(User.username == name))
            if user is None or not user.is_active:
                passwords.burn_time(password)
                self._fail(None, name, ip, "unknown_user")
                raise AuthenticationError(GENERIC_LOGIN_ERROR)
            if user.locked_until and user.locked_until > now:
                passwords.burn_time(password)
                wait = int((user.locked_until - now).total_seconds()) + 1
                self._audit.record("auth.login", "locked", target=name, ip=ip)
                raise AccountLockedError("account temporarily locked", retry_after=wait)
            password_ok = passwords.verify_password(user.password_hash, password)
            step = None
            if password_ok and user.totp_secret_enc:
                secret = self._vault.decrypt(user.totp_secret_enc)
                step = totp.verify(secret, code, user.totp_last_step)
            if not password_ok or step is None:
                reason = "bad_password" if not password_ok else "bad_totp"
                self._register_failure(user, now)
                session.commit()
                self._fail(user, name, ip, reason)
                raise AuthenticationError(GENERIC_LOGIN_ERROR)

            if passwords.needs_rehash(user.password_hash):
                user.password_hash = passwords.hash_password(password)
            user.totp_last_step = step
            user.failed_logins = 0
            user.lockouts = 0
            user.locked_until = None
            user.last_login_at = now
            token = secrets.token_urlsafe(32)
            csrf = secrets.token_urlsafe(32)
            expires = now + timedelta(hours=self._settings.session_absolute_hours)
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
            result = LoginResult(token, csrf, user.id, user.username, expires)
        self._audit.record("auth.login", "success", actor=name, ip=ip)
        return result

    def _register_failure(self, user: User, now: datetime) -> None:
        user.failed_logins += 1
        if user.failed_logins >= self._settings.login_max_failures:
            factor = 2 ** min(user.lockouts, MAX_LOCKOUT_EXPONENT)
            user.locked_until = now + timedelta(
                minutes=self._settings.login_lockout_minutes * factor
            )
            user.lockouts += 1
            user.failed_logins = 0

    def _fail(self, user: User | None, name: str, ip: str | None, reason: str) -> None:
        locked = bool(user and user.locked_until and user.locked_until > utcnow())
        self._audit.record(
            "auth.login",
            "failure",
            target=name,
            ip=ip,
            details={"reason": reason, "locked": locked},
        )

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
        """Delete sessions that can no longer be used. Run from the scheduler (M4)."""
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
