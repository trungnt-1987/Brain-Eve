# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Copy the project descriptions of eveone.vn into the wiki (v0.1.2; no review, the owner's
choice).

A daily job, off until the owner turns it on in Tự học, reads the home page of eveone.vn and
the pages it links on the same site, takes what stands under each project's name **word for
word** (no Model touches it) and writes ``wiki/eveone/du-an.md`` in one commit. What keeps it
safe without a review: only that site is ever asked, a line that holds a secret or reads like
an instruction is left out and noted in ``wiki/_open-questions.md``, a network failure keeps
the old page, and every change is one git commit that can be reverted.
"""

from __future__ import annotations

import asyncio
import re
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

import httpx

from eve.brain.notes import fold, render_note, split_frontmatter
from eve.brain.store import BrainStore
from eve.core.db import utcnow
from eve.core.errors import EveError
from eve.jobs.schedule import Schedule, ScheduleKind
from eve.jobs.service import JobAction, JobsService, JobView
from eve.learning import wiki_pages
from eve.learning.safety import screen
from eve.mcp.types import ToolError
from eve.tools.web import Resolver, WebFetcher, system_resolver

HOME_URL = "https://eveone.vn/"
DOMAIN = "eveone.vn"
#: The only hosts ever asked, redirects included.
HOSTS = frozenset({DOMAIN, f"www.{DOMAIN}"})
PAGE_PATH = "wiki/eveone/du-an.md"
MAX_PAGES = 20
MAX_PAGE_BYTES = 200_000
MAX_LINES = 120
MAX_LINKS = 10
#: The whole reading of the site, seconds.
SYNC_SECONDS = 300
NO_DESCRIPTION = "chưa có mô tả"

JOB_NAME = "Cập nhật dự án EveOne"
CRON = "0 3 * * *"

TITLE = "Dự án EveOne"
HOOK = "Mô tả các dự án của EveOne, chép nguyên văn từ eveone.vn"
INTRO = "Chép nguyên văn từ eveone.vn. Sửa tay trang này sẽ bị ghi đè khi trang web đổi."

#: The starting page, until the first run: the one sentence each project has on the home page
#: (read 13/12/2026).
SEED: tuple[tuple[str, str, str], ...] = (
    (
        "EveApp",
        "Xây dựng website, phần mềm và ứng dụng của riêng bạn, với các chức năng & mục đích "
        "đúng yêu cầu bạn đưa ra.",
        "https://eveapp.eveone.vn/",
    ),
    (
        "4Temp",
        "Xử lý ảnh bằng Photoshop, Illustrator cho khách quốc tế: chỉnh màu, tách nền, "
        "retouch, thiết kế ấn phẩm TMĐT.",
        "https://4temp.eveone.vn/",
    ),
    (
        "EveBrain",
        "Trợ lý AI riêng cho mỗi cá nhân: ghi nhớ tài liệu, tóm tắt email, soạn báo cáo và "
        "nhắc việc chỉ bằng một tin nhắn.",
        "https://eve.eveone.vn/",
    ),
    (
        "EveWiFi",
        "Wifi Marketing đưa thương hiệu, giới thiệu sản phẩm, chính sách ưu đãi của bạn đến "
        "với khách hàng ngay trên mạng Wi\u2011Fi miễn phí.",
        "https://wifi.eveone.vn/",
    ),
    (
        "EveSystem",
        "Công cụ riêng cho IT: Vận hành hạ tầng & hệ thống, lịch sử bảo trì, sơ đồ hệ thống, "
        "quản lý vật tư thiết bị IT, nhật ký và quản lý ticket hỗ trợ.",
        "https://sys.eveone.vn/",
    ),
    (
        "EveOffice",
        "Số hoá quy trình doanh nghiệp: quản lý dự án, công việc, tạo việc, giao việc, nhắc "
        "hạn, duyệt đề xuất trên máy tính và điện thoại.",
        "https://office.eveone.vn/",
    ),
)
PROJECTS = tuple(name for name, _, _ in SEED)

_VOID = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}
)
_SKIP = frozenset({"script", "style", "noscript", "template", "svg", "head", "form", "button"})
_HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
_BLOCK = frozenset(
    {"address", "article", "aside", "blockquote", "dd", "div", "dl", "dt", "figcaption"}
    | {"figure", "footer", "header", "li", "main", "nav", "ol", "p", "section", "table"}
    | {"td", "th", "tr", "ul"}
    | set(_HEADINGS)
)
_MAX_DEPTH = 100


class OffSiteError(ToolError):
    """A link or redirect that leaves eveone.vn; it is never followed."""


# -- HTML -------------------------------------------------------------------------------------


class Node:
    """One element of a page; ``children`` are elements and text, in order."""

    def __init__(self, tag: str, attrs: dict[str, str], parent: Node | None) -> None:
        self.tag = tag
        self.attrs = attrs
        self.parent = parent
        self.children: list[Node | str] = []

    def walk(self) -> Iterator[Node]:
        """This element and every element inside it."""
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.walk()


class _Tree(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("", {}, None)
        self._stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # A <p> or <li> left open ends where the next block starts.
        top = self._stack[-1].tag
        if (top == "p" and tag in _BLOCK) or (top == "li" and tag == "li"):
            self._stack.pop()
        node = Node(tag, {k: v or "" for k, v in attrs}, self._stack[-1])
        self._stack[-1].children.append(node)
        if tag not in _VOID and len(self._stack) < _MAX_DEPTH:
            self._stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self._stack) - 1, 0, -1):
            if self._stack[index].tag == tag:
                del self._stack[index:]
                return

    def handle_data(self, data: str) -> None:
        self._stack[-1].children.append(data)


def parse(html: str) -> Node:
    """The element tree of a page."""
    parser = _Tree()
    parser.feed(html)
    parser.close()
    return parser.root


def _lines(nodes: list[Node | str]) -> list[str]:
    """The text of ``nodes`` as Markdown lines, one per block element, words untouched."""
    lines: list[str] = []
    buffer: list[str] = []

    def flush(prefix: str, suffix: str = "") -> None:
        text = " ".join("".join(buffer).split()).replace("[[", "[ [")
        buffer.clear()
        if not text:
            return
        if text.startswith("#"):
            text = "\\" + text  # never a heading of our page
        line = f"{prefix}{text}{suffix}"
        if not lines or lines[-1] != line:
            lines.append(line)

    def visit(node: Node | str, prefix: str, suffix: str) -> None:
        if isinstance(node, str):
            buffer.append(node)
            return
        if node.tag in _SKIP:
            return
        if node.attrs.get("role") == "img" and node.attrs.get("aria-label"):
            buffer.append(f" {node.attrs['aria-label']} ")
            return
        if node.tag == "br":
            buffer.append(" ")
            return
        block = node.tag in _BLOCK
        inner, end = prefix, suffix
        if block:
            flush(prefix, suffix)
            if node.tag == "li":
                inner = "- "
            elif node.tag in _HEADINGS:
                inner, end = "**", "**"
        for child in node.children:
            visit(child, inner, end)
        if block:
            flush(inner, end)
        elif node.tag == "a":
            buffer.append(" ")

    for node in nodes:
        visit(node, "", "")
    flush("")
    return lines[:MAX_LINES]


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", fold(name))


def _heading_key(node: Node) -> str:
    return _key("".join(_lines(list(node.children))).strip("*")) if node.tag in _HEADINGS else ""


def _has_heading(node: Node, level: int, but: Node) -> bool:
    return any(n is not but and _HEADINGS.get(n.tag, 9) <= level for n in node.walk())


def _block(heading: Node) -> list[Node | str]:
    """What belongs to a heading: its card or section, else what follows it up to the next
    heading of the same or a higher level."""
    level = _HEADINGS[heading.tag]
    ancestor = heading.parent
    while ancestor is not None:
        if ancestor.tag in {"section", "article", "li"}:
            if not _has_heading(ancestor, level, heading):
                return _without(ancestor, heading)
            break
        ancestor = ancestor.parent
    if heading.parent is None:
        return []
    siblings = heading.parent.children
    after: list[Node | str] = []
    for child in siblings[siblings.index(heading) + 1 :]:
        if isinstance(child, Node) and _has_heading(child, level, heading):
            break
        after.append(child)
    return after


def _without(node: Node, skip: Node) -> list[Node | str]:
    """The children of ``node`` with the element ``skip`` taken out, however deep it is."""
    kept: list[Node | str] = []
    for child in node.children:
        if child is skip:
            continue
        if isinstance(child, Node) and any(n is skip for n in child.walk()):
            copy = Node(child.tag, child.attrs, child.parent)
            copy.children = _without(child, skip)
            kept.append(copy)
        else:
            kept.append(child)
    return kept


def _site_link(base: str, href: str, hosts_only: bool) -> str | None:
    """``href`` as a clean https link of the site (no query, no fragment), or None."""
    try:
        parts = urlsplit(urljoin(base, href.strip()))
        host = parts.hostname or ""
    except ValueError:
        return None
    if parts.scheme not in {"http", "https"} or parts.username or parts.password:
        return None
    allowed = host in HOSTS if hosts_only else host == DOMAIN or host.endswith(f".{DOMAIN}")
    path = parts.path or "/"
    if not allowed or path.startswith("/cdn-cgi/") or len(path) > 200:
        return None
    if any(c.isspace() or not c.isprintable() for c in host + path):  # words, not an address
        return None
    return f"https://{host}{path}"


@dataclass(frozen=True)
class Section:
    """What one page says about one project."""

    lines: list[str]
    links: list[str]
    url: str


def sections(url: str, root: Node) -> dict[str, Section]:
    """The projects one page describes, keyed by project name."""
    names = {_key(name): name for name in PROJECTS}
    found: dict[str, Section] = {}
    for node in root.walk():
        name = names.get(_heading_key(node))
        if name is None:
            continue
        block = _block(node)
        elements = [n for child in block if isinstance(child, Node) for n in child.walk()]
        above = node.parent
        while above is not None:  # a whole card may be the link
            elements.append(above)
            above = above.parent
        links = [_site_link(url, n.attrs.get("href", ""), False) for n in elements if n.tag == "a"]
        section = Section(
            _lines(block),
            list(dict.fromkeys(link for link in links if link and link != HOME_URL))[:MAX_LINKS],
            url,
        )
        if section.lines and _size(section) > _size(found.get(name)):
            found[name] = section
    return found


def _size(section: Section | None) -> int:
    return sum(len(line) for line in section.lines) if section else 0


# -- the page -----------------------------------------------------------------------------


def _text_of(lines: list[str], links: list[str]) -> str:
    out = ""
    for index, line in enumerate(lines):
        # List items stay together, other lines are paragraphs of their own.
        together = index and line.startswith("- ") and lines[index - 1].startswith("- ")
        out += ("\n" if together else "\n\n" if index else "") + line
    if links:
        out += "\n\nLiên kết:\n\n" + "\n".join(f"- {link}" for link in links)
    return out


def _body(texts: dict[str, str], others: dict[str, str] | None = None) -> str:
    parts = [f"# {TITLE}", INTRO]
    parts += [f"## {name}\n\n{texts.get(name) or NO_DESCRIPTION}" for name in PROJECTS]
    # Sections that are not projects (a "Mâu thuẫn" note from learning) stay.
    parts += [f"## {name}\n\n{text}" for name, text in (others or {}).items()]
    return "\n\n".join(parts) + "\n"


def _old_texts(body: str) -> dict[str, str]:
    chunks = re.split(r"^## (.+)$", body, flags=re.MULTILINE)
    pairs = zip(chunks[1::2], chunks[2::2], strict=True)
    out: dict[str, str] = {}
    for name, text in pairs:  # a heading twice (two additions on one day) keeps both
        key = name.strip()
        out[key] = f"{out[key]}\n\n{text.strip()}" if key in out else text.strip()
    return out


class EveOneSync:
    """Reads eveone.vn and writes the wiki page of its projects."""

    def __init__(
        self,
        brain: BrainStore,
        lock: threading.Lock,
        zone: Callable[[], ZoneInfo],
        *,
        clock: Callable[[], datetime] = utcnow,
        resolver: Resolver = system_resolver,
        transport: httpx.AsyncBaseTransport | None = None,
        audit: Callable[[str], None] = lambda path: None,
    ) -> None:
        self.audit = audit
        self.brain = brain
        self._lock = lock
        self._zone = zone
        self._clock = clock
        self.resolver = resolver
        self.transport = transport

    # -- reading the site ---------------------------------------------------------------------

    def _fetcher(self) -> WebFetcher:
        def only_site(host: str) -> None:  # every hop, so a redirect cannot leave the site
            if host not in HOSTS:
                raise OffSiteError(f"{host} is not {DOMAIN}")

        return WebFetcher(
            max_bytes=MAX_PAGE_BYTES,
            ports=[443],
            resolver=self.resolver,
            transport=self.transport,
            host_check=only_site,
        )

    async def _page(self, fetcher: WebFetcher, url: str) -> tuple[str, Node] | None:
        final, ctype, body = await fetcher.fetch(url)
        if urlsplit(final).hostname not in HOSTS:
            raise OffSiteError(f"{url} leaves {DOMAIN}")
        if "html" not in ctype:
            return None
        match = re.search(r"charset=([\w-]+)", ctype)
        try:
            text = body.decode(match.group(1) if match else "utf-8", errors="replace")
        except LookupError:
            text = body.decode("utf-8", errors="replace")
        return final, await asyncio.to_thread(parse, text)  # keep the event loop free

    async def _pages(self) -> list[tuple[str, Node]]:
        """The home page and the pages of the same site it links, in its language. A broken
        link is passed over; a network or server failure stops the run."""
        fetcher = self._fetcher()
        home = await self._page(fetcher, HOME_URL)
        if home is None:
            raise ToolError("the home page is not a web page")
        links: dict[str, None] = {}
        for node in home[1].walk():
            if node.tag == "a" and (link := _site_link(home[0], node.attrs.get("href", ""), True)):
                links[link] = None
        links.pop(HOME_URL, None)
        links.pop(home[0], None)
        language = _language(home[1])
        pages = [home]
        for url in list(links)[: MAX_PAGES - 1]:
            try:
                page = await self._page(fetcher, url)
            except OffSiteError:
                continue
            except ToolError as exc:
                if str(exc).startswith("HTTP 4"):
                    continue
                raise
            if page is not None and _language(page[1]) == language:
                pages.append(page)
        return pages

    async def run(self) -> str:
        """Read the site and update the page. Returns one line for the job history."""
        try:
            # A server that trickles its answer must not hold the job for hours.
            pages = await asyncio.wait_for(self._pages(), SYNC_SECONDS)
        except (ToolError, httpx.HTTPError, TimeoutError) as exc:
            reason = str(exc) or type(exc).__name__
            raise EveError(f"không đọc được {DOMAIN}, giữ tệp cũ: {reason}") from exc
        return await asyncio.to_thread(self._save, pages)

    def _save(self, pages: list[tuple[str, Node]]) -> str:
        found: dict[str, Section] = {}
        links: dict[str, dict[str, None]] = {}  # from every page that names the project
        for url, root in pages:
            for name, section in sections(url, root).items():
                links.setdefault(name, {}).update(dict.fromkeys(section.links))
                if _size(section) > _size(found.get(name)):
                    found[name] = section
        if not found:
            raise EveError(f"không thấy dự án nào trên {DOMAIN}, giữ tệp cũ")
        found = {n: replace(s, links=list(links[n])[:MAX_LINKS]) for n, s in found.items()}
        return self._write(found, [url for url, _ in pages])

    # -- writing the wiki ---------------------------------------------------------------------

    def _text(self, path: str) -> str | None:
        full = self.brain.root / path
        return full.read_text(encoding="utf-8", errors="replace") if full.is_file() else None

    def _now(self) -> datetime:
        return self._clock().astimezone(self._zone())

    def _write(self, found: dict[str, Section], urls: list[str]) -> str:
        now = self._now()
        day = now.date().isoformat()
        dropped: list[tuple[str, str]] = []
        texts: dict[str, str] = {}
        for name, section in found.items():
            kept: list[str] = []
            reasons: set[str] = set()
            for line in section.lines:
                why = screen(line)
                reasons.update(why)
                if not why:
                    kept.append(line)
            # An instruction split over several lines: the whole section goes.
            joined = screen(" ".join(kept))
            if joined:
                reasons.update(joined)
                kept = []
            if reasons:
                why_text = ", ".join(sorted(reasons))
                dropped.append((f"eveone {name}", f"bỏ đoạn ({why_text}) ở {section.url}"))
            if kept:
                texts[name] = _text_of(kept, section.links)

        with self._lock:
            old = self._text(PAGE_PATH)
            front, old_body = split_frontmatter(old) if old is not None else ({}, "")
            previous = _old_texts(old_body)
            for name, text in previous.items():
                if name not in texts and text != NO_DESCRIPTION:
                    texts[name] = text
            others = {n: t for n, t in previous.items() if n not in PROJECTS}
            body = _body(texts, others)
            files: dict[str, str] = {}
            changed = body.strip() != old_body.strip()
            if changed:
                self._page_files(files, body, urls, now, front, old is None)
            questions = self._text(wiki_pages.OPEN_QUESTIONS) or ""
            for subject, reason in dropped:
                if f"{subject}: {reason}" not in questions:
                    questions = wiki_pages.open_question(questions or None, day, subject, reason)
                    files[wiki_pages.OPEN_QUESTIONS] = questions
            if files:
                self.brain.write_many(
                    files, message="wiki: cập nhật dự án EveOne từ eveone.vn", create_only=False
                )
                self.audit(PAGE_PATH)
        note = f", bỏ {len(dropped)} đoạn đáng ngờ (xem _open-questions)" if dropped else ""
        if not changed:
            return f"Đã đọc {len(urls)} trang, không có gì đổi{note}."
        return f"Đã cập nhật {PAGE_PATH} từ {len(urls)} trang, {len(found)} dự án{note}."

    def _page_files(
        self,
        files: dict[str, str],
        body: str,
        urls: list[str],
        now: datetime,
        old_front: dict[str, object],
        new: bool,
        *,
        fetched: bool = True,
    ) -> None:
        day = now.date().isoformat()
        front: dict[str, object] = {
            "title": TITLE,
            "type": "wiki",
            "status": "active",
            "hook": HOOK,
            "source": HOME_URL,
            "sources": urls,
            "created": old_front.get("created") or day,
            "updated": day,
            "tags": ["wiki", "eveone"],
            # Text of a web site: whoever reads it is guarded as after a web page (SR-01).
            "untrusted": True,
        }
        if fetched:
            front["fetched_at"] = now.isoformat(timespec="seconds")
        files[PAGE_PATH] = render_note(front, body)
        files[wiki_pages.INDEX] = wiki_pages.index_add(
            self._text(wiki_pages.INDEX), PAGE_PATH, TITLE, HOOK
        )
        what = "eveone | tạo trang dự án" if new else "eveone | cập nhật dự án từ eveone.vn"
        files[wiki_pages.LOG] = wiki_pages.log_add(self._text(wiki_pages.LOG), day, [], [], what)

    def seed(self) -> bool:
        """Write the starting page when there is none yet."""
        with self._lock:
            if self._text(PAGE_PATH) is not None:
                return False
            texts = {name: _text_of([sentence], [link]) for name, sentence, link in SEED}
            files: dict[str, str] = {}
            self._page_files(files, _body(texts), [HOME_URL], self._now(), {}, True, fetched=False)
            self.brain.write_many(
                files, message="wiki: tệp khởi đầu dự án EveOne", create_only=False
            )
        self.audit(PAGE_PATH)
        return True


def _language(root: Node) -> str:
    for node in root.walk():
        if node.tag == "html":
            return node.attrs.get("lang", "").split("-")[0].lower()
    return ""


# -- the daily job ----------------------------------------------------------------------------


def job_of(jobs: JobsService) -> JobView | None:
    """The scheduled job that runs the sync, when there is one."""
    return next((job for job in jobs.all() if job.action == JobAction.SITE_SYNC), None)


def set_on(jobs: JobsService, on: bool, *, zone_name: str, actor: str) -> JobView | None:
    """Turn the daily run on or off. The job stays when off, with its history."""
    found = [job for job in jobs.all() if job.action == JobAction.SITE_SYNC]
    if found:
        # a copy made on the Tasks page goes off, so the sync runs once and "off" is off
        for extra in found[1:]:
            jobs.update(extra.id, enabled=False, actor=actor)
        return jobs.update(found[0].id, enabled=on, actor=actor)
    if not on:
        return None
    return jobs.create(
        JOB_NAME,
        Schedule(ScheduleKind.CRON, zone_name, cron=CRON),
        JobAction.SITE_SYNC,
        HOME_URL,
        actor=actor,
    )
