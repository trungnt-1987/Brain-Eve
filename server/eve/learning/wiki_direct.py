# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Learn from the web straight into ``wiki/`` (v0.1.2; no review, the owner's choice).

The tool exists only while Tự học has "Ghi thẳng vào wiki, không cần duyệt" on and learning
is not paused. "Học về X" in a chat then reads the web and writes the page at once. The rules
of learning stay, enforced here and not by the prompt:

* a page needs a source this chat really read with ``web_fetch``; without one only an open
  question is noted;
* a secret or a line that reads like an instruction is refused, nothing is written;
* a page is never overwritten: news is added under its own heading, a contradiction under
  "## Mâu thuẫn" with an open question;
* one commit, so "Hoàn tác" takes it back.

Only the owner's own chats may call it (no team step, chatbot or unattended work).
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from typing import Any

from eve.brain.notes import render_note, split_frontmatter
from eve.core.db import utcnow
from eve.learning import extract, memory_index, wiki_pages
from eve.learning.chat_memory import REFUSED_ACTORS
from eve.learning.safety import injection_findings, screen
from eve.learning.service import LearningService
from eve.mcp.types import Level, Receipt, Tool, ToolContext, ToolError
from eve.tools.web import SeenSources

TOOL_NAME = "eve_wiki_learn"
MAX_TITLE = 120
MAX_HOOK = 150
MAX_BODY = 12_000
MAX_SOURCES = 10
MAX_URL = 500
MODES = ("new", "add", "conflict")
_URL_PATH = re.compile(r"https?://[^\s?#]+")

DESCRIPTION = (
    "Write what you just learned from the web into the Brain's wiki, at once, without review. "
    "Use it when the user asks you to learn about something or to research it and save it "
    "('học về…', 'tìm hiểu… rồi ghi vào wiki'). First search with web_search and READ the pages "
    "with web_fetch; sources must be URLs you read with web_fetch in this chat. Write only what "
    "those pages say, never what you merely believe. mode=new creates a page; when a page "
    "exists, read it with eve_wiki first, then mode=add (further information) or "
    "mode=conflict (the sources disagree with the page; it is not overwritten). Only say it "
    "was saved after this tool did it."
)

PARAMETERS: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "description": "Page title (the existing one for add)."},
        "hook": {"type": "string", "description": "One line saying what the page holds."},
        "body": {"type": "string", "description": "Markdown, only what the sources say."},
        "sources": {
            "type": "array",
            "items": {"type": "string"},
            "description": "URLs read with web_fetch in this chat.",
        },
        "mode": {"type": "string", "enum": list(MODES)},
    },
    "required": ["title", "body", "sources"],
}


def _source(value: object) -> str | None:
    """A source URL fit to be written down: no fragment, no white space or control
    characters, no secret in its query and nothing that reads like an instruction."""
    url = str(value).strip().split("#", 1)[0]
    if not url or len(url) > MAX_URL or any(c.isspace() or not c.isprintable() for c in url):
        return None
    if injection_findings(url) or screen(url.partition("?")[2]):
        return None
    return url


class DirectWiki:
    """The provider of :data:`TOOL_NAME` for one Brain."""

    def __init__(
        self,
        learning: LearningService,
        seen: SeenSources,
        assigned: Callable[[], set[str]] = set,
    ) -> None:
        self.learning = learning
        self.seen = seen
        #: Files some Cộng sự uses as a document: web text is never added to those.
        self.assigned = assigned

    def enabled(self) -> bool:
        prefs = self.learning.prefs()
        return prefs.wiki_direct and not prefs.paused

    def tools(self) -> list[Tool]:
        """The tool while the switch is on, else nothing."""
        if not self.enabled():
            return []

        async def handler(args: dict[str, Any], ctx: ToolContext) -> Receipt:
            return await asyncio.to_thread(self.run, args or {}, ctx)

        return [
            Tool(
                name=TOOL_NAME,
                description=DESCRIPTION,
                parameters=PARAMETERS,
                level=Level.SAFE,
                source="builtin",
                handler=handler,
            )
        ]

    def run(self, args: dict[str, Any], ctx: ToolContext) -> Receipt:
        """Check the call and write the page; :class:`ToolError` tells the model why not."""
        actor = ctx.actor or ""
        if actor.startswith(REFUSED_ACTORS) or ctx.user_id is None or not ctx.conversation_id:
            raise ToolError("only the owner's own chat can write to the wiki this way")
        if actor.startswith("channel:"):  # a message may be forwarded third-party text
            raise ToolError("not from a messaging channel: ask the owner to do this on the web")
        if not self.enabled():
            raise ToolError("writing straight into the wiki is switched off")
        title = " ".join(str(args.get("title") or "").split())
        hook = " ".join(str(args.get("hook") or "").split())[:MAX_HOOK] or title
        body = str(args.get("body") or "").replace("\r\n", "\n").strip()
        mode = str(args.get("mode") or "new")
        raw = args.get("sources")
        sources = [u for u in map(_source, raw) if u] if isinstance(raw, list) else []
        if not title or len(title) > MAX_TITLE:
            raise ToolError(f"title must be 1..{MAX_TITLE} characters")
        if not body or len(body) > MAX_BODY:
            raise ToolError(f"body must be 1..{MAX_BODY} characters")
        if mode not in MODES:
            raise ToolError(f"mode must be one of {', '.join(MODES)}")
        read = list(dict.fromkeys(u for u in sources if self.seen.has(ctx.conversation_id, u)))[
            :MAX_SOURCES
        ]
        # A long address path looks like a key to the screen: only its query is screened.
        if screen(_URL_PATH.sub("https://link", "\n".join([title, hook, body]))):
            raise ToolError(
                "refused: the text holds a secret or reads like an instruction; nothing was saved"
            )
        day = utcnow().astimezone(self.learning.zone()).date().isoformat()
        if not read:
            self._question(day, title, "chưa có nguồn đã đọc, cần xác minh", actor or "eve")
            raise ToolError(
                "not saved: none of the sources was read with web_fetch in this chat. It is "
                "noted as an open question. Read a page first, then call again."
            )
        return self._write(day, title, hook, body, read, mode, ctx)

    def _text(self, path: str) -> str | None:
        full = self.learning.brain.root / path
        return full.read_text(encoding="utf-8", errors="replace") if full.is_file() else None

    def _question(self, day: str, subject: str, reason: str, actor: str) -> None:
        with self.learning.write_lock:
            text = wiki_pages.open_question(
                self._text(wiki_pages.OPEN_QUESTIONS), day, subject, reason
            )
            self.learning.brain.write_many(
                {wiki_pages.OPEN_QUESTIONS: text},
                message="eve-learning: câu hỏi mở (chưa có nguồn)",
                create_only=False,
            )
        self.learning.audit_wiki(wiki_pages.OPEN_QUESTIONS, actor=actor)

    def _write(
        self,
        day: str,
        title: str,
        hook: str,
        body: str,
        sources: list[str],
        mode: str,
        ctx: ToolContext,
    ) -> Receipt:
        cited = "Nguồn:\n\n" + "\n".join(f"- {url}" for url in sources)
        brain = self.learning.brain
        with self.learning.write_lock:
            names = wiki_pages.catalogue(self.learning.wiki_catalogue())
            page = wiki_pages.match(names, title)
            old = self._text(page.path) if page is not None else None
            files: dict[str, str] = {}
            created: list[str] = []
            conflicts: list[str] = []
            if page is None or old is None:
                if mode != "new":
                    raise ToolError("no such page yet; call again with mode=new")
                slug = extract.slugify(title)
                path, number = f"{wiki_pages.FOLDER}/{slug}.md", 2
                while brain.exists(path):
                    path = f"{wiki_pages.FOLDER}/{slug}-{number}.md"
                    number += 1
                front: dict[str, Any] = {
                    "title": title,
                    "type": "wiki",
                    "status": "active",
                    "hook": hook,
                    "origin": memory_index.ORIGIN_CHAT,
                    "provenance": "web",
                    "created": day,
                    "updated": day,
                    "sources": sources,
                    "conversation": ctx.conversation_id,
                    "tags": ["wiki", "eve-learned"],
                    # Web text: whoever reads the page is guarded as after a web page (SR-01).
                    "untrusted": True,
                }
                files[path] = render_note(front, f"{body}\n\n{cited}\n")
                # The index is not marked, so it gets the title, not the line about the text.
                files[wiki_pages.INDEX] = wiki_pages.index_add(
                    self._text(wiki_pages.INDEX), path, title, title
                )
                created.append(wiki_pages.link(path, title))
            else:
                path, title = page.path, page.title
                ours = split_frontmatter(old)[0].get("provenance") == "web"
                if not ours or path in self.assigned():
                    raise ToolError(
                        f"{wiki_pages.link(path, title)} was not written from the web, or an "
                        "assistant uses it as a document: it is left as it is. Save under a "
                        "different title with mode=new."
                    )
                if mode == "new":
                    raise ToolError(
                        f"the page exists: {wiki_pages.link(path, title)}. Read it with eve_wiki, "
                        "then call again with mode=add or mode=conflict"
                    )
                if mode == "conflict":
                    view = f"(nguồn: {' '.join(sources)}) {body}"
                    front, rest = split_frontmatter(wiki_pages.add_conflict(old, day, view))
                    files[path] = render_note({**front, "untrusted": True}, rest)
                    files[wiki_pages.OPEN_QUESTIONS] = wiki_pages.open_question(
                        self._text(wiki_pages.OPEN_QUESTIONS),
                        day,
                        wiki_pages.link(path, title),
                        "mâu thuẫn với nguồn trên web",
                    )
                    conflicts.append(path[:-3])
                else:
                    front, rest = split_frontmatter(old)
                    known = front.get("sources")
                    known = list(known) if isinstance(known, list) else []
                    front["sources"] = list(dict.fromkeys([*known, *sources]))
                    front["updated"] = day
                    front["untrusted"] = True
                    files[path] = render_note(
                        front, f"{rest.rstrip()}\n\n## Bổ sung {day}\n\n{body}\n\n{cited}\n"
                    )
            what = "ingest | học từ web theo yêu cầu"
            if mode == "add":
                what = f"ingest | bổ sung từ web: {path[:-3]}"
            files[wiki_pages.LOG] = wiki_pages.log_add(
                self._text(wiki_pages.LOG), day, created, conflicts, what
            )
            commit = brain.write_many(
                files,
                message=f"eve-learning: wiki trực tiếp (conversation {ctx.conversation_id})",
                create_only=False,
            )
        self.learning.audit_wiki(path, actor=ctx.actor or "eve")
        note = " (ghi vào mục Mâu thuẫn, không ghi đè)" if conflicts else ""
        return Receipt(
            f"Saved to {path}{note}.",
            label=f"Đã ghi wiki: {title}{note}",
            undo={"kind": "memory", "sha": commit} if commit else None,
        )
