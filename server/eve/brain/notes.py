# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Parse and render Obsidian-compatible Markdown notes (YAML frontmatter + wikilinks)."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

import yaml

from eve.core.errors import EveError

_FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
# [[target]], [[target|alias]], [[target#heading]], ![[embed]]; target may not hold ] | # ^
# "[" is not allowed inside the target or the heading part: a note full of "[[" would otherwise
# make every attempt scan to the end of the line and back (quadratic; CodeQL, release check).
_WIKILINK = re.compile(r"!?\[\[([^\[\]\|#\^\n]+)(?:[#\^][^\[\]\|\n]*)?(?:\|[^\[\]\n]*)?\]\]")
_FENCE = re.compile(r"^(```|~~~).*?^\1[ \t]*$", re.DOTALL | re.MULTILINE)
_INLINE_CODE = re.compile(r"`[^`\n]*`")
_INLINE_TAG = re.compile(r"(?<![\w/#&])#([^\W\d][\w/-]*)", re.UNICODE)
_WORD = re.compile(r"\w+", re.UNICODE)
#: How deep lists and mappings of a frontmatter may stand in each other; people use two or
#: three. libyaml reads about a thousand levels, but copying, writing or answering with such a
#: value fails past a few hundred, and one note then broke every list (RSEC-01).
MAX_NESTING = 50
#: Python writes no number of more than 4,300 digits.
_MAX_INT_BITS = 10_000


@dataclass(frozen=True)
class Note:
    """One Markdown file in the vault."""

    path: str
    title: str
    frontmatter: dict[str, Any]
    body: str
    links: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    content_hash: str = ""

    @property
    def folder(self) -> str:
        """Top-level folder (``memory``, ``skills``...) or empty for the vault root."""
        return self.path.split("/", 1)[0] if "/" in self.path else ""


def content_hash(text: str) -> str:
    """SHA-256 of the file text; used for optimistic concurrency on edits."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class _NoAliasLoader(yaml.SafeLoader):
    """``safe_load`` that refuses YAML aliases: a few hundred bytes of nested aliases (a
    "billion laughs") would otherwise expand into billions of values when read."""

    def compose_node(self, parent: Any, index: Any) -> Any:
        if self.check_event(yaml.AliasEvent):
            raise yaml.YAMLError("aliases are not allowed in frontmatter")
        return super().compose_node(parent, index)


#: The same loader on libyaml, about ten times faster; every PyYAML wheel carries it.
_FAST_LOADER: Any = getattr(yaml, "CSafeLoader", None)


def unusable(value: Any) -> str:
    """Why a frontmatter cannot be copied, written and sent to a page, or an empty string."""
    level = [value]
    depth = 0
    while level:
        inner: list[Any] = []
        for item in level:
            if depth > MAX_NESTING and isinstance(item, dict | list | tuple):
                return "lists or mappings are nested too deeply"
            if isinstance(item, dict):
                inner += [*item, *item.values()]
            elif isinstance(item, list | tuple | set):  # tuples: the pairs of ``!!omap``
                inner += item
            elif isinstance(item, int) and item.bit_length() > _MAX_INT_BITS:
                return "a number is too long"
            elif isinstance(item, str | bytes):
                try:
                    item.encode() if isinstance(item, str) else item.decode()
                except UnicodeError:
                    return "a value is not text"
        level = inner
        depth += 1
    return ""


def load_yaml(text: str) -> Any:
    """The YAML of a frontmatter. Everything Eve cannot use raises ``yaml.YAMLError``."""
    try:
        data = _load(text)
    except (ValueError, RecursionError) as exc:  # ValueError: a date like 2026-13-45
        raise yaml.YAMLError(f"unreadable frontmatter: {type(exc).__name__}") from exc
    if problem := unusable(data):
        raise yaml.YAMLError(f"unusable frontmatter: {problem}")
    return data


def _load(text: str) -> Any:
    """An alias needs a ``*``: text without one goes to the fast loader, which cannot refuse
    aliases. Tabs, and text the fast loader does not accept, go to the other one: the two judge
    those differently, and a note must not change its meaning."""
    if _FAST_LOADER is not None and "*" not in text and "\t" not in text:
        try:
            return yaml.load(text, Loader=_FAST_LOADER)  # noqa: S506  # nosec B506
        except yaml.YAMLError:
            pass
    return yaml.load(text, Loader=_NoAliasLoader)  # noqa: S506  # nosec B506


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Return ``(frontmatter, body)``. Invalid or non-mapping YAML yields ``{}``."""
    match = _FRONTMATTER.match(text)
    if not match:
        return {}, text
    try:
        data = load_yaml(match.group(1))
    except yaml.YAMLError:
        return {}, text
    if not isinstance(data, dict):
        return {}, text[match.end() :]
    return {str(k): v for k, v in data.items()}, text[match.end() :]


def strip_code(body: str) -> str:
    """Remove fenced and inline code so links or tags inside code are ignored."""
    return _INLINE_CODE.sub("", _FENCE.sub("", body))


#: What Obsidian embeds as a file, not as a note: ``![[ảnh/pixel.png]]`` (QA3-006).
ATTACHMENT_EXTS = frozenset(
    {"png", "jpg", "jpeg", "gif", "webp", "bmp", "svg", "avif", "ico", "pdf"}
    | {"mp3", "wav", "m4a", "ogg", "flac", "mp4", "webm", "mov", "mkv"}
)


def is_attachment(target: str) -> bool:
    """True for the target of an embed that names a picture or another attached file."""
    _, dot, ext = target.strip().rpartition(".")
    return bool(dot) and ext.lower() in ATTACHMENT_EXTS


def extract_wikilinks(body: str) -> list[str]:
    """Unique link targets in order of appearance, without alias or heading. An embedded
    picture or file (``![[a.png]]``) is not a link to a note and is left out."""
    seen: dict[str, None] = {}
    for match in _WIKILINK.finditer(strip_code(body)):
        target = match.group(1).strip()
        if target and not (match.group(0).startswith("!") and is_attachment(target)):
            seen.setdefault(target, None)
    return list(seen)


def _frontmatter_tags(frontmatter: dict[str, Any]) -> list[str]:
    raw = frontmatter.get("tags", [])
    if isinstance(raw, str):
        raw = [part for part in re.split(r"[,\s]+", raw) if part]
    if not isinstance(raw, list):
        return []
    return [str(tag).lstrip("#") for tag in raw if str(tag).strip()]


def extract_tags(frontmatter: dict[str, Any], body: str) -> list[str]:
    """Tags from frontmatter ``tags`` plus inline ``#tag`` in the body, unique, lowercase."""
    tags = _frontmatter_tags(frontmatter) + _INLINE_TAG.findall(strip_code(body))
    return list(dict.fromkeys(tag.lower() for tag in tags))


def title_of(path: str, frontmatter: dict[str, Any], body: str) -> str:
    """``title`` from frontmatter, else the first ``# heading``, else the file name."""
    title = frontmatter.get("title")
    if isinstance(title, str) and title.strip():
        return title.strip()
    for line in body.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return path.rsplit("/", 1)[-1].removesuffix(".md")


def parse_note(path: str, text: str) -> Note:
    """Build a :class:`Note` from its vault-relative path and file text."""
    frontmatter, body = split_frontmatter(text)
    return Note(
        path=path,
        title=title_of(path, frontmatter, body),
        frontmatter=frontmatter,
        body=body,
        links=extract_wikilinks(body),
        tags=extract_tags(frontmatter, body),
        content_hash=content_hash(text),
    )


def render_note(frontmatter: dict[str, Any], body: str) -> str:
    """Serialise a note. Frontmatter is omitted when empty (plain Markdown file)."""
    body = body.replace("\r\n", "\n")
    if not body.endswith("\n") and (body or not frontmatter):
        # An empty note with frontmatter ends at the closing ``---`` line, so it reads back
        # with an empty body instead of a stray blank line.
        body += "\n"
    if not frontmatter:
        return body
    if problem := unusable(frontmatter):  # it would not be read back
        raise EveError(f"unusable frontmatter: {problem}")
    header = yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False).strip()
    return f"---\n{header}\n---\n{body}"


def fold(text: str) -> str:
    """Lowercase and strip Vietnamese diacritics so ``Sao lưu`` matches ``sao luu``."""
    text = text.lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def tokens(text: str) -> list[str]:
    """Folded word tokens."""
    return _WORD.findall(fold(text))
