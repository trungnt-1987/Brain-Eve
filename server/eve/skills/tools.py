# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Skill tools for the chat (v0.0.3 A8).

* ``eve_use_skill`` (readonly): load a skill by name and follow it, or ``find`` one by what the
  job is. A long skill comes back as the parts the task needs plus a list of the others
  (``section`` reads one, ``full`` reads all), as in ma_nguon-mau.
* ``skill_create`` (safe): write a new skill from a conversation ("tạo kỹ năng bằng lời");
  never replaces one, and the owner can undo it.
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import re
from collections.abc import Callable
from typing import Any

from eve.brain.notes import split_frontmatter, tokens
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.mcp.types import Level, Receipt, Tool, ToolContext, ToolError
from eve.skills.finder import SkillFinder
from eve.skills.store import DEFAULT_GROUP, Skill, SkillStore

logger = logging.getLogger("eve.skills")

SECTIONED_ABOVE = 8000
FULL_MAX = 40_000
_SECTION = re.compile(r"^##\s+(.+)$", re.MULTILINE)


def sections(body: str) -> list[tuple[str, str]]:
    """``(title, text)`` per ``##`` part; the text before the first one is "Mở đầu"."""
    marks = list(_SECTION.finditer(body))
    if not marks:
        return [("Mở đầu", body)]
    parts = [("Mở đầu", body[: marks[0].start()].strip())] if marks[0].start() else []
    for i, mark in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(body)
        parts.append((mark.group(1).strip(), body[mark.start() : end].strip()))
    return [(t, x) for t, x in parts if x]


def render_skill(skill: Skill, task: str = "", section: str = "", full: bool = False) -> str:
    head = f"# Kỹ năng: {skill.name} (`{skill.slug}`)\n{skill.description}\n\n"
    body = skill.body
    if skill.references:
        refs = ", ".join(skill.references)
        body += f"\n\n(Tệp tham khảo của kỹ năng: {refs}. Đọc bằng section=<tên tệp>.)"
    if full or len(body) <= SECTIONED_ABOVE:
        return head + body[:FULL_MAX] + ("\n[...cắt bớt]" if len(body) > FULL_MAX else "")
    parts = sections(skill.body)
    if section:
        for title, text in parts:
            if title.casefold() == section.casefold():
                return head + text
        raise ToolError(f"no section {section!r}; sections: " + "; ".join(t for t, _ in parts))
    wanted = set(tokens(task))
    picked = [parts[0]]
    for title, text in parts[1:]:
        if wanted & set(tokens(title)) or (wanted and len(wanted & set(tokens(text))) >= 2):
            picked.append((title, text))
    shown = "\n\n".join(text for _, text in picked)[:SECTIONED_ABOVE]
    rest = [t for t, _ in parts if all(t != p for p, _ in picked)]
    tail = (
        "\n\nCác phần khác (đọc bằng section=<tên>, hoặc full=true): " + "; ".join(rest)
        if rest
        else ""
    )
    return head + shown + tail


class SkillTools:
    """Tools over one Brain's skills."""

    def __init__(self, store: SkillStore, finder: SkillFinder) -> None:
        self.store = store
        self.finder = finder
        #: Slugs suggested in each conversation's last turn (a load the suggestions missed
        #: teaches routing that request, as in ma_nguon-mau).
        self.suggested: dict[str, tuple[set[str], str]] = {}
        #: (conversation, slug) of each skill loaded: learning from mistakes (5G, H8).
        self.on_use: Callable[[str, str], None] | None = None
        #: The assistant a conversation talks to (``agent:<slug>`` persona), or None.
        self.agent_of: Callable[[str], str | None] | None = None
        #: A version of a skill the owner applied to one assistant (5H, M2E/M3):
        #: ``(skill, assistant, conversation) -> SKILL.md text`` or None for the file.
        self.overlay: Callable[[str, str, str], str | None] | None = None

    def _overlaid(self, skill: Skill, conversation_id: str | None) -> Skill:
        """The skill as this chat's assistant reads it: the owner's applied version when one
        is served to this conversation, else the file. Any doubt serves the file."""
        if not conversation_id or self.overlay is None or self.agent_of is None:
            return skill
        try:
            agent = self.agent_of(conversation_id)
            text = self.overlay(skill.slug, agent, conversation_id) if agent else None
        except Exception:
            return skill
        if not text:
            return skill
        _, body = split_frontmatter(text)
        return dataclasses.replace(skill, body=body.strip())

    def remember_suggested(self, conversation_id: str | None, slugs: list[str], query: str) -> None:
        if conversation_id:
            if len(self.suggested) > 500:
                self.suggested.clear()
            self.suggested[conversation_id] = (set(slugs), query)

    def use(self, args: dict[str, Any], ctx: ToolContext) -> str:
        find = str(args.get("find") or "").strip()
        name = str(args.get("name") or "").strip()
        if find or not name:
            return self._find(find or str(args.get("task") or ""))
        try:
            skill = self.store.get(name)
        except NotFoundError:
            return f"No skill named {name!r}.\n" + self._find(name)
        if not skill.enabled:
            raise ToolError(f"skill {name!r} is switched off")
        section = str(args.get("section") or "").strip()
        if section and section in skill.references:
            try:
                return self.store.reference(skill.slug, section)
            except (NotFoundError, EveError) as exc:
                raise ToolError("could not read that file") from exc
        skill = self._overlaid(skill, ctx.conversation_id)
        text = render_skill(skill, str(args.get("task") or ""), section, bool(args.get("full")))
        slugs, query = self.suggested.get(ctx.conversation_id or "", (set(), ""))
        self.store.note_use(skill.slug, query, suggested=skill.slug in slugs or not query)
        if self.on_use is not None and ctx.conversation_id:
            try:
                self.on_use(ctx.conversation_id, skill.slug)
            except Exception:  # noting a use never costs the skill its answer
                logger.warning("skill use not noted", exc_info=True)
        return text

    def _find(self, query: str) -> str:
        matches = self.finder.search(query)
        if not matches:
            return "No skill fits. Answer without one."
        lines = [
            f"Skills for {query!r}, best first. Load one with eve_use_skill(name=<slug>) "
            "only if it fits:"
        ]
        lines += [f"- `{m.skill.slug}` ({m.skill.group}): {m.skill.description}" for m in matches]
        return "\n".join(lines)

    def create(self, args: dict[str, Any], ctx: ToolContext) -> Receipt:
        name = str(args.get("name") or "").strip()
        if not name:
            raise ToolError("name is required")
        description = str(args.get("description") or "").strip()
        body = str(args.get("body") or "").strip()
        if not body:
            raise ToolError("body (the instructions) is required")
        slug = self.store.free_slug(name)
        try:
            sha = self.store.save(
                slug,
                name=name,
                description=description,
                body=body,
                group=str(args.get("group") or DEFAULT_GROUP),
                actor=ctx.actor or "eve",
                create_only=True,
            )
        except (ConflictError, EveError) as exc:
            raise ToolError(exc.message) from exc
        return Receipt(
            f"Created skill {slug}.",
            label=f"Đã tạo kỹ năng «{name}»",
            undo={"kind": "commit", "sha": sha} if sha else None,
        )

    def tools(self) -> list[Tool]:
        async def use(args: dict[str, Any], ctx: ToolContext) -> str:
            return await asyncio.to_thread(self.use, args, ctx)

        async def create(args: dict[str, Any], ctx: ToolContext) -> Receipt:
            return await asyncio.to_thread(self.create, args, ctx)

        text = {"type": "string"}
        return [
            Tool(
                name="eve_use_skill",
                description=(
                    "Load a skill (detailed instructions) and FOLLOW it. Pass name=<slug> and "
                    "task=<what you are about to do, a few words>; a long skill may come back as "
                    "the parts this task needs, listing the rest: read one with section=<title>, "
                    "or all with full=true. Not sure which skill fits? Pass find=<the job> "
                    "instead of name: it searches every skill by its whole description."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "name": text,
                        "task": text,
                        "section": text,
                        "full": {"type": "boolean"},
                        "find": text,
                    },
                },
                level=Level.READONLY,
                source="builtin",
                handler=use,
            ),
            Tool(
                name="skill_create",
                description=(
                    "Create a NEW skill in this Brain from what the owner described. "
                    "description: what it does and when to use it (<= 1024 chars, state the "
                    "capability directly, no 'Use this skill when'); body: the step-by-step "
                    "instructions in Markdown, with a '## Khi nào dùng' part. Undoable."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "name": text,
                        "description": text,
                        "body": text,
                        "group": text,
                    },
                    "required": ["name", "description", "body"],
                },
                level=Level.SAFE,
                source="builtin",
                handler=create,
                # A skill steers every later chat: from a tainted chat the owner approves it.
                guard_tainted=True,
            ),
        ]
