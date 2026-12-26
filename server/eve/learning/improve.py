# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``eve_improve``: Eve improves itself when the owner asks (v0.0.3 Đợt 5, H18, H19).

As in ma_nguon-mau's improvement tool, the owner says in a chat "sửa trợ lý X cho …", "thêm vào
kỹ năng Y …" or "quy trình Z nên …" and Eve writes the file right away, on a Model with tools:

* ``status``: what can be changed here (folders, the assistant's own file), recent changes,
  the running and newest version;
* ``save {path, content | edits, reason}``: write ONE Markdown file of the Brain under
  ``agents/``, ``skills/``, ``workflows/``, ``loops/`` or ``memory/``. Every change is one git
  commit and gets a short number ``#N``; the chat shows "Hoàn tác" under the answer;
* ``undo {id}``: put change ``#N`` back (a file it created is removed); the undo is a change too;
* ``history``: recent changes;
* ``report {title, body}``: a link that opens a prefilled issue on Eve's repository (H19).
  Nothing is sent: the person reads it and presses Submit;
* ``update``: read only, says whether a newer version exists and points to Cài đặt > Cập nhật.
  Eve never updates itself.

Who may change files: only a turn the owner started in their own chat (H18). Scheduled work,
Auto, an assistant running alone and a team step get a proposal in "Chờ duyệt"
instead (the improvement sandbox, decision 19/11) and must say so; a customer chatbot never
gets the tool. A team step can only read the status and propose (v0.1.15: before, it was refused
at once, so a Team could not ask for a change even with the leader's approval). A chat that read
third-party content asks the owner for each call (``guard_tainted``), and what it saves is marked
untrusted. Secrets are refused. The
``untrusted``/``created_by`` marks of a file cannot be set or cleared by a change.
"""

from __future__ import annotations

import asyncio
import difflib
import hashlib
import json
import logging
import os
import re
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import yaml

from eve.brain.logs import is_log
from eve.brain.notes import load_yaml, parse_note, render_note, split_frontmatter
from eve.brain.store import BrainStore, InvalidPathError, normalize_path
from eve.core import hostos
from eve.core.errors import EveError
from eve.learning.memory_index import OLD_KINDS, OWNER_KINDS
from eve.learning.safety import secret_findings
from eve.mcp.types import Level, Receipt, Tool, ToolContext, ToolError
from eve.projects.scope import ALL_PROJECTS, ScopeOf

logger = logging.getLogger("eve.learning.improve")

TOOL_NAME = "eve_improve"
OPS = ("status", "save", "undo", "history", "report", "update")
#: Ops that change nothing: any caller that has the tool may run them.
READ_OPS = frozenset({"status", "history", "report", "update"})
#: Callers that never get the tool (a customer chatbot).
REFUSED_ACTORS = ("chatbot:",)
#: A team step may read the status and PROPOSE a change (``save`` only ever becomes a proposal in
#: "Tự học > Chờ duyệt", the owner decides); it never writes, undoes or reports (v0.1.15).
TEAM_ACTOR = "team:"
TEAM_OPS = frozenset({"status", "save"})
#: Actors with a colon that still speak for the owner: their own channel (Telegram, Zalo).
OWNER_PREFIXES = ("channel:",)
#: Work the owner set up runs with the owner's word (ma_nguon-mau OWNER_SCHEDULED).
OWNER_SCHEDULED = ("job:",)
#: Folders an improvement may write (ma_nguon-mau: agents, skills, workflows, loops, memory).
AREAS = {
    "agents": "agent",
    "skills": "skill",
    "workflows": "workflow",
    "loops": "loop",
    "memory": "memory",
}
#: Folders the improvement sandbox accepts, for proposals from callers that may not write.
PROPOSAL_AREAS = ("memory", "skills", "agents", "workflows")
#: Marks a change never sets or clears (brain tools, security review 2A, H2).
KEPT_KEYS = ("untrusted", "created_by")
#: Per folder, marks only the owner sets: a loop is switched on by the owner after reading it
#: (as ``eve_loop_save`` saves loops off), never by an edit (security review 5F, #1).
KEPT_BY_AREA = {"loop": {"enabled": False}}
MAX_CHARS = 200_000
DIFF_LINES = 60
HISTORY_KEEP = 300
SKILL_DESC_MAX = 1024
#: GitHub answers 414 a little above 8 KB of URL; keep room for the browser.
REPORT_URL_MAX = 7500
REPORT_CUT = "\n\n_(... cắt bớt cho vừa đường link, chi tiết xin hỏi thêm)_"
_REPO = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")
ACTOR = "eve-improve"

REFUSE_TEXT = (
    "Chỉ sửa ngay khi CHỦ yêu cầu trong chat của chủ. Lượt này không phải (việc chạy nền, Auto, "
    "trợ lý tự chạy), nên thay đổi được gửi thành đề xuất trong Tự học > Chờ duyệt."
)


class ImproveError(EveError):
    """A change that cannot be made; the text goes back to the Model."""


@dataclass
class Wiring:
    """What the tool reaches besides the Brain (all optional in tests)."""

    #: The improvement sandbox (proposals for callers that may not write, H18).
    proposals: Any = None
    #: () -> (running version, newest known version or "", newer exists).
    versions: Callable[[], tuple[str, str, bool]] | None = None
    #: ``owner/repo`` that "report" opens an issue on (``EVE_REPORT_REPO``).
    repo: str = ""
    #: What the caller may see: a chat in a project writes no memory other projects read (H5).
    scope: ScopeOf | None = None


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _str(args: dict[str, Any], key: str, limit: int = MAX_CHARS) -> str:
    value = args.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ToolError(f"{key} must be text")
    return value[:limit]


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


def resolve(path: str) -> tuple[str, str]:
    """(vault path, kind) of a file an improvement may write; raises :class:`ImproveError`."""
    raw = str(path or "").strip().replace("\\", "/").lstrip("/")
    if not raw:
        raise ImproveError("path is required, e.g. agents/tro-ly.md")
    try:
        # any text file of those folders, as in ma_nguon-mau (5F keep/remove table, F6)
        rel = normalize_path(raw, notes_only=False)
    except InvalidPathError as exc:
        raise ImproveError(f"{raw}: {exc.message}") from exc
    parts = rel.split("/")
    kind = AREAS.get(parts[0])
    if kind is None or len(parts) < 2:
        raise ImproveError(
            f"{rel} is outside what an improvement may change (agents/, skills/, workflows/, "
            "loops/, memory/). Notes go through the note tools, settings through their screens."
        )
    if is_log(rel):
        # Eve's own logs hold the work of every project; an edit that needs the old text
        # would also tell what is in them (H5).
        raise ImproveError(f"{rel} is a log Eve writes by itself; it is never changed")
    if kind == "skill" and len(parts) < 3:
        raise ImproveError("a skill lives in a folder: skills/<slug>/SKILL.md")
    return rel, kind


def apply_edits(text: str, edits: Any) -> str:
    """Replace each ``old`` (found exactly once) by ``new``, in order."""
    if not isinstance(edits, list) or not edits:
        raise ImproveError("edits must be a list of {old, new}")
    out = text
    for i, item in enumerate(edits[:50], 1):
        if not isinstance(item, dict):
            raise ImproveError(f"edit {i} must be {{old, new}}")
        old, new = item.get("old"), item.get("new")
        if not isinstance(old, str) or not old or not isinstance(new, str):
            raise ImproveError(f"edit {i}: old (not empty) and new must be text")
        count = out.count(old)
        if count != 1:
            raise ImproveError(
                f"edit {i}: the old text appears {count} times; it must appear exactly once"
            )
        out = out.replace(old, new, 1)
    return out


def validate(kind: str, rel: str, text: str) -> str:
    """Empty string when the new text keeps the file usable, else why not."""
    if not text.strip():
        return "the new text is empty; to drop a change use op=undo"
    if len(text) > MAX_CHARS:
        return f"the file would be longer than {MAX_CHARS} characters"
    if rel.lower().endswith(".md") and text.startswith("---"):
        end = text.find("\n---", 3)
        if end < 0:
            return "the frontmatter is not closed with ---"
        try:
            data = load_yaml(text[3:end])
        except yaml.YAMLError:
            return "the frontmatter is not valid YAML"
        if data is not None and not isinstance(data, dict):
            return "the frontmatter must be key: value lines"
    if kind == "skill" and rel.endswith("/SKILL.md"):
        front, _ = split_frontmatter(text)
        name = str(front.get("name") or "").strip()
        desc = str(front.get("description") or "").strip()
        if not name or not desc:
            return "SKILL.md needs name and description in its frontmatter"
        if len(desc) > SKILL_DESC_MAX:
            return (
                f"the skill description is {len(desc)} characters, at most {SKILL_DESC_MAX} "
                "(Eve only reads that much to find a skill)"
            )
    found = secret_findings(text)
    if found:
        return "the text looks like it holds a secret (" + ", ".join(found) + "); never store one"
    return ""


def keep_marks(old: str | None, new: str, *, untrusted: bool, kind: str = "") -> str:
    """``new`` with the protected marks of ``old`` (and ``untrusted`` when the chat is tainted).

    Marks of :data:`KEPT_BY_AREA` keep their old value, or take the safe default on a new file."""
    front, body = split_frontmatter(new)
    old_front = split_frontmatter(old)[0] if old else {}
    wanted = dict(front)
    for key in KEPT_KEYS:
        if key in old_front:
            wanted[key] = old_front[key]
        else:
            wanted.pop(key, None)
    for key, default in KEPT_BY_AREA.get(kind, {}).items():
        if key in old_front:
            wanted[key] = old_front[key]
        elif old is None or key in wanted:
            wanted[key] = default
    if untrusted:
        wanted["untrusted"] = True
    return new if wanted == front else render_note(wanted, body)


def diff_text(rel: str, old: str, new: str) -> tuple[int, int, str]:
    lines = list(
        difflib.unified_diff(
            old.splitlines(), new.splitlines(), f"a/{rel}", f"b/{rel}", lineterm="", n=1
        )
    )
    added = sum(1 for x in lines if x.startswith("+") and not x.startswith("+++"))
    removed = sum(1 for x in lines if x.startswith("-") and not x.startswith("---"))
    shown = lines[:DIFF_LINES]
    if len(lines) > DIFF_LINES:
        shown.append(f"… (+{len(lines) - DIFF_LINES} dòng)")
    return added, removed, "\n".join(shown)


def report_url(repo: str, title: str, body: str, version: str = "") -> str:
    """A link that opens a new issue on ``repo`` with title and body filled in; nothing is sent."""
    if not _REPO.match(repo or ""):
        raise ImproveError("no repository to report to (EVE_REPORT_REPO)")
    title = " ".join(str(title or "").split())[:200]
    if not title:
        raise ImproveError("title is required: one line saying what the bug or proposal is")
    body = str(body or "").strip()
    found = secret_findings(f"{title}\n{body}")
    if found:
        raise ImproveError("the report looks like it holds a secret; leave it out of the report")
    if version:
        body += f"\n\n---\nEve v{version}"
    base = f"https://github.com/{repo}/issues/new?title={quote(title, safe='')}&body="
    room = REPORT_URL_MAX - len(base)
    if len(quote(body, safe="")) <= room:
        return base + quote(body, safe="")
    lo, hi = 0, len(body)
    while lo < hi:  # the longest start whose encoded form fits beside the cut note
        mid = (lo + hi + 1) // 2
        if len(quote(body[:mid] + REPORT_CUT, safe="")) <= room:
            lo = mid
        else:
            hi = mid - 1
    return base + quote(body[:lo].rstrip() + REPORT_CUT, safe="")


class Improvements:
    """Changes made by ``eve_improve`` in one Brain, numbered ``#N`` (ledger outside the vault)."""

    def __init__(self, brain: BrainStore, ledger: Path, wiring: Wiring | None = None) -> None:
        self.brain = brain
        self.ledger = ledger
        self.wiring = wiring or Wiring()
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ ledger
    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.ledger.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"next": 1, "changes": []}
        if not isinstance(data, dict) or not isinstance(data.get("changes"), list):
            return {"next": 1, "changes": []}
        return data

    def _store(self, data: dict[str, Any]) -> None:
        data["changes"] = data["changes"][-HISTORY_KEEP:]
        _atomic(self.ledger, json.dumps(data, ensure_ascii=False, indent=1))

    def _append(self, data: dict[str, Any], entry: dict[str, Any]) -> dict[str, Any]:
        entry["id"] = int(data.get("next") or 1)
        data["next"] = entry["id"] + 1
        data["changes"].append(entry)
        return entry

    def history(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._lock:
            changes = list(self._load()["changes"])
        return list(reversed(changes))[: max(1, min(int(limit), 50))]

    def get(self, change_id: int) -> dict[str, Any] | None:
        with self._lock:
            return next((c for c in self._load()["changes"] if c.get("id") == change_id), None)

    # ------------------------------------------------------------------ files
    def _current(self, rel: str) -> str | None:
        try:
            # the store's own check: no symlinked folder leads outside the vault
            _, full = self.brain._file(rel, notes_only=False)
        except InvalidPathError as exc:
            raise ImproveError(f"{rel}: {exc.message}") from exc
        if full.is_symlink() or not full.is_file():
            return None
        return full.read_text(encoding="utf-8", errors="replace")

    def compose(
        self, rel: str, kind: str, content: Any, edits: Any, *, untrusted: bool
    ) -> tuple[str | None, str]:
        """(current text or None, checked new text) of a change to ``rel``."""
        if content is not None and not isinstance(content, str):
            raise ImproveError("content must be text")
        if (content is None) == (not edits):
            raise ImproveError("pass content (the whole file) OR edits ([{old, new}]), not both")
        old = self._current(rel)
        if edits:
            if old is None:
                raise ImproveError(f"{rel} does not exist; pass content to create it")
            new = apply_edits(old, edits)
        else:
            new = str(content)
        if rel.lower().endswith(".md"):
            new = keep_marks(old, new, untrusted=untrusted, kind=kind)
        why = validate(kind, rel, new)
        if why:
            raise ImproveError(why)
        return old, new

    def save(
        self,
        path: str,
        *,
        content: Any,
        edits: Any,
        reason: str,
        actor: str,
        untrusted: bool = False,
        project: str | None = None,
    ) -> dict[str, Any]:
        """``project``: where the change was asked for (empty: outside every project, None: not
        known), so that its reason is told to that project only (H5)."""
        rel, kind = resolve(path)
        with self._lock:
            old, new = self.compose(rel, kind, content, edits, untrusted=untrusted)
            if old is not None and new == old:
                return {"unchanged": True, "path": rel}
            note = " ".join(reason.split())[:300]
            commit = self.brain.apply(
                {rel: new},
                message=f"eve_improve: {rel}" + (f" ({note[:80]})" if note else ""),
                notes_only=False,
            )
            if commit is None:
                return {"unchanged": True, "path": rel}
            added, removed, diff = diff_text(rel, old or "", new)
            data = self._load()
            entry = self._append(
                data,
                {
                    "at": _now(),
                    "path": rel,
                    "kind": kind,
                    "created": old is None,
                    "commit": commit,
                    "after": _sha(new),
                    "reason": note,
                    "actor": actor[:120],
                    "project": project,
                    "added": added,
                    "removed": removed,
                    "undo_of": None,
                    "undone_by": None,
                },
            )
            self._store(data)
        return dict(entry, diff=diff)

    def undo(self, change_id: Any, *, actor: str, force: bool = False) -> dict[str, Any]:
        """Take back change ``#N``. Refused when the file changed since (someone edited it
        after Eve), unless ``force``: an undo never silently throws away later edits."""
        try:
            cid = int(str(change_id).strip().lstrip("#"))
        except (TypeError, ValueError) as exc:
            raise ImproveError("id must be the number of a change (see op=history)") from exc
        with self._lock:
            data = self._load()
            change = next((c for c in data["changes"] if c.get("id") == cid), None)
            if change is None:
                raise ImproveError(f"there is no change #{cid}")
            if change.get("undone_by"):
                raise ImproveError(f"change #{cid} was already undone by #{change['undone_by']}")
            rel, kind = resolve(str(change.get("path") or ""))
            current = self._current(rel)
            restored: str | None
            if change.get("created"):
                restored = None
            else:
                parent = self.brain.repo.parent(str(change.get("commit") or ""))
                restored = (
                    self.brain.repo.show_file(parent, rel, max_bytes=4 * MAX_CHARS)
                    if parent
                    else None
                )
                if restored is None:
                    raise ImproveError(f"the text from before change #{cid} is not in the history")
            if current == restored:
                raise ImproveError(f"{rel} is already as it was before change #{cid}")
            drifted = current is not None and _sha(current) != change.get("after")
            if drifted and not force:
                raise ImproveError(
                    f"{rel} was edited after change #{cid}; undoing it would throw those edits "
                    "away. Tell the user and undo only if they ask again (force=true)."
                )
            commit = self.brain.apply(
                {rel: restored}, message=f"eve_improve: undo #{cid} {rel}", notes_only=False
            )
            added, removed, diff = diff_text(rel, current or "", restored or "")
            entry = self._append(
                data,
                {
                    "at": _now(),
                    "path": rel,
                    "kind": kind,
                    "created": current is None,
                    "commit": commit,
                    "after": _sha(restored) if restored is not None else "",
                    "reason": f"undo #{cid}",
                    "actor": actor[:120],
                    "added": added,
                    "removed": removed,
                    "undo_of": cid,
                    "undone_by": None,
                    "removed_file": restored is None,
                },
            )
            change["undone_by"] = entry["id"]
            self._store(data)
        out = dict(entry, diff=diff)
        if drifted:
            out["note"] = (
                "Tệp đã được sửa thêm sau thay đổi đó; bản trước khi hoàn tác được giữ trong "
                f"lịch sử (hoàn tác #{entry['id']} để lấy lại)."
            )
        return out


def _when(value: Any) -> str:
    try:
        return datetime.fromisoformat(str(value)).strftime("%d/%m %H:%M")
    except ValueError:
        return "?"


def line(change: dict[str, Any], *, reason: bool = True) -> str:
    """One change as a line of text. ``reason``: whether the caller may read why."""
    tail = []
    if change.get("undo_of"):
        tail.append(f"hoàn tác #{change['undo_of']}")
    elif change.get("created"):
        tail.append("tạo mới")
    if change.get("undone_by"):
        tail.append(f"đã hoàn tác bởi #{change['undone_by']}")
    if reason and change.get("reason") and not change.get("undo_of"):
        tail.append(str(change["reason"]))
    head = (
        f"#{change.get('id')} {_when(change.get('at'))} {change.get('path')} "
        f"(+{change.get('added', 0)}/-{change.get('removed', 0)})"
    )
    return head + (" · " + " · ".join(tail) if tail else "")


def owner_turn(ctx: ToolContext) -> bool:
    """A turn the owner started: their web chat or their own channel (H18), or work the owner
    scheduled (a reminder or a scheduled job, ``job:`` turns), as in ma_nguon-mau (5F table,
    F6). Auto, loops, workflows and assistants running alone are nobody, never the owner."""
    actor = ctx.actor or ""
    if (ctx.conversation_id or "").startswith(OWNER_SCHEDULED):
        return True
    if ctx.user_id is None or actor in ("", "eve"):
        return False
    return ":" not in actor or actor.startswith(OWNER_PREFIXES)


class ImproveTool:
    """The operations behind ``eve_improve``."""

    def __init__(self, changes: Improvements) -> None:
        self.changes = changes

    @property
    def wiring(self) -> Wiring:
        return self.changes.wiring

    def run(self, args: dict[str, Any], ctx: ToolContext) -> str | Receipt:
        op = str(args.get("op") or "status").strip().lower()
        if op not in OPS:
            raise ToolError(f"op must be one of {', '.join(OPS)}")
        actor = ctx.actor or ""
        if actor.startswith(REFUSED_ACTORS):
            raise ToolError("a chatbot cannot change Eve")
        if actor.startswith(TEAM_ACTOR) and op not in TEAM_OPS:
            raise ToolError("a team step can only propose a change (op=save) or read the status")
        try:
            if op in READ_OPS:
                return str(getattr(self, f"_op_{op}")(args, ctx))
            if not owner_turn(ctx):
                if op == "save":
                    return self._propose(args, ctx)
                return REFUSE_TEXT
            result: str | Receipt = getattr(self, f"_op_{op}")(args, ctx)
            return result
        except ImproveError as exc:
            raise ToolError(exc.message) from exc

    # ------------------------------------------------------------------ read ops
    def _lines(self, limit: int, ctx: ToolContext) -> list[str]:
        """The latest changes. A chat in a project reads why a change was made only when it was
        made in that project; number, time and file stay, to undo it (H5)."""
        view = ALL_PROJECTS if self.wiring.scope is None else self.wiring.scope(ctx)
        return [
            line(c, reason=view.shares(c.get("project") or None))
            for c in self.changes.history(limit)
        ]

    def _op_status(self, args: dict[str, Any], ctx: ToolContext) -> str:
        lines = [
            "Sửa được (op=save, mỗi thay đổi một mã #N, hoàn tác bằng op=undo): "
            "agents/<slug>.md (trợ lý), skills/<slug>/SKILL.md (kỹ năng), workflows/<slug>.md "
            "(quy trình), loops/<slug>.md (việc lặp), memory/... (ghi nhớ; ghi nhớ thường thì "
            "dùng eve_memory), kể cả tệp kèm (scripts của kỹ năng).",
        ]
        if not owner_turn(ctx):
            lines.append(
                "Lượt này không do chủ yêu cầu trực tiếp: op=save chỉ tạo đề xuất chờ duyệt."
            )
        recent = self._lines(5, ctx)
        if recent:
            lines.append("Thay đổi gần đây:")
            lines += ["  " + text for text in recent]
        if self.wiring.versions is not None:
            current, latest, newer = self.wiring.versions()
            lines.append(
                f"Phiên bản: đang chạy v{current or '?'}"
                + (f", mới nhất v{latest}" if latest else "")
                + (" (có bản mới)" if newer else "")
            )
        if self.wiring.repo:
            lines.append(
                f"Mã nguồn Eve ({self.wiring.repo}) không sửa được từ đây: lỗi hay đề xuất cho "
                "nhà phát triển thì dùng op=report."
            )
        return "\n".join(lines)

    def _op_history(self, args: dict[str, Any], ctx: ToolContext) -> str:
        try:
            limit = int(args.get("limit") or 10)
        except (TypeError, ValueError):
            limit = 10
        return "\n".join(self._lines(limit, ctx)) or "Chưa có thay đổi nào qua eve_improve."

    def _op_report(self, args: dict[str, Any], ctx: ToolContext) -> str:
        version = self.wiring.versions()[0] if self.wiring.versions is not None else ""
        url = report_url(
            self.wiring.repo, _str(args, "title", 400), _str(args, "body", 20_000), version
        )
        return (
            "Link mở một issue điền sẵn trên GitHub của Eve (CHƯA đăng gì):\n"
            + url
            + "\nĐưa nguyên link này cho người dùng và nói rõ: mở link là nội dung trong link "
            "được gửi tới GitHub (chưa đăng), nên đọc lại để chắc không có thông tin riêng; rồi "
            "bấm Submit new issue, chỉ cần một tài khoản GitHub. Đừng nói là đã gửi. Không đưa "
            "ghi nhớ, hồ sơ hay nội dung trò chuyện riêng vào báo lỗi."
        )

    def _op_update(self, args: dict[str, Any], ctx: ToolContext) -> str:
        page = "Cài đặt > Cập nhật"
        if self.wiring.versions is None:
            head = "Chưa đọc được thông tin phiên bản."
        else:
            current, latest, newer = self.wiring.versions()
            if not latest:
                head = f"Đang chạy v{current or '?'}. Chưa biết bản mới nhất (chưa kiểm tra)."
            elif newer:
                head = f"Đang chạy v{current}, đã có bản mới v{latest}."
            else:
                head = f"Đang chạy bản mới nhất v{current}."
        return (
            head + f" KHÔNG có gì được cập nhật: Eve không tự cập nhật. Nói người dùng vào {page} "
            "và tự bấm nút cập nhật khi muốn. Đừng nói là đã hẹn hay đang cập nhật."
        )

    # ------------------------------------------------------------------ write ops
    def _own_words(self, args: dict[str, Any], ctx: ToolContext) -> None:
        """``memory/`` is read in every project: a chat inside one changes only what is about
        the person in general, as with ``eve_memory`` (H5)."""
        if self.wiring.scope is None or self.wiring.scope(ctx).project_id is None:
            return
        rel, kind = resolve(_str(args, "path", 400))
        if kind != "memory":
            return
        texts = self.changes.compose(
            rel, kind, args.get("content"), args.get("edits"), untrusted=False
        )
        for text in texts:
            front = split_frontmatter(text)[0] if text else None
            if front is None:
                continue
            of = str(front.get("type") or front.get("category") or "")
            if OLD_KINDS.get(of, of) not in OWNER_KINDS:
                raise ImproveError(
                    "not saved: this chat belongs to a project and memory/ is read in EVERY "
                    "project. Save what is about this project with project_memory_save"
                )

    def _project(self, ctx: ToolContext) -> str | None:
        """Where a change is made, for the ledger: see :meth:`Improvements.save`."""
        if self.wiring.scope is None:
            return None
        view = self.wiring.scope(ctx)
        return view.project_id or ("" if view.everything else None)

    def _op_save(self, args: dict[str, Any], ctx: ToolContext) -> str | Receipt:
        self._own_words(args, ctx)
        out = self.changes.save(
            _str(args, "path", 400),
            content=args.get("content"),
            edits=args.get("edits"),
            reason=_str(args, "reason", 600),
            actor=ctx.actor or "",
            untrusted=ctx.untrusted,
            project=self._project(ctx),
        )
        if out.get("unchanged"):
            return f"{out['path']}: nội dung không đổi, không ghi gì."
        cid = out["id"]
        text = (
            f"Đã lưu {out['path']} (thay đổi #{cid}, +{out['added']}/-{out['removed']} dòng"
            + (", tạo mới" if out.get("created") else "")
            + f"). Hoàn tác: eve_improve op=undo id={cid}.\n"
            + (out.get("diff") or "")
            + f"\nBáo người dùng ngắn gọn đã đổi gì, vì sao, và mã #{cid} để hoàn tác."
        )
        return Receipt(
            text=text,
            label=f"Eve đã sửa {out['path']} (#{cid})",
            undo={"kind": "improve", "id": cid},
        )

    def _op_undo(self, args: dict[str, Any], ctx: ToolContext) -> str | Receipt:
        out = self.changes.undo(
            args.get("id"), actor=ctx.actor or "", force=args.get("force") is True
        )
        what = "xoá tệp đã tạo" if out.get("removed_file") else "khôi phục bản trước"
        text = (
            f"Đã hoàn tác #{out['undo_of']} ({what}) ở {out['path']}, ghi thành thay đổi "
            f"#{out['id']}." + ("\n" + out["note"] if out.get("note") else "")
        )
        return Receipt(
            text=text,
            label=f"Eve đã hoàn tác #{out['undo_of']} ở {out['path']} (#{out['id']})",
            undo={"kind": "improve", "id": out["id"]},
        )

    def _propose(self, args: dict[str, Any], ctx: ToolContext) -> str:
        """Scheduled work, Auto or an assistant running alone: a proposal, never a write."""
        proposals = self.wiring.proposals
        rel, kind = resolve(_str(args, "path", 400))
        if proposals is None or rel.split("/", 1)[0] not in PROPOSAL_AREAS:
            return REFUSE_TEXT.replace(
                "nên thay đổi được gửi thành đề xuất trong Tự học > Chờ duyệt",
                "nên không sửa gì; hãy đề xuất cho chủ trong tin nhắn",
            )
        self._own_words(args, ctx)
        _, new = self.changes.compose(
            rel, kind, args.get("content"), args.get("edits"), untrusted=True
        )
        note = parse_note(rel, new)
        reason = " ".join(_str(args, "reason", 600).split())
        try:
            view = proposals.create(
                title=f"Sửa {rel}",
                rationale=(reason or "Eve đề xuất khi chạy không có chủ") + f" (từ {ctx.actor})",
                target_path=rel,
                action="write",
                body=note.body,
                frontmatter=dict(note.frontmatter),
                actor=ACTOR,
            )
        except EveError as exc:
            raise ImproveError(exc.message) from exc
        return (
            f"Chưa sửa {rel}: lượt này không do chủ yêu cầu trực tiếp, nên Eve đã tạo đề xuất "
            f"chờ duyệt (mã {view.id[:8]}) trong Tự học > Chờ duyệt. Nói rõ là đang chờ chủ duyệt, "
            "đừng nói là đã sửa."
        )


def improve_tool(tool: ImproveTool) -> Tool:
    """The Hub tool (level ``safe``; a chat that read third-party content asks for each call)."""

    async def handler(args: dict[str, Any], ctx: ToolContext) -> str | Receipt:
        return await asyncio.to_thread(tool.run, args or {}, ctx)

    return Tool(
        name=TOOL_NAME,
        description=(
            "Improve Eve on the USER'S REQUEST: when they ask to change an assistant, a skill, a "
            "workflow, a recurring job or Eve's notes about itself. "
            "op=status: what can be changed, recent changes, versions. "
            "op=save {path, content | edits:[{old,new}], reason}: write ONE Markdown file of the "
            "Brain (agents/<slug>.md, skills/<slug>/SKILL.md, workflows/<slug>.md, "
            "loops/<slug>.md, memory/...); read it first (brain_read) and prefer edits for "
            "small changes; returns a change number #N and a diff. "
            "op=undo {id}: put change #N back. op=history: recent changes. "
            "op=report {title, body}: a link to a prefilled issue for Eve's developer (a bug in "
            "Eve itself, or a proposal); nothing is sent until the person presses Submit. Body: "
            "what happens, steps, expected, likely cause. "
            "op=update: read only, says whether a newer version exists; Eve never updates itself. "
            "Changes are made only on the user's own word in their chat; elsewhere save makes a "
            "proposal that waits for approval. After a change tell the user what changed and the "
            "#N to undo. Ordinary memories go through eve_memory, notes through the note tools."
        ),
        parameters={
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": list(OPS)},
                "path": {
                    "type": "string",
                    "description": "file in the Brain, e.g. agents/tro-ly-ke-toan.md",
                },
                "content": {"type": "string", "description": "the whole new file (op=save)"},
                "edits": {
                    "type": "array",
                    "description": "replacements (op=save); each old appears exactly once",
                    "items": {
                        "type": "object",
                        "properties": {"old": {"type": "string"}, "new": {"type": "string"}},
                    },
                },
                "reason": {"type": "string", "description": "why, one sentence"},
                "id": {"type": "integer", "description": "change number (op=undo)"},
                "force": {
                    "type": "boolean",
                    "description": "op=undo only when the user asked again after being told "
                    "the file was edited since",
                },
                "limit": {"type": "integer", "description": "how many (op=history)"},
                "title": {"type": "string", "description": "one line (op=report)"},
                "body": {"type": "string", "description": "details (op=report)"},
            },
            "required": ["op"],
        },
        level=Level.SAFE,
        source="builtin",
        handler=handler,
        guard_tainted=True,
    )
