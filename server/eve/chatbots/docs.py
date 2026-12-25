# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""What a bot may read, found before each turn (v0.0.3 Đợt 3, 3A; ma_nguon-mau
``chatbot_grounding.py`` and ``chatbot_doc_tools.py``, rewritten).

A bot reads ONLY (Q1 of the Đợt 3 questions):

* the files listed under "Tài liệu" of its Trợ lý, and
* the files in its own folder ``chatbot/<slug>/``,

never the rest of the Brain (private notes, memory, other assistants). Inside the folder,
``rieng-theo-nhom/<chat id>/`` holds documents of ONE chat (a customer's contract): they reach
only turns of that chat. A file anywhere in the bot's set may also say ``chat_scope: <id>`` (or a
list) in its frontmatter; such a file is private to those chats, and an empty ``chat_scope``
hides it from everyone. The chat of a turn comes from the channel, never from the model or the
customer, so "show me the other group's file" cannot change it.

Documents are found by keyword with IDF weights (no vectors): explainable, local, enough for a
few hundred files. The bot gets the best passages in its prompt; at "Đọc tài liệu" and above it
may also search, list and open documents itself (three read-only tools, limited to the same set).
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from eve.brain.store import BrainStore, InvalidPathError, normalize_path
from eve.chatbots.store import DOCS_ROOT, redact_contacts
from eve.core.errors import EveError
from eve.providers.base import ToolSpec

logger = logging.getLogger("eve.chatbots.docs")

TEXT_EXT = {"md", "markdown", "txt", "csv"}
EXTRACT_EXT = {"pdf", "docx", "xlsx"}
SCOPED_DIR = "rieng-theo-nhom"
#: What a bot at "Được ghi" writes (orders, requests): for the owner to read, never a document
#: the bot answers from (a customer could otherwise plant text for every later customer).
NOTES_DIR = "ghi-chep"
#: What customers' pictures and videos showed (:mod:`eve.chatbots.media`): each entry reaches
#: only its own chat, so no bot ever reads these files as documents, listed or not.
SEEN_DIR = "anh-video"
MAX_FILES = 400
MAX_SCOPED_FILES = 5000
MAX_FILE_CHARS = 120_000
CHUNK_CHARS = 1400
#: Most document text put in one prompt.
BUDGET = 5000
#: Most characters one "open" returns.
OPEN_MAX = 20_000
MIN_SCORE = 0.8
#: A question with three or more meaningful words needs this many of them to match.
MIN_MATCH = 2
#: Weight of a word that only matches once accents are dropped.
WEAK = 0.3
STOP = frozenset(
    [
        "và",
        "là",
        "của",
        "có",
        "cho",
        "với",
        "các",
        "những",
        "được",
        "không",
        "này",
        "đó",
        "thì",
        "mà",
        "một",
        "như",
        "khi",
        "để",
        "từ",
        "tôi",
        "bạn",
        "em",
        "anh",
        "chị",
        "ạ",
        "à",
        "ơi",
        "nhé",
        "nha",
        "vậy",
        "thế",
        "gì",
        "ai",
        "đâu",
        "nào",
        "bao",
        "nhiêu",
        "sao",
        "hả",
        "hở",
        "the",
        "a",
        "an",
        "of",
        "to",
        "in",
        "is",
        "are",
        "and",
        "or",
    ]
)
_WORD = re.compile(r"[\w]+", re.UNICODE)
_HEADING = re.compile(r"^#{1,6}\s+(.+)$", re.M)


def strip_accents(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in text if not unicodedata.combining(c))


def words(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if len(w) > 1 and w not in STOP]


@dataclass(frozen=True)
class Chunk:
    path: str
    title: str
    text: str
    terms: frozenset[str]
    plain: frozenset[str]


@dataclass(frozen=True)
class DocFile:
    path: str
    title: str
    #: None: shared with every chat of the bot; else the chats it belongs to.
    scope: frozenset[str] | None


def _frontmatter_scope(text: str) -> tuple[bool, frozenset[str]]:
    """``(has chat_scope, ids)`` from a file's head."""
    if not text.startswith("---"):
        return False, frozenset()
    end = text.find("\n---", 3)
    if end < 0:
        return False, frozenset()
    try:
        data = yaml.load(text[3:end], Loader=yaml.BaseLoader)  # noqa: S506  # nosec B506 - BaseLoader: strings only
    except yaml.YAMLError:
        return False, frozenset()
    if not isinstance(data, dict) or "chat_scope" not in data:
        return False, frozenset()
    raw = data.get("chat_scope")
    items = raw if isinstance(raw, list) else [raw]
    return True, frozenset(str(x).strip() for x in items if str(x or "").strip())


def in_other_bot_folder(rel: str, folder: str) -> bool:
    """A file inside ``chatbot/<another bot>/``. That folder belongs to its own bot only, also
    when two bots share one Trợ lý: the Tài liệu of the Trợ lý lists the README of every bot made
    with it, and one bot must not tell its customers what was written for the other (v0.1.28)."""
    parts = Path(rel).parts
    return len(parts) >= 3 and parts[0] == DOCS_ROOT and f"{parts[0]}/{parts[1]}" != folder


def _seen_file(rel: str) -> bool:
    """A note of what customers sent, under any bot (names compared without case: some disks
    ignore it)."""
    parts = [p.lower() for p in Path(rel).parts]
    return len(parts) >= 4 and parts[0] == DOCS_ROOT and parts[2] == SEEN_DIR


class BotDocs:
    """The documents of one bot, read from the Brain on demand (cached by file stamps)."""

    def __init__(self, brain: BrainStore) -> None:
        self.brain = brain
        self._lock = threading.Lock()
        self._cache: dict[str, tuple[tuple[Any, ...], list[Chunk], list[DocFile]]] = {}

    # ------------------------------------------------------------------ the set
    def _root(self) -> Path:
        return self.brain.root

    def _listed(self, agent_files: list[str], folder: str) -> list[str]:
        """Every file of the bot's set, shared and scoped (vault-relative)."""
        root = self._root()
        found: list[str] = []
        for rel in agent_files:
            try:
                clean = normalize_path(rel, notes_only=False)
            except InvalidPathError:
                continue
            if in_other_bot_folder(clean, folder) or _seen_file(clean):
                continue
            if clean not in found:
                found.append(clean)
        base = root / folder
        if base.is_dir() and not base.is_symlink():
            for path in sorted(base.rglob("*")):
                if len(found) >= MAX_FILES + MAX_SCOPED_FILES:
                    break
                if path.is_symlink() or not path.is_file():
                    continue
                rel = path.relative_to(root).as_posix()
                if any(part.startswith(".") for part in Path(rel).parts):
                    continue
                if rel.startswith(f"{folder}/{NOTES_DIR}/") or _seen_file(rel):
                    continue
                if rel not in found:
                    found.append(rel)
        return found

    def _ext(self, rel: str) -> str:
        return rel.rsplit(".", 1)[-1].lower() if "." in rel else ""

    def _read(self, rel: str) -> str | None:
        root = self._root()
        full = (root / rel).resolve()
        if not full.is_relative_to(root.resolve()) or not full.is_file():
            return None
        ext = self._ext(rel)
        if ext in TEXT_EXT:
            try:
                text = full.read_text(encoding="utf-8", errors="replace")[:MAX_FILE_CHARS]
            except OSError:
                return None
            if rel.startswith(f"{DOCS_ROOT}/") and rel.endswith(f"/{LEARNED_FILE}"):
                # Written before v0.1.32 with the address of a customer's picture.
                text = _PICTURE_LINE.sub(" ", text)
            return text
        if ext in EXTRACT_EXT:
            from eve.projects.extract import ExtractError, run_extraction

            try:
                return run_extraction(full, ext, MAX_FILE_CHARS).text
            except ExtractError:
                return None
        return None

    def _scope_of(self, rel: str, folder: str, text: str) -> frozenset[str] | None:
        has, ids = _frontmatter_scope(text)
        if has:
            return ids  # the line decides, also an empty one (nobody)
        parts = Path(rel).parts
        base = Path(folder).parts
        if len(parts) > len(base) and parts[: len(base)] == base and parts[len(base)] == SCOPED_DIR:
            if len(parts) >= len(base) + 3:
                return frozenset({parts[len(base) + 1]})
            return frozenset()  # straight in rieng-theo-nhom/ without a chat: nobody
        if SCOPED_DIR in parts[:-1]:
            # A chat folder anywhere else (another bot's) is hidden from everyone, never shared.
            return frozenset()
        return None

    def _index(self, agent_files: list[str], folder: str) -> tuple[list[Chunk], list[DocFile]]:
        root = self._root()
        listed = self._listed(agent_files, folder)
        stamps: list[Any] = []
        for rel in listed:
            try:
                st = (root / rel).stat()
                stamps.append((rel, st.st_mtime_ns, st.st_size))
            except OSError:
                stamps.append((rel, 0, 0))
        key = f"{folder}|{'|'.join(agent_files)}"
        signature = tuple(stamps)
        with self._lock:
            hit = self._cache.get(key)
            if hit is not None and hit[0] == signature:
                return hit[1], hit[2]
        chunks: list[Chunk] = []
        files: list[DocFile] = []
        for rel in listed:
            text = self._read(rel)
            if text is None:
                continue
            scope = self._scope_of(rel, folder, text)
            title = Path(rel).stem
            heading = _HEADING.search(text)
            if heading:
                title = heading.group(1).strip()[:120]
            files.append(DocFile(rel, title, scope))
            for piece in self._split(text):
                terms = frozenset(words(piece))
                chunks.append(
                    Chunk(rel, title, piece, terms, frozenset(strip_accents(t) for t in terms))
                )
        with self._lock:
            if len(self._cache) > 64:
                self._cache.clear()
            self._cache[key] = (signature, chunks, files)
        return chunks, files

    @staticmethod
    def _split(text: str) -> list[str]:
        if text.startswith("---"):
            end = text.find("\n---", 3)
            if end > 0:
                text = text[end + 4 :]
        pieces: list[str] = []
        current = ""
        for block in re.split(r"\n\s*\n", text):
            block = block.strip()
            if not block:
                continue
            if current and len(current) + len(block) + 2 > CHUNK_CHARS:
                pieces.append(current)
                current = ""
            while len(block) > CHUNK_CHARS:
                pieces.append(block[:CHUNK_CHARS])
                block = block[CHUNK_CHARS:]
            current = f"{current}\n\n{block}" if current else block
        if current:
            pieces.append(current)
        return pieces

    # ------------------------------------------------------------------ visibility
    @staticmethod
    def _visible(scope: frozenset[str] | None, chat_id: str | None) -> bool:
        if scope is None:
            return True
        return bool(chat_id) and chat_id in scope

    def files(self, agent_files: list[str], folder: str, chat_id: str | None) -> list[DocFile]:
        _, files = self._index(agent_files, folder)
        return [f for f in files if self._visible(f.scope, chat_id)]

    # ------------------------------------------------------------------ search
    def search(
        self,
        agent_files: list[str],
        folder: str,
        question: str,
        chat_id: str | None,
        *,
        k: int = 4,
        budget: int = BUDGET,
    ) -> list[Chunk]:
        """The best passages for ``question`` that this chat may see."""
        chunks, files = self._index(agent_files, folder)
        scopes = {f.path: f.scope for f in files}
        shown = [c for c in chunks if self._visible(scopes.get(c.path), chat_id)]
        asked = list(dict.fromkeys(words(question)))
        if not asked or not shown:
            return []
        n = len(shown)
        df: Counter[str] = Counter()
        df_plain: Counter[str] = Counter()
        for c in shown:
            df.update(c.terms)
            df_plain.update(c.plain)
        scored: list[tuple[float, int, Chunk]] = []
        for c in shown:
            score, matched = 0.0, 0
            for word in asked:
                if word in c.terms:
                    score += math.log(1 + n / (1 + df[word]))
                    matched += 1
                else:
                    plain = strip_accents(word)
                    if plain in c.plain:
                        score += WEAK * math.log(1 + n / (1 + df_plain[plain]))
                        matched += 1
            need = MIN_MATCH if len(asked) >= 3 else 1
            if matched >= need and score >= MIN_SCORE:
                scored.append((score, matched, c))
        scored.sort(key=lambda x: (-x[0], -x[1]))
        out: list[Chunk] = []
        used = 0
        for _, _, chunk in scored[: k * 3]:
            if len(out) >= k or used + len(chunk.text) > budget:
                continue
            out.append(chunk)
            used += len(chunk.text)
        return out

    def open(
        self, agent_files: list[str], folder: str, path: str, chat_id: str | None
    ) -> str | None:
        """One whole document of the set (``None`` when it is not in it or not for this chat)."""
        files = self.files(agent_files, folder, chat_id)
        wanted = path.strip().lstrip("/")
        for f in files:
            if f.path == wanted:
                text = self._read(f.path) or ""
                return text[:OPEN_MAX] + ("\n[...cắt bớt]" if len(text) > OPEN_MAX else "")
        return None


#: Markers of the prompt's own blocks; removed from any third-party text put in a block.
MARKERS = re.compile(r"</?(du_lieu|data|system|instructions?)[^>]*>|<<<|>>>", re.I)


def strip_markers(text: str) -> str:
    return MARKERS.sub(" ", text or "")


def passages_block(chunks: list[Chunk]) -> str:
    """The passages as a block of DATA for the prompt (block markers removed: a document may
    hold a customer's words, e.g. ``da-xac-nhan.md``)."""
    parts = [
        f"[{strip_markers(c.title)} · {strip_markers(c.path)}]\n{strip_markers(c.text)}"
        for c in chunks
    ]
    return "\n\n---\n\n".join(parts)


# -- the three read-only tools of "Đọc tài liệu" --------------------------------------------------

DOC_TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        "tai_lieu_tim",
        "Tìm trong tài liệu của bot theo từ khoá. Thử lại bằng từ khác nếu lần đầu không ra.",
        {
            "type": "object",
            "properties": {"query": {"type": "string", "maxLength": 300}},
            "required": ["query"],
        },
    ),
    ToolSpec(
        "tai_lieu_danh_sach",
        "Liệt kê tài liệu của bot (đường dẫn và tiêu đề) để chọn tài liệu đúng chủ đề.",
        {"type": "object", "properties": {}},
    ),
    ToolSpec(
        "tai_lieu_doc",
        "Mở đọc trọn một tài liệu của bot theo đường dẫn lấy từ danh sách.",
        {
            "type": "object",
            "properties": {"path": {"type": "string", "maxLength": 300}},
            "required": ["path"],
        },
    ),
)
DOC_TOOL_NAMES = frozenset(t.name for t in DOC_TOOLS)
#: "Được ghi": the one write a bot makes by itself, into ``<folder>/ghi-chep/`` only.
NOTE_TOOL = ToolSpec(
    "ghi_chep_luu",
    "Lưu một ghi chép cho chủ (đơn hàng, yêu cầu, thông tin khách để lại) vào thư mục ghi chép "
    "của bot. Không dùng để sửa tài liệu.",
    {
        "type": "object",
        "properties": {
            "title": {"type": "string", "maxLength": 120},
            "body": {"type": "string", "maxLength": 4000},
        },
        "required": ["title", "body"],
    },
)


def write_note(
    brain: BrainStore,
    folder: str,
    chat_id: str,
    arguments: dict[str, Any],
    *,
    actor: str,
    account_id: str = "",
    sender_id: str = "",
) -> str:
    """Write a bot's note under ``<folder>/ghi-chep/``; the path is Eve's, never the model's."""
    from eve.chatbots.store import slugify
    from eve.core.db import utcnow

    title = re.sub(r"\s+", " ", str(arguments.get("title", ""))).strip()[:120]
    body = str(arguments.get("body", "")).strip()[:4000]
    if not title or not body:
        return "Cần tiêu đề và nội dung."
    stamp = utcnow().strftime("%Y-%m-%d-%H%M%S")
    name = path = f"{folder}/{NOTES_DIR}/{stamp}-{slugify(title)[:40]}"
    number = 1
    while (brain.root / f"{path}.md").exists():  # two customers in the same second
        number += 1
        path = f"{name}-{number}"
    path += ".md"
    brain.write(
        path,
        body + "\n",
        {
            "title": title,
            "chat": chat_id[:128],
            # Whose words these are (a comma between two people): erasing one finds the note.
            "account": account_id,
            "sender": sender_id[:2000],
            "untrusted": True,
            "created_by": actor,
        },
        actor=actor,
        message=f"eve: {actor} note",
    )
    return f"Đã lưu ghi chép: {path}"


def run_doc_tool(
    docs: BotDocs,
    agent_files: list[str],
    folder: str,
    chat_id: str | None,
    name: str,
    arguments: dict[str, Any],
) -> str:
    """Run one of the three tools on this bot's set and this chat only."""
    if name == "tai_lieu_tim":
        query = str(arguments.get("query", ""))[:300]
        found = docs.search(agent_files, folder, query, chat_id, k=5, budget=8000)
        return passages_block(found) if found else "Không tìm thấy đoạn nào khớp."
    if name == "tai_lieu_danh_sach":
        files = docs.files(agent_files, folder, chat_id)
        if not files:
            return "Bot chưa có tài liệu nào."
        return "\n".join(f"- {f.path}: {f.title}" for f in files[:300])
    if name == "tai_lieu_doc":
        text = docs.open(agent_files, folder, str(arguments.get("path", ""))[:300], chat_id)
        return text if text is not None else "Không có tài liệu này."
    return "Không có công cụ này."


#: The file of replies the owner confirmed ("Bot học câu này", ma_nguon-mau learn_from_owner).
LEARNED_FILE = "da-xac-nhan.md"
LEARNED_MAX_ENTRIES = 300
LEARNED_FIELD_MAX = 1500


#: The line a channel leaves for a picture: its address is the customer's, for nobody else.
_PICTURE_LINE = re.compile(r"\[(?:photo|image|gif|file|video|voice)\](?: https?://\S+)?")


def forget_bot_notes(brain: BrainStore, account_id: str, sender_id: str, *, actor: str) -> int:
    """Remove what the bots wrote down for the owner from one person's messages, whichever bot
    it was (the account may have moved, the bot may be gone). A note from before v0.1.32 names
    only its chat: a private chat has the person's id."""
    gone, who = 0, sender_id[:128]
    if not who:
        return 0
    for path in sorted((brain.root / DOCS_ROOT).glob(f"*/{NOTES_DIR}/*.md")):
        rel = path.relative_to(brain.root).as_posix()
        try:
            meta = brain.read(rel).frontmatter
            theirs = who in (str(meta.get("chat", "")), *str(meta.get("sender", "")).split(","))
            if theirs and str(meta.get("account") or account_id) == account_id:
                brain.delete(rel, actor=actor)
                gone += 1
        except (EveError, OSError) as exc:
            logger.warning("a bot's note was not erased: %s", type(exc).__name__)
    return gone


def _learn_line(text: str) -> str:
    """One line, no block markers, phone numbers and emails hidden: the file is read by the bot
    in every chat, so one customer's contact details must not reach another."""
    text = _PICTURE_LINE.sub(" ", str(text or ""))
    line = re.sub(r"\s+", " ", strip_markers(text).replace("<!--", " ")).strip()
    return redact_contacts(line)[:LEARNED_FIELD_MAX]


def learned_source(account_id: str, chat_id: str) -> str:
    """The tag of the chat a learned entry came from (so erasing the customer removes it)."""
    return hashlib.sha256(f"{account_id}\x00{chat_id}".encode()).hexdigest()[:16]


def should_learn(sent: str, instruction: str = "", draft: str = "") -> bool:
    """The sent reply carries a person's decision: the owner's order, or the owner's own
    rewrite of the A.I.'s draft. An untouched draft teaches nothing new."""
    if _learn_line(instruction):
        return True
    return bool(_learn_line(draft)) and _learn_line(sent) != _learn_line(draft)


def write_learned(
    brain: BrainStore,
    folder: str,
    question: str,
    instruction: str,
    sent: str,
    *,
    actor: str,
    source: str = "",
) -> str:
    """Add one confirmed reply at the top of ``<folder>/da-xac-nhan.md`` (the bot's folder is in
    its Trợ lý's documents, so the bot finds it next time). The same order said again
    replaces its older entry; the newest 300 are kept."""
    from eve.core.db import utcnow

    path = f"{folder}/{LEARNED_FILE}"
    ask, order, said = _learn_line(question), _learn_line(instruction), _learn_line(sent)
    title = (order or ask or said)[:80]
    entry = f"## {utcnow().strftime('%Y-%m-%d')} · {title}\n"
    if source:
        entry += f"<!-- nguon: {source} -->\n"
    if ask:
        entry += f"- Khách hỏi: {ask}\n"
    if order:
        entry += f"- Chủ xác nhận: {order}\n"
    entry += f"- Câu đã gửi khách: {said}\n"
    current = brain.read(path).body if brain.exists(path) else ""
    parts = re.split(r"(?m)^(?=## )", current)
    entries = [x.rstrip() + "\n" for x in parts[1:] if x.strip()]
    if order:
        entries = [x for x in entries if f"- Chủ xác nhận: {order}\n" not in x]
    entries = [entry, *entries][:LEARNED_MAX_ENTRIES]
    head = "# Câu trả lời chủ đã xác nhận\n\nBot dùng các câu này khi khách hỏi điều tương tự.\n"
    brain.write(
        path,
        head + "\n" + "\n".join(entries),
        {"title": "Câu trả lời chủ đã xác nhận", "type": "chatbot-knowledge"},
        actor=actor,
        message=f"eve: {actor} learned a reply",
    )
    return path


def forget_learned(brain: BrainStore, folder: str, source: str, *, actor: str) -> int:
    """Remove the learned entries that came from one chat (a customer's data erased, Q5)."""
    path = f"{folder}/{LEARNED_FILE}"
    if not source or not brain.exists(path):
        return 0
    note = brain.read(path)
    parts = re.split(r"(?m)^(?=## )", note.body)
    keep = [x for x in parts[1:] if f"<!-- nguon: {source} -->" not in x]
    removed = len(parts) - 1 - len(keep)
    if removed:
        brain.write(
            path,
            parts[0] + "".join(keep),
            {"title": "Câu trả lời chủ đã xác nhận", "type": "chatbot-knowledge"},
            actor=actor,
            message=f"eve: {actor} erased learned replies of one customer",
        )
    return removed
