# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The minutes of a meeting (v0.1.30, EVE-173): what stands in them and in which order.

Two templates, ``business`` and ``official``. The official one follows the model of a "Biên bản" in
the appendix of Decree 30/2020/NĐ-CP; what Eve does not know stays a dotted line to be filled in by
hand. Both are a list of blocks: the page, the Word file, the PDF file and the note are drawn from
the same list, so none of them can say something else than the others.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

Template = Literal["business", "official"]
TEMPLATES: tuple[Template, ...] = ("business", "official")

DOTS = "………………………"
RECORDED = "Cuộc họp có ghi âm, người dự đã được thông báo."
_NOTHING = "Không có."
_HEADS = ("STT", "Nội dung", "Người thực hiện", "Hạn")


@dataclass(frozen=True)
class Block:
    """One piece of the paper. ``kind`` says which of the others are used:

    ``pair`` two columns of lines, ``left`` and ``right`` (a line starting with ``*`` is bold);
    ``title`` lines in the middle; ``fact`` ``label`` and ``text``; ``head`` a heading; ``items``
    a list; ``table`` ``rows``, the first one with the names of the columns; ``text`` a
    paragraph; ``sign`` who signs on the left and on the right.
    """

    kind: Literal["pair", "title", "fact", "head", "items", "table", "text", "sign"]
    text: str = ""
    label: str = ""
    left: list[str] = field(default_factory=list)
    right: list[str] = field(default_factory=list)
    items: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)


@dataclass(frozen=True)
class Info:
    """What the words do not tell and the owner fills in."""

    #: The company; for the official template the office above and the one that held it.
    org: str = ""
    unit: str = ""
    number: str = ""
    place: str = ""
    chair: str = ""
    secretary: str = ""


@dataclass(frozen=True)
class Duty:
    """A task that was given out."""

    text: str
    who: str
    due: date | None


@dataclass(frozen=True)
class Minutes:
    """Everything that is written down. Times are the owner's local ones."""

    title: str
    start: datetime
    end: datetime
    people: Sequence[str]
    summary: Sequence[str]
    decisions: Sequence[str]
    open: Sequence[str]
    duties: Sequence[Duty]
    info: Info
    #: The number Eve gives, used by the business template when the owner wrote none.
    number: str = ""
    approved: bool = True


def day(value: date) -> str:
    """``23/12/2026``."""
    return f"{value.day:02d}/{value.month:02d}/{value.year}"


def _formal(value: datetime) -> str:
    return (
        f"{value.hour:02d} giờ {value.minute:02d}, ngày {value.day:02d} tháng {value.month:02d} "
        f"năm {value.year}"
    )


def _list(items: Sequence[str]) -> Block:
    return Block("items", items=list(items)) if items else Block("text", text=_NOTHING)


def _duties(duties: Sequence[Duty]) -> Block:
    if not duties:
        return Block("text", text=_NOTHING)
    rows = [list(_HEADS)]
    for k, duty in enumerate(duties, 1):
        due = day(duty.due) if duty.due else "Chưa có"
        rows.append([str(k), duty.text, duty.who or "Chưa phân công", due])
    return Block("table", rows=rows)


def _business(m: Minutes) -> list[Block]:
    info = m.info
    times = f"{m.start:%H:%M} đến {m.end:%H:%M} ngày {day(m.start)}"
    if m.end.date() != m.start.date():
        times = f"{m.start:%H:%M} ngày {day(m.start)} đến {m.end:%H:%M} ngày {day(m.end)}"
    facts = [
        ("Thời gian", times),
        ("Địa điểm", info.place),
        ("Chủ trì", info.chair),
        ("Thư ký", info.secretary),
        ("Thành phần", "; ".join(m.people)),
    ]
    return [
        Block(
            "pair",
            left=[f"*{info.org}", *([info.unit] if info.unit else [])],
            right=[info.number or m.number],
        ),
        Block("title", items=["BIÊN BẢN HỌP", m.title]),
        *(Block("fact", label=label, text=text) for label, text in facts if text),
        Block("text", text=RECORDED),
        Block("head", text="1. Tóm tắt"),
        _list(m.summary),
        Block("head", text="2. Quyết định"),
        _list(m.decisions),
        Block("head", text="3. Vấn đề còn để ngỏ"),
        _list(m.open),
        Block("head", text="4. Phân công"),
        _duties(m.duties),
    ]


def _official(m: Minutes) -> list[Block]:
    info = m.info
    above = [info.org.upper()] if info.unit else []
    name = (info.unit or info.org).upper() or DOTS
    left = [*above, f"*{name}", f"Số: {info.number or '……/BB'}"]
    right = ["*CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", "*Độc lập - Tự do - Hạnh phúc"]
    blocks = [
        Block("pair", left=left, right=right),
        Block("title", items=["BIÊN BẢN", m.title]),
        Block("fact", label="Thời gian bắt đầu", text=_formal(m.start)),
        Block("fact", label="Địa điểm", text=info.place or DOTS),
        Block("fact", label="Thành phần tham dự", text="; ".join(m.people) or DOTS),
        Block("fact", label="Chủ trì (chủ tọa)", text=info.chair or DOTS),
        Block("fact", label="Thư ký (người ghi biên bản)", text=info.secretary or DOTS),
        Block("head", text="Nội dung"),
        _list(m.summary),
    ]
    if m.open:
        blocks += [Block("head", text="Vấn đề còn để ngỏ"), _list(m.open)]
    return [
        *blocks,
        Block("head", text="Kết luận"),
        _list(m.decisions),
        Block("head", text="Phân công nhiệm vụ"),
        _duties(m.duties),
        Block("text", text=f"{RECORDED} Cuộc họp kết thúc vào {_formal(m.end)}./."),
        Block(
            "sign",
            left=["THƯ KÝ", "(Chữ ký)", info.secretary],
            right=["CHỦ TỌA", "(Chữ ký)", info.chair],
        ),
    ]


def blocks(minutes: Minutes, template: Template) -> list[Block]:
    """The paper, block by block."""
    return _business(minutes) if template == "business" else _official(minutes)


# --------------------------------------------------------------------------------- the note
#: What a Markdown page turns into a link by itself. Written as code it stays what was said.
_ADDRESS = re.compile(r"((?:https?://|www\.)[^\s`|]+|[\w.+-]+@[\w-]*(?:\.+[\w-]+)+)", re.IGNORECASE)
#: What is left of one that a sign cut in two ("www.|@example.com"); something unseen breaks it.
_BROKEN = re.compile(r"https?:(?=//)|www(?=\.)", re.IGNORECASE)
#: "2027. " or "1) " at the start would begin a list.
_NUMBERED = re.compile(r"^(\d+)([.)])(?=\s|$)")


def plain(text: str) -> str:
    """Words as words: no link, picture, emphasis, heading or HTML comes out of what somebody
    said."""
    # "[[name]]" opens a note: something nobody sees keeps the two apart.
    parts = _ADDRESS.split(re.sub(r"\[(?=\[)", "[\u2060", " ".join(text.split())))
    for k, part in enumerate(parts):
        if k % 2:
            parts[k] = f"`{part}`"
        else:
            whole = _BROKEN.sub("\\g<0>\u2060", part)
            parts[k] = re.sub(r"([\\`*_~\[\]<]|&(?=#?\w+;)|#$)", r"\\\1", whole)
    text = _NUMBERED.sub(r"\1\\\2", "".join(parts))
    return "\\" + text if text.startswith(("#", "-", "+", ">")) else text


def _cell(text: str) -> str:
    return plain(text).replace("|", "\\|")


def markdown(minutes: Minutes) -> str:
    """The minutes as the body of a note; the frontmatter is the caller's."""
    out = [f"# Biên bản họp: {plain(minutes.title)}"]
    for block in blocks(minutes, "business"):
        if block.kind == "fact":
            out.append(f"**{block.label}:** {plain(block.text)}")
        elif block.kind == "head":
            out.append(f"## {block.text}")
        elif block.kind == "items":
            out.append("\n".join(f"- {plain(item)}" for item in block.items))
        elif block.kind == "table":
            head, *rows = [[_cell(c) for c in row] for row in block.rows]
            lines = [head, ["---"] * len(head), *rows]
            out.append("\n".join(f"| {' | '.join(row)} |" for row in lines))
        elif block.kind == "text":
            out.append(plain(block.text))
    return "\n\n".join(out) + "\n"
