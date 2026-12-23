# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Secret guard (EVE-030, MCP-08/09): no tool may read Eve's or the host's secret files.

The guard checks every argument that is, or looks like, a file path, before the tool runs,
whatever its source (built-in, plugin, external MCP server). Paths are checked both as given
and after resolving symlinks, so a harmless-looking link to ``master.key`` is refused too.
Tool output is scrubbed of private-key blocks and credential-shaped strings afterwards.

Rules (decision for MCP-09, see docs/spec/mcp-hub.md):

* file names: ``.env`` and ``.env.*``, private keys and keystores, SSH keys, ``.netrc``,
  ``.pgpass``, ``.git-credentials``, cloud credential files, ``rclone.conf``, ``master.key``,
  Eve's database files;
* folders: ``.ssh``, ``.gnupg``, ``.aws``, ``.azure``, ``.kube``, ``.docker``, ``.password-store``,
  ``/etc/ssl/private``, ``/proc``, and Eve's own key folder and data folder.
"""

from __future__ import annotations

import fnmatch
import os
import re
from collections.abc import Iterable
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from eve.core.log import redact_text

SECRET_NAMES: tuple[str, ...] = (
    ".env",
    ".env.*",
    "*.env",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "*.keystore",
    "*.kdbx",
    "*.ppk",
    "*.gpg",
    "*.asc",
    "id_rsa*",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    ".netrc",
    "_netrc",
    ".pgpass",
    ".git-credentials",
    ".npmrc",
    ".pypirc",
    ".htpasswd",
    "credentials",
    "credentials.json",
    "credentials.db",
    "secrets.json",
    "secrets.yaml",
    "secrets.yml",
    "service-account*.json",
    "token.json",
    "rclone.conf",
    "master.key",
    "master.key.*",
    "eve.db",
    "eve.db-*",
    "shadow",
    "gshadow",
    "sam",
    "ntds.dit",
)

SECRET_DIRS: frozenset[str] = frozenset(
    {".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".password-store", ".config/gcloud"}
)

SYSTEM_DIRS: tuple[str, ...] = ("/etc/ssl/private", "/proc", "/sys", "/root")

_PRIVATE_BLOCK = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY( BLOCK)?-----.*?"
    r"-----END [A-Z0-9 ]*PRIVATE KEY( BLOCK)?-----",
    re.DOTALL,
)
_MAX_ARG_CHARS = 4096


def _is_secret_name(name: str) -> bool:
    lowered = name.lower()
    return any(fnmatch.fnmatchcase(lowered, pattern) for pattern in SECRET_NAMES)


def _parts(text: str) -> list[str]:
    if "\\" in text or re.match(r"^[A-Za-z]:", text):
        return [p.lower() for p in PureWindowsPath(text).parts]
    return [p.lower() for p in PurePosixPath(text).parts]


def _looks_like_path(text: str) -> bool:
    if not text or len(text) > _MAX_ARG_CHARS or "\n" in text:
        return False
    if text.startswith(("file:", "/", "~", "./", "../", "\\\\")) or re.match(
        r"^[A-Za-z]:[\\/]", text
    ):
        return True
    if " " in text:
        return False
    return "/" in text or "\\" in text or _is_secret_name(text.rsplit("/", 1)[-1])


class SecretGuard:
    """Decides whether a path may be touched by a tool."""

    def __init__(self, protected: Iterable[Path] = ()) -> None:
        self._protected = [self._resolve(p) for p in protected]

    @staticmethod
    def _resolve(path: Path) -> Path:
        try:
            return path.expanduser().resolve(strict=False)
        except (OSError, RuntimeError):
            return path.expanduser().absolute()

    def _reason_for_parts(self, parts: list[str]) -> str | None:
        if parts and _is_secret_name(parts[-1]):
            return f"'{parts[-1]}' is a secret file"
        for i, part in enumerate(parts):
            if part in SECRET_DIRS or "/".join(parts[i : i + 2]) in SECRET_DIRS:
                return f"'{part}' is a secret folder"
        return None

    def check_path(self, raw: str) -> str | None:
        """Return why ``raw`` is refused, or None when it may be used."""
        text = raw.strip()
        if "\0" in text:
            return "a path cannot hold a NUL character"
        if text.lower().startswith("file:"):
            text = re.sub(r"^file:(//)?", "", text, flags=re.IGNORECASE)
        reason = self._reason_for_parts(_parts(text))
        if reason:
            return reason
        resolved = self._resolve(Path(text))
        reason = self._reason_for_parts(_parts(str(resolved)))
        if reason:
            return reason
        posix = resolved.as_posix()
        for system in SYSTEM_DIRS:
            if posix == system or posix.startswith(system + "/"):
                return f"'{system}' is a protected system folder"
        for protected in self._protected:
            if resolved == protected or protected in resolved.parents:
                return "Eve's own data and key folders are protected"
        return None

    def check_arguments(
        self, arguments: dict[str, Any], path_args: Iterable[str] = ()
    ) -> str | None:
        """Check declared path arguments and every string that looks like a path."""
        declared = set(path_args)
        for key, value in _walk(arguments):
            if not isinstance(value, str):
                continue
            if key in declared or _looks_like_path(value):
                reason = self.check_path(value)
                if reason:
                    return reason
        return None

    @staticmethod
    def scrub(text: str) -> str:
        """Mask private-key blocks and credential-shaped strings in tool output."""
        return redact_text(_PRIVATE_BLOCK.sub("[REDACTED PRIVATE KEY]", text))


def _walk(value: Any, key: str = "", depth: int = 0) -> Iterable[tuple[str, Any]]:
    if depth > 8:
        return
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _walk(v, str(k), depth + 1)
    elif isinstance(value, list | tuple):
        for item in value[:200]:
            yield from _walk(item, key, depth + 1)
    else:
        yield key, value


def default_protected(data_dir: Path, master_key_file: Path) -> list[Path]:
    """Eve's data folder (database, vault, plugin state) and key folder."""
    paths = [data_dir, master_key_file.parent]
    home = os.environ.get("HOME")
    if home:
        paths.append(Path(home) / ".config" / "rclone")
    return paths
