# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Shared plumbing of "Cải tiến có kiểm chứng" (5H): ids, owner events, policy, sources.

Every owner change carries an ``event_key`` (the web client makes one per click and keeps it
through a retried request). The same key with the same payload returns the first result; the
same key with another payload is refused. Changes run under one lock per Brain and check the
generation the owner saw (a stale tab gets 409), like ma_nguon-mau's CAS.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from eve.brain.notes import _NoAliasLoader
from eve.core import hostos
from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError, PermissionDeniedError
from eve.improvement.blobs import MAX_BYTES, Blobs, sha256
from eve.improvement.models import ImprovementEvent, ImprovementPolicy
from eve.security.vault import Vault

logger = logging.getLogger(__name__)

MODES = ("off", "suggest")
#: Like ma_nguon-mau: capture and the owner's manual apply are on; trials by policy and
#: conditional activation by policy stay off (an owner-granted canary is the only automatic
#: step, M3).
CAPABILITIES = {"capture": True, "trial": False, "activation": False, "manual_apply": True}
_EVENT_KEY = re.compile(r"^[A-Za-z0-9._:-]{8,100}$")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")


class ImprovementError(EveError):
    status_code = 400
    code = "improvement_invalid"


class ImprovementOffError(PermissionDeniedError):
    code = "improvement_disabled"


class StaleError(ConflictError):
    code = "improvement_stale"


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(12)}"


def digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def sub_key(key: str, part: str) -> str:
    """A key for one step of a bigger action: never collides with its parent or a sibling,
    however long the parent key is."""
    return "sub:" + hashlib.sha256(f"{key}\n{part}".encode()).hexdigest()[:40]


def check_event_key(value: Any) -> str:
    if not isinstance(value, str) or not _EVENT_KEY.match(value):
        raise ImprovementError("event_key is required (8-100 letters, digits, . _ : -)")
    return value


def check_slug(value: Any) -> str:
    if not isinstance(value, str) or not _SLUG.match(value):
        raise ImprovementError("invalid slug")
    return value


def generation(value: Any) -> int:
    if type(value) is not int or value < 1:
        raise ImprovementError("expected_generation must be a whole number from 1")
    return value


@dataclass(frozen=True)
class Source:
    """The exact current bytes of a skill or an assistant file."""

    kind: str
    slug: str
    canonical_ref: str
    content: bytes
    identity: str

    @property
    def content_hash(self) -> str:
        return sha256(self.content)


def frontmatter(text: str) -> tuple[dict[str, Any], str, int]:
    """(metadata, body, offset of the body in characters). Malformed metadata is refused."""
    if not text.startswith("---"):
        return {}, text, 0
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text, 0
    head = text[3:end]
    if len(head.encode()) > 16384:
        raise ImprovementError("frontmatter too large")
    try:
        meta = yaml.load(head, Loader=_NoAliasLoader) or {}  # noqa: S506  # nosec B506
    except yaml.YAMLError as exc:
        raise ImprovementError("invalid frontmatter") from exc
    if not isinstance(meta, dict):
        raise ImprovementError("invalid frontmatter")
    close = text.find("\n", end + 4)
    offset = len(text) if close < 0 else close + 1
    return meta, text[offset:], offset


def _locked(meta: dict[str, Any]) -> bool:
    return meta.get("learn_lock", False) not in (False, None, "", 0, "false", "off", "no")


class Core:
    """One Brain's database, blobs and lock, shared by every part of 5H."""

    def __init__(
        self,
        db: Database,
        root: Path,
        blobs: Blobs,
        vault: Vault,
        *,
        is_system_skill: Callable[[str], bool] = lambda slug: False,
        skill_enabled: Callable[[str], bool] = lambda slug: True,
    ) -> None:
        self.db = db
        self.root = root
        self.vault = vault
        self.blobs = blobs
        self.lock = threading.RLock()
        self.is_system_skill = is_system_skill
        self.skill_enabled = skill_enabled
        #: Called after an owner change that can alter what a chat reads (cache drop).
        self.on_change: list[Callable[[], None]] = []

    # ----------------------------------------------------------------- sessions
    @contextmanager
    def write(self) -> Iterator[Session]:
        with self.lock, self.db.session() as session:
            yield session
        for hook in list(self.on_change):
            try:
                hook()
            except Exception:  # a cache drop never undoes an owner change
                logger.warning("improvement change hook failed", exc_info=True)

    def read(self) -> Any:
        return self.db.session()

    # ------------------------------------------------------------------- events
    @staticmethod
    def replay(session: Session, key: str, kind: str, payload: Any) -> dict[str, Any] | None:
        row = session.scalars(
            select(ImprovementEvent).where(ImprovementEvent.event_key == key)
        ).first()
        if row is None:
            return None
        if row.kind != kind or row.payload_hash != digest(payload):
            raise ConflictError("this event_key was already used for another change")
        return dict(row.result)

    @staticmethod
    def record(
        session: Session, key: str, kind: str, payload: Any, result: dict[str, Any], actor: str
    ) -> dict[str, Any]:
        session.add(
            ImprovementEvent(
                event_key=key,
                kind=kind,
                payload_hash=digest(payload),
                result=result,
                actor=actor[:80],
            )
        )
        return result

    # ------------------------------------------------------------------- policy
    @staticmethod
    def policy_row(session: Session) -> ImprovementPolicy:
        row = session.get(ImprovementPolicy, 1)
        if row is None:
            row = ImprovementPolicy(id=1, mode="suggest", version=0)
            session.add(row)
            session.flush()
        return row

    def policy(self) -> dict[str, Any]:
        with self.read() as session:
            row = session.get(ImprovementPolicy, 1)
            mode, version = (row.mode, row.version) if row else ("suggest", 0)
        return {"mode": mode, "version": version, "capabilities": dict(CAPABILITIES)}

    def set_policy(
        self, mode: str, *, expected_version: int, event_key: str, actor: str
    ) -> dict[str, Any]:
        if mode not in MODES or type(expected_version) is not int or expected_version < 0:
            raise ImprovementError("mode must be off or suggest")
        key = check_event_key(event_key)
        payload = {"mode": mode, "expected_version": expected_version}
        with self.write() as session:
            again = self.replay(session, key, "policy", payload)
            if again is not None:
                return again
            row = self.policy_row(session)
            if row.version != expected_version:
                raise StaleError("the policy changed in another tab")
            row.mode, row.version, row.updated_at = mode, expected_version + 1, utcnow()
            result = {"mode": mode, "version": row.version}
            return self.record(session, key, "policy", payload, result, actor)

    def require_on(self, session: Session) -> None:
        if self.policy_row(session).mode == "off":
            raise ImprovementOffError("Cải tiến có kiểm chứng is off for this Brain")

    # ------------------------------------------------------------------ sources
    def _path(self, kind: str, slug: str) -> tuple[str, Path]:
        check_slug(slug)
        ref = f"skills/{slug}/SKILL.md" if kind == "skill" else f"agents/{slug}.md"
        if kind not in ("skill", "agent"):
            raise ImprovementError("kind must be skill or agent")
        return ref, self.root / ref

    def source(self, kind: str, slug: str) -> Source:
        """Exact bytes of a Brain skill or assistant file, refusing what 5H never edits:
        system skills, skills switched off, files under ``learn_lock`` and links."""
        ref, path = self._path(kind, slug)
        if kind == "skill":
            if self.is_system_skill(slug):
                raise PermissionDeniedError("system skills are protected")
            if not self.skill_enabled(slug):
                raise PermissionDeniedError("this skill is switched off")
        try:
            resolved_root = self.root.resolve(strict=True)
            if path.is_symlink() or path.parent.is_symlink():
                raise NotFoundError("source unavailable")
            if not path.resolve(strict=True).is_relative_to(resolved_root):
                raise NotFoundError("source unavailable")
            fd = hostos.open_fd(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(fd, "rb") as handle:
                info = os.fstat(handle.fileno())
                content = handle.read(MAX_BYTES + 1)
        except FileNotFoundError as exc:
            raise NotFoundError("source unavailable", slug=slug) from exc
        except OSError as exc:
            raise NotFoundError("source unavailable", slug=slug) from exc
        if len(content) > MAX_BYTES:
            raise ImprovementError("source too large (1 MB at most)")
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ImprovementError("source is not UTF-8 text") from exc
        meta, _, _ = frontmatter(text)
        if _locked(meta):
            raise PermissionDeniedError("this file is locked against learning (learn_lock)")
        # Like ma_nguon-mau: the file itself (device + inode), so a file deleted and made
        # again, or replaced by another file, is a new target even with the same bytes.
        owner = slug if kind == "agent" else ""
        identity = hashlib.sha256(f"{owner}:{info.st_dev}:{info.st_ino}".encode()).hexdigest()
        return Source(kind, slug, ref, content, identity)

    def current(self, kind: str, slug: str) -> Source | None:
        """The live file, or None when it is gone, off or unreadable."""
        try:
            return self.source(kind, slug)
        except EveError:
            return None

    def current_hash(self, kind: str, slug: str) -> str | None:
        """SHA-256 of the live file, or None when it is gone, off or unreadable."""
        try:
            return self.source(kind, slug).content_hash
        except EveError:
            return None
