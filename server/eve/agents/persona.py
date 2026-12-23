# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A chat with an assistant or with Eve Core (v0.0.3 A1), and the list of the Trợ lý page.

A chat on the Trợ lý page carries a ``persona``: ``agent:<slug>``, ``workflow:<slug>`` or
``core``. The chat service asks this module what to add to the prompt of a turn
(:meth:`PersonaService.turn`) and, after the answer, what the assistant learned
(:meth:`PersonaService.learn`). A workflow chat runs the workflow instead of a model turn.

Eve Core is not a separate assistant: it is Eve's own chat with a role block saying it
coordinates the Trợ lý and workflows of this Brain, and a Model of its own for all its chats
(ma_nguon-mau 0.402.0: pick a Model in any Core chat and every Core chat uses it).
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from eve.agents.lessons import PROJECT_SCOPE, InvalidLessonError, LessonStore, split_markers
from eve.agents.models import PersonaState
from eve.agents.store import Agent, AgentStore, check_slug
from eve.chat.models import ChatMessage, Conversation
from eve.core.db import Database, utcnow
from eve.core.errors import EveError
from eve.projects.scope import ProjectScope, ProjectView
from eve.workflows.store import WorkflowStore

logger = logging.getLogger(__name__)

CORE = "core"
CORE_SLUG = "eve-core"
#: Mute choices of the ⋮ menu (ma_nguon-mau 0.205.0).
MUTE_CHOICES = ("1h", "4h", "morning", "forever")

TOOLKIT_BLOCK = (
    "\n"
    "\n"
    "## Công cụ và giới hạn thật của bạn\n"
    "- Vai trò ở trên là chuyên môn chính, không phải hàng rào. Bạn dùng được mọi "
    "công cụ Eve đang cho phép trong cuộc trò chuyện này (đọc, tìm, ghi chú, wiki, kỹ"
    " năng, việc, nhắc hẹn, kết nối). Việc ngoài chuyên môn mà công cụ làm được thì "
    "làm luôn, không bảo chủ tự đi chép sang trợ lý khác.\n"
    '- Không có cơ chế "gọi trợ lý khác" hay "bàn giao cho đồng nghiệp". Không bịa '
    'tên trợ lý, không kể rằng ai đó "đang làm". Chỉ nói đã giao việc khi chính bạn '
    "vừa gọi công cụ tạo việc và đọc được kết quả.\n"
    "- Lượt trả lời kết thúc khi bạn nói xong, không ai đánh thức bạn làm nốt. Không "
    'hẹn "có kết quả em báo lại". Làm xong ngay và trả kết quả thật, hoặc tạo việc '
    "hay nhắc hẹn rồi nói rõ đã tạo gì; không làm được thì nói thẳng."
)

LEARN_BLOCK = (
    "\n"
    "\n"
    "## Tự học lúc làm việc\n"
    "- Nếu cuối việc rút ra được bài học dùng lại được cho vai này (cách làm tốt hơn,"
    " lỗi cần tránh, điều riêng đã biết), kết thúc câu trả lời bằng tối đa 2 dòng "
    "riêng, mỗi dòng đúng dạng `EVE_LESSON: <bài học một câu>`. Eve tự ghi vào mục "
    '"Đã học" của bạn (tự loại trùng). Lượt không có gì đáng nhớ thì đừng ghi, và '
    "đừng lặp lại bài học đã có.\n"
    '- Khi CHỦ nói rõ một luật lâu dài cho vai này ("từ giờ", "luôn", "đừng bao '
    'giờ"), làm theo ngay VÀ kết thúc câu trả lời bằng một dòng riêng `EVE_RULE: '
    '<luật một câu, giữ nguyên ý chủ>`. Eve ghi vào mục "Luật chủ dặn" trong bộ nhớ '
    "của bạn, mục này không bao giờ tự bị xoá. Chỉ dùng cho lời chủ dặn; luật đã có "
    "thì đừng ghi lại.\n"
    "- Không tự sửa tệp bộ nhớ của mình."
)


@dataclass(frozen=True)
class PersonaTurn:
    """What a turn of an assistant or Eve Core adds to the chat."""

    persona: str
    system: str = ""
    provider: str | None = None
    model: str | None = None
    #: A pinned document holds third-party text: the chat is guarded (SR-01).
    untrusted: bool = False
    #: The assistant that may learn from this turn, and the lesson scope.
    agent: str | None = None
    context: str | None = None
    #: The project the turn works in: what it teaches stays there (H5).
    project_id: str | None = None
    name: str = ""
    #: The assistant's own thinking level; used when the chat did not pick one.
    effort: str | None = None
    #: GitHub repositories (``owner/name``, branch or "") every chat of the assistant reads.
    repos: tuple[tuple[str, str], ...] = ()


@dataclass
class Learned:
    text: str
    receipts: list[dict[str, Any]] = field(default_factory=list)


def kind_of(persona: str | None) -> tuple[str, str] | None:
    """``("agent", slug)``, ``("workflow", slug)``, ``("core", "")`` or None."""
    if not persona:
        return None
    if persona == CORE:
        return CORE, ""
    head, _, slug = persona.partition(":")
    if head in ("agent", "workflow") and slug:
        check_slug(slug)
        return head, slug
    raise EveError("unknown persona")


class PersonaService:
    """Prompts, learning and list state of the Trợ lý page of one Brain."""

    def __init__(
        self,
        db: Database,
        agents: AgentStore,
        lessons: LessonStore,
        workflows: WorkflowStore,
        *,
        learning_on: Any = None,
    ) -> None:
        self._db = db
        self.agents = agents
        self.lessons = lessons
        self.workflows = workflows
        #: Whether self-learning is on for this Brain (Tự học page); None: always on.
        self.learning_on = learning_on
        #: The procedure the owner applied to an assistant for one surface (5H, M5):
        #: ``(slug, surface, started_at) -> block``; "" when none.
        self.procedure_block: Callable[[str, str, datetime | None], str] | None = None

    # -------------------------------------------------------------------- checks
    def check(self, persona: str | None) -> None:
        """Refuse a persona that names an assistant or workflow this Brain does not have."""
        kind = kind_of(persona)
        if kind is None or kind[0] == CORE:
            return
        if kind[0] == "agent":
            self.agents.get(kind[1])
        else:
            self.workflows.get(kind[1])

    # -------------------------------------------------------------------- prompt
    def agent_system(
        self,
        agent: Agent,
        context: str,
        *,
        learn: bool = True,
        surface: str = "dm",
        started_at: datetime | None = None,
        project_id: str | None = None,
        view: ProjectView | None = None,
    ) -> tuple[str, bool]:
        """The block an assistant's turn adds to Eve's prompt, and whether it holds
        third-party text. ``surface`` (dm, team, workflow) picks the procedure the owner
        applied there (5H, M5); ``started_at`` keeps a chat that began earlier on what it had;
        ``project_id``: the turn also gets the lessons of its own project (H5); ``view``:
        what it may see, when that is not simply this project."""
        skills = ", ".join(agent.skills) or "(chưa gán kỹ năng)"
        text = (
            "\n\n# Vai trò của bạn trong cuộc trò chuyện này\n"
            f"Bạn là trợ lý **{agent.name}**, một Trợ lý của chủ trong Eve.\n"
            + (f"Vai trò: {agent.role}\n" if agent.role else "")
            + (f"\n## Cách làm việc\n{agent.prompt}\n" if agent.prompt else "")
            + f"\n## Kỹ năng được giao\n{skills}."
            + " Nạp kỹ năng bằng công cụ eve_use_skill khi cần."
        )
        if view is None:
            view = ProjectScope(self._db).of_project(project_id)
        docs, untrusted = self.agents.pinned_text(agent, view.hides)
        # Written from a guarded chat or imported: the instructions are third-party text.
        untrusted = untrusted or bool(agent.frontmatter.get("untrusted"))
        text += docs
        memory = self.agents.memory(agent.slug)
        text += f"\n\n## Bộ nhớ của bạn (tệp {self.agents.memory_path(agent.slug)})\n" + (
            memory[:8000] if memory else "(chưa có gì)"
        )
        text += self.lessons.prompt_block(agent.slug, context, project_id)
        text += self._procedure(agent.slug, surface, started_at)
        if learn:
            text += LEARN_BLOCK
        text += TOOLKIT_BLOCK
        return text, untrusted

    def core_system(self) -> str:
        agents = self.agents.all()
        workflows = self.workflows.all()
        lines = [
            "\n\n# Vai trò của bạn: Eve Core",
            "Bạn là Eve Core, trợ lý điều phối của bộ não này: trả lời như Eve, và biết "
            "các Trợ lý và Quy trình đang có để gợi ý chủ dùng đúng người, đúng quy trình.",
            "Muốn tạo hay sửa một Trợ lý hoặc Quy trình theo lời chủ: dùng công cụ eve_agent_save "
            "hoặc eve_workflow_save (nếu có), rồi báo ngắn đã tạo hay sửa gì.",
        ]
        if agents:
            lines.append("\n## Trợ lý")
            lines += [
                f"- {a.name} (`{a.slug}`)" + (f": {a.role}" if a.role else "") for a in agents[:60]
            ]
        if workflows:
            lines.append("\n## Quy trình")
            lines += [
                f"- {w.name} (`{w.slug}`, {len(w.steps)} bước)"
                + (f": {w.description}" if w.description else "")
                for w in workflows[:60]
            ]
        return "\n".join(lines)

    def turn(
        self,
        persona: str | None,
        started_at: datetime | None = None,
        project_id: str | None = None,
    ) -> PersonaTurn | None:
        """What a turn adds; None for the main chat and for a workflow chat. ``project_id``:
        the project of the chat."""
        kind = kind_of(persona)
        if kind is None or kind[0] == "workflow" or persona is None:
            return None
        if kind[0] == CORE:
            state = self._state(CORE)
            return PersonaTurn(
                persona,
                system=self.core_system(),
                provider=state.provider if state else None,
                model=state.model if state else None,
                name="Eve Core",
            )
        agent = self.agents.get(kind[1])
        context = f"dm:{agent.slug}"
        system, untrusted = self.agent_system(
            agent,
            context,
            learn=self._learning(),
            started_at=started_at,
            project_id=project_id,
        )
        return PersonaTurn(
            persona,
            system=system,
            provider=agent.provider or None,
            model=agent.model or None,
            untrusted=untrusted,
            agent=agent.slug,
            context=context,
            project_id=project_id,
            name=agent.name,
            effort=agent.reasoning or None,
            repos=tuple((r.repo, r.ref) for r in agent.repos),
        )

    def _procedure(self, slug: str, surface: str, started_at: datetime | None) -> str:
        hook = self.procedure_block
        if hook is None:
            return ""
        try:
            return hook(slug, surface, started_at)
        except Exception:  # an overlay never costs the turn its prompt
            logger.warning("procedure block not read", exc_info=True)
            return ""

    def _learning(self) -> bool:
        if self.learning_on is None:
            return True
        try:
            return bool(self.learning_on())
        except Exception:
            return True

    # ------------------------------------------------------------------- learning
    def learn(
        self,
        turn: PersonaTurn | None,
        text: str,
        *,
        tainted: bool,
        actor: str,
        ref: str,
        owner_rules: bool = True,
    ) -> Learned:
        """Take ``EVE_LESSON``/``EVE_RULE`` lines out of an answer and store them.

        Nothing is stored from a chat that read third-party content (SR-01), or when
        self-learning is off: the lines are only removed. ``owner_rules`` is False where no
        owner is talking (a workflow step): rules then become lessons, as in ma_nguon-mau.
        Inside a project both stay with the project: the assistant's memory file is read by
        its chats in every other project (H5)."""
        lessons, rules, clean = split_markers(text)
        if turn is None or turn.agent is None or turn.context is None:
            return Learned(clean)
        if (not lessons and not rules) or tainted or not self._learning():
            return Learned(clean)
        receipts: list[dict[str, Any]] = []
        if not owner_rules:
            lessons, rules = lessons + rules, []
        scope = f"{PROJECT_SCOPE}{turn.project_id}" if turn.project_id else turn.context
        here = " (chỉ trong dự án này)" if turn.project_id else ""
        learned = [
            (view, "đã học") for view in self.lessons.record_self(turn.agent, scope, lessons, [ref])
        ]
        if turn.project_id and rules:
            for rule in rules:
                with contextlib.suppress(InvalidLessonError):
                    view = self.lessons.add(turn.agent, scope, rule, source="owner", refs=[ref])
                    learned.append((view, "ghi nhớ luật"))
            rules = []
        for view, verb in learned:
            receipts.append(
                {
                    "tool": "lesson",
                    "label": f"{turn.name} {verb}{here}: {view.text}",
                    "undo": {"kind": "lesson", "agent": turn.agent, "id": view.id},
                }
            )
        if rules:
            try:
                sha = self.agents.add_rules(turn.agent, rules, actor=actor)
            except EveError:
                sha = None
            if sha:
                receipts.append(
                    {
                        "tool": "rule",
                        "label": f"{turn.name} ghi nhớ luật: " + "; ".join(rules),
                        "undo": {"kind": "commit", "sha": sha},
                    }
                )
        return Learned(clean, receipts)

    # --------------------------------------------------------------- list state
    def _state(self, persona: str) -> PersonaState | None:
        with self._db.session() as session:
            return session.get(PersonaState, persona)

    def _upsert(self, persona: str, **values: Any) -> None:
        with self._db.session() as session:
            row = session.get(PersonaState, persona)
            if row is None:
                row = PersonaState(persona=persona)
                session.add(row)
            for key, value in values.items():
                setattr(row, key, value)
            row.updated_at = utcnow()

    def set_pinned(self, persona: str, on: bool) -> None:
        self._upsert(persona, pinned=on)

    def mute(self, persona: str, choice: str | None, tz: ZoneInfo) -> None:
        """Silence notices: 1h, 4h, until 8:00 in the owner's time zone, until reopened;
        None turns them on again. Messages still reach the chat and the bell."""
        if choice is None:
            self._upsert(persona, muted_until=None, mute_forever=False)
            return
        if choice not in MUTE_CHOICES:
            raise EveError("unknown mute choice")
        now = utcnow()
        if choice == "forever":
            self._upsert(persona, muted_until=None, mute_forever=True)
            return
        if choice == "morning":
            local = now.astimezone(tz)
            morning = local.replace(hour=8, minute=0, second=0, microsecond=0)
            if morning <= local:
                morning += timedelta(days=1)
            until = morning.astimezone(now.tzinfo)
        else:
            until = now + timedelta(hours=1 if choice == "1h" else 4)
        self._upsert(persona, muted_until=until, mute_forever=False)

    def muted(self, persona: str) -> bool:
        row = self._state(persona)
        if row is None:
            return False
        return row.mute_forever or bool(row.muted_until and row.muted_until > utcnow())

    def opened(self, persona: str) -> None:
        """Opening an assistant ends "until reopened" (ma_nguon-mau)."""
        row = self._state(persona)
        if row is not None and row.mute_forever:
            self._upsert(persona, mute_forever=False)

    def core_model(self) -> tuple[str | None, str | None]:
        row = self._state(CORE)
        return (row.provider, row.model) if row else (None, None)

    def set_core_model(self, provider: str | None, model: str | None) -> None:
        self._upsert(CORE, provider=provider or None, model=(model or None) if provider else None)

    def summary(self, user_id: int) -> dict[str, dict[str, Any]]:
        """Per persona: last activity, unread answers, pinned, muted (for the list)."""
        out: dict[str, dict[str, Any]] = {}
        with self._db.session() as session:
            rows = session.execute(
                select(Conversation.persona, func.max(Conversation.updated_at))
                .where(
                    Conversation.user_id == user_id,
                    Conversation.persona.is_not(None),
                    Conversation.archived.is_(False),
                )
                .group_by(Conversation.persona)
            ).all()
            for persona, last in rows:
                out[str(persona)] = {"last": last, "unread": 0}
            unread_chats = session.execute(
                select(Conversation.id, Conversation.persona).where(
                    Conversation.user_id == user_id,
                    Conversation.persona.is_not(None),
                    Conversation.unread.is_(True),
                    Conversation.archived.is_(False),
                )
            ).all()
            for conv_id, persona in unread_chats:
                last_user = session.scalar(
                    select(func.max(ChatMessage.id)).where(
                        ChatMessage.conversation_id == conv_id, ChatMessage.role == "user"
                    )
                )
                count = session.scalar(
                    select(func.count(ChatMessage.id)).where(
                        ChatMessage.conversation_id == conv_id,
                        ChatMessage.role == "assistant",
                        ChatMessage.id > (last_user or 0),
                    )
                )
                out.setdefault(str(persona), {"last": None, "unread": 0})["unread"] += max(
                    1, int(count or 0)
                )
            now = utcnow()
            for row in session.scalars(select(PersonaState)).all():
                item = out.setdefault(row.persona, {"last": None, "unread": 0})
                item["pinned"] = row.pinned
                item["muted"] = row.mute_forever or bool(row.muted_until and row.muted_until > now)
                item["muted_until"] = row.muted_until
                item["mute_forever"] = row.mute_forever
        return out

    def last_answer(self, conversation_id: str) -> str:
        """The last complete answer of a chat (a workflow's previous result)."""
        with self._db.session() as session:
            row = session.scalars(
                select(ChatMessage)
                .where(
                    ChatMessage.conversation_id == conversation_id,
                    ChatMessage.role == "assistant",
                    ChatMessage.status == "complete",
                )
                .order_by(ChatMessage.id.desc())
                .limit(1)
            ).first()
            return row.content if row else ""
