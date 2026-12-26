# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Push archives to rclone remotes (EVE-035 Google Drive and OneDrive, M11 EVE-106).

Only ``crypt`` remotes are accepted, so files are encrypted on this host before they
leave it (A.5.23, A.8.24). The owner picks a primary and an optional standby remote on the
other cloud (decision 26/11). Synology through SFTP/WebDAV works the same way but is "in
development": not tested on real hardware yet. The rclone config holds secrets; it lives next
to the master key, never in the data folder or a backup.
"""

from __future__ import annotations

import configparser
import json
import os
import shutil
import subprocess  # nosec B404
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from eve.backup.archive import _NAME, PREFIX
from eve.core import hostos
from eve.core.errors import ConfigurationError, EveError

Runner = Callable[[Sequence[str]], "subprocess.CompletedProcess[str]"]


class RcloneError(EveError):
    """rclone failed or a remote is not allowed."""

    status_code = 500
    code = "rclone_error"


@dataclass
class PushResult:
    """Outcome per remote."""

    remote: str
    ok: bool
    message: str = ""
    pruned: bool = False
    details: list[str] = field(default_factory=list)
    role: str = ""


#: rclone backend type -> provider shown on the Backup screen.
PROVIDERS = {"drive": "google_drive", "onedrive": "onedrive", "sftp": "sftp", "webdav": "webdav"}
_ENCRYPTED_MARKERS = ("RCLONE_ENCRYPT_V0:", "# Encrypted rclone configuration File")


def remote_providers(config: Path) -> dict[str, str]:
    """``{"crypt-name": provider}`` for every crypt remote in ``config``.

    Reads only the ``type`` and ``remote`` keys of each section, never a token or password,
    and never runs rclone. The provider is the type of the remote the crypt wraps:
    ``google_drive``, ``onedrive``, ``sftp``, ``webdav``, ``other`` or ``unknown`` (the config
    is encrypted with a password, missing, or unreadable).
    """
    try:
        text = config.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}
    if any(marker in text for marker in _ENCRYPTED_MARKERS):
        return {"*": "unknown"}
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read_string(text)
    except configparser.Error:
        return {"*": "unknown"}
    kinds = {name: parser.get(name, "type", fallback="") for name in parser.sections()}
    providers: dict[str, str] = {}
    for name, kind in kinds.items():
        if kind != "crypt":
            continue
        wrapped = parser.get(name, "remote", fallback="")
        provider = "unknown"
        for _ in range(3):  # a crypt may wrap an alias or another crypt; stop after a few hops
            base = wrapped.split(":", 1)[0]
            if base not in kinds:
                break
            if kinds[base] in ("crypt", "alias"):
                wrapped = parser.get(base, "remote", fallback="")
                continue
            provider = PROVIDERS.get(kinds[base], "other")
            break
        providers[name] = provider
    return providers


def provider_of(providers: dict[str, str], remote: str) -> str:
    """Provider for ``name:path`` from :func:`remote_providers`."""
    name = remote.split(":", 1)[0]
    return providers.get(name) or providers.get("*") or "unknown"


def _default_runner(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    env = {
        **hostos.system_env(Path.home()),
        "PATH": os.environ.get("PATH", hostos.default_path()),
        "HOME": os.environ.get("HOME") or str(Path.home()),
        # The container root is read-only; rclone's cache goes to the tmpfs.
        "XDG_CACHE_HOME": tempfile.gettempdir(),
    }
    return subprocess.run(  # noqa: S603  # nosec B603
        list(args),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=6 * 3600,
        check=False,
        env=env,
    )


class Rclone:
    """Run rclone with an explicit config file."""

    def __init__(self, binary: str, config: Path, runner: Runner | None = None) -> None:
        self.binary = binary
        self.config = config
        self._runner = runner or _default_runner

    def _cmd(self, *args: str) -> subprocess.CompletedProcess[str]:
        resolved = shutil.which(self.binary) if self._runner is _default_runner else self.binary
        if not resolved:
            raise ConfigurationError(f"rclone not found: {self.binary}")
        if not self.config.is_file():
            raise ConfigurationError(f"rclone config not found: {self.config}")
        return self._runner([resolved, "--config", str(self.config), *args])

    def remote_types(self) -> dict[str, str]:
        """``{"name": "type"}`` from ``rclone listremotes --long`` (no secrets printed)."""
        result = self._cmd("listremotes", "--long")
        if result.returncode != 0:
            raise RcloneError("rclone listremotes failed", stderr=result.stderr.strip()[:300])
        types = {}
        for line in result.stdout.splitlines():
            if ":" in line:
                name, _, kind = line.partition(":")
                types[name.strip()] = kind.strip()
        return types

    def push(
        self,
        source_dir: Path,
        remotes: list[str],
        *,
        keep_days: int | None = None,
        allow_plain: bool = False,
    ) -> list[PushResult]:
        """Copy the archives to each remote, then delete remote archives older than keep_days.

        ``allow_plain``: the owner switched encryption off for the one-click cloud backup
        (v0.0.3 A5, TOTP and a ticked risk box); then a plain remote is taken and checked with
        ``check`` instead of ``cryptcheck``.
        """
        types = self.remote_types()
        results = []
        # What the clean-up below would delete again is not sent (DEV5-07).
        young = ("--max-age", f"{keep_days}d") if keep_days else ()
        for remote in remotes:
            name = remote.split(":", 1)[0]
            plain = allow_plain and types.get(name) in PROVIDERS
            if types.get(name) != "crypt" and not plain:
                results.append(
                    PushResult(
                        remote,
                        False,
                        f"remote '{name}' must be type crypt, not {types.get(name, 'missing')}",
                    )
                )
                continue
            copy = self._cmd(
                "copy", str(source_dir), remote,
                "--include", f"{PREFIX}*.tar.gz",
                "--checksum", "--immutable", "--no-traverse",
                "--retries", "3", "--low-level-retries", "10", *young,
            )  # fmt: skip
            if copy.returncode != 0:
                results.append(
                    PushResult(remote, False, "copy failed", details=[copy.stderr[-500:]])
                )
                continue
            # cryptcheck compares checksums through the crypt layer (plain check only sizes).
            check = self._cmd(
                "check" if plain else "cryptcheck", str(source_dir), remote, "--one-way",
                "--include", f"{PREFIX}*.tar.gz", *young,
            )  # fmt: skip
            if check.returncode != 0:
                results.append(
                    PushResult(remote, False, "check failed", details=[check.stderr[-500:]])
                )
                continue
            result = PushResult(remote, True, "copied and checked")
            if keep_days:
                prune = self._cmd(
                    "delete", remote, "--min-age", f"{keep_days}d",
                    "--include", f"{PREFIX}*.tar.gz",
                )  # fmt: skip
                result.pruned = prune.returncode == 0
                if not result.pruned:
                    result.details.append(prune.stderr[-300:])
            results.append(result)
        return results

    def list(self, remote: str) -> list[dict[str, object]]:
        """Archives on ``remote``, newest first: ``{"name", "size", "modified"}``."""
        result = self._cmd(
            "lsjson", remote, "--files-only", "--no-mimetype", "--include", f"{PREFIX}*.tar.gz"
        )
        if result.returncode != 0:
            raise RcloneError("rclone lsjson failed", stderr=result.stderr.strip()[-300:])
        try:
            items = json.loads(result.stdout or "[]")
        except ValueError as exc:
            raise RcloneError("rclone lsjson gave no list") from exc
        out = [
            {
                "name": str(i.get("Name")),
                "size": int(i.get("Size") or 0),
                "modified": i.get("ModTime"),
            }
            for i in items
            if isinstance(i, dict) and _NAME.fullmatch(str(i.get("Name", "")))
        ]
        return sorted(out, key=lambda i: str(i["name"]), reverse=True)

    def fetch(self, remote: str, name: str, target_dir: Path) -> Path:
        """Copy one archive from ``remote`` into ``target_dir`` and return its path."""
        if not _NAME.fullmatch(name):
            raise RcloneError("not an archive name")
        target_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        result = self._cmd("copyto", f"{remote}{name}", str(target_dir / name), "--retries", "3")
        if result.returncode != 0:
            raise RcloneError("rclone copy failed", stderr=result.stderr.strip()[-300:])
        return target_dir / name
