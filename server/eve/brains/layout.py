# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Where a Brain lives on disk and which tables belong to the core or to a Brain (ADR 0012).

A Brain id is 8 random characters ``[a-z0-9]``. It names the Brain's folder and key file, so
the label the owner types never reaches a file path.
"""

from __future__ import annotations

import re
import secrets
import string
from dataclasses import dataclass
from pathlib import Path

from eve.core.config import Settings

BRAIN_ID = re.compile(r"^[a-z0-9]{8}$")
_ALPHABET = string.ascii_lowercase + string.digits

#: Shared by every Brain: accounts, sessions, audit trail, devices, server-wide secrets and
#: the Models page.
CORE_TABLES: frozenset[str] = frozenset(
    {
        "users",
        "auth_sessions",
        "audit_events",
        "push_subscriptions",
        "secrets",
        "brains",
        "models_settings",
    }
)
#: Tables that used to be in ``eve.db`` and now live only in the core database.
MOVED_TO_CORE: tuple[str, ...] = ("users", "auth_sessions", "audit_events", "push_subscriptions")
#: Tables a Brain database never has (``secrets`` is in both: server-wide and Brain secrets).
CORE_ONLY_TABLES: frozenset[str] = frozenset({*MOVED_TO_CORE, "brains", "models_settings"})


def new_brain_id() -> str:
    """A fresh random id (36^8, about 2.8e12 values)."""
    return "".join(secrets.choice(_ALPHABET) for _ in range(8))


def valid_brain_id(value: str) -> bool:
    """Whether ``value`` has the shape of a Brain id."""
    return bool(BRAIN_ID.fullmatch(value))


@dataclass(frozen=True)
class BrainPaths:
    """Every file and folder of one Brain."""

    id: str
    root: Path
    db_file: Path
    vault_dir: Path
    key_file: Path
    workspace: Path
    logs: Path

    @property
    def meetings(self) -> Path:
        """Encrypted sound of the meetings (v0.1.30). Outside the vault: never in a backup."""
        return self.root / "meetings"

    @property
    def git_dir(self) -> Path:
        """Where the notes' git repository lives for a server folder opened in place."""
        return self.root / "vault.git"

    @property
    def folder_marker(self) -> Path:
        """Written when a server folder is opened in place: its git lives in :attr:`git_dir`."""
        return self.root / "opened-folder"

    @property
    def outside_git(self) -> Path | None:
        """The repository outside the notes folder, when this Brain has one (PR 2b-2)."""
        if self.git_dir.is_dir() or self.folder_marker.exists():
            return self.git_dir
        return None

    @property
    def db_url(self) -> str:
        """SQLAlchemy URL of the Brain's database."""
        return f"sqlite:///{self.db_file.as_posix()}"


def brain_paths(settings: Settings, brain_id: str, vault_dir: str | None = None) -> BrainPaths:
    """Paths for ``brain_id``. ``vault_dir`` overrides the notes folder (kept from v0.0.x)."""
    if not valid_brain_id(brain_id):
        raise ValueError("invalid Brain id")
    root = settings.brains_dir / brain_id
    return BrainPaths(
        id=brain_id,
        root=root,
        db_file=root / "brain.db",
        vault_dir=Path(vault_dir) if vault_dir else root / "vault",
        key_file=settings.brain_keys_dir / f"{brain_id}.key",
        workspace=root / "provider-workspace",
        logs=root / "logs",
    )
