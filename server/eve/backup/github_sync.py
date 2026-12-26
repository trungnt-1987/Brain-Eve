# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Two-way sync of every Brain's notes with one private GitHub repository (v0.0.3 Đợt 2, 2E).

Behaviour follows ma_nguon-mau's "Đồng bộ brain với GitHub (2 chiều)" (docs 18); the code is
Eve's own. One repository holds every Brain, so several machines (a home server and a VPS) stay
in step through it, and a new machine gets every Brain back from it.

Layout of the repository::

    main/...                    notes of the default Brain (default at its first sync)
    <brain id>/...              notes of every other Brain
    .eve-sync/brains/<f>.json   {"label": ...}: the name a machine gives a Brain it gets from here
    .eve-sync/tombstones/<f>.json  a Brain deleted on purpose: other machines move it to the trash

Each round, under one lock:

1. **Snapshot**: copy every Brain's text files into a private mirror (a git repository under
   ``<data>/github-sync/mirror``) and commit. A Brain whose notes are only the files a new Brain
   starts with counts as *restoring*: it is not copied, so an empty machine never records
   "everything was deleted" and pushes that over the backup.
2. **Fetch and merge**: fast-forward when possible, otherwise merge. Two machines that changed
   the same file: the newer commit wins and the other copy is kept beside it as
   ``<name>.conflict-<local|remote>-<time><ext>``. Changed on one side and deleted on the other:
   the changed copy wins.
3. **Brains**: a folder that no Brain here has becomes a new Brain (same id); a tombstone moves
   the Brain to the trash (30 days, as a delete by hand), unless it is the default Brain or it
   was changed after the delete.
4. **Apply**: the files the merge changed are written into each Brain's notes (atomic copy; a
   file changed here during the round is left alone) and committed in that Brain's history.
5. **Push** (never forced). Another machine pushed first: fetch, merge and apply once more.

Conversation data (chat logs, what came out of customers' chats, pictures sent in chat) never goes
to GitHub: :func:`conversation_data`.

Safety (ISMS R110): only text files (images optional, 10 MB each); hidden files, ``.gitignore``,
run logs, loop logs, project uploads and scratch folders never travel. The token is kept in the
core secret store (master key), given to git as an HTTP header in the environment for one
command (never in ``.git/config`` or on a command line) and removed from every message. Only
``https`` URLs; a public GitHub repository is refused. Nothing from the repository runs: hooks
and fsmonitor are off and symbolic links are checked out as plain files and never applied. If
applying fails the mirror goes back to before the merge and nothing is pushed.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import os
import platform
import re
import shutil
import subprocess  # nosec B404
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from eve.brain.git import find_git
from eve.brains.layout import valid_brain_id
from eve.brains.registry import free_label
from eve.core import hostos
from eve.core.errors import ConflictError, EveError
from eve.core.tls import shared_tls

if TYPE_CHECKING:
    from eve.state import CoreState

logger = logging.getLogger(__name__)

#: Name of the default Brain's folder in the repository.
MAIN = "main"
META = ".eve-sync"
TOMBSTONE_DAYS = 180
TOKEN_SECRET = "sync.github.token"  # noqa: S105  # nosec B105
INTERVALS = (1, 2, 3, 6, 12, 24)
DEFAULT_INTERVAL = 6
#: Two failures in a row ring the bell, once a day (as ma_nguon-mau's backup_alert).
ALERT_AFTER = 2
GIT_TIMEOUT = 900
ACTOR = "github-sync"

TEXT_EXTS = frozenset(
    {
        ".md", ".markdown", ".txt", ".rst", ".org",
        ".html", ".htm", ".css", ".csv", ".tsv", ".json", ".jsonl", ".yaml", ".yml", ".toml",
        ".xml", ".ini", ".cfg",
        ".canvas", ".base",
        ".py", ".js", ".mjs", ".cjs", ".ts", ".sh", ".sql",
        ".svg",
    }
)  # fmt: skip
TEXT_NAMES = frozenset({"LICENSE", "README", "Makefile"})
IMAGE_EXTS = frozenset({".jpg", ".jpeg", ".png", ".gif", ".webp"})
IMAGE_MAX_BYTES = 10 * 1024 * 1024
#: A file from the repository larger than this is not written into the notes.
APPLY_MAX_BYTES = 25 * 1024 * 1024
BUILD_DIRS = frozenset(
    {"__pycache__", "node_modules", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".venv", "venv"}
)
#: Folders of a chatbot (``chatbot/<bot>/<folder>/``) that hold what came out of its chats.
BOT_CHAT_DIRS = frozenset({"ghi-chep", "anh-video"})
_MONTH = re.compile(r"\d{4}-\d{2}")
SCRATCH_DIRS = frozenset({"tmp", "temp", ".tmp", ".temp", ".cache"})
_SEGMENT = re.compile(r"^[^\x00-\x1f<>:\"\\|?*]{1,120}$")
_BRANCH = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$")


class SyncError(EveError):
    """A setting the sync will not take, or a round that cannot start."""

    status_code = 422
    code = "github_sync_invalid"


class SyncBusyError(ConflictError):
    """A round is already running."""

    code = "github_sync_busy"


# ------------------------------------------------------------------------------- what travels
def is_text(name: str) -> bool:
    """Whether a file name is one of the text kinds that go to the repository."""
    if name in TEXT_NAMES:
        return True
    return os.path.splitext(name)[1].lower() in TEXT_EXTS


def is_image(name: str) -> bool:
    return os.path.splitext(name)[1].lower() in IMAGE_EXTS


def conversation_data(rel: str) -> bool:
    """What people wrote, sent or said to Eve or to a chatbot, and what was taken from it.

    The owner's rule (v0.1.32): conversation data never goes to GitHub. It does not travel
    either way, and a copy an earlier version put into the repository is removed from it
    (:meth:`Mirror.strip`).
    """
    parts = [p.lower() for p in rel.split("/")]
    dirs, name = parts[:-1], parts[-1]
    if dirs[:2] == ["memory", "conversations"] or dirs[:1] == ["zalo-media"]:
        return True
    if dirs[:3] == ["memory", "learned", "bots"]:
        # Cases learned from customers' chats (bảng 3C, C8); the other file holds chat ids and
        # lessons drawn from group chats.
        return True
    if len(dirs) >= 2 and dirs[0] == "attachments" and _MONTH.fullmatch(dirs[1]):
        return True  # pictures sent in chat
    if len(dirs) >= 2 and dirs[0] == "chatbot":
        # Notes a bot wrote, what it saw in pictures, and the replies it learned (copies of that
        # file have longer names).
        return (len(dirs) >= 3 and dirs[2] in BOT_CHAT_DIRS) or (
            len(dirs) == 2 and name.startswith("da-xac-nhan")
        )
    return False


def kept_out(rel: str) -> bool:
    """Raw material that never travels either way, and is never pruned from the repository.

    Scratch and build folders, an assistant's run logs, the daily loop log, files uploaded to a
    project and text under an attachments folder: the vault's ``.gitignore`` keeps most of them
    out of its own history too.
    """
    parts = rel.split("/")
    dirs = parts[:-1]
    lower = [d.lower() for d in dirs]
    if any(d in BUILD_DIRS for d in lower):
        return True
    if any(d in SCRATCH_DIRS for d in lower) and not parts[-1].lower().endswith(".md"):
        return True
    if len(dirs) >= 4 and dirs[0] == "memory" and dirs[1] == "agents" and dirs[3] == "runs":
        return True
    if dirs[:2] == ["loops", "log"]:
        return True
    if len(dirs) >= 3 and dirs[0] == "projects" and dirs[2] == "files":
        return True
    return is_text(parts[-1]) and any(d.endswith("attachments") for d in lower)


def skipped(rel: str, sync_images: bool) -> bool:
    """Whether a vault-relative path stays on this machine (both ways)."""
    parts = rel.split("/")
    if any(not p or p.startswith(".") for p in parts):
        return True  # hidden files: .git, .obsidian, .trash, .gitignore, .gitkeep
    name = parts[-1]
    if name.endswith(".tmp") or conversation_data(rel) or kept_out(rel):
        return True
    if is_text(name):
        return False
    return not (sync_images and is_image(name) and "inbox" not in [p.lower() for p in parts])


def safe_rel(rel: str) -> bool:
    """A repository path that may be written into a vault: plain segments only."""
    if not rel or rel.startswith("/") or "\\" in rel:
        return False
    parts = PurePosixPath(rel).parts
    return all(
        p not in {".", ".."} and _SEGMENT.fullmatch(p) and hostos.plain_name(p) for p in parts
    )


def _seed(rel: str, path: Path) -> bool:
    """A file every new Brain starts with: README, Dashboard, empty journal files."""
    from eve.brain.store import _README
    from eve.brain.tasks import DASHBOARD_SEED

    try:
        size = path.stat().st_size
        if size == 0:
            return True
        if rel == "README.md":
            return path.read_text(encoding="utf-8") == _README
        if rel.endswith("/Dashboard.md") and rel.count("/") == 1:
            return path.read_text(encoding="utf-8") == DASHBOARD_SEED
    except (OSError, UnicodeDecodeError):
        return False
    return False


def has_content(vault: Path, sync_images: bool) -> bool:
    """Whether a vault holds anything of its own (else it is restored, never snapshotted)."""
    return any(not skipped(rel, sync_images) and not _seed(rel, path) for rel, path in _walk(vault))


def _walk(root: Path) -> list[tuple[str, Path]]:
    out: list[tuple[str, Path]] = []
    if not root.is_dir():
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        # Never enter hidden or build folders (node_modules alone can be tens of thousands).
        dirnames[:] = [
            d
            for d in dirnames
            if not d.startswith(".")
            and d.lower() not in BUILD_DIRS
            and not os.path.islink(os.path.join(dirpath, d))
        ]
        for name in filenames:
            full = Path(dirpath) / name
            if full.is_symlink() or not full.is_file():
                continue
            out.append((full.relative_to(root).as_posix(), full))
    return out


# ------------------------------------------------------------------------------- settings
def check_url(url: str, *, allow_file: bool = False) -> str:
    """An ``https://github.com/...`` repository URL without credentials (``file://`` only in
    tests). Only github.com: the check that the repository is private needs GitHub's API, and
    no other host may receive the notes (security review 2E, finding 1)."""
    text = (url or "").strip()
    if text.endswith("/"):
        text = text[:-1]
    if allow_file and text.startswith("file://"):
        return text
    parts = urlsplit(text)
    path = parts.path.strip("/")
    if (
        parts.scheme != "https"
        or parts.hostname != "github.com"
        or parts.port is not None
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
        or path.count("/") < 1
        or len(text) > 300
        or any(c.isspace() for c in text)
    ):
        raise SyncError("Địa chỉ repository phải có dạng https://github.com/<tài khoản>/<repo>.")
    return text


def check_branch(branch: str) -> str:
    text = (branch or "").strip() or "main"
    if not _BRANCH.fullmatch(text) or ".." in text or text.endswith((".lock", "/", ".")):
        raise SyncError("Tên nhánh không hợp lệ.")
    return text


def redact(text: str, *secrets: str) -> str:
    """``text`` with every secret (and its Basic form) replaced by ``***``."""
    out = text or ""
    for secret in secrets:
        if secret and len(secret) >= 6:
            out = out.replace(secret, "***")
            out = out.replace(_basic(secret), "***")
    return out


def _basic(token: str) -> str:
    return base64.b64encode(f"x-access-token:{token}".encode()).decode()


def _host_tag() -> str:
    name = (platform.node() or "").strip().lower()
    name = "".join(c if c.isalnum() or c == "-" else "-" for c in name).strip("-")
    return name[:24] or "may"


def github_private(repo_url: str, token: str, *, timeout: float = 15.0) -> bool | None:
    """``True``/``False`` for a github.com repository, ``None`` when it cannot be told."""
    parts = urlsplit(repo_url)
    if parts.hostname != "github.com":
        return None
    owner_repo = parts.path.strip("/").removesuffix(".git")
    if owner_repo.count("/") != 1:
        return None
    import httpx

    try:
        response = httpx.get(
            f"https://api.github.com/repos/{owner_repo}",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=timeout,
            verify=shared_tls(),
        )
    except httpx.HTTPError:
        return None
    if response.status_code != 200:
        return None
    data = response.json()
    return bool(data.get("private")) if isinstance(data, dict) else None


# ------------------------------------------------------------------------------- git
#: Nothing in the repository runs, symbolic links come out as plain files, bytes stay as sent.
_GIT_CONFIG = (
    f"core.hooksPath={hostos.nowhere('/dev/null')}",
    "core.fsmonitor=false",
    "core.symlinks=false",
    "core.autocrlf=false",
    "core.quotePath=false",
    "commit.gpgsign=false",
    "user.name=Eve Sync",
    "user.email=eve@localhost",
    "merge.renames=false",
)


class _Git:
    """git in the mirror. Repository config only, no hooks, no symlinks, one protocol."""

    def __init__(
        self, root: Path, *, token: str = "", url: str = "", allow_file: bool = False
    ) -> None:
        binary = find_git()
        if not binary:
            raise SyncError("Máy chưa cài git.")
        self.root = root
        self.binary = binary
        self.token = token
        self.env = {
            **hostos.system_env(hostos.nowhere("/nonexistent-eve-git-home")),
            "PATH": os.environ.get("PATH", hostos.default_path()),
            # Never a folder the repository fills: libcurl would read a ``.netrc`` from it.
            "HOME": hostos.nowhere("/nonexistent-eve-git-home"),
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_ALLOW_PROTOCOL": "https:file" if allow_file else "https",
            "LC_ALL": "C.UTF-8",
        }
        if token and url.startswith("https://"):
            parts = urlsplit(url)
            # Scoped to the repository's host, read from the environment of this one process.
            self.env.update(
                {
                    "GIT_CONFIG_COUNT": "1",
                    "GIT_CONFIG_KEY_0": f"http.https://{parts.hostname}/.extraHeader",
                    "GIT_CONFIG_VALUE_0": f"Authorization: Basic {_basic(token)}",
                }
            )

    def _cmd(self, args: tuple[str, ...]) -> list[str]:
        options = [part for item in _GIT_CONFIG for part in ("-c", item)]
        return [self.binary, "-C", str(self.root), *options, *args]

    def run(self, *args: str, timeout: int = 60) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603  # nosec B603
            self._cmd(args),
            env=self.env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )

    def raw(self, *args: str, timeout: int = 60) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(  # noqa: S603  # nosec B603
            self._cmd(args), env=self.env, capture_output=True, timeout=timeout, check=False
        )

    def lines(self, *args: str, timeout: int = 120) -> list[str]:
        """NUL-separated output (``-z`` is in ``args``): names come back exactly as stored."""
        result = self.raw(*args, timeout=timeout)
        if result.returncode != 0:
            return []
        return [p.decode("utf-8", "replace") for p in result.stdout.split(b"\0") if p]

    def ok(self, *args: str, timeout: int = 60) -> bool:
        return self.run(*args, timeout=timeout).returncode == 0

    def head(self) -> str | None:
        result = self.run("rev-parse", "-q", "--verify", "HEAD")
        return result.stdout.strip() if result.returncode == 0 else None

    def error(self, step: str, result: subprocess.CompletedProcess[str]) -> str:
        text = (result.stderr or result.stdout or "lỗi").strip()[:250]
        return redact(f"{step}: {text}", self.token)


# ------------------------------------------------------------------------------- a round
@dataclass
class Report:
    """What one round did."""

    ok: bool = False
    pushed: bool = False
    committed: bool = False
    merged: bool = False
    applied: int = 0
    deleted: int = 0
    conflicts: list[dict[str, str]] = field(default_factory=list)
    restored: list[str] = field(default_factory=list)
    created: list[str] = field(default_factory=list)
    trashed: list[str] = field(default_factory=list)
    media_skipped: int = 0
    media_bytes: int = 0
    warnings: list[str] = field(default_factory=list)
    error: str = ""
    busy: bool = False

    def summary(self) -> str:
        if not self.ok:
            return self.error or "Lỗi."
        bits: list[str] = []
        if self.applied:
            bits.append(f"nhận {self.applied} tệp")
        if self.deleted:
            bits.append(f"xoá {self.deleted} tệp")
        if self.conflicts:
            bits.append(f"{len(self.conflicts)} xung đột (giữ cả 2 bản)")
        if self.created:
            bits.append("thêm Brain " + ", ".join(self.created))
        if self.trashed:
            bits.append("chuyển vào thùng rác " + ", ".join(self.trashed))
        if self.restored:
            bits.append("khôi phục " + ", ".join(self.restored))
        return "Đồng bộ 2 chiều xong" + (": " + ", ".join(bits) if bits else "") + "."

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "pushed": self.pushed,
            "committed": self.committed,
            "merged": self.merged,
            "applied": self.applied,
            "deleted": self.deleted,
            "conflicts": self.conflicts[:20],
            "restored": self.restored[:20],
            "created": self.created[:20],
            "trashed": self.trashed[:20],
            "media_skipped": self.media_skipped,
            "media_bytes": self.media_bytes,
            "warnings": self.warnings[:10],
            "error": self.error[:300],
        }


@dataclass
class _Brain:
    """One Brain taking part in a round."""

    id: str
    label: str
    folder: str
    vault: Path
    is_default: bool
    restoring: bool = False
    #: Files changed here at or after this time are not overwritten in this round.
    guard: float = 0.0


@dataclass
class _Plan:
    """What the merge asks the Brains to do (step 3)."""

    pre_head: str | None
    create: list[tuple[str, str]] = field(default_factory=list)  # (folder, label)
    trash: list[tuple[str, str]] = field(default_factory=list)  # (brain id, folder)


class Mirror:
    """The git work of one round, run in a worker thread. Brains change in between."""

    def __init__(
        self,
        root: Path,
        url: str,
        token: str,
        branch: str,
        sync_images: bool,
        *,
        allow_file: bool = False,
    ) -> None:
        self.root = root
        self.url = url
        self.branch = branch
        self.sync_images = sync_images
        self.git = _Git(root, token=token, url=url, allow_file=allow_file)

    # ---------------------------------------------------------------- 1. snapshot
    def prepare(self) -> None:
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not (self.root / ".git").is_dir():
            result = self.git.run("init", "--quiet", "--initial-branch=eve-sync")
            if result.returncode != 0:
                raise SyncError(self.git.error("git init", result))

    def snapshot(
        self, brains: list[_Brain], tombstone: list[str], untomb: list[str], report: Report
    ) -> None:
        meta = self.root / META
        for folder in tombstone:
            path = meta / "tombstones" / f"{folder}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            data = {"folder": folder, "deleted_at": int(time.time()), "host": _host_tag()}
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8", newline="\n")
            hostos.rmtree(self.root / folder, ignore_errors=True)
            (meta / "brains" / f"{folder}.json").unlink(missing_ok=True)
        for folder in untomb:
            (meta / "tombstones" / f"{folder}.json").unlink(missing_ok=True)
        for brain in brains:
            if brain.restoring:
                continue
            self._copy(brain, report)
            label = meta / "brains" / f"{brain.folder}.json"
            text = json.dumps({"label": brain.label}, ensure_ascii=False)
            if not label.exists() or label.read_text(encoding="utf-8") != text:
                label.parent.mkdir(parents=True, exist_ok=True)
                label.write_text(text, encoding="utf-8", newline="\n")
        # A .gitignore or .gitattributes from the repository would decide what this machine
        # records (or how its bytes are stored): only Eve's own filters count here.
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if d != ".git"]
            for name in {".gitignore", ".gitattributes"} & set(filenames):
                (Path(dirpath) / name).unlink(missing_ok=True)
        self.git.run("add", "-A", "--force", timeout=GIT_TIMEOUT)
        stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
        result = self.git.run(
            "commit", "--quiet", "-m", f"eve: sao lưu {stamp} ({_host_tag()})", timeout=GIT_TIMEOUT
        )
        report.committed = result.returncode == 0

    def _copy(self, brain: _Brain, report: Report) -> None:
        target = self.root / brain.folder
        keep: set[str] = set()
        for rel, full in _walk(brain.vault):
            if skipped(rel, self.sync_images):
                if not is_text(full.name) and not rel.split("/")[-1].startswith("."):
                    report.media_skipped += 1
                    with contextlib.suppress(OSError):
                        report.media_bytes += full.stat().st_size
                continue
            stat = full.stat()
            if not is_text(full.name) and stat.st_size > IMAGE_MAX_BYTES:
                report.media_skipped += 1
                report.media_bytes += stat.st_size
                continue
            keep.add(rel)
            dst = target / rel
            try:
                if dst.is_file() and not dst.is_symlink():
                    now = dst.stat()
                    if now.st_size == stat.st_size and int(now.st_mtime) >= int(stat.st_mtime):
                        continue
                if dst.is_symlink():
                    dst.unlink()
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(full, dst)
            except OSError:
                logger.warning("github sync: a file could not be copied", extra={"brain": brain.id})
        # Prune what the Brain no longer has. Images are out of scope on a machine that does not
        # sync them, and are only pruned when really gone, as in ma_nguon-mau.
        for rel, full in _walk(target):
            if rel in keep or conversation_data(rel) or kept_out(rel):
                continue  # conversation data leaves the repository in strip()
            image = is_image(full.name) and not is_text(full.name)
            if image and (not self.sync_images or (brain.vault / rel).exists()):
                continue
            with contextlib.suppress(OSError):
                full.unlink()

    # ---------------------------------------------------------------- 2. fetch and merge
    def fetch(self) -> tuple[bool, str]:
        """``(found, error)``: whether the branch exists on the remote."""
        result = self.git.run("fetch", "--quiet", self.url, self.branch, timeout=GIT_TIMEOUT)
        if result.returncode == 0:
            return True, ""
        text = (result.stderr or "") + (result.stdout or "")
        if "couldn't find remote ref" in text.lower():
            return False, ""
        return False, self.git.error("fetch", result)

    def integrate(self, pre_head: str | None, report: Report) -> str:
        """Merge FETCH_HEAD into the mirror. Returns an error, or ``""``."""
        git = self.git
        if pre_head is None:
            result = git.run("reset", "--quiet", "--hard", "FETCH_HEAD", timeout=GIT_TIMEOUT)
            if result.returncode != 0:
                return git.error("reset", result)
            report.merged = True
            return ""
        fetched = git.run("rev-parse", "FETCH_HEAD").stdout.strip()
        if fetched == pre_head or git.ok("merge-base", "--is-ancestor", "FETCH_HEAD", "HEAD"):
            return ""
        if git.ok("merge-base", "--is-ancestor", "HEAD", "FETCH_HEAD"):
            result = git.run("merge", "--quiet", "--ff-only", "FETCH_HEAD", timeout=GIT_TIMEOUT)
            if result.returncode != 0:
                return git.error("merge", result)
            report.merged = True
            return ""
        return self._merge(report)

    def _merge(self, report: Report) -> str:
        git = self.git
        args = ("merge", "--quiet", "--no-edit", "FETCH_HEAD")
        result = git.run(*args, timeout=GIT_TIMEOUT)
        if result.returncode != 0 and "unrelated histories" in (result.stderr + result.stdout):
            # Two machines that started their mirrors on their own: the first merge joins them.
            result = git.run(*args, "--allow-unrelated-histories", timeout=GIT_TIMEOUT)
        if result.returncode == 0:
            report.merged = True
            return ""
        if not git.ok("rev-parse", "-q", "--verify", "MERGE_HEAD"):
            git.run("merge", "--abort")
            return git.error("merge", result)
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        for path in git.lines("diff", "--name-only", "--diff-filter=U", "-z"):
            ours = git.raw("show", f":2:{path}")
            theirs = git.raw("show", f":3:{path}")
            full = self.root / path
            if not safe_rel(path):
                git.run("merge", "--abort")
                return f"merge: tên tệp không hợp lệ trong repository ({path[:80]})"
            if ours.returncode == 0 and theirs.returncode == 0:
                remote_wins = self._time("MERGE_HEAD", path) > self._time("HEAD", path)
                win, lose = (theirs, ours) if remote_wins else (ours, theirs)
                full.parent.mkdir(parents=True, exist_ok=True)
                full.write_bytes(win.stdout)
                if lose.stdout != win.stdout:
                    base, ext = os.path.splitext(path)
                    side = "local" if remote_wins else "remote"
                    saved = f"{base}.conflict-{side}-{stamp}{ext or '.md'}"
                    (self.root / saved).write_bytes(lose.stdout)
                    git.run("add", "--", path, saved)
                    winner = "remote" if remote_wins else "local"
                    report.conflicts.append({"path": path, "winner": winner, "saved": saved})
                else:
                    git.run("add", "--", path)
            elif ours.returncode == 0 or theirs.returncode == 0:
                # Changed on one side, deleted on the other: the changed copy wins.
                kept = ours if ours.returncode == 0 else theirs
                full.parent.mkdir(parents=True, exist_ok=True)
                full.write_bytes(kept.stdout)
                git.run("add", "--", path)
                winner = "local" if ours.returncode == 0 else "remote"
                report.conflicts.append({"path": path, "winner": winner, "saved": ""})
            else:
                git.run("rm", "--quiet", "-f", "--", path)
        result = git.run("commit", "--quiet", "--no-edit", timeout=GIT_TIMEOUT)
        if result.returncode != 0:
            git.run("merge", "--abort")
            return git.error("commit", result)
        report.merged = True
        return ""

    def _time(self, ref: str, path: str) -> int:
        result = self.git.run("log", "-1", "--format=%ct", ref, "--", path)
        try:
            return int(result.stdout.strip() or 0)
        except ValueError:
            return 0

    def changed(self, pre_head: str | None) -> set[str]:
        if self.git.head() is None:
            return set()
        if pre_head is None:
            return set(self.git.lines("ls-tree", "-r", "--name-only", "-z", "HEAD"))
        return set(self.git.lines("diff", "--name-only", "-z", pre_head, "HEAD"))

    def tracked(self) -> set[str]:
        if self.git.head() is None:
            return set()
        return set(self.git.lines("ls-tree", "-r", "--name-only", "-z", "HEAD"))

    def carries(self, remote_exists: bool) -> bool:
        """Whether a commit GitHub does not have yet holds conversation data, whatever the
        current files are."""
        new = "FETCH_HEAD..HEAD" if remote_exists else "HEAD"
        # -m: what a merge itself brought in, too. A deletion carries no content.
        past = self.git.run(
            "log", "-m", "--format=", "--name-only", "--no-renames", "--diff-filter=d", "-z", new,
            timeout=GIT_TIMEOUT,
        )  # fmt: skip
        if past.returncode != 0:
            raise SyncError(self.git.error("log", past))  # unsure: nothing is sent
        names = (p.strip("\n") for p in past.stdout.split("\0"))
        return any(conversation_data(p.partition("/")[2]) for p in names if p)

    def strip(self, remote_exists: bool, report: Report) -> str:
        """Take conversation data out of the merged tree. Returns an error, or ``""``.

        Earlier versions sent some of it. Removing it here removes it from the repository's
        current files; the commits already on GitHub keep it, which the owner is told. Commits
        that are only on this machine (a push that failed, a repository made anew) must not
        carry it there either: they are replaced by one commit of the clean tree.
        """
        git = self.git
        if git.head() is None:
            return ""
        found = [p for p in self.tracked() if conversation_data(p.partition("/")[2])]
        for start in range(0, len(found), 200):
            result = git.run(
                "rm", "--quiet", "-f", "--ignore-unmatch", "--", *found[start : start + 200]
            )
            if result.returncode != 0:
                return git.error("rm", result)
        if found:
            result = git.run("commit", "--quiet", "-m", "eve: gỡ dữ liệu hội thoại")
            if result.returncode != 0:
                return git.error("commit", result)
        sent = [
            p
            for p in (
                git.lines("ls-tree", "-r", "--name-only", "-z", "FETCH_HEAD")
                if remote_exists
                else ()
            )
            if conversation_data(p.partition("/")[2])
        ]
        if sent:
            report.warnings.append(
                f"Đã gỡ {len(sent)} tệp hội thoại khỏi repository. Bản cũ vẫn còn trong lịch sử "
                "commit trên GitHub: muốn xoá hẳn thì tạo repository mới, đổi địa chỉ ở đây rồi "
                "xoá repository cũ."
            )
        if self.carries(remote_exists):
            parent = ("-p", "FETCH_HEAD") if remote_exists else ()
            fresh = git.run("commit-tree", "HEAD^{tree}", *parent, "-m", "eve: gộp thay đổi")
            if fresh.returncode != 0:
                return git.error("commit-tree", fresh)
            result = git.run("update-ref", "HEAD", fresh.stdout.strip())
            if result.returncode != 0:
                return git.error("update-ref", result)
        return ""

    # ---------------------------------------------------------------- 3. what Brains change
    def folders(self) -> set[str]:
        """Brain folders in the merged tree."""
        return {
            p.split("/", 1)[0]
            for p in self.tracked()
            if "/" in p and (p.split("/", 1)[0] == MAIN or valid_brain_id(p.split("/", 1)[0]))
        }

    def label(self, folder: str) -> str:
        path = self.root / META / "brains" / f"{folder}.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ""
        label = data.get("label") if isinstance(data, dict) else None
        return str(label)[:60] if isinstance(label, str) else ""

    def tombstones(self) -> dict[str, int]:
        """``{folder: deleted_at}`` of tombstones still in force; expired ones are removed."""
        out: dict[str, int] = {}
        folder = self.root / META / "tombstones"
        if not folder.is_dir():
            return out
        expired = time.time() - TOMBSTONE_DAYS * 86400
        for path in sorted(folder.glob("*.json")):
            name = path.stem
            if name != MAIN and not valid_brain_id(name):
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                when = int(data.get("deleted_at", 0))
            except (OSError, ValueError, TypeError, AttributeError):
                continue
            if when < expired:
                self.git.run("rm", "--quiet", "-f", "--", f"{META}/tombstones/{path.name}")
                continue
            out[name] = when
        return out

    def drop_tombstone(self, folder: str) -> None:
        path = f"{META}/tombstones/{folder}.json"
        self.git.run("rm", "--quiet", "-f", "--ignore-unmatch", "--", path)
        (self.root / META / "tombstones" / f"{folder}.json").unlink(missing_ok=True)

    def drop_folder(self, folder: str) -> None:
        self.git.run("rm", "--quiet", "-r", "-f", "--ignore-unmatch", "--", folder)
        hostos.rmtree(self.root / folder, ignore_errors=True)

    def commit(self, message: str) -> None:
        self.git.run("add", "-A", timeout=GIT_TIMEOUT)
        self.git.run("commit", "--quiet", "-m", f"{message} ({_host_tag()})", timeout=GIT_TIMEOUT)

    def rollback(self, pre_head: str | None) -> None:
        if pre_head:
            self.git.run("reset", "--quiet", "--hard", pre_head, timeout=GIT_TIMEOUT)
            return
        branch = self.git.run("symbolic-ref", "--short", "HEAD").stdout.strip()
        if branch:
            self.git.run("update-ref", "-d", f"refs/heads/{branch}")
        self.git.run("read-tree", "--empty")

    # ---------------------------------------------------------------- 4. apply, 5. push
    def push(self) -> tuple[bool, bool, str]:
        """``(pushed, overtaken, error)``."""
        result = self.git.run(
            "push", "--quiet", self.url, f"HEAD:refs/heads/{self.branch}", timeout=GIT_TIMEOUT
        )
        if result.returncode == 0:
            return True, False, ""
        text = result.stderr or ""
        overtaken = any(s in text for s in ("fetch first", "non-fast-forward", "rejected"))
        return False, overtaken, self.git.error("push", result)


def apply_back(
    mirror: Path,
    brain: _Brain,
    rels: list[str],
    sync_images: bool,
    lock: threading.Lock,
    commit: Callable[[list[str]], object],
    report: Report,
) -> list[str]:
    """Write ``rels`` (vault-relative) from the mirror into one Brain. Returns failed paths."""
    failed: list[str] = []
    done: list[str] = []
    vault = brain.vault
    with lock:
        for rel in sorted(rels):
            if not safe_rel(rel) or skipped(rel, sync_images):
                continue
            src = mirror / brain.folder / rel
            dst = vault / rel
            try:
                if _escapes(vault, dst):
                    continue
                if src.is_file() and not src.is_symlink():
                    if src.stat().st_size > APPLY_MAX_BYTES:
                        report.warnings.append(f"Bỏ qua tệp quá lớn: {brain.label}/{rel[:80]}")
                        continue
                    if dst.exists() and dst.stat().st_mtime >= brain.guard:
                        continue  # changed here during the round: kept, next round merges it
                    if dst.is_file() and _same(src, dst):
                        continue
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    tmp = dst.parent / f".{dst.name}.eve-sync.tmp"
                    shutil.copyfile(src, tmp)
                    hostos.replace(tmp, dst)
                    report.applied += 1
                    done.append(rel)
                elif not src.exists() and dst.is_file() and not dst.is_symlink():
                    if dst.stat().st_mtime >= brain.guard:
                        continue
                    dst.unlink()
                    report.deleted += 1
                    done.append(rel)
            except OSError:
                failed.append(rel)
        if done:
            try:
                commit(done if len(done) <= 300 else ["."])
            except EveError:
                logger.warning("github sync: history not committed", extra={"brain": brain.id})
    return failed


def _same(a: Path, b: Path) -> bool:
    if a.stat().st_size != b.stat().st_size:
        return False
    return a.read_bytes() == b.read_bytes()


def _escapes(vault: Path, path: Path) -> bool:
    """Whether writing ``path`` would leave the vault (a symlinked folder on the way)."""
    root = vault.resolve()
    current = path.parent
    while True:
        if current.is_symlink():
            return True
        if current == vault or current == current.parent:
            break
        current = current.parent
    try:
        return not path.parent.resolve().is_relative_to(root) if path.parent.exists() else False
    except OSError:
        return True


# ------------------------------------------------------------------------------- the service
class GitHubSync:
    """Settings, status and rounds of the GitHub sync. Server-wide, owner only."""

    def __init__(
        self,
        core: CoreState,
        *,
        private_check: Callable[[str, str], bool | None] = github_private,
        allow_file: bool = False,
    ) -> None:
        self.core = core
        self.dir = core.settings.data_dir / "github-sync"
        self.private_check = private_check
        self.allow_file = allow_file
        self._lock = asyncio.Lock()
        self._file_lock = threading.Lock()
        self.running = False

    # ---------------------------------------------------------------- settings
    @property
    def _config_file(self) -> Path:
        return self.dir / "config.json"

    @property
    def mirror_dir(self) -> Path:
        return self.dir / "mirror"

    def config(self) -> dict[str, Any]:
        with self._file_lock:
            try:
                data = json.loads(self._config_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
        if not isinstance(data, dict):
            data = {}
        data.setdefault("repo_url", "")
        data.setdefault("branch", "main")
        data.setdefault("enabled", False)
        data.setdefault("interval_hours", DEFAULT_INTERVAL)
        data.setdefault("sync_images", False)
        data.setdefault("folders", {})
        data.setdefault("tombstoned", [])
        data.setdefault("last", None)
        data.setdefault("fail_streak", 0)
        data.setdefault("alert_day", "")
        return data

    def _save(self, data: dict[str, Any]) -> None:
        with self._file_lock:
            self.dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            tmp = self._config_file.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n"
            )
            os.chmod(tmp, 0o600)
            hostos.replace(tmp, self._config_file)

    def _update(self, **values: Any) -> dict[str, Any]:
        data = self.config()
        data.update(values)
        self._save(data)
        return data

    def token(self) -> str:
        try:
            return self.core.secrets.get(TOKEN_SECRET)
        except EveError:
            return ""

    def status(self) -> dict[str, Any]:
        data = self.config()
        last = data.get("last") or None
        interval = int(data.get("interval_hours") or DEFAULT_INTERVAL)
        next_run = None
        if data["enabled"] and data["repo_url"] and last:
            next_run = float(last.get("at", 0)) + interval * 3600
        return {
            "repo_url": data["repo_url"],
            "branch": data["branch"],
            "enabled": bool(data["enabled"]),
            "interval_hours": interval,
            "sync_images": bool(data["sync_images"]),
            "token_set": bool(self.token()),
            "has_git": find_git() is not None,
            "running": self.running,
            "last": last,
            "next_run": next_run,
            "brains": self._brain_rows(data),
        }

    def _brain_rows(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        rows = []
        for info in self.core.brains.infos():
            rows.append(
                {
                    "id": info.id,
                    "label": info.label,
                    "folder": data["folders"].get(info.id),
                    "synced": info.vault_dir is None,
                }
            )
        return rows

    def configure(
        self,
        *,
        actor: str,
        repo_url: str | None = None,
        token: str | None = None,
        branch: str | None = None,
        enabled: bool | None = None,
        interval_hours: int | None = None,
        sync_images: bool | None = None,
    ) -> dict[str, Any]:
        data = self.config()
        changed: list[str] = []
        new_repo = False
        if repo_url is not None:
            url = check_url(repo_url, allow_file=self.allow_file) if repo_url.strip() else ""
            if url != data["repo_url"]:
                new_repo = bool(data["repo_url"])
                data["repo_url"] = url
                changed.append("repo_url")
        if branch is not None:
            value = check_branch(branch)
            if value != data["branch"]:
                new_repo = new_repo or bool(data["repo_url"])
                data["branch"] = value
                changed.append("branch")
        if interval_hours is not None:
            if interval_hours not in INTERVALS:
                raise SyncError("Chu kỳ phải là 1, 2, 3, 6, 12 hoặc 24 giờ.")
            data["interval_hours"] = interval_hours
            changed.append("interval_hours")
        if sync_images is not None:
            data["sync_images"] = bool(sync_images)
            changed.append("sync_images")
        if token is not None and token.strip():
            value = token.strip()
            if len(value) > 400 or any(c.isspace() for c in value):
                raise SyncError("Token không hợp lệ.")
            self.core.secrets.set(TOKEN_SECRET, value, description="GitHub sync", actor=actor)
            changed.append("token")
        if enabled is not None:
            if enabled and not (data["repo_url"] and (self.token() or self.allow_file)):
                raise SyncError("Cần địa chỉ repository và token trước khi bật Tự động.")
            data["enabled"] = bool(enabled)
            changed.append("enabled")
        if new_repo:
            # Another repository: the mirror of the old one must not be pushed into it.
            hostos.rmtree(self.mirror_dir, ignore_errors=True)
            data["tombstoned"] = []
            data["last"] = None
            data["fail_streak"] = 0
        self._save(data)
        if changed:
            self.core.audit.record(
                "github_sync.configure", "success", actor=actor, details={"changed": changed}
            )
        return self.status()

    def disconnect(self, *, actor: str) -> dict[str, Any]:
        """Forget the token and the repository. The repository on GitHub is never touched."""
        with contextlib.suppress(EveError):
            self.core.secrets.delete(TOKEN_SECRET, actor=actor)
        hostos.rmtree(self.mirror_dir, ignore_errors=True)
        data = self.config()
        data.update(repo_url="", enabled=False, tombstoned=[], last=None, fail_streak=0)
        self._save(data)
        self.core.audit.record("github_sync.disconnect", "success", actor=actor)
        return self.status()

    # ---------------------------------------------------------------- test
    async def test(self) -> dict[str, Any]:
        data = self.config()
        token = self.token()
        if not data["repo_url"] or not (token or self.allow_file):
            return {"ok": False, "error": "Chưa có địa chỉ repository hoặc token."}
        return await asyncio.to_thread(self._test, data["repo_url"], token)

    def _test(self, url: str, token: str) -> dict[str, Any]:
        try:
            git = _Git(self.dir, token=token, url=url, allow_file=self.allow_file)
        except SyncError as exc:
            return {"ok": False, "error": str(exc)}
        self.dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            result = git.run("ls-remote", "--heads", url, timeout=30)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "Hết thời gian chờ GitHub trả lời."}
        if result.returncode != 0:
            return {"ok": False, "error": git.error("ls-remote", result)}
        private = self.private_check(url, token) if token else None
        if private is False:
            return {"ok": False, "error": _PUBLIC}
        return {"ok": True, "private": private}

    # ---------------------------------------------------------------- a round
    async def run(self, *, actor: str) -> Report:
        """One full round. Refused while another runs."""
        if self._lock.locked():
            raise SyncBusyError("Đang có một lượt đồng bộ khác chạy, thử lại sau.")
        async with self._lock:
            self.running = True
            try:
                report = await self._run()
            except subprocess.TimeoutExpired:
                report = Report(error="Lệnh git chạy quá 15 phút nên bị dừng. Thử lại sau.")
            except SyncError as exc:
                report = Report(error=str(exc))
            except Exception as exc:  # a round must never take the loop down
                logger.exception("github sync failed")
                report = Report(error=redact(f"{type(exc).__name__}: {exc}", self.token()))
            finally:
                self.running = False
        self._record(report, actor)
        return report

    async def _run(self) -> Report:
        data = self.config()
        token = self.token()
        url = data["repo_url"]
        if not url or not (token or self.allow_file):
            raise SyncError("Chưa có địa chỉ repository hoặc token.")
        if token and await asyncio.to_thread(self.private_check, url, token) is False:
            raise SyncError(_PUBLIC)
        report = Report()
        brains, tombstone, untomb = self._brains(data)
        mirror = Mirror(
            self.mirror_dir,
            url,
            token,
            data["branch"],
            bool(data["sync_images"]),
            allow_file=self.allow_file,
        )
        start = time.time()
        for brain in brains:
            brain.guard = start
        await asyncio.to_thread(mirror.prepare)
        await asyncio.to_thread(mirror.snapshot, brains, tombstone, untomb, report)
        tombstoned = sorted((set(data["tombstoned"]) | set(tombstone)) - set(untomb))
        self._update(tombstoned=tombstoned)
        pre_head = mirror.git.head()
        for _attempt in (1, 2):
            found, error = await asyncio.to_thread(mirror.fetch)
            if error:
                report.error = error
                return report
            if found:
                error = await asyncio.to_thread(mirror.integrate, pre_head, report)
                if error:
                    report.error = error
                    return report
            error = await asyncio.to_thread(mirror.strip, found, report)
            if error:
                report.error = error  # never push what may still hold conversation data
                return report
            plan = await asyncio.to_thread(self._plan, mirror, brains, pre_head)
            error = await self._brain_changes(mirror, plan, brains, report)
            if error:
                await asyncio.to_thread(mirror.rollback, pre_head)
                report.error = error
                return report
            failed = await asyncio.to_thread(self._apply, mirror, brains, pre_head, report)
            if failed:
                # Never push what this machine could not take: the next round starts again.
                await asyncio.to_thread(mirror.rollback, pre_head)
                report.error = (
                    f"Không ghi được {len(failed)} tệp vào Brain (vd {failed[0][:80]}), "
                    "lần này không đẩy gì lên, lượt sau tự thử lại."
                )
                return report
            if mirror.git.head() is None:
                report.ok = True  # both sides empty
                return report
            if await asyncio.to_thread(mirror.carries, found):
                report.error = "Lượt này còn chứa dữ liệu hội thoại nên không gửi gì lên GitHub."
                return report
            pushed, overtaken, error = await asyncio.to_thread(mirror.push)
            if pushed:
                report.ok = report.pushed = True
                return report
            if not overtaken:
                report.error = error
                return report
            pre_head = mirror.git.head()  # another machine pushed first: merge once more
        report.error = "Máy khác liên tục đẩy chen, thử lại sau ít phút."
        return report

    def _brains(self, data: dict[str, Any]) -> tuple[list[_Brain], list[str], list[str]]:
        """Brains in this round, folders to tombstone and tombstones to take back."""
        manager = self.core.brains
        registry = self.core.registry
        folders: dict[str, str] = dict(data["folders"])
        used = set(folders.values())
        infos = manager.infos()
        # The default Brain first, so it takes "main" when nothing has it yet.
        for info in sorted(infos, key=lambda i: not i.is_default):
            if info.vault_dir is not None or info.id in folders:
                continue
            folder = MAIN if info.is_default and MAIN not in used else info.id
            folders[info.id] = folder
            used.add(folder)
        if folders != data["folders"]:
            self._update(folders=folders)
        sync_images = bool(data["sync_images"])
        brains: list[_Brain] = []
        open_ids = {i.id for i in infos}
        for info in infos:
            if info.vault_dir is not None:
                continue
            vault = manager.paths(info).vault_dir
            brains.append(
                _Brain(
                    id=info.id,
                    label=info.label,
                    folder=folders[info.id],
                    vault=vault,
                    is_default=info.is_default,
                    restoring=not has_content(vault, sync_images),
                )
            )
        trashed = {i.id for i in registry.trashed()}
        known = registry.known_ids()
        done = set(data["tombstoned"])
        tombstone = [
            folder
            for brain_id, folder in folders.items()
            if brain_id not in open_ids
            and (brain_id in trashed or brain_id not in known)
            and folder not in done
            and folder != MAIN
        ]
        untomb = [folders[b.id] for b in brains if folders[b.id] in done]
        return brains, tombstone, untomb

    def _plan(self, mirror: Mirror, brains: list[_Brain], pre_head: str | None) -> _Plan:
        plan = _Plan(pre_head=pre_head)
        data = self.config()
        mapped = set(data["folders"].values())
        tombs = mirror.tombstones()
        by_folder = {b.folder: b for b in brains}
        for folder, deleted_at in tombs.items():
            brain = by_folder.get(folder)
            if brain is None:
                continue
            if brain.is_default or _newer(brain.vault, deleted_at):
                mirror.drop_tombstone(folder)  # kept on purpose: the delete is taken back
                continue
            plan.trash.append((brain.id, folder))
        for folder in sorted(mirror.folders()):
            if folder in mapped or folder in tombs:
                continue
            plan.create.append((folder, mirror.label(folder)))
        return plan

    async def _brain_changes(
        self, mirror: Mirror, plan: _Plan, brains: list[_Brain], report: Report
    ) -> str:
        manager = self.core.brains
        for brain_id, folder in plan.trash:
            gone = next((b.label for b in brains if b.id == brain_id), folder)
            try:
                await manager.trash(brain_id, actor=ACTOR)
            except EveError as exc:
                report.warnings.append(f"Không chuyển được {folder} vào thùng rác: {exc}")
                continue
            brains[:] = [b for b in brains if b.id != brain_id]
            data = self.config()
            self._update(tombstoned=sorted(set(data["tombstoned"]) | {folder}))
            await asyncio.to_thread(mirror.drop_folder, folder)
            report.trashed.append(gone)
        if plan.trash:
            await asyncio.to_thread(mirror.commit, "eve: áp giấy báo xoá Brain")
        for folder, label in plan.create:
            taken = {i.label.casefold() for i in manager.infos()}
            name = free_label(label or f"Brain {folder}", taken)
            new_id = folder if folder != MAIN else None
            if new_id and new_id in self.core.registry.known_ids():
                report.warnings.append(f"Bỏ qua thư mục {folder}: mã Brain đã dùng ở máy này.")
                continue
            try:
                made = await manager.create(name, actor=ACTOR, brain_id=new_id)
            except EveError as exc:
                report.warnings.append(f"Không tạo được Brain {name}: {exc}")
                continue
            data = self.config()
            self._update(folders={**data["folders"], made.id: folder})
            vault = manager.paths(made).vault_dir
            brains.append(
                _Brain(
                    id=made.id,
                    label=made.label,
                    folder=folder,
                    vault=vault,
                    is_default=False,
                    restoring=True,
                    guard=time.time() + 1,
                )
            )
            report.created.append(made.label)
        return ""

    def _apply(
        self, mirror: Mirror, brains: list[_Brain], pre_head: str | None, report: Report
    ) -> list[str]:
        changed = mirror.changed(pre_head)
        # Self-heal: a file in the merged tree that a Brain lacks is always written (a restore,
        # a wiped folder). Only added, never deleted: deletes come from the merge's diff.
        tracked = mirror.tracked()
        failed: list[str] = []
        for brain in brains:
            prefix = brain.folder + "/"
            rels = {p[len(prefix) :] for p in changed if p.startswith(prefix)}
            for path in tracked:
                if path.startswith(prefix):
                    rel = path[len(prefix) :]
                    if not (brain.vault / rel).exists():
                        rels.add(rel)
            if not rels:
                continue
            state = self.core.brains.get(brain.id)
            store = state.brain

            def commit(paths: list[str], store: Any = store) -> object:
                return store.repo.commit_paths(paths, "eve: đồng bộ GitHub")

            before = report.applied
            failed += apply_back(
                mirror.root,
                brain,
                list(rels),
                mirror.sync_images,
                store.lock,
                commit,
                report,
            )
            if brain.restoring and report.applied > before and brain.label not in report.created:
                report.restored.append(brain.label)
        return failed

    # ---------------------------------------------------------------- status and bell
    def _record(self, report: Report, actor: str) -> None:
        now = time.time()
        data = self.config()
        data["last"] = {"at": now, "summary": report.summary(), **report.as_dict()}
        if report.ok:
            data["fail_streak"] = 0
        else:
            data["fail_streak"] = int(data.get("fail_streak") or 0) + 1
        alert = False
        day = datetime.now(UTC).strftime("%Y-%m-%d")
        if data["fail_streak"] >= ALERT_AFTER and data.get("alert_day") != day:
            data["alert_day"] = day
            alert = True
        self._save(data)
        self.core.audit.record(
            "github_sync.run",
            "success" if report.ok else "failure",
            actor=actor,
            details={
                "applied": report.applied,
                "deleted": report.deleted,
                "conflicts": len(report.conflicts),
                "created": len(report.created),
                "trashed": len(report.trashed),
            },
        )
        if alert:
            self._alert(data["fail_streak"], report.error)

    def _alert(self, streak: int, error: str) -> None:
        from eve.jobs.inbox import InboxKind, Level

        try:
            self.core.brains.default().jobs.inbox.add(
                InboxKind.SYSTEM,
                "Đồng bộ GitHub đang lỗi",
                f"Đồng bộ Brain với GitHub đã lỗi {streak} lần liên tiếp, bản sao trên GitHub "
                f"không được cập nhật. Lỗi gần nhất: {error[:300]}\nMở trang Sao lưu, mục Đồng "
                "bộ với GitHub, để xem và bấm Đồng bộ ngay.",
                level=Level.WARNING,
                source_ref="sync:github",
            )
        except EveError:
            logger.warning("github sync: failure notice not stored")

    async def loop(self, every: float = 60.0) -> None:
        """Run a round when automatic sync is on and the interval has passed."""
        while True:
            await asyncio.sleep(every)
            try:
                data = self.config()
                if not data["enabled"] or not data["repo_url"] or self._lock.locked():
                    continue
                last = data.get("last") or {}
                interval = int(data.get("interval_hours") or DEFAULT_INTERVAL) * 3600
                if time.time() - float(last.get("at", 0)) < interval:
                    continue
                await self.run(actor=ACTOR)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("github sync loop")


_PUBLIC = (
    "Repository này đang công khai. Brain có ghi chú và số liệu riêng, chỉ dùng repository "
    "riêng tư (Private)."
)


def _newer(vault: Path, deleted_at: int) -> bool:
    """Whether a Brain was changed after it was deleted elsewhere (then it is kept)."""
    for rel, full in _walk(vault):
        if skipped(rel, True):
            continue
        with contextlib.suppress(OSError):
            if full.stat().st_mtime > deleted_at + 1:
                return True
    return False
