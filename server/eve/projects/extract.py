# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Read the text of an uploaded project file (EVE-095, round 4: PDF, Word, Excel, TXT, MD, CSV).

Parsing untrusted files is the riskiest part of projects, so it never runs in the server
process: :func:`run_extraction` starts ``python -I -B -m eve.projects.extract`` with a time
limit, and the child caps its own memory and CPU time on Linux. A crash, a hang or a
decompression bomb ends only that child process. The child prints one JSON object on stdout.

Checks before parsing (A.8.7, A.8.26):

* the content must match the extension (``%PDF-`` for PDF, a ZIP with the expected part for
  .docx/.xlsx, no NUL byte for text files): a renamed executable is refused;
* Office files: limits on the number of ZIP entries and on the uncompressed size, and
  ``defusedxml`` so entity tricks in the XML are refused;
* the text returned is capped at ``max_chars``.
"""

from __future__ import annotations

import json
import os
import subprocess  # nosec B404  # runs our own module with a fixed argument list
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from eve.core import hostos

#: Extensions the owner may upload (round 4). Old binary .doc/.xls are not accepted.
FILE_TYPES = ("pdf", "docx", "xlsx", "txt", "md", "csv")
TEXT_TYPES = ("txt", "md", "csv")
MAX_ZIP_ENTRIES = 2000
MAX_UNZIPPED_BYTES = 200 * 1024 * 1024
MAX_PART_BYTES = 60 * 1024 * 1024
MAX_PDF_PAGES = 2000
MAX_SHEET_ROWS = 20000
WORKER_TIMEOUT = 90
WORKER_MEMORY_BYTES = 1024 * 1024 * 1024
WORKER_CPU_SECONDS = 80

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PKG_R = "{http://schemas.openxmlformats.org/package/2006/relationships}"


class ExtractError(Exception):
    """The file cannot be read. ``code`` is shown to the owner (translated in the web app)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Extracted:
    """Text of a file and whether it was cut at ``max_chars``."""

    text: str
    truncated: bool


def file_type(filename: str) -> str:
    """Lower-case extension if it is allowed, else raise ``unsupported_type``."""
    ext = Path(filename).suffix.lower().lstrip(".")
    if ext not in FILE_TYPES:
        raise ExtractError("unsupported_type")
    return ext


def check_magic(path: Path, ext: str, *, deep: bool = False) -> None:
    """Refuse a file whose bytes do not match its extension.

    The server process calls this with ``deep=False``: it only reads the first bytes. Reading
    a ZIP's directory (``deep=True``) can cost a lot of memory for a crafted archive, so that
    part runs in the limited child process only.
    """
    with path.open("rb") as handle:
        head = handle.read(8192)
    if not head:
        raise ExtractError("empty_file")
    if ext == "pdf":
        if not head.startswith(b"%PDF-"):
            raise ExtractError("content_mismatch")
    elif ext in ("docx", "xlsx"):
        if not head.startswith(b"PK\x03\x04"):
            raise ExtractError("content_mismatch")
        if not deep:
            return
        part = "word/document.xml" if ext == "docx" else "xl/workbook.xml"
        try:
            with zipfile.ZipFile(path) as archive:
                names = archive.namelist()
        except zipfile.BadZipFile as exc:
            raise ExtractError("content_mismatch") from exc
        if part not in names:
            raise ExtractError("content_mismatch")
        if any(n.lower().endswith("vbaproject.bin") for n in names):
            raise ExtractError("macro_not_allowed")
    elif b"\x00" in head:
        raise ExtractError("content_mismatch")


# --------------------------------------------------------------------- parsers (child only)


def _xml(archive: zipfile.ZipFile, name: str) -> Any:
    from defusedxml import ElementTree  # child process only

    info = archive.getinfo(name)
    if info.file_size > MAX_PART_BYTES:
        raise ExtractError("too_large")
    return ElementTree.fromstring(archive.read(info))


def _open_zip(path: Path) -> zipfile.ZipFile:
    archive = zipfile.ZipFile(path)
    infos = archive.infolist()
    if len(infos) > MAX_ZIP_ENTRIES or sum(i.file_size for i in infos) > MAX_UNZIPPED_BYTES:
        archive.close()
        raise ExtractError("too_large")
    return archive


def _docx(path: Path) -> str:
    with _open_zip(path) as archive:
        root = _xml(archive, "word/document.xml")
    lines: list[str] = []
    for para in root.iter(f"{_W}p"):
        parts: list[str] = []
        for node in para.iter():
            if node.tag == f"{_W}t" and node.text:
                parts.append(node.text)
            elif node.tag == f"{_W}tab":
                parts.append("\t")
            elif node.tag in (f"{_W}br", f"{_W}cr"):
                parts.append("\n")
        lines.append("".join(parts))
    return "\n".join(lines)


def _xlsx(path: Path) -> str:
    with _open_zip(path) as archive:
        names = set(archive.namelist())
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            for item in _xml(archive, "xl/sharedStrings.xml").iter(f"{_S}si"):
                shared.append("".join(t.text or "" for t in item.iter(f"{_S}t")))
        rels: dict[str, str] = {}
        if "xl/_rels/workbook.xml.rels" in names:
            for rel in _xml(archive, "xl/_rels/workbook.xml.rels").iter(f"{_PKG_R}Relationship"):
                target = (rel.get("Target") or "").lstrip("/")
                rels[rel.get("Id") or ""] = target if target.startswith("xl/") else f"xl/{target}"
        out: list[str] = []
        rows_left = MAX_SHEET_ROWS
        for sheet in _xml(archive, "xl/workbook.xml").iter(f"{_S}sheet"):
            target = rels.get(sheet.get(f"{_R}id") or "", "")
            if target not in names or rows_left <= 0:
                continue
            out.append(f"## {sheet.get('name') or 'Sheet'}")
            for row in _xml(archive, target).iter(f"{_S}row"):
                cells: list[str] = []
                for cell in row.iter(f"{_S}c"):
                    kind = cell.get("t")
                    if kind == "inlineStr":
                        cells.append("".join(t.text or "" for t in cell.iter(f"{_S}t")))
                        continue
                    value = cell.find(f"{_S}v")
                    raw = value.text if value is not None and value.text else ""
                    if kind == "s" and raw.isdigit() and int(raw) < len(shared):
                        cells.append(shared[int(raw)])
                    else:
                        cells.append(raw)
                if any(c.strip() for c in cells):
                    out.append(" | ".join(c.strip() for c in cells))
                rows_left -= 1
                if rows_left <= 0:
                    break
    return "\n".join(out)


def _pdf(path: Path) -> str:
    from pypdf import PdfReader  # child process only
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExtractError("encrypted")
        pages = []
        for i, page in enumerate(reader.pages):
            if i >= MAX_PDF_PAGES:
                break
            pages.append(page.extract_text() or "")
    except PdfReadError as exc:
        raise ExtractError("unreadable") from exc
    return "\n\n".join(pages)


def _text(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    return raw.decode("utf-8-sig", errors="replace")


def extract_text(path: Path, ext: str, max_chars: int) -> Extracted:
    """Parse one file (call in the child process). Raises :class:`ExtractError`."""
    check_magic(path, ext, deep=True)
    parser = {"pdf": _pdf, "docx": _docx, "xlsx": _xlsx}.get(ext, _text)
    try:
        text = parser(path)
    except ExtractError:
        raise
    except (zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise ExtractError("unreadable") from exc
    text = text.replace("\x00", "").replace("\r\n", "\n")
    if not text.strip():
        raise ExtractError("no_text")
    if len(text) > max_chars:
        return Extracted(text[:max_chars], True)
    return Extracted(text, False)


def _limit_self() -> None:
    """Cap the child's own memory and CPU time (set inside the child: thread-safe)."""
    try:
        import resource  # POSIX only
    except ImportError:  # pragma: no cover - Windows
        hostos.limit_self(WORKER_MEMORY_BYTES, WORKER_CPU_SECONDS, processes=1)
        return
    resource.setrlimit(resource.RLIMIT_AS, (WORKER_MEMORY_BYTES, WORKER_MEMORY_BYTES))
    resource.setrlimit(resource.RLIMIT_CPU, (WORKER_CPU_SECONDS, WORKER_CPU_SECONDS))


def run_extraction(path: Path, ext: str, max_chars: int) -> Extracted:
    """Parse ``path`` in a separate, limited Python process."""
    env = {
        **hostos.system_env(),
        "PATH": os.environ.get("PATH", hostos.default_path()),
        "LC_ALL": "C.UTF-8",
    }
    try:
        result = subprocess.run(  # noqa: S603  # nosec B603  # fixed argv, no shell
            [
                sys.executable,
                "-I",
                "-B",
                "-X",
                "utf8",  # "-I" ignores PYTHONIOENCODING: Windows would answer in cp1252
                "-m",
                "eve.projects.extract",
                str(path),
                ext,
                str(max_chars),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,  # never kept: a noisy parser cannot fill memory
            cwd=path.parent,
            timeout=WORKER_TIMEOUT,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ExtractError("timeout") from exc
    try:
        data = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ExtractError("unreadable") from exc
    if not isinstance(data, dict):
        raise ExtractError("unreadable")
    if "error" in data:
        raise ExtractError(str(data["error"])[:40])
    return Extracted(str(data.get("text", ""))[:max_chars], bool(data.get("truncated")))


def main(argv: list[str]) -> int:
    """Child entry point: ``extract.py <path> <ext> <max_chars>`` -> one JSON line."""
    try:
        _limit_self()
        if len(argv) != 3 or argv[1] not in FILE_TYPES:
            raise ExtractError("bad_arguments")
        found = extract_text(Path(argv[0]), argv[1], int(argv[2]))
        payload: dict[str, Any] = {"text": found.text, "truncated": found.truncated}
    except ExtractError as exc:
        payload = {"error": exc.code}
    except MemoryError:
        payload = {"error": "too_large"}
    except Exception:  # any parser bug: report, never print file content or a traceback
        payload = {"error": "unreadable"}
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised through run_extraction
    raise SystemExit(main(sys.argv[1:]))
