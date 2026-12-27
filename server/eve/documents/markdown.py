# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A small, safe Markdown reader for the HTML that Google Drive turns into a Google Doc (v0.1.35).

What it takes: headings (``#`` to ``######``), paragraphs, bullet and numbered lists (nested by
indent), tables with ``|``, quotes (``>``), a rule (``---``), **bold**, *italic*, `code` and
``[text](https://...)``. Nothing else: raw HTML is written out as text, an address other than
``http://`` or ``https://`` stays plain text and a picture is not read (Google has to fetch the
address, and a picture from the Brain cannot be reached from outside).

Every piece of text is escaped here. The styles are written into each tag (Drive keeps inline
styles and drops most of a style sheet), picked by the template.
"""

from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlsplit

from eve.core.errors import EveError

#: What one document may hold: Drive refuses a very large upload and a person cannot read it.
MAX_CHARS = 200_000
MAX_LINES = 5_000
MAX_DEPTH = 4
MAX_COLUMNS = 12


class DocumentError(EveError):
    """The text cannot become a document."""

    status_code = 400
    code = "document_invalid"


@dataclass(frozen=True)
class Template:
    """How a document looks: the font, the sizes and the colours."""

    key: str
    label: str
    font: str
    size: int
    heading: str
    title_center: bool
    justify: bool


TEMPLATES: dict[str, Template] = {
    t.key: t
    for t in (
        Template("mac-dinh", "Mặc định", "Arial", 11, "#1a1a1a", False, False),
        Template("thu", "Thư", "Times New Roman", 13, "#000000", False, True),
        Template("don", "Đơn", "Times New Roman", 13, "#000000", True, True),
        Template("jd", "Mô tả công việc (JD)", "Arial", 11, "#1f3a5f", False, False),
        Template("bao-cao", "Báo cáo", "Arial", 11, "#1f3a5f", False, True),
        Template("cong-van", "Công văn", "Times New Roman", 13, "#000000", True, True),
    )
}
DEFAULT_TEMPLATE = "mac-dinh"

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_BULLET = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_NUMBER = re.compile(r"^(\s*)\d{1,3}[.)]\s+(.*)$")
_DASHES = re.compile(r":?-{2,}:?")
_CODE = re.compile(r"`([^`\n]+)`")
_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_ITALIC = re.compile(r"(?<![\w*])\*([^*\n]+?)\*(?![\w*])|(?<![\w_])_([^_\n]+?)_(?![\w_])")
_LINK = re.compile(r"\[([^\]\n]{1,300})\]\((https?://[^\s)]{1,2000})\)")
#: What is dropped from the text before it is written: controls and the marks that reverse text.
_UNSAFE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\u202a-\u202e\u2066-\u2069\ufffe\uffff]")


def is_table_separator(line: str) -> bool:
    """``| --- | :-: |``: cut by string work, because a pattern with two ``\\s*`` side by side
    takes time with the square of the spaces (SEC2-01)."""
    cells = line.strip().strip("|").split("|")
    return bool(cells) and all(_DASHES.fullmatch(cell.strip()) for cell in cells)


def is_rule(stripped: str) -> bool:
    """``---``, ``* * *`` or ``___`` (three or more of one mark, spaces between)."""
    marks = "".join(stripped.split())
    return len(marks) >= 3 and marks[0] in "-*_" and marks == marks[0] * len(marks)


def clean(text: str) -> str:
    return _UNSAFE.sub("", text)


def plain_text(text: str, limit: int) -> str:
    """One line of plain text for a name or a title: no control, format or line-break character
    (the marks that reverse text among them), spaces collapsed, cut to ``limit``."""
    kept = "".join(
        " " if c.isspace() else c
        for c in text or ""
        if c.isspace() or unicodedata.category(c) not in ("Cc", "Cf", "Zl", "Zp", "Cs", "Co", "Cn")
    )
    return " ".join(kept.split())[:limit]


def strip_marks(text: str) -> str:
    """A heading as a title: without the marks of bold, italic and code."""
    return plain_text(re.sub(r"[*_`]", "", text), 300)


def heading(line: str) -> tuple[int, str] | None:
    """``(level, text)`` of a heading line. The closing ``#`` marks are cut with string
    operations: a regex for them backtracks without end on a long run of spaces."""
    found = _HEADING.match(line.strip())
    if found is None:
        return None
    text = found.group(2).rstrip()
    bare = text.rstrip("#")
    if bare != text and (not bare or bare[-1] in " \t"):
        text = bare.rstrip()
    return len(found.group(1)), text


def _safe_url(url: str) -> str | None:
    if not re.fullmatch(r"https?://[^\s<>\"']+", url):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    # "https://docs.google.com@evil.example/" would go to evil.example under a Google name.
    if not parts.hostname or "@" in parts.netloc:
        return None
    return html.escape(url, quote=True)


def inline(text: str) -> str:
    """One line of text with the few marks it may carry, as HTML."""
    stash: list[str] = []

    def keep(markup: str) -> str:
        stash.append(markup)
        return f"\x00{len(stash) - 1}\x00"

    def code(match: re.Match[str]) -> str:
        body = html.escape(match.group(1))
        return keep(f'<span style="font-family:Courier New,monospace">{body}</span>')

    def link(match: re.Match[str]) -> str:
        url = _safe_url(match.group(2))
        label = html.escape(match.group(1).replace("`", ""))
        return keep(f'<a href="{url}">{label}</a>') if url else keep(label)

    text = _LINK.sub(link, text)
    text = _CODE.sub(code, text)
    out = html.escape(text, quote=False)
    out = _BOLD.sub(lambda m: f"<b>{m.group(1) or m.group(2)}</b>", out)
    out = _ITALIC.sub(lambda m: f"<i>{m.group(1) or m.group(2)}</i>", out)
    # A code span may hold the mark of a link written before it: put back until none is left.
    for _ in range(3):
        out = re.sub(r"\x00(\d+)\x00", lambda m: stash[int(m.group(1))], out)
    return out


def _cells(line: str) -> list[str]:
    body = line.strip()
    body = body.removeprefix("|").removesuffix("|")
    return [c.strip() for c in re.split(r"(?<!\\)\|", body)][:MAX_COLUMNS]


class _Writer:
    def __init__(self, template: Template) -> None:
        self.t = template
        self.out: list[str] = []
        self.first_heading = True

    def _style(self, extra: str = "") -> str:
        t = self.t
        base = f"font-family:{t.font};font-size:{t.size}pt;"
        return base + extra

    def heading(self, level: int, text: str) -> None:
        t = self.t
        sizes = {1: t.size + 7, 2: t.size + 4, 3: t.size + 2, 4: t.size + 1, 5: t.size, 6: t.size}
        level = min(max(level, 1), 6)
        center = t.title_center and self.first_heading and level == 1
        self.first_heading = False
        align = "text-align:center;" if center else ""
        style = (
            f"font-family:{t.font};font-size:{sizes[level]}pt;font-weight:bold;"
            f"color:{t.heading};margin:14pt 0 6pt 0;{align}"
        )
        self.out.append(f'<h{level} style="{style}">{inline(text)}</h{level}>')

    def paragraph(self, lines: list[str]) -> None:
        align = "text-align:justify;" if self.t.justify else ""
        body = "<br>".join(inline(line) for line in lines)
        self.out.append(f'<p style="{self._style(f"margin:0 0 8pt 0;{align}")}">{body}</p>')

    def rule(self) -> None:
        self.out.append('<hr style="border:0;border-top:1px solid #999999">')

    def quote(self, lines: list[str]) -> None:
        body = "<br>".join(inline(line) for line in lines)
        style = self._style("margin:0 0 8pt 18pt;color:#444444;font-style:italic;")
        self.out.append(f'<p style="{style}">{body}</p>')

    def table(self, rows: list[list[str]]) -> None:
        width = max(len(r) for r in rows)
        cell = self._style("border:1px solid #888888;padding:4pt;vertical-align:top;")
        parts = ['<table style="border-collapse:collapse;width:100%;margin:0 0 8pt 0">']
        for index, row in enumerate(rows):
            tag = "th" if index == 0 else "td"
            bg = "background-color:#eeeeee;font-weight:bold;" if index == 0 else ""
            padded = row + [""] * (width - len(row))
            cells = "".join(f'<{tag} style="{cell}{bg}">{inline(c)}</{tag}>' for c in padded)
            parts.append(f"<tr>{cells}</tr>")
        parts.append("</table>")
        self.out.append("".join(parts))

    def list_block(self, items: list[tuple[int, str, str]]) -> None:
        """``items``: (depth, kind, text); nesting follows the indent."""
        stack: list[str] = []
        html_parts: list[str] = []
        style = self._style("margin:0 0 6pt 0;")
        for depth, kind, text in items:
            depth = min(depth, MAX_DEPTH)
            while len(stack) > depth + 1:
                html_parts.append(f"</li></{stack.pop()}>")
            if len(stack) == depth + 1 and stack[-1] != kind:
                html_parts.append(f"</li></{stack.pop()}>")
            if len(stack) == depth + 1:
                html_parts.append("</li>")
            while len(stack) < depth + 1:
                html_parts.append(f'<{kind} style="{style}">')
                stack.append(kind)
                if len(stack) < depth + 1:
                    html_parts.append("<li>")
            html_parts.append(f'<li style="{self._style()}">{inline(text)}')
        while stack:
            html_parts.append(f"</li></{stack.pop()}>")
        self.out.append("".join(html_parts).replace("<li></li>", ""))


def _depth(indent: str) -> int:
    return len(indent.expandtabs(4)) // 2


def render(markdown: str, template: str = DEFAULT_TEMPLATE) -> str:
    """The HTML of ``markdown``. Raises :class:`DocumentError` for an empty or oversized text."""
    chosen = TEMPLATES.get(template)
    if chosen is None:
        raise DocumentError(f"unknown template {template!r}: use one of {', '.join(TEMPLATES)}")
    text = clean(markdown or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise DocumentError("the document has no text")
    if len(text) > MAX_CHARS:
        raise DocumentError(f"the document is too long ({MAX_CHARS} characters at most)")
    lines = text.split("\n")
    if len(lines) > MAX_LINES:
        raise DocumentError(f"the document has too many lines ({MAX_LINES} at most)")
    writer = _Writer(chosen)
    i = 0
    para: list[str] = []

    def flush() -> None:
        if para:
            writer.paragraph(para.copy())
            para.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            flush()
            i += 1
            continue
        if (found := heading(stripped)) is not None and not line.startswith("    "):
            flush()
            writer.heading(found[0], found[1])
            i += 1
        elif is_rule(stripped):
            flush()
            writer.rule()
            i += 1
        elif "|" in stripped and i + 1 < len(lines) and is_table_separator(lines[i + 1]):
            flush()
            rows = [_cells(stripped)]
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(_cells(lines[i]))
                i += 1
            writer.table(rows)
        elif stripped.startswith(">"):
            flush()
            quote: list[str] = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip().lstrip(">").strip())
                i += 1
            writer.quote(quote)
        elif _BULLET.match(line) or _NUMBER.match(line):
            flush()
            items: list[tuple[int, str, str]] = []
            while i < len(lines):
                bullet, number = _BULLET.match(lines[i]), _NUMBER.match(lines[i])
                if bullet:
                    items.append((_depth(bullet.group(1)), "ul", bullet.group(2)))
                elif number:
                    items.append((_depth(number.group(1)), "ol", number.group(2)))
                else:
                    break
                i += 1
            writer.list_block(items)
        else:
            para.append(stripped)
            i += 1
    flush()
    body = "\n".join(writer.out)
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>' + body + "</body></html>"
    )


def title_of(markdown: str, fallback: str = "Tài liệu") -> str:
    """The first heading of the text, or ``fallback``."""
    for line in clean(markdown or "").split("\n"):
        if (found := heading(line)) is not None:
            return strip_marks(found[1])[:120] or fallback
    return fallback
