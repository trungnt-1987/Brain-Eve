# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""What assistants learn, each lesson with a scope (v0.0.3 A1, C3 "như mẫu").

Rewritten after ma_nguon-mau's lesson store (0.156.0+), not copied:

* a scope says where a lesson is loaded: ``dm:<slug>`` the assistant's private chats with the
  owner (and its workflow steps), ``team:<id>`` one team (Đợt 4), ``customers`` the chatbot
  (Đợt 3), ``project:<id>`` the chats and background work of one project (v0.1.29, H5), ``*``
  everywhere. A turn never loads the lessons of another context;
* an assistant proposes a lesson by ending its answer with ``EVE_LESSON: <one sentence>``; Eve,
  not the model, writes it: duplicates (same words without accents and punctuation) only add a
  source, at most 12 lessons of each scope go into a prompt, at most 40 stay active per scope
  (the oldest self-learned one is set aside), 300 characters each;
* the owner can edit, revoke or add lessons on the "Đã học" tab. Revoking keeps the row and its
  history, and the assistant does not learn the same words again (only the owner can).

Lessons are never written from a chat that has read third-party content (SR-01): a web page
could otherwise plant a lasting instruction.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from eve.agents.models import AgentLesson, AgentLessonEvent
from eve.core.db import Database, utcnow
from eve.core.errors import EveError, NotFoundError

KINDS = ("speak", "method", "presentation", "collab")
SOURCES = ("owner", "self", "teammate", "leader", "review", "reaction")
TEXT_MAX = 300
PROMPT_LIMIT = 12
SCOPE_ACTIVE_CAP = 40
CUSTOMER_SCOPE = "customers"
PROJECT_SCOPE = "project:"
CUSTOMER_PROMPT_LIMIT = 30
PER_TURN = 3
LESSON_RE = re.compile(r"^[ \t]*EVE_LESSON:[ \t]*(.+?)[ \t]*$", re.MULTILINE)
RULE_RE = re.compile(r"^[ \t]*EVE_RULE:[ \t]*(.+?)[ \t]*$", re.MULTILINE)
HEADER_DM = "## Bài học của bạn trong chat riêng với chủ (có phạm vi, có nguồn)"
HEADER_TEAM = "## Bài học của bạn trong nhóm này (có phạm vi, có nguồn)"
_HERE = {"team": "nhóm này", "project": "dự án này"}
NOTE = (
    "Bài học do bạn tự rút ra hay chủ thêm; luật của chủ vẫn đứng trên. "
    'Bài học chung có nhãn "mọi nơi".'
)


class InvalidLessonError(EveError):
    """A lesson cannot be stored as given."""

    code = "invalid_lesson"
    status_code = 422


@dataclass(frozen=True)
class LessonView:
    id: int
    agent: str
    scope: str
    kind: str
    text: str
    source: str
    source_refs: list[str]
    status: str
    created_at: datetime

    @property
    def where(self) -> str:
        """all, customers, project, team or dm: where the lesson applies, for the page."""
        if self.scope == "*":
            return "all"
        if self.scope == CUSTOMER_SCOPE:
            return "customers"
        if self.scope.startswith(PROJECT_SCOPE):
            return "project"
        return "team" if self.scope.startswith("team:") else "dm"


def normalize(text: str) -> str:
    """Accents, case, punctuation and extra spaces removed: the key against duplicates."""
    s = unicodedata.normalize("NFD", str(text or "")).lower().replace("đ", "d")
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()[:TEXT_MAX].rstrip()


def valid_scope(scope: str, agent: str) -> bool:
    if scope in ("*", CUSTOMER_SCOPE):
        return True
    if scope.startswith("team:") and len(scope) > 5:
        return True
    if scope.startswith(PROJECT_SCOPE) and len(scope) > len(PROJECT_SCOPE):
        return True
    return scope == f"dm:{agent}"


def split_markers(text: str) -> tuple[list[str], list[str], str]:
    """``EVE_LESSON`` and ``EVE_RULE`` lines out of an answer: (lessons, rules, clean text).
    The markers must leave the text: it is shown, stored and fed to the next workflow step."""
    if "EVE_LESSON" not in text and "EVE_RULE" not in text:
        return [], [], text
    lessons = [clean_text(m.group(1)) for m in LESSON_RE.finditer(text)][:PER_TURN]
    rules = [clean_text(m.group(1)) for m in RULE_RE.finditer(text)][:PER_TURN]
    clean = RULE_RE.sub("", LESSON_RE.sub("", text))
    clean = re.sub(r"\n{3,}", "\n\n", clean).strip()
    return [x for x in lessons if x], [x for x in rules if x], clean


def _view(row: AgentLesson) -> LessonView:
    return LessonView(
        row.id,
        row.agent,
        row.scope,
        row.kind,
        row.text,
        row.source,
        list(row.source_refs or []),
        row.status,
        row.created_at,
    )


class LessonStore:
    """Lessons of the assistants of one Brain."""

    def __init__(self, db: Database) -> None:
        self._db = db

    @staticmethod
    def _event(
        session: Session, lesson: AgentLesson, kind: str, by: str, payload: dict[str, object]
    ) -> None:
        session.add(
            AgentLessonEvent(
                lesson_id=lesson.id, agent=lesson.agent, kind=kind, by=by, payload=payload
            )
        )

    def add(
        self,
        agent: str,
        scope: str,
        text: str,
        *,
        source: str,
        kind: str = "method",
        refs: list[str] | None = None,
        by: str = "",
    ) -> LessonView:
        """Store a lesson; the same words already active in the scope only gain the source."""
        if not valid_scope(scope, agent):
            raise InvalidLessonError("invalid scope")
        if kind not in KINDS or source not in SOURCES:
            raise InvalidLessonError("invalid lesson kind or source")
        body = clean_text(text)
        norm = normalize(body)
        if not norm:
            raise InvalidLessonError("Bài học trống")
        refs = [r for r in (refs or []) if r][:20]
        with self._db.session() as session:
            same = session.scalars(
                select(AgentLesson).where(
                    AgentLesson.agent == agent,
                    AgentLesson.scope == scope,
                    AgentLesson.text_norm == norm,
                )
            ).all()
            live = next((r for r in same if r.status == "active"), None)
            if live is None and source != "owner":
                gone = next((r for r in same if r.status == "revoked"), None)
                if gone is not None:
                    # The owner took these words back: the assistant does not learn them again.
                    self._event(session, gone, "relearn_blocked", by or source, {"refs": refs})
                    return _view(gone)
            if live is not None:
                merged = list(live.source_refs or [])
                merged += [r for r in refs if r not in merged]
                live.source_refs = merged[:40]
                self._event(session, live, "dup", by or source, {"refs": refs})
                return _view(live)
            row = AgentLesson(
                agent=agent,
                scope=scope,
                kind=kind,
                text=body,
                text_norm=norm[:400],
                source=source,
                source_refs=refs,
                status="active",
            )
            session.add(row)
            session.flush()
            self._event(session, row, "add", by or source, {"scope": scope, "kind": kind})
            active = session.scalars(
                select(AgentLesson)
                .where(
                    AgentLesson.agent == agent,
                    AgentLesson.scope == scope,
                    AgentLesson.status == "active",
                )
                .order_by(AgentLesson.id)
            ).all()
            extra = len(active) - SCOPE_ACTIVE_CAP
            for old in active:
                if extra <= 0:
                    break
                if old.source == "owner" or old.id == row.id:
                    continue
                old.status, old.revoked_at, old.revoked_by = "superseded", utcnow(), "cap"
                self._event(session, old, "supersede", "cap", {"by_lesson": row.id})
                extra -= 1
            return _view(row)

    def drop_by_ref(self, agent: str, ref: str) -> int:
        """Take ``ref`` away from the active lessons that cite it. A lesson written only from
        reactions (``reaction``) whose last reference goes is set aside (``superseded``, not
        ``revoked``: the same words may be learned again). Returns lessons changed."""
        changed = 0
        with self._db.session() as session:
            rows = session.scalars(
                select(AgentLesson).where(
                    AgentLesson.agent == agent,
                    AgentLesson.status == "active",
                    AgentLesson.source == "reaction",
                )
            ).all()
            for row in rows:
                refs = list(row.source_refs or [])
                if ref not in refs:
                    continue
                refs.remove(ref)
                row.source_refs = refs
                changed += 1
                if not refs:
                    row.status, row.revoked_at, row.revoked_by = "superseded", utcnow(), "reaction"
                    self._event(session, row, "supersede", "reaction", {"ref": ref})
        return changed

    def _owned(self, session: Session, agent: str, lesson_id: int) -> AgentLesson:
        row = session.get(AgentLesson, lesson_id)
        if row is None or row.agent != agent:
            raise NotFoundError("lesson not found")
        return row

    def revoke(self, agent: str, lesson_id: int, *, by: str = "owner") -> LessonView:
        with self._db.session() as session:
            row = self._owned(session, agent, lesson_id)
            if row.status != "active":
                raise NotFoundError("lesson is not in use")
            row.status, row.revoked_at, row.revoked_by = "revoked", utcnow(), by[:40]
            self._event(session, row, "revoke", by, {})
            return _view(row)

    def restore(self, agent: str, lesson_id: int, *, by: str = "owner") -> LessonView:
        """Bring a revoked lesson back ("Hoàn tác")."""
        with self._db.session() as session:
            row = self._owned(session, agent, lesson_id)
            if row.status == "active":
                return _view(row)
            clash = session.scalars(
                select(AgentLesson).where(
                    AgentLesson.agent == agent,
                    AgentLesson.scope == row.scope,
                    AgentLesson.text_norm == row.text_norm,
                    AgentLesson.status == "active",
                )
            ).first()
            if clash is not None:
                return _view(clash)
            row.status, row.revoked_at, row.revoked_by = "active", None, ""
            self._event(session, row, "restore", by, {})
            return _view(row)

    def edit(self, agent: str, lesson_id: int, text: str, *, by: str = "owner") -> LessonView:
        """Change the words; the lesson becomes the owner's (it keeps its scope)."""
        body = clean_text(text)
        norm = normalize(body)
        if not norm:
            raise InvalidLessonError("Bài học trống")
        with self._db.session() as session:
            row = self._owned(session, agent, lesson_id)
            if row.status != "active":
                raise NotFoundError("lesson is not in use")
            old = row.text
            row.text, row.text_norm, row.source = body, norm[:400], "owner"
            self._event(session, row, "edit", by, {"old": old})
            return _view(row)

    def for_prompt(
        self, agent: str, scopes: list[str], limit: int = PROMPT_LIMIT
    ) -> list[LessonView]:
        """Active lessons of exactly these scopes, newest first, ``limit`` per scope."""
        out: list[LessonView] = []
        with self._db.session() as session:
            for scope in dict.fromkeys(scopes):
                if not valid_scope(scope, agent):
                    continue
                rows = session.scalars(
                    select(AgentLesson)
                    .where(
                        AgentLesson.agent == agent,
                        AgentLesson.scope == scope,
                        AgentLesson.status == "active",
                    )
                    .order_by(AgentLesson.id.desc())
                    .limit(limit)
                ).all()
                out.extend(_view(r) for r in rows)
        return out

    def prompt_block(self, agent: str, context: str, project_id: str | None = None) -> str:
        """The lessons for one turn in ``context`` (``dm:<slug>`` or ``team:<id>``); a turn
        inside a project also gets what that project taught, no other turn does (H5)."""
        own = [f"{PROJECT_SCOPE}{project_id}"] if project_id else []
        rows = self.for_prompt(agent, [context, *own, "*"])
        if not rows:
            return ""
        head = HEADER_TEAM if context.startswith("team:") else HEADER_DM
        lines = []
        for r in rows:
            where = "mọi nơi" if r.scope == "*" else _HERE.get(r.where, "chat riêng")
            lines.append(f"- [L{r.id}] ({where}, nguồn {r.source}) {r.text}")
        return f"\n\n{head}\n" + "\n".join(lines) + "\n" + NOTE

    def customer_rules(self, agent: str) -> list[LessonView]:
        """How this assistant handles customers (Đợt 3 chatbot), oldest first."""
        return list(reversed(self.for_prompt(agent, [CUSTOMER_SCOPE], limit=CUSTOMER_PROMPT_LIMIT)))

    def listing(self, agent: str, limit: int = 200) -> list[LessonView]:
        """Lessons in use: the owner's first, then the newest."""
        with self._db.session() as session:
            rows = session.scalars(
                select(AgentLesson)
                .where(AgentLesson.agent == agent, AgentLesson.status == "active")
                .order_by(AgentLesson.id.desc())
                .limit(limit)
            ).all()
            views = [_view(r) for r in rows]
        views.sort(key=lambda v: v.source != "owner")
        return views

    def overview(
        self, *, agent: str | None = None, where: str | None = None, limit: int = 300
    ) -> list[LessonView]:
        """Every lesson in use of every assistant, newest first: the "Bài học" table of the
        Tự học page (K5). ``where``: all, dm, project, team or customers."""
        with self._db.session() as session:
            query = select(AgentLesson).where(AgentLesson.status == "active")
            if agent:
                query = query.where(AgentLesson.agent == agent)
            if where == "all":
                query = query.where(AgentLesson.scope == "*")
            elif where == "customers":
                query = query.where(AgentLesson.scope == CUSTOMER_SCOPE)
            elif where == "team":
                query = query.where(AgentLesson.scope.startswith("team:"))
            elif where == "project":
                query = query.where(AgentLesson.scope.startswith(PROJECT_SCOPE))
            elif where == "dm":
                query = query.where(AgentLesson.scope.startswith("dm:"))
            rows = session.scalars(
                query.order_by(AgentLesson.id.desc()).limit(max(1, min(limit, 1000)))
            ).all()
            return [_view(r) for r in rows]

    @staticmethod
    def forget_project(session: Session, project_id: str) -> None:
        """A project deleted for good leaves no lessons of its own behind."""
        scope = f"{PROJECT_SCOPE}{project_id}"
        gone = select(AgentLesson.id).where(AgentLesson.scope == scope)
        session.execute(delete(AgentLessonEvent).where(AgentLessonEvent.lesson_id.in_(gone)))
        session.execute(delete(AgentLesson).where(AgentLesson.scope == scope))

    def record_self(
        self, agent: str, context: str, lessons: list[str], refs: list[str]
    ) -> list[LessonView]:
        """``EVE_LESSON`` lines an assistant proposed in ``context``: scope = context."""
        out: list[LessonView] = []
        for text in lessons[:PER_TURN]:
            try:
                view = self.add(agent, context, text, source="self", refs=refs)
            except InvalidLessonError:
                continue
            if view.status == "active":
                out.append(view)
        return out
