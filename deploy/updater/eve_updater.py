#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Eve updater, host side (M9 PR11a, round 13; ADR 0013).

Runs on the host under systemd, as the account that owns the Eve checkout, never inside a
container and never with Docker's socket handed to Eve. This version only *checks*:

1. waits until at least :data:`CHECK_COOLDOWN` seconds passed since the last fetch, whoever
   asks and however often (security review PR11a, M2);
2. takes the "check again" requests Eve left in the request folder (untrusted input: only a
   small regular file with the expected shape counts; every other ``check-*.json`` entry is
   removed, or set aside when it is a folder, so the path unit does not start again);
3. ``git fetch`` of the ``eve`` branch and the ``eve-v*`` tags only, with the git access the
   host already has; a release tag that moved upstream is refused and reported;
4. keeps the stable release tags ``eve-vX.Y.Z`` on the ``eve`` branch where each one follows
   the previous release and its own ``CHANGELOG.md`` has its ``## [X.Y.Z]`` section (a tag put
   on an old commit is rejected and reported, review M1);
5. reads each tag's ``CHANGELOG.md`` (``git show``, nothing is checked out) and writes the
   summary to ``status.json`` in the state folder, which Eve mounts read-only.

Only fixed error codes reach ``status.json``: git's own messages can hold a URL with a token.
Standard library only; run it with ``python3 -I``.

    python3 -I eve_updater.py check --repo /opt/brain-eve \\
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
import re
import secrets
import stat
import subprocess  # nosec B404 - runs git with fixed arguments, never a shell
import sys
import tempfile
import time
import unicodedata
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

UPDATER_VERSION = "2"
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
MAX_RELEASES = 30
#: Release tags looked at, newest first; more than this on the branch is not a real history.
MAX_CANDIDATES = 2 * MAX_RELEASES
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

logger = logging.getLogger("eve-updater")


class GitError(Exception):
    """A git command failed; the message holds no output of git. ``moved_tag``: git refused to
    move a release tag that changed upstream."""

    def __init__(self, message: str, *, moved_tag: bool = False) -> None:
        super().__init__(message)
        self.moved_tag = moved_tag


# ------------------------------------------------------------------------------ git
_SSH_CONFIGURED: dict[str, bool] = {}


def _env(repo: Path) -> dict[str, str]:
    """git without prompts. ssh gets ``BatchMode`` only when the owner set no ssh command of
    their own (``core.sshCommand``, for example a deploy key): theirs wins (review N4)."""
    env = dict(os.environ)
    env.update({"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "/bin/false", "LC_ALL": "C"})
    key = str(repo)
    if key not in _SSH_CONFIGURED:
        try:
            probe = subprocess.run(  # noqa: S603  # nosec B603 B607 - fixed git arguments
                ["git", "-C", key, "config", "--get", "core.sshCommand"],  # noqa: S607
                capture_output=True,
                timeout=GIT_TIMEOUT,
                env=env,
                check=False,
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
    env = _env(repo)
    try:
        done = subprocess.run(  # noqa: S603  # nosec B603 B607 - fixed git arguments, no shell
            ["git", "-C", str(repo), *args],  # noqa: S607 - git from PATH, as the operator runs it
            capture_output=True,
            timeout=timeout,
            env=env,
            check=False,
        )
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
    env_args = ("merge-base", "--is-ancestor", older, newer)
    try:
        subprocess.run(  # noqa: S603  # nosec B603 B607 - fixed git arguments, no shell
            ["git", "-C", str(repo), *env_args],  # noqa: S607 - git from PATH
            capture_output=True,
            timeout=GIT_TIMEOUT,
            check=True,
            env=_env(repo),
        )
    except subprocess.CalledProcessError:
        return False
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitError("git merge-base did not finish") from exc
    return True


# ------------------------------------------------------------------------------ requests
def take_requests(folder: Path) -> list[str]:
    """Remove every request entry and return the ids of the valid ones.

    Eve writes these files, so a broken Eve could write anything: a link (not followed), a
    pipe (not opened for blocking reads), a folder, a huge file, bad JSON, a name that the path
    unit's ``check-*.json`` matches but Eve never writes. Only a regular file of at most 4 KB,
    named and shaped like Eve's requests, counts. Every ``check-*.json`` entry goes away (a
    folder is renamed aside, never opened), so the path unit stops seeing it. One entry that
    cannot be handled never stops the others or the check (security review PR11a, M2). Work
    goes through a handle on the folder, so a renamed or swapped folder is not followed.
    """
    taken: list[str] = []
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
                if fnmatch.fnmatchcase(name, REQUEST_GLOB):
                    ident = _take(dir_fd, name)
                    if ident is not None:
                        taken.append(ident)
                elif name.startswith(".check-") and name.endswith(".tmp"):
                    _drop_stale(dir_fd, name)
            except OSError as exc:
                logger.warning("request %r not handled: %s", name[:80], exc.strerror)
    finally:
        os.close(dir_fd)
    return taken


def _take(dir_fd: int, name: str) -> str | None:
    ident = _read_request(dir_fd, name) if REQUEST_RE.fullmatch(name) else None
    try:
        os.unlink(name, dir_fd=dir_fd)
    except FileNotFoundError:
        pass
    except (IsADirectoryError, PermissionError):
        # A folder (Linux unlink gives EISDIR): renamed aside, not deleted, it could hold
        # anything. The dot name keeps it out of the path unit's sight.
        _set_aside(dir_fd, name)
        return None
    if ident is None:
        logger.warning("request %r ignored: not a valid check request", name[:80])
    return ident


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


def _read_request(dir_fd: int, name: str) -> str | None:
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
    if not isinstance(body, dict) or body.get("schema") != 1 or body.get("action") != "check":
        return None
    ident = body.get("id")
    if not isinstance(ident, str) or not ID_RE.fullmatch(ident):
        return None
    if name != f"check-{ident}.json":
        return None
    return ident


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
    assert match is not None  # noqa: S101 - callers filter by TAG_RE first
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


def collect(repo: Path, host_commit: str | None) -> tuple[list[dict[str, Any]], str | None]:
    """Stable releases on the ``eve`` branch, newest first, with their notes, and what went
    wrong with them (``tag_rejected``, ``changelog_unreadable``) or ``None``.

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
    return kept[:MAX_RELEASES], problem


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
    """Whole file or nothing: write a temporary file, then rename it over ``status.json``."""
    body = fit(status)
    fd, temp = tempfile.mkstemp(prefix=".status-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(body)
            handle.flush()
            os.fchmod(handle.fileno(), 0o644)
            os.fsync(handle.fileno())
        os.replace(temp, folder / STATUS_NAME)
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
                releases, problem = collect(repo, host_commit)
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


def main(argv: Sequence[str] | None = None) -> int:
    here = Path(__file__).resolve()
    parser = argparse.ArgumentParser(prog="eve-updater", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("check", help="look for new releases and write status.json")
    run.add_argument("--repo", type=Path, default=here.parents[2])
    run.add_argument("--state", type=Path, required=True)
    run.add_argument("--requests", type=Path, default=None)
    run.add_argument("--no-fetch", action="store_true", help="use the tags already fetched")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stderr)
    os.umask(0o022)
    return check(args.repo.resolve(), args.state, args.requests, fetch=not args.no_fetch)


if __name__ == "__main__":
    sys.exit(main())
