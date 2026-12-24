# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``eve_notify``: the notification filter by talking (v0.0.3 Đợt 2, 2E; table 1 G2, as
ma_nguon-mau's notify tool).

"Tắt thông báo đăng nhập", "báo hết cho tôi", "đừng báo kết quả việc nữa": the owner says it in
a chat and the assistant changes the filter of the bell. Every change comes back with
"Hoàn tác" under the answer (and in the bell's "Bộ lọc").

* ``op=status``: each group's mode and the per-kind rules;
* ``op=set_mode``: a group's mode (all, important, urgent, off);
* ``op=mute`` / ``op=always``: one kind of notice (its group and a title of it);
* ``op=unmute``: remove the rules whose kind or label holds ``query``;
* ``op=undo``: take back one change by its id.

The filter serves the whole server and a rule keeps the title of a notice, which may be about the
work of any project. So a chat inside a project reads the titles of the rules made in that project
only; group, rule and id stay, to undo a change (v0.1.29, H5).

Level ``safe``: it only decides what rings, every change can be undone, and nothing leaves the
server. It changes what reaches the owner, so a chat that has read third-party content needs the
owner's approval for each call (``guard_tainted``), and customer chatbots must never get it
(owner-only, as in ma_nguon-mau).
"""

from __future__ import annotations

import asyncio
from typing import Any

from eve.core.notify_policy import (
    GROUP_NAMES,
    GROUPS,
    MODE_NAMES,
    MODES,
    NotifyPolicy,
    describe,
    signature,
)
from eve.mcp.types import Level, Receipt, Tool, ToolContext, ToolError
from eve.projects.scope import ProjectView, ScopeOf, no_project

TOOL_NAME = "eve_notify"
#: Shown for the title of a rule that was not made in the caller's project.
HIDDEN = "(đặt ngoài dự án này)"


def _told(row: dict[str, Any], view: ProjectView) -> dict[str, Any]:
    """A rule or a change with its title, or without it when it is not the caller's business."""
    if row.get("kind") == "group" or view.shares(row.get("project") or None):
        return row
    return {**row, "label": HIDDEN}


class NotifyTools:
    def __init__(self, policy: NotifyPolicy, *, scope: ScopeOf = no_project) -> None:
        self.policy = policy
        self.scope = scope

    def run(self, args: dict[str, Any], view: ProjectView) -> str | Receipt:
        op = str(args.get("op") or "status").strip().lower()
        if op == "status":
            return self._status(view)
        if op == "undo":
            change = self.policy.undo(str(args.get("id") or ""))
            if change is None:
                raise ToolError("unknown change id, already undone, or changed again since")
            return f"Đã hoàn tác: {describe(_told(change, view))}"
        group = str(args.get("group") or "").strip().lower()
        if op == "set_mode":
            mode = str(args.get("mode") or "").strip().lower()
            if group not in GROUPS or mode not in MODES:
                raise ToolError(f"group must be one of {', '.join(GROUPS)}; mode one of {MODES}")
            change = self.policy.set_mode(group, mode, set_by="owner", reason="Bạn nói trong chat.")
            return self._receipt(change, f"{GROUP_NAMES[group]} đã là {MODE_NAMES[mode]}.")
        if op in ("mute", "always"):
            title = " ".join(str(args.get("kind") or "").split())[:120]
            if group not in GROUPS or not signature(title):
                raise ToolError("group and kind (the title of such a notice) are required")
            change = self.policy.set_rule(
                group,
                signature(title),
                op,
                set_by="owner",
                label=title,
                reason="Bạn nói trong chat.",
                project=view.project_id or ("" if view.everything else None),
            )
            return self._receipt(change, "Loại tin này đã có luật đó.")
        if op == "unmute":
            query = str(args.get("query") or "")
            rules = [
                rule
                for rule in self.policy.find_rules(query)
                if view.shares(rule.get("project") or None)
            ]
            if not rules and not view.everything:
                return (
                    "Không có luật nào khớp trong dự án này. Luật đặt ở nơi khác gỡ được trong "
                    "Cài đặt, mục Thông báo."
                )
            if not rules:
                return "Không có luật nào khớp."
            last: dict[str, Any] | None = None
            lines = []
            for rule in rules[:10]:
                change = self.policy.set_rule(
                    str(rule["group"]), str(rule["sig"]), None, reason="Bạn nói trong chat."
                )
                if change:
                    last = change
                    lines.append(f"{describe(change)} (id {change['id']})")
            if last is None:
                return "Không có luật nào khớp."
            return Receipt(
                "\n".join(lines),
                label=lines[0] if len(lines) == 1 else f"Đã gỡ {len(lines)} luật thông báo",
                undo={"kind": "notify", "id": last["id"]} if len(lines) == 1 else None,
            )
        raise ToolError("op must be status, set_mode, mute, always, unmute or undo")

    def _status(self, view: ProjectView) -> str:
        status = self.policy.status(changes=5)
        lines = ["Nhóm thông báo (group: mode):"]
        for g in status["groups"]:
            extra = f", đã bỏ {g['dropped']} tin" if g["dropped"] else ""
            lines.append(f"- {g['group']} ({g['name']}): {g['mode']}{extra}")
        if status["rules"]:
            lines.append("Luật riêng từng loại tin:")
            lines += [
                f'- {r["group"]}: {r["rule"]} "{r["label"]}"'
                for r in (_told(rule, view) for rule in status["rules"][:20])
            ]
        if status["changes"]:
            lines.append("Thay đổi gần đây (id để hoàn tác):")
            lines += [
                f"- {c['id']}: {describe(_told(c, view))}"
                for c in status["changes"]
                if not c["undone"]
            ]
        return "\n".join(lines)

    @staticmethod
    def _receipt(change: dict[str, Any] | None, unchanged: str) -> str | Receipt:
        if change is None:
            return unchanged
        text = describe(change)
        return Receipt(
            f"{text} (id {change['id']}, op=undo to take it back)",
            label=text,
            undo={"kind": "notify", "id": change["id"]},
        )

    def tool(self) -> Tool:
        async def handler(args: dict[str, Any], ctx: ToolContext) -> str | Receipt:
            return await asyncio.to_thread(lambda: self.run(args, self.scope(ctx)))

        return Tool(
            name=TOOL_NAME,
            description=(
                "Change which notices reach the owner (the bell, phone and channels). Groups: "
                + ", ".join(GROUPS)
                + ". Modes: all, important (important and urgent), urgent (urgent only), off. "
                "op=status shows modes and rules; op=set_mode with group and mode; op=mute or "
                "op=always with group and kind (the title of such a notice) for one kind; "
                "op=unmute with query removes matching rules; op=undo with id. Only when the "
                "owner asks; tell them what changed."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "op": {
                        "type": "string",
                        "enum": ["status", "set_mode", "mute", "always", "unmute", "undo"],
                    },
                    "group": {"type": "string", "enum": list(GROUPS)},
                    "mode": {"type": "string", "enum": list(MODES)},
                    "kind": {"type": "string", "maxLength": 120},
                    "query": {"type": "string", "maxLength": 120},
                    "id": {"type": "string", "maxLength": 12},
                },
            },
            level=Level.SAFE,
            source="builtin",
            handler=handler,
            guard_tainted=True,
        )
