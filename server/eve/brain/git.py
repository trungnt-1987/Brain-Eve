# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Thin wrapper around the ``git`` command for the vault (BRN-02).

Arguments are always passed as a list (no shell). Only fixed sub-commands are used and
commit identifiers are validated before they reach git.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess  # nosec B404
from dataclasses import dataclass
from pathlib import Path

from eve.core.errors import ConfigurationError, EveError

_SHA = re.compile(r"^[0-9a-f]{7,40}$")
# Fixed identity, no signing, hooks and fsmonitor disabled: files in the vault cannot run code.
# Only the repository's own config is read (no system or global config); for a folder opened
# in place that repository lives outside the folder (PR 2b-2, security review M1).
_IDENTITY = (
    *("-c", "user.name=Eve One", "-c", "user.email=eve@localhost"),
    *("-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"),
    *("-c", "core.fsmonitor=false"),
)


class GitError(EveError):
    """A git command failed."""

    status_code = 500
    code = "vault_git_error"


@dataclass(frozen=True)
class Commit:
    """One entry of ``git log``."""

    sha: str
    date: str
    author: str
    message: str


def find_git() -> str | None:
    """Absolute path of the git binary, or ``None`` when it is not installed."""
    return shutil.which("git")


def is_sha(value: str) -> bool:
    """True for a short or full lowercase hex commit id."""
    return bool(_SHA.match(value))


class GitRepo:
    """Run git inside one working tree.

    ``git_dir`` keeps the repository outside the working tree (a server folder opened in
    place): whatever sits in the folder, a ``.git`` of its own included, is never read as git
    configuration.
    """

    def __init__(self, root: Path, git_bin: str | None = None, git_dir: Path | None = None) -> None:
        binary = git_bin or find_git()
        if not binary:
            raise ConfigurationError("git is not installed; the vault needs git (BRN-02)")
        self.root = root
        self.git_dir = git_dir
        self._git = binary

    def run(self, *args: str, check: bool = True) -> str:
        """Run ``git <args>`` in the vault and return stdout."""
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(self.root),
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "LC_ALL": "C.UTF-8",
        }
        where: tuple[str, ...] = ()
        if self.git_dir is not None:
            where = (f"--git-dir={self.git_dir}", f"--work-tree={self.root}")
        result = subprocess.run(  # noqa: S603  # nosec B603
            [self._git, *where, *_IDENTITY, *args],
            cwd=self.root,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if check and result.returncode != 0:
            raise GitError(f"git {args[0]} failed", stderr=result.stderr.strip()[:500])
        return result.stdout

    def is_repo(self) -> bool:
        """Whether the vault root is the top of a git work tree."""
        if not (self.git_dir / "HEAD" if self.git_dir else self.root / ".git").exists():
            return False
        return self.run("rev-parse", "--is-inside-work-tree", check=False).strip() == "true"

    def init(self) -> None:
        """Create the repository with branch ``main``."""
        self.run("init", "--quiet", "--initial-branch=main")

    def commit_paths(self, paths: list[str], message: str) -> str | None:
        """Stage the given paths (adds, edits, deletions) and commit. ``None`` if no change."""
        self.run("add", "--all", "--", *paths)
        if not self.run("status", "--porcelain", "--", *paths).strip():
            return None
        self.run("commit", "--quiet", "-m", message, "--", *paths)
        return self.run("rev-parse", "HEAD").strip()

    def log(self, path: str | None = None, limit: int = 20) -> list[Commit]:
        """Newest commits first, optionally for one file."""
        args = ["log", f"--max-count={limit}", "--format=%H%x1f%cI%x1f%an%x1f%s"]
        if path:
            args += ["--follow", "--", path]
        out = self.run(*args, check=False)
        commits = []
        for line in out.splitlines():
            parts = line.split("\x1f")
            if len(parts) == 4:
                commits.append(Commit(*parts))
        return commits

    def revert(self, sha: str) -> str:
        """Create a commit that undoes ``sha``. Returns the new commit id."""
        if not is_sha(sha):
            raise EveError("invalid commit id")
        try:
            self.run("revert", "--no-edit", sha)
        except GitError:
            self.run("revert", "--abort", check=False)
            raise
        return self.run("rev-parse", "HEAD").strip()
