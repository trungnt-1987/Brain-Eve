# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Push archives to rclone remotes (EVE-034 Synology, EVE-035 Google Drive/OneDrive/Dropbox).

Only ``crypt`` remotes are accepted, so files are encrypted on this host before they
leave it (A.5.23, A.8.24). A Synology NAS is reached the same way: an SFTP or WebDAV
remote wrapped by a crypt remote. The rclone config holds secrets; it lives next to the
master key, never in the data folder or a backup.
"""

from __future__ import annotations

import os
import shutil
import subprocess  # nosec B404
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from eve.backup.archive import PREFIX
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


def _default_runner(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME") or str(Path.home()),
        # The container root is read-only; rclone's cache goes to the tmpfs.
        "XDG_CACHE_HOME": tempfile.gettempdir(),
    }
    return subprocess.run(  # noqa: S603  # nosec B603
        list(args), capture_output=True, text=True, timeout=6 * 3600, check=False, env=env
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
        self, source_dir: Path, remotes: list[str], *, keep_days: int | None = None
    ) -> list[PushResult]:
        """Copy every archive to each remote, then delete remote archives older than keep_days."""
        types = self.remote_types()
        results = []
        for remote in remotes:
            name = remote.split(":", 1)[0]
            if types.get(name) != "crypt":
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
                "--retries", "3", "--low-level-retries", "10",
            )  # fmt: skip
            if copy.returncode != 0:
                results.append(
                    PushResult(remote, False, "copy failed", details=[copy.stderr[-500:]])
                )
                continue
            # cryptcheck compares checksums through the crypt layer (plain check only sizes).
            check = self._cmd(
                "cryptcheck", str(source_dir), remote, "--one-way",
                "--include", f"{PREFIX}*.tar.gz",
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
