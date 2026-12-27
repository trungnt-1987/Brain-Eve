# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Thin wrapper around the ``git`` command for the vault (BRN-02).

Arguments are always passed as a list (no shell). Only fixed sub-commands are used and
commit identifiers are validated before they reach git.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess  # nosec B404
from dataclasses import dataclass
from pathlib import Path

from eve.core import hostos
from eve.core.errors import ConfigurationError, ConflictError, EveError, NotFoundError
from eve.core.log import redact_text

logger = logging.getLogger("eve.brain.git")

_SHA = re.compile(r"^[0-9a-f]{7,40}$")
# Fixed identity, no signing, hooks and fsmonitor disabled: files in the vault cannot run code.
# Only the repository's own config is read (no system or global config); for a folder opened
# in place that repository lives outside the folder (PR 2b-2, security review M1).
_IDENTITY = (
    *("-c", "user.name=Eve", "-c", "user.email=eve@localhost"),
    *("-c", "commit.gpgsign=false", "-c", f"core.hooksPath={hostos.nowhere('/dev/null')}"),
    *("-c", "core.fsmonitor=false"),
)


class GitError(EveError):
    """A git command failed. What git said (``stderr``) is for the log, never for the page."""

    status_code = 500
    code = "vault_git_error"

    def __init__(self, message: str | None = None, *, stderr: str = "") -> None:
        super().__init__(message)
        self.stderr = stderr


#: What git says when a commit cannot be undone because of what came after it, or because there is
#: nothing left of it (the messages are English: ``LC_ALL`` is C).
_CANNOT_UNDO = (
    "could not revert",
    "nothing to commit",
    # The same, with files that were added or changed outside Eve (RQA2-05).
    "nothing added to commit",
    "no changes added to commit",
    "would be overwritten",
    "is a merge",
)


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

    def ignored(self, paths: list[str]) -> set[str]:
        """Which of ``paths`` .gitignore keeps out of git (names as given, unquoted)."""
        if not paths:
            return set()
        out = self.run("-c", "core.quotePath=false", "check-ignore", "--", *paths, check=False)
        return {line for line in out.splitlines() if line}

    def run(self, *args: str, check: bool = True, errors: str = "strict") -> str:
        """Run ``git <args>`` in the vault and return stdout (``errors``: how to decode it)."""
        env = {
            **hostos.system_env(self.root),
            "PATH": os.environ.get("PATH", hostos.default_path()),
            "HOME": str(self.root),
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "LC_ALL": "C.UTF-8",
        }
        # Paths are names, never patterns: "M[ab].txt" must not also match "Ma.txt".
        # check-ignore takes no pathspec magic (it refuses the whole call) and only matches
        # names against .gitignore, so it runs without it.
        if "check-ignore" not in args[:3]:
            env["GIT_LITERAL_PATHSPECS"] = "1"
        where: tuple[str, ...] = ()
        if self.git_dir is not None:
            where = (f"--git-dir={self.git_dir}", f"--work-tree={self.root}")
        result = subprocess.run(  # noqa: S603  # nosec B603
            [self._git, *where, *_IDENTITY, *args],
            cwd=self.root,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors=errors,
            timeout=60,
            check=False,
        )
        if check and result.returncode != 0:
            # On stdout the sentence that counts comes last, after a list of files.
            said = result.stderr.strip()[:500] or result.stdout.strip()[-500:]
            raise GitError(f"git {args[0]} failed", stderr=said)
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
        try:
            self.run("add", "--all", "--", *paths)
        except GitError:
            # A path the vault keeps out of its history (.gitignore) is saved, not committed.
            out = self.ignored(paths)
            kept = [p for p in paths if p not in out]
            if len(kept) == len(paths):
                raise  # something else went wrong
            paths = kept
            if not paths:
                return None
            self.run("add", "--all", "--", *paths)
        if not self.run("status", "--porcelain", "--", *paths).strip():
            return None
        self.run("commit", "--quiet", "-m", message, "--", *paths)
        return self.run("rev-parse", "HEAD").strip()

    def can_extend(self, path: str, message: str, window: float, now: float) -> bool:
        """True when HEAD is an editing session that may take one more save of ``path``.

        That is: HEAD has exactly this message, changes only this file, has one parent, was
        started less than ``window`` seconds ago (author date, which an amend keeps), and no
        remote branch holds it yet (a pushed commit is never rewritten).
        """
        head = self.run("log", "-1", "--format=%H%x1f%at%x1f%P%x1f%s", check=False).strip()
        parts = head.split("\x1f")
        if len(parts) != 4 or parts[3] != message or len(parts[2].split()) != 1:
            return False
        try:
            started = int(parts[1])
        except ValueError:
            return False
        if not 0 <= now - started < window:
            return False
        # -z: names unquoted, so a Vietnamese file name compares as it is.
        files = self.run("show", "--name-only", "-z", "--format=", "HEAD", check=False).split("\0")
        if [f.strip("\n") for f in files if f.strip("\n")] != [path]:
            return False
        try:
            pushed = self.run("branch", "-r", "--contains", "HEAD").strip()
        except GitError:
            return False  # unsure: start a new commit rather than rewrite one
        return not pushed

    def extend_head(self, path: str) -> str | None:
        """Fold the current state of ``path`` into HEAD (see :meth:`can_extend`).

        Returns the new HEAD, or ``None`` when the session's edits cancel out: the session
        commit is then dropped, so the history shows no empty edit.
        """
        self.run("add", "--all", "--", path)
        if not self.run("diff", "--cached", "--name-only", "HEAD~1", "--", path).strip():
            self.run("reset", "--quiet", "--soft", "HEAD~1")
            return None
        self.run("commit", "--quiet", "--amend", "--no-edit", "--", path)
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

    def added_times(self) -> dict[str, int]:
        """When each tracked ``.md`` file was last added (unix seconds), for the graph timelapse.

        One pass over the history (newest first, so a file deleted and written again keeps the
        date of its current copy). A file git does not know is left out.
        """
        out = self.run(
            "-c",
            "core.quotePath=false",
            "log",
            "--diff-filter=A",
            "--no-renames",
            "--format=@%ct",
            "--name-only",
            check=False,
            errors="replace",
        )
        when = 0
        found: dict[str, int] = {}
        for line in out.splitlines():
            if line.startswith("@") and line[1:].isdigit():
                when = int(line[1:])
            elif line.lower().endswith(".md"):
                found.setdefault(line, when)
        return found

    def in_history(self, sha: str) -> bool:
        """Whether ``sha`` is HEAD or one of its ancestors (not a commit an amend replaced)."""
        if not is_sha(sha):
            return False
        try:
            self.run("merge-base", "--is-ancestor", sha, "HEAD")
        except GitError:
            return False
        return True

    def parent(self, sha: str) -> str | None:
        """The first parent of ``sha``, or None for the first commit."""
        if not is_sha(sha):
            raise EveError("invalid commit id")
        out = self.run("rev-parse", "--verify", "--quiet", f"{sha}^", check=False).strip()
        return out if is_sha(out) else None

    def changed_paths(self, sha: str) -> list[str]:
        """Files ``sha`` added, changed or removed (``-z``: names as they are)."""
        if not is_sha(sha):
            raise EveError("invalid commit id")
        out = self.run("diff-tree", "--no-commit-id", "--name-only", "-r", "-z", "--root", sha)
        return [p for p in out.split("\0") if p]

    def show_file(self, sha: str, path: str, max_bytes: int | None = None) -> str | None:
        """The text of ``path`` as it was in commit ``sha``; ``None`` if it was not there.

        A file larger than ``max_bytes`` is refused before it is read; bytes that are not
        UTF-8 are replaced, like :meth:`BrainStore.read` does for the current file.
        """
        if not is_sha(sha):
            raise EveError("invalid commit id")
        try:
            if max_bytes is not None:
                size = int(self.run("cat-file", "-s", f"{sha}:{path}").strip() or 0)
                if size > max_bytes:
                    raise EveError("this version is too large to show")
            return self.run("show", f"{sha}:{path}", errors="replace")
        except (GitError, ValueError):
            return None

    def revert(self, sha: str) -> str:
        """Create a commit that undoes ``sha``. Returns the new commit id."""
        if not is_sha(sha):
            raise EveError("invalid commit id")
        try:
            self.run("cat-file", "-e", f"{sha}^{{commit}}")
        except GitError as exc:
            raise NotFoundError("this change is not in the history") from exc
        try:
            self.run("revert", "--no-edit", sha)
        except GitError as exc:
            self.run("revert", "--abort", check=False)
            if any(words in exc.stderr for words in _CANNOT_UNDO):
                raise ConflictError(
                    "this was changed again later, so it cannot be undone automatically"
                ) from exc
            logger.warning("git revert failed: %s", redact_text(exc.stderr))
            raise
        return self.run("rev-parse", "HEAD").strip()
