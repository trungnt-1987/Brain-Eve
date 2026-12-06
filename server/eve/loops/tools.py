# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Loops by talking (v0.0.3 C8, as ma_nguon-mau's schedule tool does for loops).

* ``eve_loop_save`` (safe): create a loop, or change one (pass slug). Two hard rules no argument
  changes: a loop made or changed here is always OFF (the owner switches it on on the Việc định
  kỳ page), and a loop without a clear interval is refused, never guessed. A name already in use
  is refused too: change the existing loop instead.
* ``eve_loop_list`` (read only): the loops of this Brain with their state.
* ``eve_loop_off`` (safe): switch a loop off ("Huỷ việc quét đơn đi").

Reminders at a time or on a cron schedule keep their own tool (``reminder_create``).
"""

from __future__ import annotations

import asyncio
from typing import Any

from eve.core.errors import EveError, NotFoundError
from eve.loops.service import MODE_LABEL, LoopService
from eve.loops.store import MIN_INTERVAL, LoopMode
from eve.mcp.types import Level, Receipt, Tool, ToolContext, ToolError

_MODES = {
    "suggest": LoopMode.SUGGEST,
    "read": LoopMode.SUGGEST,
    "readonly": LoopMode.SUGGEST,
    "draft": LoopMode.DRAFT,
    "write": LoopMode.DRAFT,
    "full": LoopMode.FULL,
}


class LoopTools:
    def __init__(self, loops: LoopService) -> None:
        self.loops = loops

    def save(self, args: dict[str, Any], ctx: ToolContext) -> Receipt:
        store = self.loops.store
        slug = str(args.get("slug") or "").strip()
        name = " ".join(str(args.get("name") or "").split())
        task = str(args.get("task") or "")
        raw_interval = args.get("interval_minutes")
        mode_text = str(args.get("mode") or "suggest").strip().lower()
        mode = _MODES.get(mode_text)
        if mode is None:
            raise ToolError("mode must be suggest, draft or full")
        try:
            current = store.get(slug) if slug else None
            if raw_interval in (None, ""):
                if current is None:
                    raise ToolError(
                        "interval_minutes is required: ask the owner how often (never guess)"
                    )
                interval = current.interval_minutes
            else:
                interval = int(raw_interval)
            if interval < MIN_INTERVAL:
                raise ToolError(f"interval_minutes must be at least {MIN_INTERVAL}")
            if current is None:
                if not name:
                    raise ToolError("name is required")
                if store.find_name(name) is not None:
                    raise ToolError(
                        f"a loop named {name!r} exists already: change it (pass its slug)"
                    )
                slug = store.free_slug(name)
            sha, _ = store.save(
                slug,
                name=name or (current.name if current else ""),
                task=task or (current.task if current else ""),
                mode=mode if args.get("mode") or current is None else current.mode,
                interval_minutes=interval,
                actor=ctx.actor or "eve",
                enabled=False,
                create_only=current is None,
                untrusted=True if ctx.untrusted else None,
            )
        except NotFoundError as exc:
            raise ToolError(f"no loop {slug!r}") from exc
        except (EveError, ValueError) as exc:
            raise ToolError(getattr(exc, "message", str(exc))) from exc
        verb = "sửa" if current else "tạo"
        shown = name or (current.name if current else slug)
        return Receipt(
            f"Saved loop {slug} (OFF; mode {mode.value}, every {interval} min). Tell the owner to "
            "read it and switch it on in Việc định kỳ.",
            label=f"Đã {verb} việc lặp «{shown}» (đang tắt)",
            undo={"kind": "commit", "sha": sha} if sha else None,
        )

    def listing(self) -> str:
        rows = []
        for view in self.loops.all():
            loop = view.loop
            state = (
                "tự tạm dừng"
                if view.paused_at
                else ("bật" if loop.enabled else "tắt")
                + (", chờ xác nhận Toàn quyền" if view.needs_confirm and loop.enabled else "")
            )
            last = view.last_run_at.isoformat(timespec="minutes") if view.last_run_at else "chưa"
            rows.append(
                f"- {loop.slug}: {loop.name} · {MODE_LABEL[loop.mode]} · mỗi "
                f"{loop.interval_minutes} phút · {state} · lần cuối {last}"
            )
        return "\n".join(rows) or "No loops in this Brain."

    def off(self, args: dict[str, Any], ctx: ToolContext) -> Receipt:
        slug = str(args.get("slug") or "").strip()
        try:
            loop = self.loops.store.get(slug)
            self.loops.store.set_enabled(slug, False, actor=ctx.actor or "eve")
        except NotFoundError as exc:
            raise ToolError(f"no loop {slug!r}") from exc
        except EveError as exc:
            raise ToolError(exc.message) from exc
        return Receipt(f"Loop {slug} is off.", label=f"Đã tắt việc lặp «{loop.name}»")

    def tools(self) -> list[Tool]:
        async def save(args: dict[str, Any], ctx: ToolContext) -> Receipt:
            return await asyncio.to_thread(self.save, args, ctx)

        async def listing(args: dict[str, Any], ctx: ToolContext) -> str:
            return await asyncio.to_thread(self.listing)

        async def off(args: dict[str, Any], ctx: ToolContext) -> Receipt:
            return await asyncio.to_thread(self.off, args, ctx)

        text = {"type": "string"}
        return [
            Tool(
                name="eve_loop_save",
                description=(
                    "Create a recurring loop (Việc lặp) that wakes every interval_minutes "
                    f"(at least {MIN_INTERVAL}) and does exactly `task`, or change one (pass "
                    "slug). mode: suggest (read only, default), draft (may write notes), full "
                    "(every tool, incl. acting outside). The loop is saved OFF: the owner "
                    "switches it on. If the owner gave no clear interval, ask; never guess. For "
                    "a fixed time or a one-off, use a reminder instead."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "slug": text,
                        "name": text,
                        "task": text,
                        "mode": {"type": "string", "enum": ["suggest", "draft", "full"]},
                        "interval_minutes": {"type": "integer"},
                    },
                },
                level=Level.SAFE,
                source="builtin",
                handler=save,
                guard_tainted=True,
            ),
            Tool(
                name="eve_loop_list",
                description="List the recurring loops (Việc lặp) of this Brain with their state.",
                parameters={"type": "object", "properties": {}},
                level=Level.READONLY,
                source="builtin",
                handler=listing,
            ),
            Tool(
                name="eve_loop_off",
                description="Switch a recurring loop off (pass its slug from eve_loop_list).",
                parameters={"type": "object", "properties": {"slug": text}, "required": ["slug"]},
                level=Level.SAFE,
                source="builtin",
                handler=off,
            ),
        ]
