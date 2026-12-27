# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The minutes as a Word file and as a PDF file (v0.1.30).

Word names the font "Times New Roman", which every office computer has. The PDF carries Liberation
Serif, a free font with the same measures, taken from the system (Debian package
``fonts-liberation``). A4 with the margins of Decree 30/2020/NĐ-CP for both templates.

The libraries behind it take 14 MB and 0.1 s: this module is imported where a file or the page of
some minutes is asked for, not when the server starts (DEV1-04).
"""

from __future__ import annotations

import html
import io
import os
import re
import threading
import unicodedata
from collections.abc import Container, Iterator, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    CondPageBreak,
    KeepTogether,
    ListFlowable,
    ListItem,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from eve.core import hostos
from eve.core.errors import EveError
from eve.meetings.paper import Block, Minutes, Template, blocks

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
DRAFT = "Bản nháp, chưa được duyệt"
_WORD_FONT = "Times New Roman"
#: Left, right, top, bottom in mm.
_LEFT, _RIGHT, _TOP, _BOTTOM = 30, 15, 20, 20
_WIDTH = 210 - _LEFT - _RIGHT
#: Widths of the columns of the tasks in mm.
_COLUMNS = (14, 81, 42, 28)
#: The two columns at the top and at the signatures.
_SIDES = (_WIDTH * 0.4, _WIDTH * 0.6)
_FONT_DIRS = (
    Path("/usr/share/fonts/truetype/liberation"),
    Path("/usr/share/fonts/truetype/liberation2"),
    Path("/usr/share/fonts/liberation-serif"),
)
_FACES = {"Regular": "", "Bold": "-Bold", "Italic": "-Italic"}
#: Windows brings Times New Roman, the font of the Word file, with every Vietnamese sign.
_WINDOWS_FACES = ("times.ttf", "timesbd.ttf", "timesi.ttf")


def _font_files() -> Iterator[list[Path]]:
    """Where the three faces may be, one place after the other."""
    if hostos.WINDOWS:
        fonts = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "Fonts"
        yield [fonts / name for name in _WINDOWS_FACES]
    for folder in _FONT_DIRS:
        yield [folder / f"LiberationSerif-{face}.ttf" for face in _FACES]


class NoFontError(EveError):
    """The font of the PDF is not installed on this server."""

    status_code = 503
    code = "no_font"


def _bold(line: str) -> tuple[str, bool]:
    return (line[1:], True) if line.startswith("*") else (line, False)


# ------------------------------------------------------------------------------------ Word
#: What XML, a Word file that is, cannot hold.
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def _run(paragraph: Any, text: str, *, bold: bool = False, italic: bool = False) -> Any:
    run = paragraph.add_run(_CONTROL.sub("", text))
    run.bold, run.italic = bold, italic
    return run


def _tight(paragraph: Any, *, center: bool = False, after: float = 0) -> Any:
    paragraph.paragraph_format.space_after = Pt(after)
    paragraph.paragraph_format.space_before = Pt(0)
    if center:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    return paragraph


def _page_number(paragraph: Any) -> None:
    for kind, text in (("begin", ""), ("", "PAGE"), ("end", "")):
        run = paragraph.add_run()
        if kind:
            mark = OxmlElement("w:fldChar")
            mark.set(qn("w:fldCharType"), kind)
        else:
            mark = OxmlElement("w:instrText")
            mark.set(qn("xml:space"), "preserve")
            mark.text = text
        run._r.append(mark)


def _widths(table: Any, widths: Sequence[float]) -> None:
    """Word goes by the cells, LibreOffice and Google Docs by the columns."""
    table.autofit = False
    for column, width in zip(table.columns, widths, strict=True):
        column.width = Mm(width)
        for cell in column.cells:
            cell.width = Mm(width)


def _word_columns(document: Any, left: Sequence[str], right: Sequence[str]) -> Any:
    """Two columns without lines around them."""
    table = document.add_table(rows=1, cols=2)
    _widths(table, _SIDES)
    for cell, lines in zip(table.rows[0].cells, (left, right), strict=True):
        for k, line in enumerate(lines):
            paragraph = cell.paragraphs[0] if k == 0 else cell.add_paragraph()
            text, bold = _bold(line)
            _run(_tight(paragraph, center=True), text, bold=bold).font.size = Pt(12)
    return table


def _word_block(document: Any, block: Block) -> None:
    if block.kind == "pair":
        _word_columns(document, block.left, block.right)
        _tight(document.add_paragraph(), after=0)
    elif block.kind == "title":
        for k, line in enumerate(block.items):
            paragraph = _tight(document.add_paragraph(), center=True, after=2 if k == 0 else 12)
            _run(paragraph, line, bold=True).font.size = Pt(14)
    elif block.kind == "fact":
        paragraph = _tight(document.add_paragraph(), after=4)
        _run(paragraph, f"{block.label}: ", bold=True)
        _run(paragraph, block.text)
    elif block.kind == "head":
        paragraph = _tight(document.add_paragraph(style="Heading 2"), after=4)
        paragraph.paragraph_format.space_before = Pt(10)
        _run(paragraph, block.text)
    elif block.kind == "items":
        for item in block.items:
            _run(_tight(document.add_paragraph(style="List Bullet"), after=3), item)
    elif block.kind == "table":
        _word_table(document, block.rows)
    elif block.kind == "text":
        paragraph = _tight(document.add_paragraph(), after=6)
        _run(paragraph, block.text)
        paragraph.paragraph_format.space_before = Pt(4)
    else:
        _tight(document.add_paragraph(), after=6)
        table = _word_columns(document, [], [])
        for cell, lines in zip(table.rows[0].cells, (block.left, block.right), strict=True):
            who, how, name = lines
            _run(_tight(cell.paragraphs[0], center=True), who, bold=True)
            _run(_tight(cell.add_paragraph(), center=True, after=60), how, italic=True)
            _run(_tight(cell.add_paragraph(), center=True), name, bold=True)
        _keep_row(table.rows[0])


def _keep_row(row: Any, *, repeat: bool = False) -> None:
    """The row is not cut at the end of a page; ``repeat``: it stands on every page."""
    properties = row._tr.get_or_add_trPr()
    properties.append(OxmlElement("w:cantSplit"))
    if repeat:
        properties.append(OxmlElement("w:tblHeader"))


def _word_table(document: Any, rows: Sequence[Sequence[str]]) -> None:
    table = document.add_table(rows=len(rows), cols=len(_COLUMNS), style="Table Grid")
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _widths(table, _COLUMNS)
    for r, (row, cells) in enumerate(zip(table.rows, rows, strict=True)):
        _keep_row(row, repeat=r == 0)
        for c, (cell, text) in enumerate(zip(row.cells, cells, strict=True)):
            paragraph = _tight(cell.paragraphs[0], center=r == 0 or c in (0, 3), after=3)
            paragraph.paragraph_format.space_before = Pt(3)
            _run(paragraph, text, bold=r == 0)


def _word_font(style: Any, size: float) -> None:
    style.font.name = _WORD_FONT
    style.font.size = Pt(size)
    style.font.color.rgb = None
    fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
    for name in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        fonts.set(qn(name), _WORD_FONT)
    for name in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if fonts.get(qn(name)) is not None:
            del fonts.attrib[qn(name)]


def to_docx(minutes: Minutes, template: Template, now: datetime) -> bytes:
    """The minutes as a Word file."""
    document = Document()
    _word_font(document.styles["Normal"], 13)
    _word_font(document.styles["Heading 2"], 13)
    section = document.sections[0]
    section.start_type = WD_SECTION.NEW_PAGE
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin, section.right_margin = Mm(_LEFT), Mm(_RIGHT)
    section.top_margin, section.bottom_margin = Mm(_TOP), Mm(_BOTTOM)
    section.header_distance = Mm(10)
    section.different_first_page_header_footer = True
    _page_number(_tight(section.header.paragraphs[0], center=True))
    if not minutes.approved:
        for part in (section.footer, section.first_page_footer):
            _run(_tight(part.paragraphs[0], center=True), DRAFT, italic=True)
    about = document.core_properties
    about.author = about.last_modified_by = "Eve"
    about.title = _CONTROL.sub("", f"Biên bản họp: {minutes.title}")[:255]
    about.comments = ""
    about.created = about.modified = now.replace(tzinfo=None)
    for block in blocks(minutes, template):
        _word_block(document, block)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


# ------------------------------------------------------------------------------------- PDF
_fonts = threading.Lock()


def _load_fonts() -> None:
    with _fonts:
        if "EveSerif" in pdfmetrics.getRegisteredFontNames():
            return
        for files in _font_files():
            if all(f.is_file() for f in files):
                for suffix, file in zip(_FACES.values(), files, strict=True):
                    pdfmetrics.registerFont(TTFont(f"EveSerif{suffix}", str(file)))
                pdfmetrics.registerFontFamily(
                    "EveSerif",
                    normal="EveSerif",
                    bold="EveSerif-Bold",
                    italic="EveSerif-Italic",
                    boldItalic="EveSerif-Bold",
                )
                return
        raise NoFontError("the font Liberation Serif is not installed")


#: Signs the font lacks that have a plain twin: hyphens and spaces that do not break.
_TWINS = str.maketrans(dict.fromkeys("\u2010\u2011\u2012\u2212", "-"))


def _plainer(text: str) -> str:
    """Text with the signs the font has: a cable "Cat-6" is no "Cat?6"."""
    kinds = ((ch, unicodedata.category(ch)) for ch in text)
    # The font draws a mark for U+200D, which joins the parts of an emoji it does not have.
    spaced = "".join(" " if kind == "Zs" else ch for ch, kind in kinds if kind != "Cf")
    return unicodedata.normalize("NFC", spaced).translate(_TWINS)


def _shown(text: str) -> str:
    """Text for the PDF: its own markup is no markup. What the font does not have becomes "?",
    so that nobody takes the rest for the whole."""
    known = _letters()
    kept = "".join(ch if ord(ch) in known else "?" if _seen(ch) else "" for ch in _plainer(text))
    return html.escape(" ".join(kept.split()), quote=False)


def _seen(ch: str) -> bool:
    """A letter or a sign of its own; not what only changes the one before it (the parts of an
    emoji) or steers the text."""
    return unicodedata.category(ch)[0] in "LNPS" and unicodedata.category(ch) != "Sk"


def _letters() -> Container[int]:
    font: Any = pdfmetrics.getFont("EveSerif")
    known: Container[int] = font.face.charToGlyph
    return known


def pdf_gaps(paper: Sequence[Block]) -> bool:
    """Whether the PDF will miss letters or signs of these minutes; Word has them all."""
    try:
        _load_fonts()
    except NoFontError:
        return False
    known = _letters()
    words = "".join(
        text
        for b in paper
        for text in (b.text, *b.items, *b.left, *b.right, *(cell for row in b.rows for cell in row))
    )
    return any(_seen(ch) and ord(ch) not in known for ch in _plainer(words))


def _styles() -> dict[str, ParagraphStyle]:
    base = ParagraphStyle(
        "base", fontName="EveSerif", fontSize=13, leading=17, spaceAfter=4, alignment=TA_JUSTIFY
    )
    return {
        "base": base,
        "center": ParagraphStyle(
            "center", base, fontSize=12, leading=16, alignment=TA_CENTER, spaceAfter=0
        ),
        "title": ParagraphStyle(
            "title", base, fontName="EveSerif-Bold", fontSize=14, leading=19, alignment=TA_CENTER
        ),
        "head": ParagraphStyle("head", base, fontName="EveSerif-Bold", spaceBefore=8),
        "cell": ParagraphStyle("cell", base, alignment=0, spaceAfter=0, leading=16),
    }


def _pdf_columns(left: list[Any], right: list[Any]) -> Table:
    table = Table([[left, right]], colWidths=[w * mm for w in _SIDES])
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return table


def _pdf_block(block: Block, style: dict[str, ParagraphStyle]) -> list[Any]:
    def lines(items: Sequence[str]) -> list[Any]:
        out = []
        for item in items:
            text, bold = _bold(item)
            shown = _shown(text)
            out.append(Paragraph(f"<b>{shown}</b>" if bold else shown, style["center"]))
        return out

    if block.kind == "pair":
        return [_pdf_columns(lines(block.left), lines(block.right)), Spacer(1, 12)]
    if block.kind == "title":
        return [*(Paragraph(_shown(t), style["title"]) for t in block.items), Spacer(1, 6)]
    if block.kind == "fact":
        return [Paragraph(f"<b>{_shown(block.label)}:</b> {_shown(block.text)}", style["base"])]
    if block.kind == "head":
        # Never alone at the end of a page.
        return [CondPageBreak(30 * mm), Paragraph(_shown(block.text), style["head"])]
    if block.kind == "items":
        items: list[Any] = [ListItem(Paragraph(_shown(t), style["base"])) for t in block.items]
        return [
            ListFlowable(
                items,
                bulletType="bullet",
                start="•",
                bulletFontName="EveSerif",
                bulletFontSize=13,
                leftIndent=16,
            )
        ]
    if block.kind == "text":
        return [Spacer(1, 4), Paragraph(_shown(block.text), style["base"])]
    if block.kind == "table":
        return [_pdf_table(block.rows, style)]
    sides = []
    for who, how, name in (block.left, block.right):
        shown = f"<i>{_shown(how)}</i>"
        sides.append(
            [
                Paragraph(f"<b>{_shown(who)}</b>", style["center"]),
                Paragraph(shown, style["center"]),
                Spacer(1, 60),
                Paragraph(f"<b>{_shown(name)}</b>", style["center"]),
            ]
        )
    return [KeepTogether([Spacer(1, 14), _pdf_columns(*sides)])]


def _pdf_table(rows: Sequence[Sequence[str]], style: dict[str, ParagraphStyle]) -> Table:
    center = ParagraphStyle("mid", style["cell"], alignment=TA_CENTER)
    data = []
    for r, cells in enumerate(rows):
        line = []
        for c, text in enumerate(cells):
            shown = _shown(text)
            middle = r == 0 or c in (0, 3)
            line.append(
                Paragraph(
                    f"<b>{shown}</b>" if r == 0 else shown, center if middle else style["cell"]
                )
            )
        data.append(line)
    table = Table(data, colWidths=[w * mm for w in _COLUMNS], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return table


def to_pdf(minutes: Minutes, template: Template) -> bytes:
    """The minutes as a PDF file."""
    _load_fonts()
    style = _styles()
    flow = [item for block in blocks(minutes, template) for item in _pdf_block(block, style)]

    def frame(canvas: Any, document: Any) -> None:
        canvas.saveState()
        canvas.setFont("EveSerif", 13)
        if document.page > 1:
            canvas.drawCentredString(A4[0] / 2, A4[1] - 13 * mm, str(document.page))
        if not minutes.approved:
            canvas.setFont("EveSerif-Italic", 11)
            canvas.drawCentredString(A4[0] / 2, 10 * mm, DRAFT)
        canvas.restoreState()

    out = io.BytesIO()
    document = SimpleDocTemplate(
        out, pagesize=A4,
        leftMargin=_LEFT * mm - 6, rightMargin=_RIGHT * mm - 6,
        topMargin=_TOP * mm - 6, bottomMargin=_BOTTOM * mm - 6,
        title=f"Biên bản họp: {minutes.title}", author="Eve", creator="Eve",
    )  # fmt: skip
    document.build(flow, onFirstPage=frame, onLaterPages=frame)
    return out.getvalue()
