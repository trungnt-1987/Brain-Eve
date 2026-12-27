# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``document_create``: Eve makes a Google Doc from text it wrote (v0.1.35).

The text is Markdown. Eve turns it into HTML itself (:mod:`eve.documents.markdown`: every piece of
text escaped, no script, no picture) and Google Drive converts it into a Google Doc in the folder
"Eve" of the owner's own Drive. Anyone with the link may read it (never edit) unless the owner
asked for a private one.

Level ``safe`` because it only adds a file to the owner's Drive. It sends what Eve wrote to Google
and can open it to people with the link, so after third-party text (a web page, a mail, a
customer's message) the owner is asked first (``egress``, SR-01). A customer bot never gets it.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select

from eve.core.db import Database, utcnow
from eve.core.errors import EveError
from eve.documents.markdown import DEFAULT_TEMPLATE, TEMPLATES, plain_text, render, title_of
from eve.documents.models import GoogleDocMade
from eve.gworkspace.service import CreatedDoc, GoogleWorkspace
from eve.mcp.types import Level, Receipt, Tool, ToolContext, ToolError
from eve.security.audit import AuditLog

TOOL_NAME = "document_create"
#: A runaway loop or a planted instruction cannot fill the owner's Drive with public files.
MAX_PER_HOUR = 20

_DESCRIPTION = (
    "Make a Google Doc from text you wrote and give back its link. Use it when the owner wants "
    "a document (a letter, an application, a job description, a report, an official letter) as "
    "a Google Doc, or wants a link to send. `content` is Markdown: headings with #, lists, "
    "tables with |, **bold**, *italic*, [text](https://...). No pictures. The document goes "
    "into the folder 'Eve' of the owner's Google Drive; by default anyone with the link can "
    "read it but not change it. Pick `template` to fit what was asked. To edit an existing "
    "document, make a new one with the changed text. If Google is not connected, the tool says "
    "so: tell the owner once, in your answer, how to connect it."
)


class DocumentTools:
    def __init__(self, google: GoogleWorkspace, db: Database, audit: AuditLog) -> None:
        self._google = google
        self._db = db
        self._audit = audit

    def _made_this_hour(self) -> int:
        with self._db.session() as session:
            return int(
                session.scalar(
                    select(func.count())
                    .select_from(GoogleDocMade)
                    .where(GoogleDocMade.created_at >= utcnow() - timedelta(hours=1))
                )
                or 0
            )

    def _account(self, wanted: str) -> str:
        accounts = self._google.doc_accounts()
        if not accounts:
            raise ToolError(
                "Google Drive is not connected, so no Google Doc can be made. Tell the owner "
                "this once in your answer and show the way: Kết nối MCP > Đang kết nối > "
                "Google Workspace, switch on Google Drive and sign in. Offer to make the "
                "document again afterwards. Do not write the document out as a file instead."
            )
        wanted = wanted.strip().lower()
        if wanted:
            if wanted not in accounts:
                raise ToolError("That Google account has no Google Drive. Ask the owner which one.")
            return wanted
        if len(accounts) > 1:
            raise ToolError(
                "Several Google accounts can keep the document. Ask the owner which one: "
                + ", ".join(accounts)
            )
        return accounts[0]

    def _save(self, doc: CreatedDoc, title: str, account: str) -> None:
        with self._db.session() as session:
            session.add(
                GoogleDocMade(
                    file_id=doc.file_id,
                    title=title,
                    url=doc.url,
                    account=account,
                    folder=doc.folder,
                    shared=doc.shared,
                )
            )

    async def run(self, args: dict[str, Any], ctx: ToolContext) -> Receipt:
        content = args.get("content")
        if not isinstance(content, str) or not content.strip():
            raise ToolError("`content` is the text of the document and must not be empty")
        template = str(args.get("template") or DEFAULT_TEMPLATE)
        if template not in TEMPLATES:
            raise ToolError("`template` must be one of: " + ", ".join(TEMPLATES))
        share = str(args.get("share") or "link_view")
        if share not in ("link_view", "private"):
            raise ToolError("`share` must be link_view or private")
        account = self._account(str(args.get("account") or ""))
        if await asyncio.to_thread(self._made_this_hour) >= MAX_PER_HOUR:
            raise ToolError(
                f"{MAX_PER_HOUR} Google Docs were already made in the last hour. Stop here and "
                "tell the owner; try again later."
            )
        raw_title = args.get("title")
        try:
            given = plain_text(raw_title, 150) if isinstance(raw_title, str) else ""
            title = given or await asyncio.to_thread(title_of, content, "Tài liệu Eve")
            html = await asyncio.to_thread(render, content, template)
        except EveError as exc:
            raise ToolError(exc.message) from exc
        title = plain_text(title, 150) or "Tài liệu Eve"
        doc = await self._google.create_doc(account, title, html, share=share == "link_view")
        await asyncio.to_thread(self._save, doc, title, account)
        self._audit.record(
            "document.create",
            "success",
            actor=ctx.actor,
            target=doc.file_id,
            details={"account": account, "shared": doc.shared, "template": template},
        )
        if doc.shared:
            who = "Anyone with the link can read it (not change it)."
        else:
            who = doc.note or "It is private: only the owner's Google account opens it."
        text = (
            f"Made the Google Doc «{title}» in the folder {doc.folder}.\n{doc.url}\n{who}\n"
            "Give the owner this link as it is. Google may shift the layout of a table a little: "
            "the owner can open the document and adjust it."
        )
        return Receipt(
            text=text,
            label=f"Đã tạo Google Doc «{title}»",
            link={"title": title, "url": doc.url},
        )

    def tool(self) -> Tool:
        async def handler(args: dict[str, Any], ctx: ToolContext) -> Receipt:
            return await self.run(args, ctx)

        return Tool(
            name=TOOL_NAME,
            description=_DESCRIPTION,
            parameters={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "maxLength": 150},
                    "content": {"type": "string", "maxLength": 200000},
                    "template": {
                        "type": "string",
                        "enum": list(TEMPLATES),
                        "description": "; ".join(f"{k}: {t.label}" for k, t in TEMPLATES.items()),
                    },
                    "share": {"type": "string", "enum": ["link_view", "private"]},
                    "account": {"type": "string"},
                },
                "required": ["content"],
            },
            level=Level.SAFE,
            source="builtin",
            handler=handler,
            egress=True,
            timeout=150.0,
        )
