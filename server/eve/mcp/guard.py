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
from urllib.parse import unquote

from eve.core import hostos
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
    "eve-tep-khoa-khoi-phuc-*.json",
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

#: The same kind of place on Windows, below the user's folder: sign-ins of the command line
#: tools and of the browsers, and what Windows itself keeps under lock.
WINDOWS_SECRET_DIRS: frozenset[str] = frozenset(
    {
        *(".claude", ".codex", ".gemini", "roaming/gcloud", "roaming/github cli", "roaming/rclone"),
        *("microsoft/credentials", "microsoft/protect", "microsoft/vault", "microsoft/edge"),
        *("google/chrome", "bravesoftware/brave-browser", "mozilla/firefox"),
    }
)
#: Eve's own folders beside its data in "Eve Brain"; "work" stays open to tools.
WINDOWS_OWN_DIRS: tuple[str, ...] = ("backups", "logs", "tunnel", "zalo-link", "zalo-data")

SYSTEM_DIRS: tuple[str, ...] = ("/etc/ssl/private", "/proc", "/sys", "/root")

_PRIVATE_BLOCK = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY( BLOCK)?-----.*?"
    r"-----END [A-Z0-9 ]*PRIVATE KEY( BLOCK)?-----",
    re.DOTALL,
)
_MAX_ARG_CHARS = 4096
#: What the readers of an address leave out: these anywhere, and blanks of any kind around it.
_DROPPED = {9: None, 10: None, 13: None}
_AROUND = "".join(c for c in map(chr, range(0x3001)) if ord(c) < 33 or c.isspace()) + "\u200b\ufeff"
#: Also behind another scheme: "view-source:file:", "url:file:".
_FILE = re.compile(r"(?:[a-z][a-z0-9+.-]*:)*?file:", re.IGNORECASE)


def _is_secret_name(name: str) -> bool:
    lowered = name.lower()
    return any(fnmatch.fnmatchcase(lowered, pattern) for pattern in SECRET_NAMES)


def _parts(text: str) -> list[str]:
    if "\\" in text or re.match(r"^[A-Za-z]:", text):
        found = PureWindowsPath(text).parts
        if hostos.WINDOWS:
            # "master.key." and "master.key::$DATA": Windows opens master.key for both.
            found = (*found[:1], *(p.split(":")[0].rstrip(". ") or p for p in found[1:]))
        return [p.lower() for p in found]
    return [p.lower() for p in PurePosixPath(text).parts]


def _address(text: str) -> str | None:
    """What follows ``file:`` in an address, as the programs that open one read it: no line ends
    or tabs anywhere, no blanks around it, one kind of slash, decoded once. ``None`` for any
    other text, also for a sentence such as "File: báo cáo quý 4"."""
    plain = text.translate(_DROPPED).strip(_AROUND)
    found = _FILE.match(plain)
    if found is None:
        return None
    rest = plain[found.end() :].replace("\\", "/")
    if rest[:1].isspace():
        rest = unquote(rest[: _MAX_ARG_CHARS + 1]).replace("\\", "/")
        if len(rest) > _MAX_ARG_CHARS:
            return None
        # A folder whose name starts with a blank: a sentence, unless ".." leaves it again.
        paths = (_without_dots(rest), _without_dots(rest, ends="/"))
        return next((f"/{path}" for path in paths if not path[:1].isspace()), None)
    return rest


def _drives_named(text: str) -> list[str]:
    """Places on a drive that a sentence after ``file:`` names, as in "File: C:/a/b". Python on
    Windows opens such an address too: the letter before the colon, whatever stands before it."""
    plain = text.translate(_DROPPED).strip(_AROUND)
    found = _FILE.match(plain) if hostos.WINDOWS else None
    if found is None:
        return []
    rest = plain[found.end() :]
    places = []
    for form in (rest, rest.split("#")[0], re.split(r"[?#]", rest, maxsplit=1)[0]):
        before, colon, after = unquote(form).replace("|", ":").rpartition(":")
        if colon and re.search(r"[A-Za-z]$", before):
            after = after.replace("\\", "/")
            places.append(f"{before[-1]}:/{_without_dots(after)}"[:_MAX_ARG_CHARS])
    return places


def _without_dots(path: str, ends: str = "/?#") -> str:
    kept: list[str] = []
    for part in re.split(f"[{ends}]", path):
        if part == "..":
            del kept[-1:]
        elif part not in ("", "."):
            kept.append(part)
    return "/".join(kept)


def _looks_like_path(text: str) -> bool:
    if _address(text) is not None or _drives_named(text):
        return True
    if not text or len(text) > _MAX_ARG_CHARS or "\n" in text:
        return False
    if text.startswith(("/", "~", "./", "../", "\\\\")) or re.match(r"^[A-Za-z]:[\\/]", text):
        return True
    if hostos.WINDOWS:
        # Also with blanks, as in the folder "Eve Brain".
        if "\\" in text or re.match(r"^[A-Za-z]:.*/", text):
            return True
        if "/" in text and _is_secret_name(_parts(text)[-1]):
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
            return path.absolute()

    def _reason_for_parts(self, parts: list[str]) -> str | None:
        if parts and _is_secret_name(parts[-1]):
            return f"'{parts[-1]}' is a secret file"
        secret = SECRET_DIRS | WINDOWS_SECRET_DIRS if hostos.WINDOWS else SECRET_DIRS
        for i, part in enumerate(parts):
            if part in secret or "/".join(parts[i : i + 2]) in secret:
                return f"'{part}' is a secret folder"
        return None

    def check_path(self, raw: str) -> str | None:
        """Return why ``raw`` is refused, or None when it may be used."""
        rest = _address(raw)
        if rest is None:
            places = _drives_named(raw) or [raw.strip()]
            return next(filter(None, map(self._check, places)), None)
        # Only the plain form goes on, with the whole path and an empty or "localhost" host:
        # programs differ in what they make of the odd ones, and nobody needs them.
        if len(rest) > _MAX_ARG_CHARS:
            return "this file address is too long"
        if hostos.WINDOWS and re.search(r"file:[\\/]*(\\/|/\\)", raw.translate(_DROPPED), re.I):
            return "this file address mixes two kinds of slashes"  # a share for some programs
        ended = unquote(re.split(r"[?#]", rest, maxsplit=1)[0]).replace("\\", "/")
        rest = unquote(rest).replace("\\", "/")
        if re.search(r"%[0-9a-fA-F]{2}", rest):
            return "this file address is encoded more than once"
        if any(part.strip() in (".", "..") for part in re.split(r"[/?#]", rest)):
            return "this file address goes up and down folders"
        # "?" and "#" end the path or, for a careless program, belong to it.
        return self._check_address(rest) or self._check_address(ended)

    def _check_address(self, rest: str) -> str | None:
        host = re.match(r"//([^/]*)", rest)
        if host is not None:
            if host[1].lower() not in ("", "localhost"):
                return "only files of this computer, as in file:///folder/name"
            rest = rest[host.end() :]
        if hostos.WINDOWS:
            if rest.startswith("//"):
                return "network places are not allowed"
            drive = re.match(r"/?([A-Za-z]:/)", rest)
            path = rest[drive.end() :] if drive else rest
            if re.search(r"[:|]" if rest.startswith("/") else r"[:|].*/", path):
                return "this file address names its drive in an odd way"
            if drive:
                return self._check(drive[1] + path)
        # Without a slash in front it is a name here or, for a URL parser, one at the top.
        whole = "/" + rest.lstrip("/")
        return self._check(whole) or (None if rest.startswith("/") else self._check(rest))

    def _check(self, text: str) -> str | None:
        if "\0" in text:
            return "a path cannot hold a NUL character"
        if hostos.WINDOWS and re.match(r"^[\\/]([\\/]|\?\?[\\/])", text):
            # Before anything touches the disk: only asking about a share already sends the
            # owner's Windows sign-in to the server that holds it.
            return "network and device places are not allowed"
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
            if resolved.is_relative_to(protected):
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
    if hostos.WINDOWS:
        paths += [data_dir.parent / name for name in WINDOWS_OWN_DIRS]
    home = os.environ.get("HOME")
    if home:
        paths.append(Path(home) / ".config" / "rclone")
    return paths
