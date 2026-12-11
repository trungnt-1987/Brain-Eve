#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Eve updater, host side (M9 PR11a and PR11b, round 13; ADR 0013).

Runs on the host under systemd, never inside a container and never with Docker's socket handed
to Eve. Two steps, two units:

``check`` (the account that owns the Eve checkout, PR11a):

1. waits until at least :data:`CHECK_COOLDOWN` seconds passed since the last fetch, whoever
   asks and however often (security review PR11a, M2);
2. takes the "check again" requests Eve left in the request folder (untrusted input: only a
   small regular file with the expected shape counts; every other ``check-*.json`` entry is
   removed, or set aside when it is a folder, so the path unit does not start again);
3. ``git fetch`` of the ``eve`` branch and the ``eve-v*`` tags only, with the git access the
   host already has; a release tag that moved upstream is refused and reported;
4. keeps the stable release tags ``eve-vX.Y.Z`` on the ``eve`` branch where each one follows
   the previous release and its own ``CHANGELOG.md`` has its ``## [X.Y.Z]`` section (a tag put
   on an old commit is rejected and reported, review M1), and tells which ones are signed with
   a key pinned on the host (PR11b);
5. reads each tag's ``CHANGELOG.md`` (``git show``, nothing is checked out) and writes the
   summary to ``status.json`` in the state folder, which Eve mounts read-only.

``apply`` (root, installed outside the checkout, PR11b): takes one "update" or "back to the
previous version" request, checks it again on its own (the newest release, signed with a pinned
key, after the running one), then: new code (git runs as the checkout's owner, never as root),
build while Eve still runs, stop, back up the data and the keys, start, watch the health for
three minutes, and put everything back by itself when the new version does not come up. It
writes its progress and history to ``apply.json`` in the state folder.

Only fixed error codes reach the state folder: git's own messages can hold a URL with a token.
Standard library only; run it with ``python3 -I``.

    python3 -I eve_updater.py check --repo /opt/brain-eve \\
        --state /opt/brain-eve/deploy/volumes/updater/state \\
        --requests /opt/brain-eve/deploy/volumes/updater/requests
    sudo python3 -I eve_updater.py apply --repo /opt/brain-eve \\
        --state /opt/brain-eve/deploy/volumes/updater/state \\
        --requests /opt/brain-eve/deploy/volumes/updater/requests
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import fnmatch
import json
import logging
import os
import pwd
import re
import secrets
import shutil
import signal
import stat
import subprocess  # nosec B404 - runs git, docker and tar with fixed arguments, never a shell
import sys
import tempfile
import time
import unicodedata
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TypeVar

UPDATER_VERSION = "3"
SCHEMA = 1
STATUS_NAME = "status.json"
LOCK_NAME = ".lock"
LAST_FETCH_NAME = ".last-fetch"
BRANCH = "eve"
TAG_RE = re.compile(r"^eve-v(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
# Always used with fullmatch: "$" would also accept a trailing newline.
REQUEST_RE = re.compile(r"check-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}\.json")
REQUEST_GLOB = "check-*.json"  # what eve-updater-check.path reacts to
ID_RE = re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}")
MAX_REQUEST_BYTES = 4096
#: Eve's own half-written requests (``.check-*.tmp``) older than this are crash leftovers.
STALE_TEMP_SECONDS = 600
#: Fetches are at least this far apart, however often a check is asked for.
CHECK_COOLDOWN = 30.0
MAX_CHANGELOG_BYTES = 2_000_000
#: Longer CHANGELOG lines are cut before any pattern runs on them (review L1).
MAX_LINE = 4000
MAX_RELEASES = 10
#: Release tags looked at, newest first; more than this on the branch is not a real history.
MAX_CANDIDATES = 60
MAX_SECTIONS = 12
MAX_ITEMS = 200
MAX_MIGRATIONS = 999
#: status.json stays under Eve's 1 MB limit: the oldest releases lose their notes first.
MAX_STATUS_BYTES = 800_000
FETCH_TIMEOUT = 180
GIT_TIMEOUT = 60
MIGRATION_DIRS = ("server/eve/migrations/versions", "server/eve/migrations_core/versions")
_CREDENTIALS = re.compile(r"(://)[^/@\s]+@")
_LINK = re.compile(r"\[([^\[\]\n]{0,300})\]\(([^()\s]{0,500})\)")

# ---- apply step (PR11b)
#: The keys that may sign release tags, one ``allowed_signers`` line each (ssh-keygen(1)).
SIGNERS = Path("/etc/eve-updater/allowed_signers")
#: Only files of these accounts are trusted as the list of keys (tests add their own).
TRUSTED_UIDS: tuple[int, ...] = (0,)
#: Root's own folder: the history the apply step trusts, the run in progress, docker's config.
PRIVATE = Path("/var/lib/eve-updater")
BACKUPS = Path("/var/backups/eve-updater")
APPLY_NAME = "apply.json"
HISTORY_NAME = "history.json"
RUN_NAME = "run.json"
#: Left by a run that ended badly (revert_failed, interrupted): no new run until root removes it
#: after following the runbook (review L3).
ATTENTION_NAME = "needs-attention"
#: Refusals kept in root's history: a loop of bad requests never pushes real runs out (L2).
REFUSED_KEEP = 20
#: Longest wait for the check step's lock (a fetch); never forever (review N1).
LOCK_WAIT = 600
APPLY_LOCK = ".apply.lock"
APPLY_REQUEST_RE = re.compile(r"(update|rollback)-([0-9]{8}T[0-9]{6}Z-[0-9a-f]{8})\.json")
APPLY_GLOBS = ("update-*.json", "rollback-*.json")  # what eve-updater-apply.path reacts to
#: A request older than this is not acted on (for example one left before a reboot).
REQUEST_MAX_AGE = 15 * 60
KEEP_BACKUPS = 3
ROLLBACK_DAYS = 7
#: No update or rollback starts sooner than this after the last one ended.
APPLY_COOLDOWN = 300
HEALTH_SECONDS = 180
HEALTH_EVERY = 5.0
BUILD_TIMEOUT = 3600
COMPOSE_TIMEOUT = 600
HISTORY_KEEP = 200
HISTORY_SHOWN = 50
#: Free room kept beside a backup or a restore, on top of the data's own size.
SPACE_MARGIN = 256 * 1024 * 1024
DATA_TARGET = "/var/lib/eve/data"
#: The group Eve's container runs as (uid and gid 10001).
WORK_GID = 10001
KEYS_TARGET = "/var/lib/eve/keys"
#: Images of the version before the last update (the 7-day rollback, without a build).
ROLLBACK_TAG = "eve-rollback"
#: Images in use when a run started, until it ends (putting things back after a failure).
RUN_TAG = "eve-run-before"
SAFE_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
HEALTH_PROBE = (
    "import urllib.request;"
    "print(urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).read()"
    ".decode('utf-8', 'replace')[:300])"
)

logger = logging.getLogger("eve-updater")


class GitError(Exception):
    """A git command failed; the message holds no output of git. ``moved_tag``: git refused to
    move a release tag that changed upstream."""

    def __init__(self, message: str, *, moved_tag: bool = False) -> None:
        super().__init__(message)
        self.moved_tag = moved_tag


class RefusedError(Exception):
    """The apply step does not take the request; nothing on the host changed. ``code`` is one
    of the fixed codes Eve knows."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Owner:
    """The account that owns the checkout. The apply step runs as root, but every git command
    runs as this account: git never works on a repository as root (ADR 0013, section 9)."""

    uid: int
    gid: int
    name: str
    home: str

    @classmethod
    def of_repo(cls, repo: Path) -> Owner:
        uid = os.stat(repo / ".git").st_uid
        if uid == 0:
            raise RefusedError("repo_owner")
        return cls._of(pwd.getpwuid(uid))

    @classmethod
    def me(cls) -> Owner:
        return cls._of(pwd.getpwuid(os.geteuid()))

    @staticmethod
    def _of(entry: pwd.struct_passwd) -> Owner:
        return Owner(entry.pw_uid, entry.pw_gid, entry.pw_name, entry.pw_dir)


#: Set by the apply step for its whole run: git runs as this account. The check step already
#: runs as the owner and leaves it unset.
_RUN_AS: Owner | None = None


@contextlib.contextmanager
def run_git_as(owner: Owner | None) -> Iterator[None]:
    global _RUN_AS  # one setting for every git call of a run
    before = _RUN_AS
    _RUN_AS = owner
    _SSH_CONFIGURED.clear()
    try:
        yield
    finally:
        _RUN_AS = before
        _SSH_CONFIGURED.clear()


def _spawn(
    argv: list[str], *, env: dict[str, str], timeout: float
) -> subprocess.CompletedProcess[bytes]:
    """Run a git command, as the checkout's owner when the apply step (root) runs it."""
    owner = _RUN_AS
    if owner is not None and os.geteuid() == 0 and owner.uid != 0:
        return subprocess.run(  # noqa: S603  # nosec B603 - fixed arguments, no shell
            argv,
            capture_output=True,
            timeout=timeout,
            env=env,
            check=False,
            user=owner.uid,
            group=owner.gid,
            extra_groups=[],
            umask=0o022,
        )
    return subprocess.run(  # noqa: S603  # nosec B603 - fixed arguments, no shell
        argv, capture_output=True, timeout=timeout, env=env, check=False
    )


# ------------------------------------------------------------------------------ git
_SSH_CONFIGURED: dict[str, bool] = {}


def _env(repo: Path) -> dict[str, str]:
    """git without prompts. ssh gets ``BatchMode`` only when the owner set no ssh command of
    their own (``core.sshCommand``, for example a deploy key): theirs wins (review N4). Started
    by root, git gets only what it needs, under the owner's name and home, nothing of root's."""
    owner = _RUN_AS
    if owner is None:
        env = dict(os.environ)
    else:
        env = {"PATH": SAFE_PATH, "HOME": owner.home, "USER": owner.name, "LOGNAME": owner.name}
    env.update(
        {
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ASKPASS": "/bin/false",
            "LC_ALL": "C",
            # refs/replace could show other objects than the signed ones (review M1).
            "GIT_NO_REPLACE_OBJECTS": "1",
        }
    )
    key = str(repo)
    if key not in _SSH_CONFIGURED:
        try:
            probe = _spawn(
                ["git", "-C", key, "config", "--get", "core.sshCommand"],
                env=env,
                timeout=GIT_TIMEOUT,
            )
            _SSH_CONFIGURED[key] = bool(probe.stdout.strip())
        except (OSError, subprocess.TimeoutExpired):
            _SSH_CONFIGURED[key] = False
    if not _SSH_CONFIGURED[key]:
        env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    return env


def git(repo: Path, *args: str, timeout: int = GIT_TIMEOUT, check: bool = True) -> str:
    """Run git in ``repo`` without a prompt; stdout as text. Output never goes to the log
    unredacted."""
    try:
        done = _spawn(["git", "-C", str(repo), *args], env=_env(repo), timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitError(f"git {args[0]} did not finish") from exc
    if check and done.returncode != 0:
        stderr = done.stderr.decode("utf-8", "replace")
        detail = _CREDENTIALS.sub(r"\1***@", stderr)[-300:]
        logger.warning("git %s exited %s: %s", args[0], done.returncode, detail.strip())
        raise GitError(
            f"git {args[0]} exited {done.returncode}",
            moved_tag="would clobber existing tag" in stderr,
        )
    return done.stdout.decode("utf-8", "replace")


def is_ancestor(repo: Path, older: str, newer: str) -> bool:
    argv = ["git", "-C", str(repo), "merge-base", "--is-ancestor", older, newer]
    try:
        done = _spawn(argv, env=_env(repo), timeout=GIT_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitError("git merge-base did not finish") from exc
    return done.returncode == 0


#: What the log says for each reason ``trusted_signers`` gives: fixed words only, never a path or
#: anything read from the list of keys.
SIGNERS_REASON_TEXT = {
    "no_signers": "the list of signing keys is missing or empty",
    "signers_unsafe": "the list of signing keys is not safe to trust",
}


def trusted_signers(path: Path | None) -> tuple[Path | None, str | None]:
    """The pinned list of keys that may sign release tags, when it is safe to trust: a regular
    file of root that neither group nor others may write, in a folder of root that only root
    may write, with at least one key. Else ``None`` and why (``no_signers``,
    ``signers_unsafe``)."""
    if path is None:
        return None, "no_signers"
    try:
        info = os.lstat(path)
        folder = os.lstat(path.parent)
    except FileNotFoundError:
        return None, "no_signers"
    except OSError:
        return None, "signers_unsafe"
    for entry, kind in ((info, stat.S_ISREG), (folder, stat.S_ISDIR)):
        if not kind(entry.st_mode) or entry.st_uid not in TRUSTED_UIDS or entry.st_mode & 0o022:
            logger.warning("the list of signing keys is not safe to trust (owner or mode)")
            return None, "signers_unsafe"
    try:
        with open(path, "rb") as handle:  # a regular file: checked just above
            text = handle.read(65536).decode("utf-8", "replace")
    except OSError:
        return None, "signers_unsafe"
    if not any(line.strip() and not line.lstrip().startswith("#") for line in text.splitlines()):
        return None, "no_signers"
    return path, None


SSH_SIGNATURE = "-----BEGIN SSH SIGNATURE-----"
OTHER_SIGNATURES = ("-----BEGIN PGP", "-----BEGIN SIGNED MESSAGE-----", "-----BEGIN CERTIFICATE")


def tag_signed(repo: Path, tag: str, signers: Path | None) -> bool:
    """The tag is an annotated tag that names itself ``tag`` and points at a commit, signed by
    one of the pinned keys. git's own settings for signatures (the owner's or the system's,
    which could name another program) are overridden on the command line. A signed tag of
    another release copied under this name names the other release, so it does not count."""
    if signers is None:
        return False
    try:
        out = git(
            repo,
            "for-each-ref",
            "--format=%(objecttype)%00%(tag)%00%(*objecttype)",
            f"refs/tags/{tag}",
        )
    except GitError:
        return False
    if out.rstrip("\n").split("\0") != ["tag", tag, "commit"]:
        return False
    # git picks the program by the kind of signature in the tag, not by gpg.format: an OpenPGP
    # or X.509 signature would be checked with the owner's keyring or a program named in their
    # config. Only one SSH signature counts, and the other programs are turned off (review M1).
    try:
        raw = git(repo, "cat-file", "tag", f"refs/tags/{tag}")
    except GitError:
        return False
    if raw.count(SSH_SIGNATURE) != 1 or any(mark in raw for mark in OTHER_SIGNATURES):
        logger.warning("tag %s: not signed with an SSH key", tag)
        return False
    argv = [
        "git",
        "-C",
        str(repo),
        "-c",
        "gpg.format=ssh",
        "-c",
        "gpg.ssh.program=ssh-keygen",
        "-c",
        f"gpg.ssh.allowedSignersFile={signers}",
        "-c",
        "gpg.program=/bin/false",
        "-c",
        "gpg.openpgp.program=/bin/false",
        "-c",
        "gpg.x509.program=/bin/false",
        "verify-tag",
        f"refs/tags/{tag}",
    ]
    try:
        done = _spawn(argv, env=_env(repo), timeout=GIT_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return False
    if done.returncode != 0:
        logger.warning("tag %s: no valid signature of a pinned key", tag)
    return done.returncode == 0


# ------------------------------------------------------------------------------ requests
T = TypeVar("T")


def take_requests(folder: Path) -> list[str]:
    """Remove every "check again" entry and return the ids of the valid ones.

    Eve writes these files, so a broken Eve could write anything: a link (not followed), a
    pipe (not opened for blocking reads), a folder, a huge file, bad JSON, a name that the path
    unit's ``check-*.json`` matches but Eve never writes. Only a regular file of at most 4 KB,
    named and shaped like Eve's requests, counts. Every ``check-*.json`` entry goes away (a
    folder is renamed aside, never opened), so the path unit stops seeing it. One entry that
    cannot be handled never stops the others or the check (security review PR11a, M2). Work
    goes through a handle on the folder, so a renamed or swapped folder is not followed.
    """
    return _sweep(folder, (REQUEST_GLOB,), (".check-",), _read_request)


def take_apply_requests(folder: Path) -> list[dict[str, str]]:
    """The same for "update" and "back to the previous version" (``update-*.json``,
    ``rollback-*.json``): every entry goes, the valid ones come back."""
    return _sweep(folder, APPLY_GLOBS, (".update-", ".rollback-"), _read_apply)


def _sweep(  # noqa: UP047 - runs on Python 3.11 too
    folder: Path,
    globs: tuple[str, ...],
    temps: tuple[str, ...],
    read: Callable[[int, str], T | None],
) -> list[T]:
    taken: list[T] = []
    try:
        dir_fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        logger.warning("request folder cannot be opened")
        return taken
    try:
        try:
            names = os.listdir(dir_fd)
        except OSError:
            logger.warning("request folder cannot be read")
            return taken
        for name in names:
            try:
                if any(fnmatch.fnmatchcase(name, g) for g in globs):
                    found = _take(dir_fd, name, read)
                    if found is not None:
                        taken.append(found)
                elif name.startswith(temps) and name.endswith(".tmp"):
                    _drop_stale(dir_fd, name)
            except OSError as exc:
                logger.warning("request %r not handled: %s", name[:80], exc.strerror)
    finally:
        os.close(dir_fd)
    return taken


def _take(  # noqa: UP047 - runs on Python 3.11 too
    dir_fd: int, name: str, read: Callable[[int, str], T | None]
) -> T | None:
    found = read(dir_fd, name)
    try:
        os.unlink(name, dir_fd=dir_fd)
    except FileNotFoundError:
        pass
    except (IsADirectoryError, PermissionError):
        # A folder (Linux unlink gives EISDIR): renamed aside, not deleted, it could hold
        # anything. The dot name keeps it out of the path unit's sight.
        _set_aside(dir_fd, name)
        return None
    if found is None:
        logger.warning("request %r ignored: not a valid request", name[:80])
    return found


def _set_aside(dir_fd: int, name: str) -> None:
    for _ in range(5):
        aside = f".bad-{secrets.token_hex(8)}"
        try:
            os.rename(name, aside, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        except FileNotFoundError:
            return
        except OSError:
            continue  # the name was taken: try another one
        logger.warning("request %r is a folder; set aside as %s", name[:80], aside)
        return
    logger.warning("request %r is a folder and could not be set aside", name[:80])


def _drop_stale(dir_fd: int, name: str) -> None:
    info = os.lstat(name, dir_fd=dir_fd)
    if stat.S_ISREG(info.st_mode) and time.time() - info.st_mtime > STALE_TEMP_SECONDS:
        os.unlink(name, dir_fd=dir_fd)


def _read_small(dir_fd: int, name: str) -> dict[str, Any] | None:
    """A JSON object from a small regular file, without following a link or blocking on a
    pipe; ``None`` for anything else."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        fd = os.open(name, flags, dir_fd=dir_fd)
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_REQUEST_BYTES:
            return None
        raw = os.read(fd, MAX_REQUEST_BYTES + 1)
    except OSError:
        return None
    finally:
        os.close(fd)
    if len(raw) > MAX_REQUEST_BYTES:
        return None
    try:
        body = json.loads(raw.decode("ascii"))
    except (UnicodeDecodeError, ValueError):
        return None
    return body if isinstance(body, dict) else None


def _read_request(dir_fd: int, name: str) -> str | None:
    if not REQUEST_RE.fullmatch(name):
        return None
    body = _read_small(dir_fd, name)
    if body is None or body.get("schema") != 1 or body.get("action") != "check":
        return None
    ident = body.get("id")
    if not isinstance(ident, str) or not ID_RE.fullmatch(ident):
        return None
    if name != f"check-{ident}.json":
        return None
    return ident


def _read_apply(dir_fd: int, name: str) -> dict[str, str] | None:
    """``update-<id>.json`` (``tag``, ``commit``) or ``rollback-<id>.json`` (``update_id``),
    as Eve writes them: only known fields of the expected shape are kept."""
    match = APPLY_REQUEST_RE.fullmatch(name)
    if match is None:
        return None
    action, ident = match.groups()
    body = _read_small(dir_fd, name)
    if body is None or body.get("schema") != 1 or body.get("action") != action:
        return None
    if body.get("id") != ident:
        return None
    by = body.get("by")
    requested_at = body.get("requested_at")
    if not isinstance(by, str) or not isinstance(requested_at, str):
        return None
    when = _parse_time(requested_at)
    if when is None:
        return None
    request = {
        "action": action,
        "id": ident,
        "by": clean_text(by)[:64],
        "requested_at": when.isoformat(timespec="seconds"),
    }
    if action == "update":
        tag, commit = body.get("tag"), body.get("commit")
        if not isinstance(tag, str) or not TAG_RE.fullmatch(tag):
            return None
        if not isinstance(commit, str) or not COMMIT_RE.fullmatch(commit):
            return None
        request.update(tag=tag, commit=commit)
    else:
        target = body.get("update_id")
        if not isinstance(target, str) or not ID_RE.fullmatch(target):
            return None
        request["update_id"] = target
    return request


def _parse_time(text: str) -> datetime | None:
    if len(text) > 40:
        return None
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


# ------------------------------------------------------------------------------ CHANGELOG
def clean_text(text: str) -> str:
    """One line without control, format (bidi overrides, zero-width), line or paragraph
    separator characters (review N1): release notes come from repository files."""
    text = re.sub(r"\s+", " ", text)
    return "".join(c for c in text if unicodedata.category(c) not in ("Cc", "Cf", "Zl", "Zp"))


def _plain(text: str) -> str:
    """Markdown to one line of plain text. Every pattern here is bounded (review L1)."""
    text = _LINK.sub(r"\1", text[: 2 * MAX_LINE])  # [text](link) -> text
    text = text.replace("**", "").replace("__", "").replace("`", "")
    return clean_text(text).strip()


def _first_sentence(text: str, limit: int = 300) -> str:
    text = text.lstrip(" :.-\u2013\u2014")
    # The first ". " after a few words; "v0.0.1" or "e.g." inside a word does not end it.
    match = re.search(r"(?<=[.!?])\s", text[10:])
    if match:
        text = text[: 10 + match.start()]
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def _kind(title: str) -> str:
    low = title.lower()
    if low.startswith("tính năng") or low.startswith("features"):
        return "features"
    if low.startswith("sửa") or low.startswith("fix"):
        return "fixes"
    if low.startswith("bảo mật") or low.startswith("security"):
        return "security"
    if any(low.startswith(w) for w in ("lưu ý", "thay đổi hành vi", "cần làm", "breaking")):
        return "notes"
    return "other"


def _item(text: str, child: str = "") -> dict[str, str] | None:
    """One bullet: ``**Title** (refs): rest`` or ``Title (refs): rest`` -> the title and the
    first sentence of the rest; when the rest is empty, the first sentence of its first nested
    bullet (``child``)."""
    match = re.match(r"^\*\*(.+?)\*\*\s*(.*)$", text.strip(), re.S)
    if match:
        title, rest = _plain(match.group(1)), _plain(match.group(2))
    else:
        plain = _plain(text)
        cut = plain.find(": ", 0, 160)
        if cut > 0:
            title, rest = plain[:cut], plain[cut + 2 :]
        else:
            title, rest = _first_sentence(plain, 200), ""
    title = title.rstrip(":. ")
    # "(M9 PR10a, câu hỏi vòng 12 P1-P3):" is a reference, not a summary.
    rest = re.sub(r"^\([^()]{0,120}\)", "", rest).lstrip(" :;,.\u2013\u2014")
    summary = _first_sentence(rest) if rest else _first_sentence(_plain(child)) if child else ""
    if not title:
        return None
    if len(title) > 200:
        title = title[:199].rstrip() + "…"
    return {"title": title, "summary": summary[:500]}


def parse_changelog(text: str, version: str) -> list[dict[str, Any]]:
    """The ``### `` sections of ``## [version]``: each top-level bullet (or table row) is one
    item. Nested bullets are details and stay out of the summary."""
    lines = text.splitlines()
    head = re.compile(rf"^##\s+\[{re.escape(version)}\](\s|$)")
    try:
        start = next(i for i, line in enumerate(lines) if head.match(line))
    except StopIteration:
        return []
    sections: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    bullet: list[str] | None = None
    child: list[str] = []  # the first nested bullet, a stand-in summary

    def close_bullet() -> None:
        nonlocal bullet, child
        if bullet is not None and current is not None and len(current["items"]) < MAX_ITEMS:
            text = " ".join(bullet)[: 2 * MAX_LINE]
            item = _item(text, " ".join(c for c in child if c != "\n")[: 2 * MAX_LINE])
            if item:
                current["items"].append(item)
        bullet, child = None, []

    for full in lines[start + 1 :]:
        line = full[:MAX_LINE]
        if line.startswith("## "):
            break
        if line.startswith("### "):
            close_bullet()
            title = _plain(line[4:])[:80]
            current = {"kind": _kind(title), "title": title, "items": []}
            if len(sections) < MAX_SECTIONS:
                sections.append(current)
            continue
        if current is None:
            continue
        if line.startswith("- "):
            close_bullet()
            bullet = [line[2:]]
        elif line.startswith("|"):
            close_bullet()
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 2 or set("".join(cells)) <= set("-: "):
                continue
            if cells[0].lower() in ("nhóm", "group", "mục") and current["items"] == []:
                continue  # the table's header row
            if len(current["items"]) < MAX_ITEMS:
                title = _plain(cells[0])[:200]
                summary = _first_sentence(_plain(cells[1]))[:500]
                if title:
                    current["items"].append({"title": title, "summary": summary})
        elif bullet is not None and line.startswith("  ") and line.lstrip().startswith("- "):
            if not child:
                child = [line.lstrip()[2:]]
            elif child[-1] != "\n":
                child.append("\n")  # later nested bullets are details
        elif bullet is not None and line.startswith("  "):
            # A wrapped line: of the first nested bullet while it is open, else of the bullet.
            if child and child[-1] != "\n" and len(child) < 8:
                child.append(line.strip())
            elif not child and len(bullet) < 8:
                bullet.append(line.strip())
        elif bullet is not None and line.strip() == "":
            close_bullet()
    close_bullet()
    return [s for s in sections if s["items"]]


# ------------------------------------------------------------------------------ check
def _version(tag: str) -> tuple[int, int, int]:
    match = TAG_RE.match(tag)
    if match is None:  # callers filter by TAG_RE first
        raise ValueError(tag)
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def _tags(repo: Path) -> list[tuple[str, str, str]]:
    """``(tag, commit, day)`` of the release tags reachable from the ``eve`` branch, newest
    version first. One git call for all of them; a tag on a tree or a blob is left out, never
    an error for the whole list (review L2)."""
    fields = ("refname:strip=2", "objecttype", "objectname", "*objecttype", "*objectname")
    fmt = "%00".join(f"%({f})" for f in fields) + "%00%(creatordate:short)"
    out = git(
        repo,
        "for-each-ref",
        f"--merged=refs/remotes/origin/{BRANCH}",
        f"--format={fmt}",
        "refs/tags/eve-v*",
    )
    found = []
    for line in out.splitlines():
        parts = line.split("\0")
        if len(parts) != 6 or not TAG_RE.match(parts[0]):
            continue
        name, kind, obj, peeled_kind, peeled, day = parts
        commit = obj if kind == "commit" else peeled if peeled_kind == "commit" else ""
        if not COMMIT_RE.match(commit):
            logger.warning("tag %s skipped: it does not name a commit", name)
            continue
        found.append((name, commit, day.strip()))
    found.sort(key=lambda t: _version(t[0]), reverse=True)
    return found[:MAX_CANDIDATES]


def _changelog(repo: Path, commit: str) -> str | None:
    """``CHANGELOG.md`` of a commit; ``None`` when it is missing, too large or unreadable."""
    try:
        size = int(git(repo, "cat-file", "-s", f"{commit}:CHANGELOG.md").strip() or "0")
        if size > MAX_CHANGELOG_BYTES:
            return None
        return git(repo, "show", f"{commit}:CHANGELOG.md")
    except (GitError, ValueError):
        return None


def _migrations(repo: Path, host_commit: str | None, commit: str) -> int | None:
    if not host_commit or host_commit == commit:
        return None
    try:
        if not is_ancestor(repo, host_commit, commit):
            return None
        changed = git(
            repo,
            "diff",
            "--name-only",
            "--diff-filter=A",
            host_commit,
            commit,
            "--",
            *MIGRATION_DIRS,
        )
    except GitError:
        return None
    count = sum(
        1 for p in changed.splitlines() if p.endswith(".py") and not p.endswith("__init__.py")
    )
    return min(count, MAX_MIGRATIONS)


def collect(
    repo: Path, host_commit: str | None, signers: Path | None = None
) -> tuple[list[dict[str, Any]], str | None]:
    """Stable releases on the ``eve`` branch, newest first, with their notes, and what went
    wrong with them (``tag_rejected``, ``changelog_unreadable``) or ``None``. ``signed``: the
    tag carries a valid signature of a key in ``signers`` (PR11b).

    Anyone who may push a tag could name an old commit ``eve-v9.0.0`` (security review PR11a,
    M1). So, oldest version first, a release counts only when its commit comes after the
    previous release that counted, and its own ``CHANGELOG.md`` has its ``## [X.Y.Z]``
    section; a tag that fails is left out and reported.
    """
    problem: str | None = None
    kept: list[dict[str, Any]] = []
    previous: str | None = None
    for name, commit, day in reversed(_tags(repo)):
        version = name[len("eve-v") :]
        if previous is not None and not is_ancestor(repo, previous, commit):
            logger.warning("tag %s rejected: it does not come after the previous release", name)
            problem = "tag_rejected"
            continue
        text = _changelog(repo, commit)
        if text is None:
            logger.warning("tag %s: CHANGELOG.md cannot be read", name)
            problem = problem or "changelog_unreadable"
            notes: list[dict[str, Any]] = []
        else:
            head = re.compile(rf"^##\s+\[{re.escape(version)}\](\s|$)", re.M)
            if not head.search(text):
                logger.warning(
                    "tag %s rejected: its CHANGELOG.md has no [%s] section", name, version
                )
                problem = "tag_rejected"
                continue
            notes = parse_changelog(text, version)
        release: dict[str, Any] = {
            "tag": name,
            "version": version,
            "commit": commit,
            "sections": notes,
            "migrations": _migrations(repo, host_commit, commit),
        }
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            release["date"] = day
        kept.append(release)
        previous = commit
    kept.reverse()
    kept = kept[:MAX_RELEASES]
    for release in kept:
        release["signed"] = tag_signed(repo, release["tag"], signers)
    return kept, problem


def fit(status: dict[str, Any]) -> bytes:
    """status.json as bytes, under :data:`MAX_STATUS_BYTES`: the oldest releases lose their
    notes first, then whole releases go (review L4)."""
    releases: list[dict[str, Any]] = status["releases"]
    while True:
        body = json.dumps(status, ensure_ascii=False, indent=1).encode("utf-8")
        if len(body) <= MAX_STATUS_BYTES or not releases:
            return body
        with_notes = [r for r in reversed(releases) if r["sections"]]
        if with_notes:
            with_notes[0]["sections"] = []
        else:
            releases.pop()


def write_status(folder: Path, status: dict[str, Any]) -> None:
    write_file(folder, STATUS_NAME, fit(status))


def write_file(folder: Path, name: str, body: bytes, mode: int = 0o644) -> None:
    """Whole file or nothing: write a temporary file beside it, then rename it over ``name``."""
    fd, temp = tempfile.mkstemp(prefix=f".{name}-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(body)
            handle.flush()
            os.fchmod(handle.fileno(), mode)
            os.fsync(handle.fileno())
        os.replace(temp, folder / name)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temp)
        raise
    with contextlib.suppress(OSError):
        dir_fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)


def _cool_down(state: Path, cooldown: float) -> None:
    """Wait until ``cooldown`` seconds passed since the last fetch. While this run waits, the
    service is active, so the path unit cannot start another: requests that keep coming give
    one fetch per ``cooldown`` at most, on the host side, whatever Eve does (review M2)."""
    try:
        last = os.stat(state / LAST_FETCH_NAME).st_mtime
    except OSError:
        return
    wait = last + cooldown - time.time()
    if wait > 0:
        time.sleep(min(wait, cooldown))


def _fetch(repo: Path) -> str | None:
    """``git fetch`` of the branch and the release tags only: no other tag of any size or kind
    comes into the checkout, release tags deleted upstream go away (``--prune``), and one that
    moved upstream is refused, never followed (review L3). The error code, or ``None``."""
    try:
        git(
            repo,
            "fetch",
            "--no-tags",
            "--prune",
            "--no-auto-maintenance",
            "origin",
            f"+refs/heads/{BRANCH}:refs/remotes/origin/{BRANCH}",
            "refs/tags/eve-v*:refs/tags/eve-v*",
            timeout=FETCH_TIMEOUT,
        )
    except GitError as exc:
        return "tag_moved" if exc.moved_tag else "fetch_failed"
    return None


def check(
    repo: Path,
    state: Path,
    requests: Path | None,
    *,
    fetch: bool = True,
    cooldown: float = CHECK_COOLDOWN,
    signers: Path | None = SIGNERS,
) -> int:
    """One check. Always leaves a status file; 0 when everything worked, 1 otherwise."""
    state.mkdir(parents=True, exist_ok=True)
    with open(state / LOCK_NAME, "a+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        error: str | None = None
        host_commit: str | None = None
        releases: list[dict[str, Any]] = []
        try:
            if fetch:
                _cool_down(state, cooldown)
            taken = take_requests(requests) if requests is not None else []
            if taken:
                logger.info("check asked by Eve (%d request(s))", len(taken))
            host_commit = git(repo, "rev-parse", "HEAD").strip() or None
            if fetch:
                error = _fetch(repo)  # what was fetched before still counts
                with contextlib.suppress(OSError):
                    (state / LAST_FETCH_NAME).touch()
            if git(
                repo,
                "rev-parse",
                "--verify",
                "--quiet",
                f"refs/remotes/origin/{BRANCH}",
                check=False,
            ).strip():
                releases, problem = collect(repo, host_commit, trusted_signers(signers)[0])
                error = error or problem
            elif error is None:
                error = "no_branch"
        except GitError:
            error = error or "git_failed"
        except Exception:
            logger.exception("check failed")
            error = "internal"
        status = {
            "schema": SCHEMA,
            "updater": UPDATER_VERSION,
            "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "check": {"ok": error is None, "error": error},
            "host_commit": host_commit if host_commit and COMMIT_RE.match(host_commit) else None,
            "releases": releases,
        }
        write_status(state, status)
        logger.info(
            "check done: %s, %d release(s)", "ok" if error is None else error, len(releases)
        )
        return 0 if error is None else 1


# ------------------------------------------------------------------------------ apply: docker
class ComposeError(Exception):
    """A docker command failed; its output went to the journal only."""


Runner = Callable[[list[str], dict[str, str], float, Path], "subprocess.CompletedProcess[bytes]"]


def _run_root(
    argv: list[str], env: dict[str, str], timeout: float, cwd: Path
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(  # noqa: S603  # nosec B603 - fixed docker arguments, no shell
        argv, capture_output=True, env=env, timeout=timeout, cwd=cwd, check=False
    )


def with_tag(image: str, tag: str) -> str:
    """``eve-server:local`` -> ``eve-server:<tag>`` (a registry port is not a tag)."""
    base = image.split("@", 1)[0]
    if base.rfind(":") > base.rfind("/"):
        base = base[: base.rfind(":")]
    return f"{base}:{tag}"


@dataclass
class Compose:
    """``docker compose`` for the Eve stack, run by root in ``deploy/`` of the checkout, so
    ``.env`` and the compose files are the ones the owner uses. Fixed arguments only; output
    goes to the journal (cut), never to the state folder."""

    project: Path
    home: Path
    run: Runner = _run_root

    def _env(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        env = {
            "PATH": SAFE_PATH,
            "HOME": str(self.home),
            "DOCKER_CONFIG": str(self.home / "docker"),
            "LC_ALL": "C",
        }
        env.update(extra or {})
        return env

    def _call(
        self,
        argv: list[str],
        *,
        timeout: float = COMPOSE_TIMEOUT,
        extra: dict[str, str] | None = None,
        check: bool = True,
    ) -> str:
        what = " ".join(argv[1:3])
        try:
            done = self.run(argv, self._env(extra), timeout, self.project)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ComposeError(f"docker {what} did not finish") from exc
        if check and done.returncode != 0:
            tail = _CREDENTIALS.sub(r"\1***@", done.stderr.decode("utf-8", "replace"))[-600:]
            logger.warning("docker %s exited %s: %s", what, done.returncode, tail.strip())
            raise ComposeError(f"docker {what} exited {done.returncode}")
        return done.stdout.decode("utf-8", "replace")

    def compose(self, *args: str, **kwargs: Any) -> str:
        return self._call(["docker", "compose", *args], **kwargs)

    def docker(self, *args: str, **kwargs: Any) -> str:
        return self._call(["docker", *args], **kwargs)

    def ready(self) -> bool:
        try:
            self.compose("version", timeout=30)
        except ComposeError:
            return False
        return True

    def has_buildx(self) -> bool:
        """Docker buildx is there for root, as the updater runs it (``DOCKER_CONFIG`` above).
        Without it ``compose build`` falls back to the classic builder: Eve still builds (B4,
        05/12/2026), but slower and without newer Dockerfile features, so the page says so (K8)."""
        try:
            self.docker("buildx", "version", timeout=30)
        except ComposeError:
            return False
        return True

    def config(self) -> dict[str, Any]:
        try:
            doc = json.loads(self.compose("config", "--format", "json"))
        except ValueError as exc:
            raise ComposeError("docker compose config is not JSON") from exc
        if not isinstance(doc, dict) or not isinstance(doc.get("services"), dict):
            raise ComposeError("docker compose config has no services")
        return doc

    def image_id(self, image: str) -> str | None:
        out = self.docker("image", "inspect", "--format", "{{.Id}}", image, check=False).strip()
        return out if re.fullmatch(r"sha256:[0-9a-f]{64}", out) else None

    def tag(self, source: str, target: str) -> None:
        self.docker("image", "tag", source, target)

    def untag(self, image: str) -> None:
        self.docker("image", "rm", image, check=False)

    def build(self, commit: str) -> None:
        self.compose("build", timeout=BUILD_TIMEOUT, extra={"EVE_COMMIT": commit})

    def stop(self, *services: str, check: bool = True) -> None:
        self.compose("stop", *services, check=check)

    def up(self) -> None:
        self.compose("up", "-d", "--no-build")

    def state(self, service: str) -> tuple[str, str | None] | None:
        """``(status, health)`` of the service's container; ``None`` when there is none."""
        found = self.compose("ps", "-q", service, check=False).split()
        if not found or not re.fullmatch(r"[0-9a-f]{12,64}", found[0]):
            return None
        out = self.docker("inspect", "--format", "{{json .State}}", found[0], check=False)
        try:
            state = json.loads(out)
        except ValueError:
            return None
        if not isinstance(state, dict):
            return None
        health = state.get("Health")
        level = health.get("Status") if isinstance(health, dict) else None
        return str(state.get("Status")), str(level) if level else None

    def version(self) -> str | None:
        """The version Eve answers with on ``/api/health``, asked inside its own container."""
        out = self.compose(
            "exec", "-T", "eve-server", "python", "-c", HEALTH_PROBE, check=False, timeout=30
        )
        try:
            body = json.loads(out.strip() or "null")
        except ValueError:
            return None
        found = body.get("version") if isinstance(body, dict) else None
        if isinstance(found, str) and re.fullmatch(r"[0-9A-Za-z.+-]{1,40}", found):
            return found
        return None


def wait_healthy(
    compose: Compose,
    services: Sequence[str],
    version: str | None,
    *,
    seconds: float = HEALTH_SECONDS,
    every: float = HEALTH_EVERY,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> str | None:
    """``None`` once every service runs (healthy where it has a health check) and Eve answers
    with ``version`` (any version when ``None``); else, after ``seconds``, the error code."""
    deadline = clock() + seconds
    error = "health_failed"
    while True:
        states = [compose.state(s) for s in services]
        if all(s is not None and s[0] == "running" and s[1] in (None, "healthy") for s in states):
            answered = compose.version()
            if answered is not None and (version is None or answered == version):
                return None
            error = "wrong_version" if answered is not None else "health_failed"
        if clock() >= deadline:
            return error
        sleep(every)


# ------------------------------------------------------------------------------ apply: backups
def tree_size(path: Path) -> int:
    """Bytes on disk of the regular files under ``path``. Walked by file descriptors, so a
    folder swapped for a link while Eve still runs never leads elsewhere; blocks, not sizes,
    so a sparse file does not count as huge (review N2)."""
    total = 0
    for _top, _dirs, files, fd in os.fwalk(path, follow_symlinks=False):
        for name in files:
            with contextlib.suppress(OSError):
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if stat.S_ISREG(info.st_mode):
                    total += info.st_blocks * 512
    return total


def free_space(path: Path) -> int:
    info = os.statvfs(path)
    return info.f_bavail * info.f_frsize


def _tar(argv: list[str], *, stdout: int | None = None) -> None:
    done = subprocess.run(  # noqa: S603  # nosec B603 - fixed tar arguments, no shell
        argv,
        stdout=subprocess.DEVNULL if stdout is None else stdout,
        stderr=subprocess.PIPE,
        env={"PATH": SAFE_PATH, "LC_ALL": "C"},
        timeout=BUILD_TIMEOUT,
        check=False,
    )
    if done.returncode != 0:
        logger.warning("tar exited %s: %s", done.returncode, done.stderr.decode()[-300:].strip())
        raise OSError(f"tar exited {done.returncode}")


def make_backup(folder: Path, ident: str, sources: dict[str, Path], meta: dict[str, Any]) -> Path:
    """``data.tar.gz`` and ``keys.tar.gz`` of the stopped server (owners, modes and all), mode
    600, in a folder only root may open (U9). Half a backup never stays behind."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    # 0o700 is owner-only (root), stricter than the rule's 0o644 advice; folders need the x bit.
    # nosemgrep: python.lang.security.audit.insecure-file-permissions.insecure-file-permissions
    os.chmod(folder, 0o700)
    dest = folder / ident
    dest.mkdir(mode=0o700)
    try:
        for name, source in sources.items():
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            fd = os.open(dest / f"{name}.tar.gz", flags, 0o600)
            try:
                _tar(
                    [
                        "tar",
                        "--create",
                        "--gzip",
                        "--numeric-owner",
                        "-C",
                        str(source),
                        "-f",
                        "-",
                        ".",
                    ],
                    stdout=fd,
                )
                os.fsync(fd)
            finally:
                os.close(fd)
        body = json.dumps(meta, ensure_ascii=False, indent=1).encode("utf-8")
        write_file(dest, "meta.json", body, mode=0o600)
    except BaseException:
        shutil.rmtree(dest, ignore_errors=True)
        raise
    return dest


def backup_whole(path: Path, names: Sequence[str]) -> bool:
    return path.is_dir() and all((path / f"{n}.tar.gz").is_file() for n in names)


def restore_backup(backup: Path, targets: dict[str, Path], ident: str) -> list[Path]:
    """Put data and keys back from a backup. Each archive is unpacked beside its folder first;
    then the folders are swapped by renames, all or none, so a failure leaves the current
    folders whole. The folders swapped out come back, to remove once Eve runs again."""
    staged: dict[str, Path] = {}
    try:
        for name, target in targets.items():
            work = target.parent / f".eve-restore-{ident}-{name}"
            if work.exists():
                shutil.rmtree(work)
            work.mkdir(mode=0o700)
            staged[name] = work
            _tar(
                [
                    "tar",
                    "--extract",
                    "--gzip",
                    "--numeric-owner",
                    "--same-owner",
                    "--same-permissions",
                    "-C",
                    str(work),
                    "-f",
                    str(backup / f"{name}.tar.gz"),
                ]
            )
    except BaseException:
        for work in staged.values():
            shutil.rmtree(work, ignore_errors=True)
        raise
    moved: list[tuple[Path, Path]] = []  # (from, to), undone in reverse on failure
    olds: list[Path] = []
    try:
        for name, target in targets.items():
            old = target.parent / f".eve-old-{ident}-{name}"
            os.rename(target, old)
            moved.append((target, old))
            olds.append(old)
        for name, target in targets.items():
            os.rename(staged[name], target)
            moved.append((staged[name], target))
    except BaseException:
        for source, dest in reversed(moved):
            with contextlib.suppress(OSError):
                os.rename(dest, source)
        for work in staged.values():
            shutil.rmtree(work, ignore_errors=True)
        raise
    return olds


def prune_backups(folder: Path, keep: str | None) -> None:
    """Keep the newest :data:`KEEP_BACKUPS` and the one a rollback still needs (``keep``)."""
    try:
        names = sorted(n for n in os.listdir(folder) if ID_RE.fullmatch(n))
    except OSError:
        return
    kept = set(names[-KEEP_BACKUPS:]) | ({keep} if keep else set())
    for name in names:
        if name not in kept:
            shutil.rmtree(folder / name, ignore_errors=True)
            logger.info("backup %s removed (keeping %d)", name, KEEP_BACKUPS)


# ------------------------------------------------------------------------------ apply: runs
STEPS: dict[str, tuple[str, ...]] = {
    "update": ("verify", "code", "build", "stop", "backup", "start", "health"),
    "rollback": ("verify", "code", "build", "stop", "backup", "restore", "start", "health"),
}
STEP_ERRORS = {
    "verify": "internal",
    "code": "code_failed",
    "build": "build_failed",
    "stop": "stop_failed",
    "backup": "backup_failed",
    "restore": "restore_failed",
    "start": "start_failed",
    "health": "health_failed",
    "revert": "revert_failed",
}
#: Services whose health counts, when the compose file has them.
WATCHED = ("eve-server", "eve-web", "eve-sandbox")


class StepError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class TerminatedError(StepError):
    """systemd stops the run (docker restarted, the unit timed out, shutdown): what was done
    is put back like after a failed step, within ``TimeoutStopSec`` (review L5)."""

    def __init__(self) -> None:
        super().__init__("interrupted")


def _on_sigterm(signum: int, frame: object) -> None:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)  # once: putting back must not be cut too
    raise TerminatedError


def _ref() -> dict[str, str | None]:
    return {"version": None, "tag": None, "commit": None}


@dataclass
class Run:
    """One update or rollback, as Eve's page shows it while it runs."""

    request: dict[str, str]
    publish: Callable[[], None]
    now: Callable[[], datetime]
    steps: list[dict[str, str]] = field(default_factory=list)
    started_at: str = ""
    updated_at: str = ""
    finished_at: str | None = None
    origin: dict[str, str | None] = field(default_factory=_ref)
    target: dict[str, str | None] = field(default_factory=_ref)
    origin_ref: str | None = None
    migrations: int | None = None
    result: str | None = None
    error: str | None = None
    backup: str | None = None
    data_restored: bool = False
    stopped: bool = False
    touched: bool = False
    leftovers: list[Path] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.steps = [{"key": k, "state": "pending"} for k in STEPS[self.request["action"]]]
        self.started_at = self.updated_at = self._stamp()

    @property
    def ident(self) -> str:
        return self.request["id"]

    def _stamp(self) -> str:
        return self.now().isoformat(timespec="seconds")

    def _entry(self, key: str) -> dict[str, str]:
        for entry in self.steps:
            if entry["key"] == key:
                return entry
        entry = {"key": key, "state": "pending"}
        self.steps.append(entry)
        return entry

    def touch(self) -> None:
        self.updated_at = self._stamp()
        try:
            self.publish()
        except OSError:
            logger.warning("progress could not be written")

    def skip(self, key: str) -> None:
        self._entry(key)["state"] = "skipped"
        self.touch()

    @contextlib.contextmanager
    def step(self, key: str) -> Iterator[None]:
        entry = self._entry(key)
        entry["state"] = "running"
        self.touch()
        logger.info("%s %s: %s", self.request["action"], self.ident, key)
        try:
            yield
        except (RefusedError, StepError):
            entry["state"] = "failed"
            self.touch()
            raise
        except Exception as exc:
            entry["state"] = "failed"
            self.touch()
            logger.exception("%s %s: step %s failed", self.request["action"], self.ident, key)
            raise StepError(STEP_ERRORS[key]) from exc
        entry["state"] = "done"
        self.touch()

    def finish(self, result: str, error: str | None) -> None:
        self.result, self.error = result, error
        for entry in self.steps:
            if entry["state"] in ("pending", "running"):
                entry["state"] = "skipped"
        self.finished_at = self._stamp()
        self.updated_at = self.finished_at

    def doc(self) -> dict[str, Any]:
        """The run for Eve (``apply.json``): no paths, no output of any command."""
        return {
            "id": self.ident,
            "action": self.request["action"],
            "state": "done" if self.result else "running",
            "result": self.result,
            "error": self.error,
            "started_at": self.started_at,
            "updated_at": self.updated_at,
            "finished_at": self.finished_at,
            "from": dict(self.origin),
            "to": dict(self.target),
            "steps": [dict(s) for s in self.steps],
        }

    def entry(self) -> dict[str, Any]:
        """The run for root's own history."""
        return {
            **self.doc(),
            "by": self.request["by"],
            "requested_at": self.request["requested_at"],
            "from_ref": self.origin_ref,
            "migrations": self.migrations,
            "data_restored": self.data_restored,
            "backup": self.backup,
            "stopped": self.stopped,
            "touched": self.touched,
            "count": 1,
        }


#: What Eve's page shows of the current or last run.
RUN_FIELDS = (
    "id",
    "action",
    "state",
    "result",
    "error",
    "started_at",
    "updated_at",
    "finished_at",
    "from",
    "to",
    "steps",
)
#: What Eve's page may show of a history entry.
SHOWN_FIELDS = (
    "id",
    "action",
    "by",
    "requested_at",
    "started_at",
    "finished_at",
    "result",
    "error",
    "from",
    "to",
    "migrations",
    "data_restored",
    "count",
)


@dataclass(frozen=True)
class Layout:
    """What the compose file says: the images built from the checkout and where the data and
    the keys live on the host."""

    images: dict[str, str]
    sources: dict[str, Path]
    services: tuple[str, ...]


def trim_history(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """At most :data:`REFUSED_KEEP` refusals, the newest; then at most :data:`HISTORY_KEEP`
    entries. Refusals Eve can cause at will never push real runs out (review L2)."""
    kept: list[dict[str, Any]] = []
    refused = 0
    for entry in history:
        if entry.get("result") == "refused":
            refused += 1
            if refused > REFUSED_KEEP:
                continue
        kept.append(entry)
    return kept[:HISTORY_KEEP]


def load_history(private: Path) -> list[dict[str, Any]]:
    try:
        raw = (private / HISTORY_NAME).read_bytes()
    except FileNotFoundError:
        return []
    except OSError:
        logger.warning("update history cannot be read")
        return []
    try:
        data = json.loads(raw)
    except ValueError:
        logger.warning("update history is not JSON; starting a new one")
        return []
    if not isinstance(data, list):
        return []
    return trim_history([e for e in data if isinstance(e, dict)])


@dataclass
class Apply:
    """The apply step: one request per run, under a lock, checked again from the repository
    and the host (never from what Eve or the check step wrote)."""

    repo: Path
    state: Path
    requests: Path | None
    private: Path
    backups: Path
    signers: Path | None
    compose: Compose
    owner: Owner | None
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    monotonic: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    health_seconds: float = HEALTH_SECONDS
    history: list[dict[str, Any]] = field(default_factory=list)
    current: Run | None = None
    problem: str | None = None
    #: Warnings that do not block a run (``no_buildx``, K8), shown on the page.
    warnings: list[str] = field(default_factory=list)

    # ---------------------------------------------------------------- the whole run
    def main(self) -> int:
        self.private.mkdir(mode=0o700, parents=True, exist_ok=True)
        with open(self.private / APPLY_LOCK, "a+b") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            with run_git_as(self.owner):
                return self._main()

    def _main(self) -> int:
        self.history = load_history(self.private)
        self._mark_interrupted()
        taken = take_apply_requests(self.requests) if self.requests is not None else []
        request = self._pick(taken)
        self.problem = self._readiness()
        buildx = self.problem == "docker" or self.compose.has_buildx()
        self.warnings = [] if buildx else ["no_buildx"]
        if request is None:
            self.publish()
            return 0
        run = Run(request, self._progress, self.clock)
        self.current = run
        self._save_marker(run)
        try:
            if self.problem:
                raise RefusedError(self.problem)
            self._not_too_soon()
            if request["action"] == "update":
                self._update(run)
            else:
                self._rollback(run)
        except RefusedError as exc:
            for entry in run.steps:
                if entry["key"] == "verify" and entry["state"] == "pending":
                    entry["state"] = "failed"  # refused before the checks of the request
            run.finish("refused", exc.code)
        except StepError as exc:  # a check that could not be made (git, docker)
            run.finish("revert_failed" if run.stopped else "failed", exc.code)
        except Exception:
            logger.exception("%s %s failed", request["action"], run.ident)
            run.finish("revert_failed" if run.stopped else "failed", "internal")
        self._record(run)
        return 0 if run.result == "success" else 1

    def _record(self, run: Run) -> None:
        if run.result in ("success", "failed", "reverted"):
            for old in run.leftovers:
                shutil.rmtree(old, ignore_errors=True)
        elif run.leftovers:
            logger.warning(
                "folders kept for a manual restore: %s", ", ".join(map(str, run.leftovers))
            )
        entry = run.entry()
        first = self.history[0] if self.history else None
        if (
            run.result == "refused"
            and first is not None
            and first.get("result") == "refused"
            and first.get("error") == run.error
            and first.get("action") == entry["action"]
        ):
            # The same refusal again (a broken or hostile Eve asking in a loop): counted, so the
            # history keeps what really happened (security review PR11b).
            first["count"] = min(int(first.get("count") or 1) + 1, 9999)
            first["finished_at"] = run.finished_at
        else:
            self.history.insert(0, entry)
        self.history = trim_history(self.history)
        if run.result == "revert_failed":
            self._needs_attention(run.ident)
        write_file(
            self.private,
            HISTORY_NAME,
            json.dumps(self.history, ensure_ascii=False, indent=1).encode("utf-8"),
            mode=0o600,
        )
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.private / RUN_NAME)
        self.current = None
        if run.result == "success":
            offer = self._last_success()
            prune_backups(self.backups, offer.get("backup") if offer else None)
        self.publish()
        logger.info("%s %s: %s %s", entry["action"], run.ident, run.result, run.error or "")

    def _progress(self) -> None:
        """After every step: root's own record of the run first (what a power cut leaves for
        the runbook: the commit before, the backup, the steps done; review M2), then Eve's."""
        if self.current is not None:
            try:
                self._save_marker(self.current)
            except OSError:
                logger.warning("the record of the run could not be written")
        self.publish()

    def _save_marker(self, run: Run) -> None:
        body = json.dumps(run.entry(), ensure_ascii=False).encode("utf-8")
        write_file(self.private, RUN_NAME, body, mode=0o600)

    def _mark_interrupted(self) -> None:
        """A run that never ended (power cut, reboot): recorded once, never resumed by itself.
        What is on the host is unknown, so the page sends the owner to the runbook."""
        try:
            raw = (self.private / RUN_NAME).read_bytes()
        except FileNotFoundError:
            return
        except OSError:
            return
        try:
            entry = json.loads(raw)
        except ValueError:
            entry = None
        if isinstance(entry, dict) and isinstance(entry.get("id"), str):
            entry.update(result="interrupted", error="interrupted", state="done")
            entry["finished_at"] = self.clock().isoformat(timespec="seconds")
            for step in entry.get("steps") or []:
                if isinstance(step, dict) and step.get("state") == "running":
                    step["state"] = "failed"  # cut in the middle of it
                elif isinstance(step, dict) and step.get("state") == "pending":
                    step["state"] = "skipped"
            self.history.insert(0, entry)
            self.history = trim_history(self.history)
            self._needs_attention(entry["id"])
            write_file(
                self.private,
                HISTORY_NAME,
                json.dumps(self.history, ensure_ascii=False, indent=1).encode("utf-8"),
                mode=0o600,
            )
            logger.warning("run %s was interrupted; see the runbook", entry["id"])
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.private / RUN_NAME)

    def _needs_attention(self, ident: str) -> None:
        body = (
            f"run {ident} ended badly. Follow docs/ops/van-hanh.md section 5.6, then remove "
            "this file to allow updates again.\n"
        ).encode()
        try:
            write_file(self.private, ATTENTION_NAME, body, mode=0o600)
        except OSError:
            logger.warning("the needs-attention mark could not be written")

    def _pick(self, taken: list[dict[str, str]]) -> dict[str, str] | None:
        now = self.clock()
        fresh = []
        for request in taken:
            when = _parse_time(request["requested_at"])
            age = (now - when).total_seconds() if when else REQUEST_MAX_AGE + 1
            if age > REQUEST_MAX_AGE or age < -300:
                logger.warning("request %s ignored: too old or from the future", request["id"])
                continue
            fresh.append(request)
        fresh.sort(key=lambda r: r["id"])
        for request in fresh[:-1]:
            logger.warning("request %s ignored: a newer one came", request["id"])
        return fresh[-1] if fresh else None

    def _readiness(self) -> str | None:
        if os.path.lexists(self.private / ATTENTION_NAME):
            return "needs_attention"
        if self.owner is None:
            return "repo_owner"
        problem = trusted_signers(self.signers)[1]
        if problem:
            return problem
        if not self.compose.ready():
            return "docker"
        return None

    def _not_too_soon(self) -> None:
        until = self._cooldown_until()
        if until is not None and self.clock() < until:
            raise RefusedError("too_soon")

    def _cooldown_until(self) -> datetime | None:
        for entry in self.history:
            if entry.get("result") != "refused":
                ended = _parse_time(str(entry.get("finished_at") or ""))
                return ended + timedelta(seconds=APPLY_COOLDOWN) if ended else None
        return None

    def _last_success(self) -> dict[str, Any] | None:
        return next((e for e in self.history if e.get("result") == "success"), None)

    def offer(self) -> dict[str, Any] | None:
        """The rollback the owner may ask for: the last successful run was an update, less
        than :data:`ROLLBACK_DAYS` ago, and its backup is still there when it is needed."""
        last = self._last_success()
        if last is None or last.get("action") != "update":
            return None
        ended = _parse_time(str(last.get("finished_at") or ""))
        origin = last.get("from")
        if ended is None or not isinstance(origin, dict) or not origin.get("commit"):
            return None
        until = ended + timedelta(days=ROLLBACK_DAYS)
        if self.clock() >= until:
            return None
        restores = last.get("migrations") != 0
        if restores and not self._backup_there(last):
            return None
        return {
            "update_id": last.get("id"),
            "to": {k: origin.get(k) for k in ("version", "tag", "commit")},
            "until": until.isoformat(timespec="seconds"),
            "restores_data": restores,
            "backup_at": last.get("started_at"),
        }

    def _backup_there(self, entry: dict[str, Any]) -> bool:
        name = entry.get("backup")
        return (
            isinstance(name, str)
            and bool(ID_RE.fullmatch(name))
            and backup_whole(self.backups / name, ("data", "keys"))
        )

    def publish(self) -> None:
        """``apply.json`` for Eve: ready or why not, the current or last run, the history and
        the rollback on offer. Rewritten at every step."""
        run: dict[str, Any] | None
        if self.current is not None:
            run = self.current.doc()
        elif self.history:
            run = {k: self.history[0].get(k) for k in RUN_FIELDS}
        else:
            run = None
        until = self._cooldown_until()
        doc = {
            "schema": SCHEMA,
            "updater": UPDATER_VERSION,
            "written_at": self.clock().isoformat(timespec="seconds"),
            "ready": self.problem is None,
            "problem": self.problem,
            "warnings": self.warnings,
            "cooldown_until": until.isoformat(timespec="seconds") if until else None,
            "run": run,
            "history": [{k: e.get(k) for k in SHOWN_FIELDS} for e in self.history[:HISTORY_SHOWN]],
            "rollback": self.offer(),
        }
        body = json.dumps(doc, ensure_ascii=False, indent=1).encode("utf-8")
        write_file(self.state, APPLY_NAME, body, mode=0o644)

    # ---------------------------------------------------------------- checks on the host
    @contextlib.contextmanager
    def _git_lock(self) -> Iterator[None]:
        """The check step's lock, so a fetch never runs during a checkout. Created with the
        state folder's owner when it is missing: root must not leave a file the check step
        cannot open."""
        path = self.state / LOCK_NAME
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        try:
            fd = os.open(path, flags)
        except FileNotFoundError:
            fd = os.open(path, flags | os.O_CREAT | os.O_EXCL, 0o644)
            folder = os.stat(self.state)
            if os.geteuid() == 0:
                os.fchown(fd, folder.st_uid, folder.st_gid)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise StepError("internal")  # a FIFO or device in its place (review N1)
            deadline = self.monotonic() + LOCK_WAIT
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if self.monotonic() >= deadline:
                        raise StepError("internal") from None
                    self.sleep(1)
            yield
        finally:
            os.close(fd)

    def _head(self) -> tuple[str, str | None]:
        head = git(self.repo, "rev-parse", "--verify", "HEAD^{commit}").strip()
        if not COMMIT_RE.match(head):
            raise RefusedError("internal")
        ref = git(self.repo, "symbolic-ref", "-q", "HEAD", check=False).strip()
        return head, ref if ref.startswith("refs/heads/") else None

    def _clean_tree(self) -> None:
        """Files of the repository changed by hand on the host are never overwritten."""
        if git(self.repo, "status", "--porcelain=v1", "--untracked-files=no").strip():
            raise RefusedError("tree_dirty")

    def _checkout(self, commit: str, ref: str | None) -> None:
        args = ("-c", "core.hooksPath=/dev/null", "-c", "advice.detachedHead=false")
        branch = ref[len("refs/heads/") :] if ref else None
        if (
            branch
            and git(self.repo, "rev-parse", "-q", "--verify", ref or "", check=False).strip()
            == commit
        ):
            git(self.repo, *args, "checkout", "--quiet", branch, "--")
        else:
            git(self.repo, *args, "checkout", "--quiet", "--detach", commit, "--")
        if git(self.repo, "rev-parse", "HEAD").strip() != commit:
            raise GitError("checkout did not land on the commit")

    def _short(self) -> str:
        return git(self.repo, "rev-parse", "--short", "HEAD").strip()

    def _layout(self) -> Layout:
        try:
            config = self.compose.config()
        except ComposeError as exc:
            raise RefusedError("docker") from exc
        services: dict[str, Any] = config["services"]
        server = services.get("eve-server")
        if not isinstance(server, dict):
            raise RefusedError("layout_unsupported")
        project = str(config.get("name") or "eve")
        images = {
            name: str(svc.get("image") or f"{project}-{name}")
            for name, svc in services.items()
            if isinstance(svc, dict) and "build" in svc
        }
        sources = self._sources(server)
        size = sum(tree_size(p) for p in sources.values())
        self.backups.mkdir(mode=0o700, parents=True, exist_ok=True)
        need = size + SPACE_MARGIN
        if free_space(self.backups) < need or free_space(sources["data"].parent) < need:
            raise RefusedError("no_space")
        watched = tuple(s for s in WATCHED if isinstance(services.get(s), dict))
        return Layout(images, sources, watched)

    @staticmethod
    def _ensure_work_folder(layout: Layout) -> None:
        """The shared working folder of \"Ghim thư mục làm việc\" (v0.1.0) next to the data and
        keys folders. Created here, owned like the updater's folders and writable by the group
        Eve runs as, because Docker would otherwise create it for root and Eve could not write.
        A failure only leaves the feature off; it never stops an update."""
        data = layout.sources.get("data")
        if data is None:
            return
        folder = data.parent / "work"
        if folder.exists() or folder.is_symlink():
            return
        try:
            folder.mkdir()
            os.chmod(folder, 0o2770)  # nosemgrep  # owner and group (Eve) only, no access for others
            try:
                owner = (data.parent / "updater").stat().st_uid
            except OSError:
                owner = -1  # unchanged
            os.chown(folder, owner, WORK_GID)
            os.chmod(folder, 0o2770)  # a chown may clear the setgid bit  # nosemgrep
        except OSError as exc:
            logger.warning("cannot set up the working folder %s: %s", folder, exc)

    def _sources_now(self) -> dict[str, Path]:
        """The data and keys folders the compose file of the checkout names now."""
        try:
            config = self.compose.config()
        except ComposeError as exc:
            raise StepError("layout_unsupported") from exc
        server = config["services"].get("eve-server")
        if not isinstance(server, dict):
            raise StepError("layout_unsupported")
        try:
            return self._sources(server)
        except RefusedError as exc:
            raise StepError(exc.code) from exc

    @staticmethod
    def _sources(server: dict[str, Any]) -> dict[str, Path]:
        sources: dict[str, Path] = {}
        for name, target in (("data", DATA_TARGET), ("keys", KEYS_TARGET)):
            found = None
            for volume in server.get("volumes") or []:
                if (
                    isinstance(volume, dict)
                    and volume.get("type") == "bind"
                    and volume.get("target") == target
                ):
                    found = Path(str(volume.get("source")))
            # A named volume, a link or a mount point cannot be swapped by a rename.
            if (
                found is None
                or not found.is_absolute()
                or found.is_symlink()
                or not found.is_dir()
                or os.path.ismount(found)
                # Restoring renames in the parent folder: it must be writable here, which under
                # the unit's ProtectSystem it is only when listed in ReadWritePaths (review L4).
                or not os.access(found.parent, os.W_OK)
            ):
                raise RefusedError("layout_unsupported")
            sources[name] = found
        return sources

    def _code_version(self, commit: str) -> str | None:
        """``__version__`` of the server's code at ``commit``: what the running version must
        answer when going back, read from git, not from the container (review N3)."""
        out = git(self.repo, "show", f"{commit}:server/eve/__init__.py", check=False)
        found = re.search(r'^__version__\s*=\s*["\']([0-9A-Za-z.+-]{1,40})["\']', out, re.M)
        return found.group(1) if found else None

    def _keep_images(self, layout: Layout) -> None:
        for image in layout.images.values():
            if self.compose.image_id(image):
                self.compose.tag(image, with_tag(image, RUN_TAG))

    def _put_images_back(self, layout: Layout) -> None:
        for image in layout.images.values():
            kept = with_tag(image, RUN_TAG)
            if self.compose.image_id(kept):
                self.compose.tag(kept, image)
                self.compose.untag(kept)

    def _health(self, layout: Layout, version: str | None) -> str | None:
        return wait_healthy(
            self.compose,
            layout.services,
            version,
            seconds=self.health_seconds,
            clock=self.monotonic,
            sleep=self.sleep,
        )

    def _backup(self, run: Run, layout: Layout) -> None:
        meta = {
            "id": run.ident,
            "action": run.request["action"],
            "created_at": self.clock().isoformat(timespec="seconds"),
            "from": run.origin,
            "to": run.target,
            "images": layout.images,
            "sources": {k: str(v) for k, v in layout.sources.items()},
        }
        # The folder's name is root's own (Eve's id only shows): never the name of an older
        # backup, and the order of the names is the order of the runs (review N3).
        name = f"{self.clock().strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(4)}"
        make_backup(self.backups, name, layout.sources, meta)
        run.backup = name

    # ---------------------------------------------------------------- update
    def _update(self, run: Run) -> None:
        request = run.request
        with run.step("verify"):
            with self._git_lock():
                head, ref = self._head()
                releases, _ = collect(self.repo, head, trusted_signers(self.signers)[0])
                newest = releases[0] if releases else None
                if (
                    newest is None
                    or newest["tag"] != request["tag"]
                    or newest["commit"] != request["commit"]
                ):
                    raise RefusedError("not_latest")
                if not newest.get("signed"):
                    raise RefusedError("not_signed")
                if newest["commit"] == head or not is_ancestor(self.repo, head, newest["commit"]):
                    raise RefusedError("not_newer")
                self._clean_tree()
                run.migrations = _migrations(self.repo, head, newest["commit"])
            layout = self._layout()
            here = next((r for r in releases if r["commit"] == head), None)
            run.origin = {
                "version": self._code_version(head)
                or (here["version"] if here else None)
                or self.compose.version(),
                "tag": here["tag"] if here else None,
                "commit": head,
            }
            run.origin_ref = ref
            run.target = {
                "version": newest["version"],
                "tag": newest["tag"],
                "commit": newest["commit"],
            }
        try:
            with run.step("code"):
                self._keep_images(layout)
                with self._git_lock():
                    self._checkout(newest["commit"], None)
                # The new compose file must keep the data and keys where the backup and the
                # way back expect them (review N5).
                if self._sources_now() != layout.sources:
                    raise StepError("layout_unsupported")
            with run.step("build"):
                self.compose.build(self._short())
            with run.step("stop"):
                run.stopped = True
                self.compose.stop("eve-server")
            with run.step("backup"):
                self._backup(run, layout)
            with run.step("start"):
                run.touched = True
                self._ensure_work_folder(layout)
                self.compose.up()
            with run.step("health"):
                error = self._health(layout, newest["version"])
                if error:
                    raise StepError(error)
        except StepError as exc:
            self._put_back(run, layout, head, ref, run.origin.get("version"), exc.code)
            return
        for image in layout.images.values():
            kept = with_tag(image, RUN_TAG)
            if self.compose.image_id(kept):
                self.compose.tag(kept, with_tag(image, ROLLBACK_TAG))
                self.compose.untag(kept)
        run.finish("success", None)

    # ---------------------------------------------------------------- rollback
    def _rollback(self, run: Run) -> None:
        request = run.request
        with run.step("verify"):
            last = self._last_success()
            if (
                last is None
                or last.get("action") != "update"
                or last.get("id") != request["update_id"]
            ):
                raise RefusedError("rollback_unavailable")
            ended = _parse_time(str(last.get("finished_at") or ""))
            if ended is None or self.clock() >= ended + timedelta(days=ROLLBACK_DAYS):
                raise RefusedError("rollback_expired")
            went_from, went_to = last.get("from"), last.get("to")
            if not isinstance(went_from, dict) or not isinstance(went_to, dict):
                raise RefusedError("rollback_unavailable")
            back_to = str(went_from.get("commit") or "")
            if not COMMIT_RE.match(back_to):
                raise RefusedError("rollback_unavailable")
            with self._git_lock():
                head, ref = self._head()
                if head != went_to.get("commit"):
                    raise RefusedError("rollback_unavailable")  # the checkout was changed by hand
                self._clean_tree()
                if not git(self.repo, "cat-file", "-t", back_to, check=False).strip() == "commit":
                    raise RefusedError("rollback_unavailable")
            restores = last.get("migrations") != 0
            if restores and not self._backup_there(last):
                raise RefusedError("backup_missing")
            layout = self._layout()
            run.origin = {
                "version": self._code_version(head) or went_to.get("version"),
                "tag": went_to.get("tag"),
                "commit": head,
            }
            run.origin_ref = ref
            run.target = {k: went_from.get(k) for k in ("version", "tag", "commit")}
            run.migrations = last.get("migrations")
        try:
            with run.step("code"):
                self._keep_images(layout)
                with self._git_lock():
                    self._checkout(back_to, last.get("from_ref"))
                if self._sources_now() != layout.sources:
                    raise StepError("layout_unsupported")
            with run.step("build"):
                previous = {i: with_tag(i, ROLLBACK_TAG) for i in layout.images.values()}
                if previous and all(self.compose.image_id(p) for p in previous.values()):
                    for image, kept in previous.items():
                        self.compose.tag(kept, image)
                else:
                    self.compose.build(self._short())
            with run.step("stop"):
                run.stopped = True
                self.compose.stop("eve-server")
            with run.step("backup"):
                self._backup(run, layout)  # what changed since the update stays on the host
            if restores:
                with run.step("restore"):
                    run.touched = True
                    run.leftovers += restore_backup(
                        self.backups / str(last["backup"]), layout.sources, run.ident
                    )
                    run.data_restored = True
            else:
                run.skip("restore")
            with run.step("start"):
                run.touched = True
                self.compose.up()
            with run.step("health"):
                error = self._health(layout, run.target.get("version"))
                if error:
                    raise StepError(error)
        except StepError as exc:
            self._put_back(run, layout, head, ref, run.origin.get("version"), exc.code)
            return
        for image in layout.images.values():
            self.compose.untag(with_tag(image, RUN_TAG))
            self.compose.untag(with_tag(image, ROLLBACK_TAG))
        run.finish("success", None)

    # ---------------------------------------------------------------- putting things back
    def _put_back(
        self,
        run: Run,
        layout: Layout,
        commit: str,
        ref: str | None,
        version: str | None,
        error: str,
    ) -> None:
        """After a failed step: the code, the images and (once the new version may have
        written to it) the data of before this run, then Eve again, watched like the update."""
        try:
            with run.step("revert"):
                if run.stopped:
                    self.compose.stop("eve-server", check=False)
                if run.touched and run.backup:
                    run.leftovers += restore_backup(
                        self.backups / run.backup, layout.sources, f"{run.ident}-back"
                    )
                    run.data_restored = True
                with self._git_lock():
                    self._checkout(commit, ref)
                self._put_images_back(layout)
                if run.stopped:
                    self.compose.up()
                    if self._health(layout, version):
                        raise StepError("revert_failed")
        except StepError:
            run.finish("revert_failed", error)
            return
        run.finish("reverted" if run.touched else "failed", error)


# ------------------------------------------------------------------------------ install-self
# v0.1.0: before, a release that changed the updater needed the manual step of
# docs/ops/trinh-cap-nhat.md 7.6. Now eve-updater-install.service (OnSuccess= of the apply unit)
# runs this after every successful update: the files come from the signed tag HEAD is on, via
# `git show` as the checkout's owner, never from the working tree (ADR 0013, section 8).
LIB = Path("/usr/local/lib/eve-updater")
UNIT_DIR = Path("/etc/systemd/system")
SELF_SCRIPT = "eve_updater.py"
#: The only files this step writes (the tag cannot name others).
SELF_UNITS = (
    "eve-updater-check.service",
    "eve-updater-check.timer",
    "eve-updater-check.path",
    "eve-updater-apply.service",
    "eve-updater-apply.path",
    "eve-updater-install.service",
)
DEFAULT_CHECKOUT = "/opt/brain-eve"
INSTALLED_NAME = "installed.json"
#: Older releases looked at to tell "as installed" from "changed by hand".
SELF_HISTORY = 20
SELFTEST_TIMEOUT = 60


def _show(repo: Path, tag: str, path: str) -> str | None:
    try:
        return git(repo, "show", f"refs/tags/{tag}:{path}")
    except GitError:
        return None


def render_unit(text: str, repo: Path, user: str | None) -> str:
    """A unit as the installer writes it: the checkout's path and the owner in User=."""
    text = text.replace(DEFAULT_CHECKOUT, str(repo))
    if user:
        text = re.sub(r"(?m)^User=CHANGE_ME$", f"User={user}", text)
    return text


def installed_user(unit_dir: Path) -> str | None:
    """The account in User= of the check unit installed now (the installer put it there)."""
    try:
        text = (unit_dir / "eve-updater-check.service").read_text(encoding="utf-8")
    except OSError:
        return None
    found = re.search(r"(?m)^User=([a-z_][a-z0-9_-]{0,31})$", text)
    return found.group(1) if found and found.group(1) != "CHANGE_ME" else None


def _write_root_file(path: Path, body: str) -> None:
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(body)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def install_self(
    repo: Path,
    signers: Path | None,
    *,
    lib: Path = LIB,
    unit_dir: Path = UNIT_DIR,
    reload: Callable[[], None] | None = None,
    python: str = sys.executable,
) -> int:
    """Put the updater of the signed release HEAD is on in place. 0 when done or nothing to do,
    1 when the new script failed its self test (nothing replaced)."""
    pinned, why = trusted_signers(signers)
    if pinned is None:
        reason = SIGNERS_REASON_TEXT.get(why or "", "no trusted signing keys")
        logger.info("install-self: %s: nothing installed", reason)
        return 0
    head = git(repo, "rev-parse", "HEAD").strip()
    tags = _tags(repo)
    current = next(
        (t for t, c, _ in tags if c == head and tag_signed(repo, t, pinned)), None
    )
    if current is None:
        logger.info("install-self: HEAD is not on a signed release: nothing installed")
        return 0
    older = [t for t, _, _ in tags if _version(t) < _version(current)][:SELF_HISTORY]
    user = installed_user(unit_dir)
    files = [(SELF_SCRIPT, f"deploy/updater/{SELF_SCRIPT}", lib / SELF_SCRIPT, False)]
    files += [(u, f"deploy/systemd/{u}", unit_dir / u, True) for u in SELF_UNITS]
    plan: list[tuple[Path, str]] = []
    for name, source, dest, unit in files:
        new = _show(repo, current, source)
        if new is None:
            continue
        if unit:
            new = render_unit(new, repo, user)
        try:
            old: str | None = dest.read_text(encoding="utf-8")
        except FileNotFoundError:
            old = None
        if old == new:
            continue
        if old is not None:
            # Replaced only when it is exactly what an older release installed: a file changed
            # by hand (paths, ReadWritePaths) or one of a newer release (after "go back") stays.
            pristine = False
            for tag in older:
                text = _show(repo, tag, source)
                if text is not None and (render_unit(text, repo, user) if unit else text) == old:
                    pristine = True
                    break
            if not pristine:
                logger.warning("install-self: %s differs from every older release: left as it is", name)
                continue
        plan.append((dest, new))
    if not plan:
        logger.info("install-self: the updater of %s is in place", current)
        return 0
    script = next((body for dest, body in plan if dest.name == SELF_SCRIPT), None)
    if script is not None:
        trial = lib / f".{SELF_SCRIPT}.new"
        _write_root_file(trial, script)
        try:
            done = subprocess.run(  # noqa: S603  # nosec B603 - fixed arguments, no shell
                [python, "-I", str(trial), "selftest"],
                capture_output=True,
                timeout=SELFTEST_TIMEOUT,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            done = None
        trial.unlink(missing_ok=True)
        if done is None or done.returncode != 0:
            logger.error("install-self: the updater of %s failed its self test: kept the old one", current)
            return 1
    written: list[Path] = []
    try:
        for dest, body in plan:
            if dest.exists():
                shutil.copy2(dest, dest.with_name(dest.name + ".prev"))
            _write_root_file(dest, body)
            written.append(dest)
    except OSError:
        logger.exception("install-self: could not write the new files: putting the old ones back")
        for dest in written:
            prev = dest.with_name(dest.name + ".prev")
            if prev.exists():
                os.replace(prev, dest)
        return 1
    if any(dest.parent == unit_dir for dest in written):
        try:
            (reload or _daemon_reload)()
        except (OSError, subprocess.SubprocessError):
            logger.warning("install-self: systemctl daemon-reload failed")
    record = {
        "schema": SCHEMA,
        "tag": current,
        "commit": head,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "files": sorted(str(d) for d in written),
    }
    _write_root_file(lib / INSTALLED_NAME, json.dumps(record, indent=1))
    logger.info("install-self: installed the updater of %s (%d files)", current, len(written))
    return 0


def _daemon_reload() -> None:
    subprocess.run(  # noqa: S603  # nosec B603 - fixed arguments, no shell
        ["/usr/bin/systemctl", "daemon-reload"], check=True, timeout=120, capture_output=True
    )


def selftest() -> int:
    """What install-self runs on a new copy before it replaces the old one."""
    ok = (
        TAG_RE.match("eve-v1.2.3") is not None
        and _version("eve-v1.2.3") == (1, 2, 3)
        and render_unit("User=CHANGE_ME\n/opt/brain-eve", Path("/srv/x"), "u") == "User=u\n/srv/x"
    )
    return 0 if ok else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="eve-updater", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("check", help="look for new releases and write status.json")
    run.add_argument("--repo", type=Path, required=True)
    run.add_argument("--state", type=Path, required=True)
    run.add_argument("--requests", type=Path, default=None)
    run.add_argument("--signers", type=Path, default=SIGNERS)
    run.add_argument("--no-fetch", action="store_true", help="use the tags already fetched")
    act = sub.add_parser("apply", help="update or go back, when Eve asked (root, systemd)")
    act.add_argument("--repo", type=Path, required=True)
    act.add_argument("--state", type=Path, required=True)
    act.add_argument("--requests", type=Path, default=None)
    act.add_argument("--signers", type=Path, default=SIGNERS)
    act.add_argument("--private", type=Path, default=PRIVATE)
    act.add_argument("--backups", type=Path, default=BACKUPS)
    own = sub.add_parser("install-self", help="put the updater of the running release in place (root)")
    own.add_argument("--repo", type=Path, required=True)
    own.add_argument("--signers", type=Path, default=SIGNERS)
    sub.add_parser("selftest", help="sanity check of this copy (run by install-self)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stderr)
    if args.command == "selftest":
        return selftest()
    repo = args.repo.resolve()
    if args.command == "check":
        os.umask(0o022)
        return check(repo, args.state, args.requests, fetch=not args.no_fetch, signers=args.signers)
    if args.command == "install-self":
        if os.geteuid() != 0:
            logger.error("install-self runs as root (eve-updater-install.service)")
            return 2
        try:
            repo_owner = Owner.of_repo(repo)
        except (RefusedError, OSError, KeyError):
            logger.error("the checkout must belong to an ordinary account, never root")
            return 2
        with run_git_as(repo_owner):
            return install_self(repo, args.signers)
    if os.geteuid() != 0:
        logger.error("the apply step runs as root (eve-updater-apply.service)")
        return 2
    signal.signal(signal.SIGTERM, _on_sigterm)  # the unit's UMask=0077 stays (review N4)
    try:
        owner: Owner | None = Owner.of_repo(repo)
    except (RefusedError, OSError, KeyError):
        logger.error("the checkout must belong to an ordinary account, never root")
        owner = None
    compose = Compose(repo / "deploy", args.private)
    return Apply(
        repo=repo,
        state=args.state,
        requests=args.requests,
        private=args.private,
        backups=args.backups,
        signers=args.signers,
        compose=compose,
        owner=owner,
    ).main()


if __name__ == "__main__":
    sys.exit(main())
