# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tables for local accounts and login sessions."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from eve.core.db import Base, utcnow


class User(Base):
    """A local account. v0 has one owner; roles arrive with multi-user in v0.3."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    totp_secret_enc: Mapped[str | None] = mapped_column(Text, default=None)
    totp_last_step: Mapped[int | None] = mapped_column(Integer, default=None)
    #: A new TOTP secret waiting for its first code (5B: two-factor is optional), and when it
    #: was made; forgotten after 15 minutes or once confirmed.
    totp_pending_enc: Mapped[str | None] = mapped_column(Text, default=None)
    totp_pending_at: Mapped[datetime | None] = mapped_column(default=None)
    #: Salted SHA-256 of the unused recovery codes, as JSON (``eve.auth.totp``).
    totp_recovery: Mapped[str | None] = mapped_column(Text, default=None)
    #: Small account state as JSON: welcome screen pending, password made by the installer,
    #: "Để sau" on the two-factor reminder (``eve.auth.service.AccountFlags``).
    account_flags: Mapped[str | None] = mapped_column(Text, default=None)
    role: Mapped[str] = mapped_column(String(16), default="owner")
    is_active: Mapped[bool] = mapped_column(default=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    lockouts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(default=None)
    last_login_at: Mapped[datetime | None] = mapped_column(default=None)
    pin_hash: Mapped[str | None] = mapped_column(Text, default=None)
    pin_failed: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    lock_minutes: Mapped[int | None] = mapped_column(Integer, default=None)
    #: Screen layout as JSON (M9 PR3), checked by ``eve.auth.layout`` on the way in.
    ui_layout: Mapped[str | None] = mapped_column(Text, default=None)
    #: Display choices as JSON (M9.2), checked by ``eve.auth.display`` on the way in.
    ui_prefs: Mapped[str | None] = mapped_column(Text, default=None)
    #: Where each kind of notice goes and how long old ones stay, as JSON (M9 PR8), checked
    #: by ``eve.core.notify`` on the way in.
    notify_prefs: Mapped[str | None] = mapped_column(Text, default=None)
    #: The notification filter (2E): group modes, per-kind rules, changes, feedback and the
    #: phone's counts, as JSON checked by ``eve.core.notify_policy``.
    notify_state: Mapped[str | None] = mapped_column(Text, default=None)
    #: Name shown instead of the sign-in name (M12 D2-31); checked by ``eve.auth.avatar``.
    display_name: Mapped[str | None] = mapped_column(String(64), default=None)
    #: The user profile every Brain reads (v0.0.3 Đợt 5, H16), encrypted with the master key.
    about_enc: Mapped[str | None] = mapped_column(Text, default=None)
    #: File name of the profile picture in ``<data_dir>/avatars`` (M12 D2-31).
    avatar: Mapped[str | None] = mapped_column(String(40), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    sessions: Mapped[list[AuthSession]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class AuthSession(Base):
    """A browser session. Only the SHA-256 of the token is stored."""

    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None] = mapped_column(default=None)
    locked_at: Mapped[datetime | None] = mapped_column(default=None)
    #: Last sign-in with password and TOTP; the PIN window counts from here.
    authenticated_at: Mapped[datetime | None] = mapped_column(default=None)
    pin_failed: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    csrf_token: Mapped[str] = mapped_column(String(64))
    ip: Mapped[str | None] = mapped_column(String(64), default=None)
    user_agent: Mapped[str | None] = mapped_column(String(256), default=None)

    user: Mapped[User] = relationship(back_populates="sessions")
