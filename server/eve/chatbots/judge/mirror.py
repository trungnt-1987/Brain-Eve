# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A copy of what each bot's Bộ phán xử learned, kept in the Brain folder (bảng 3C, C8; like
ma_nguon-mau ``learned_mirror``).

Copying the Brain folder to another machine, or restoring a backup, keeps what a bot learned.
Neither file goes to GitHub (v0.1.32, ``github_sync.conversation_data``). The database stays the
source of truth; this writes, per bot (by its slug):

  memory/learned/bots/<slug>.json          no customer words: role profile, knobs, lessons,
                                           per-chat thresholds, the starting cases (written by
                                           the Model from the Trợ lý). Committed with the Brain.
  memory/learned/bots/<slug>.private.json  cases learned from customers' chats. Kept out of the
                                           Brain's git history (.gitignore).

A copy fills only the EMPTY parts of a bot (a bot with lessons keeps its own, and so on), once
per file content. A per-Brain state file remembers, per copy, the content last seen and last
written, so this machine writes only when its own data changed and deletes only a file it wrote
(or any, right after "Quên hết", erasing a customer or deleting the bot). Accounts are matched by
channel and the account's id on that channel, never by this machine's random ids.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import threading
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from eve.brain.git import GitError
from eve.brain.store import BrainStore
from eve.chatbots.judge.store import JudgeStore
from eve.chatbots.store import AccountView, BotView
from eve.core import hostos
from eve.core.db import utcnow

logger = logging.getLogger(__name__)

FOLDER = "memory/learned/bots"
PRIVATE_SUFFIX = ".private.json"
#: The Brain's .gitignore keeps the private copies out of git (and so out of GitHub).
PRIVATE_IGNORE = f"{FOLDER}/*{PRIVATE_SUFFIX}"
VERSION = 1
#: The background copy runs this often (and once shortly after start).
TICK_S = 600.0
FIRST_TICK_S = 90.0
#: A copy larger than this is not read (a bot holds at most 500 cases of 400 characters).
MAX_FILE_BYTES = 4 * 1024 * 1024


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canon(doc: dict[str, Any]) -> str:
    body = {k: v for k, v in doc.items() if k != "updated"}
    return json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def safe_name(slug: str) -> str:
    """A slug usable as a file name in the folder, or ""."""
    s = (slug or "").strip()
    if not s or len(s) > 120 or s.startswith(".") or ".." in s or s.endswith(".private"):
        return ""
    if any(ch in s for ch in "/\\\0:"):
        return ""
    return s


def account_key(account: AccountView) -> str:
    return f"{account.channel}:{account.external_id}" if account.external_id else ""


class JudgeMirror:
    """Export and import one Brain's judge knowledge, per bot."""

    def __init__(
        self,
        store: JudgeStore,
        brain: BrainStore,
        state_path: Path,
        bots: Callable[[], list[BotView]],
        accounts: Callable[[], list[AccountView]],
    ) -> None:
        self.store = store
        self.brain = brain
        self.state_path = state_path
        self._bots = bots
        self._accounts = accounts
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ state
    def _load_state(self) -> dict[str, dict[str, str]]:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        files = data.get("files") if isinstance(data, dict) else None
        return files if isinstance(files, dict) else {}

    def _save_state(self, files: dict[str, dict[str, str]]) -> None:
        text = json.dumps({"version": VERSION, "files": files}, sort_keys=True, indent=1) + "\n"
        try:
            if self.state_path.is_file() and self.state_path.read_bytes() == text.encode():
                return  # the look every 10 minutes mostly finds nothing new
            _atomic(self.state_path, text)
        except OSError:
            logger.warning("judge mirror state not saved", exc_info=True)

    # ------------------------------------------------------------------ files
    def _paths(self, name: str) -> tuple[str, str]:
        return f"{FOLDER}/{name}.json", f"{FOLDER}/{name}{PRIVATE_SUFFIX}"

    def _full(self, rel: str) -> Path | None:
        """The file inside the Brain, or None when a link or anything odd is in the way."""
        root = self.brain.root
        full = root / rel
        for parent in [full, *full.parents]:
            if parent == root:
                break
            if parent.is_symlink():
                return None
        if not full.resolve().is_relative_to(root.resolve()):
            return None
        return full

    def _file_sha(self, rel: str) -> str | None:
        full = self._full(rel)
        if full is None or not full.is_file():
            return None
        try:
            return _sha(full.read_bytes())
        except OSError:
            return None

    def _read(self, rel: str) -> dict[str, Any] | None:
        full = self._full(rel)
        if full is None or not full.is_file():
            return None
        try:
            if full.stat().st_size > MAX_FILE_BYTES:
                return None
            doc = json.loads(full.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(doc, dict) or not isinstance(doc.get("version"), int):
            return None
        return doc if doc["version"] <= VERSION else None

    def _put(self, rel: str, text: str | None, private: bool) -> bool:
        """Write (or delete, ``text`` None) one copy; the public one is committed."""
        full = self._full(rel)
        if full is None:
            return False
        with self.brain.lock:
            try:
                if text is None:
                    full.unlink(missing_ok=True)
                else:
                    _atomic(full, text)
            except OSError:
                logger.warning("judge mirror %s not written", rel, exc_info=True)
                return False
            if not private:
                self._commit(rel)
        return True

    def _commit(self, rel: str) -> None:
        """Record the public copy in the Brain's history (a copy that arrived from elsewhere
        too); an untracked file that is gone needs nothing."""
        if not self.brain.is_git():
            return
        repo = self.brain.repo
        try:
            full = self._full(rel)
            if (full is None or not full.exists()) and not repo.run("ls-files", "--", rel).strip():
                return
            repo.commit_paths([rel], f"eve: chatbot judge copy {rel}")
        except GitError:
            logger.warning("judge copy %s not committed", rel, exc_info=True)

    def _write_or_delete(
        self,
        files: dict[str, dict[str, str]],
        rel: str,
        doc: dict[str, Any] | None,
        *,
        force: bool,
        private: bool,
    ) -> str:
        rec = dict(files.get(rel) or {})
        sha = self._file_sha(rel)
        if doc is None:
            if sha is not None and (force or rec.get("wrote") == sha):
                if not self._put(rel, None, private):
                    return ""
                files.pop(rel, None)
                return "deleted"
            if sha is None:
                files.pop(rel, None)
            return ""
        canon = _canon(doc)
        local = _sha(canon.encode("utf-8"))
        if sha is not None and rec.get("local") == local:
            return ""
        if sha is not None:
            current = self._read(rel)
            if current is not None and _canon(current) == canon:
                files[rel] = {**rec, "local": local, "seen": sha, "wrote": sha}
                if not private:
                    with self.brain.lock:
                        self._commit(rel)
                return ""
        text = json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
        if not self._put(rel, text, private):
            return ""
        new = _sha(text.encode("utf-8"))
        files[rel] = {**rec, "local": local, "seen": new, "wrote": new}
        return "wrote"

    # ------------------------------------------------------------------ one bot
    def _docs(
        self, bot: BotView, keys: dict[str, str]
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        pub, private = self.store.knowledge(bot.id)

        def out(row: dict[str, Any]) -> dict[str, Any]:
            row = dict(row)
            row["account"] = keys.get(row.pop("account_id", ""), "")
            return row

        pub["threshold_offsets"] = [out(x) for x in pub["threshold_offsets"]]
        pub["threshold_offsets"] = [x for x in pub["threshold_offsets"] if x["account"]]
        head = {"slug": bot.slug, "name": bot.name, "agent_slug": bot.agent_slug}
        now = utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        has_pub = any(pub[k] for k in pub)
        pub_doc = {"version": VERSION, "kind": "bot", "bot": head, "updated": now, **pub}
        priv_doc = {
            "version": VERSION, "kind": "bot-private", "bot": {"slug": bot.slug},
            "updated": now, "cases": [out(x) for x in private],
        }  # fmt: skip
        return (pub_doc if has_pub else None), (priv_doc if private else None)

    def _process(
        self,
        files: dict[str, dict[str, str]],
        bot: BotView,
        name: str,
        *,
        force: bool,
        report: dict[str, int],
    ) -> None:
        accounts = self._accounts()
        keys = {a.id: account_key(a) for a in accounts if account_key(a)}
        local = {v: k for k, v in keys.items()}
        pub_rel, priv_rel = self._paths(name)
        fresh: list[tuple[str, str]] = []
        docs: dict[str, dict[str, Any] | None] = {pub_rel: None, priv_rel: None}
        for rel in (pub_rel, priv_rel):
            sha = self._file_sha(rel)
            if sha is None or sha == (files.get(rel) or {}).get("seen"):
                continue
            docs[rel] = self._read(rel)
            fresh.append((rel, sha))
        if fresh:
            pub = docs[pub_rel] if (docs[pub_rel] or {}).get("kind") == "bot" else {}
            priv = docs[priv_rel] if (docs[priv_rel] or {}).get("kind") == "bot-private" else {}
            try:
                counts = self.store.import_knowledge(
                    bot.id,
                    pub or {},
                    list((priv or {}).get("cases") or []),
                    lambda key: local.get(str(key or ""), ""),
                )
            except Exception:  # one bad copy must not stop the other bots
                logger.warning("judge copy of %s not imported", name, exc_info=True)
                return
            for rel, sha in fresh:
                files[rel] = {**(files.get(rel) or {}), "seen": sha, "imported": sha}
            n = sum(counts.values())
            if n:
                report["imported"] = report.get("imported", 0) + n
        pub_doc, priv_doc = self._docs(bot, keys)
        for rel, doc, private in ((pub_rel, pub_doc, False), (priv_rel, priv_doc, True)):
            done = self._write_or_delete(files, rel, doc, force=force, private=private)
            if done:
                report[done] = report.get(done, 0) + 1

    # ------------------------------------------------------------------ public
    def _listed(self) -> set[str]:
        folder = self._full(FOLDER)
        if folder is None or not folder.is_dir():
            return set()
        out = set()
        for entry in os.listdir(folder):
            if entry.endswith(PRIVATE_SUFFIX):
                stem = entry[: -len(PRIVATE_SUFFIX)]
            elif entry.endswith(".json"):
                stem = entry[:-5]
            else:
                continue
            if safe_name(stem):
                out.add(stem)
        return out

    def sync_all(self) -> dict[str, int]:
        """Import then export every bot of the Brain; a copy this machine wrote for a bot that
        is gone is deleted. Cheap when nothing changed."""
        report: dict[str, int] = {}
        with self._lock:
            files = self._load_state()
            bots = {safe_name(b.slug): b for b in self._bots() if safe_name(b.slug)}
            names = set(bots) | self._listed()
            for rel in files:
                if rel.startswith(FOLDER + "/"):
                    stem = rel[len(FOLDER) + 1 :]
                    stem = stem.removesuffix(PRIVATE_SUFFIX).removesuffix(".json")
                    if safe_name(stem):
                        names.add(stem)
            for name in sorted(names):
                bot = bots.get(name)
                if bot is not None:
                    self._process(files, bot, name, force=False, report=report)
                    continue
                for rel, private in zip(self._paths(name), (False, True), strict=True):
                    if self._write_or_delete(files, rel, None, force=False, private=private):
                        report["deleted"] = report.get("deleted", 0) + 1
            self._save_state(files)
        return report

    def sync_bots(self, bot_ids: Iterable[str] | None = None, *, force: bool = False) -> None:
        """Bring these bots' copies (all, when None) in line now: right after a bot is made
        (its copy comes in before it learns anything), or after data was erased (``force``: the
        erased words leave the Brain folder at once, even from a copy another machine wrote)."""
        wanted = set(bot_ids) if bot_ids is not None else None
        report: dict[str, int] = {}
        with self._lock:
            files = self._load_state()
            for bot in self._bots():
                name = safe_name(bot.slug)
                if name and (wanted is None or bot.id in wanted):
                    self._process(files, bot, name, force=force, report=report)
            self._save_state(files)

    def remove(self, slug: str) -> int:
        """The bot was deleted: its two copies go."""
        name = safe_name(slug)
        if not name:
            return 0
        n = 0
        with self._lock:
            files = self._load_state()
            for rel, private in zip(self._paths(name), (False, True), strict=True):
                if self._write_or_delete(files, rel, None, force=True, private=private):
                    n += 1
            self._save_state(files)
        return n


def _atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        hostos.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
