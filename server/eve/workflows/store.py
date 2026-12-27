# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Workflows: a chain of steps, each done by one assistant (v0.0.3 A8 Quy trình).

Layout, as in ma_nguon-mau: one note per workflow, ``workflows/<slug>.md``. The frontmatter
holds ``name``, ``description``, ``group`` (the column on the left, "Chung" when missing),
``status`` (``active`` or ``'off'``: an off workflow never runs in the background, but "Chạy" on
the Trợ lý page still runs it so it can be tried) and ``steps``. Each step names an
``agent``, a ``task`` that may use ``{{input}}`` (what the owner sent) and ``{{prev}}`` (the
result of the step before), and optionally a ``verify_agent`` that checks the result, with
``max_retries`` (0 to 5, 1 by default) rounds of fixes.
"""

from __future__ import annotations

import io
import json
import re
import threading
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from eve.agents.store import SLUG, check_slug
from eve.brain.notes import render_note, split_frontmatter
from eve.brain.store import BrainStore
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.learning.extract import slugify

NAME_MAX = 80
DESCRIPTION_MAX = 300
GROUP_MAX = 60
DEFAULT_GROUP = "Chung"
STEPS_MAX = 20
TASK_MAX = 8000
RETRIES_MAX = 5


class InvalidWorkflowError(EveError):
    """A workflow cannot be saved as given."""

    code = "invalid_workflow"
    status_code = 422


@dataclass(frozen=True)
class Step:
    agent: str
    task: str
    verify_agent: str = ""
    max_retries: int = 1


@dataclass(frozen=True)
class Workflow:
    slug: str
    name: str
    description: str
    group: str
    active: bool
    steps: tuple[Step, ...]
    path: str = ""
    content_hash: str = ""
    #: Written from a guarded chat or imported: its tasks are third-party text (SR-01).
    untrusted: bool = False


def _off(value: Any) -> bool:
    # ``status: off`` without quotes is read by YAML as False (ma_nguon-mau 0.107.0).
    return value is False or str(value).strip().lower() in ("off", "false", "tat", "tắt")


def _retries(value: Any) -> int:
    try:
        return max(0, min(RETRIES_MAX, int(value)))
    except (TypeError, ValueError, OverflowError):  # OverflowError: ``.inf``
        return 1


def parse_steps(raw: Any) -> tuple[Step, ...]:
    out: list[Step] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        agent = str(item.get("agent") or "").strip()
        verify = str(item.get("verify_agent") or "").strip()
        out.append(
            Step(
                agent=agent if SLUG.match(agent) else "",
                task=str(item.get("task") or "")[:TASK_MAX],
                verify_agent=verify if SLUG.match(verify) else "",
                max_retries=_retries(item.get("max_retries", 1)),
            )
        )
    return tuple(out[:STEPS_MAX])


def parse_workflow(slug: str, text: str, path: str = "", content_hash: str = "") -> Workflow:
    frontmatter, _ = split_frontmatter(text)
    return Workflow(
        slug=slug,
        name=str(frontmatter.get("name") or slug).strip()[:NAME_MAX] or slug,
        description=str(frontmatter.get("description") or "").strip()[:DESCRIPTION_MAX],
        group=str(frontmatter.get("group") or "").strip()[:GROUP_MAX] or DEFAULT_GROUP,
        active=not _off(frontmatter.get("status", "active")),
        steps=parse_steps(frontmatter.get("steps")),
        path=path,
        content_hash=content_hash,
        untrusted=bool(frontmatter.get("untrusted")),
    )


def _steps_frontmatter(steps: list[Step]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for s in steps:
        row: dict[str, Any] = {"agent": s.agent, "task": s.task}
        if s.verify_agent:
            row["verify_agent"] = s.verify_agent
            row["max_retries"] = s.max_retries
        out.append(row)
    return out


class WorkflowStore:
    """The workflows of one Brain."""

    FOLDER = "workflows"

    def __init__(self, brain: BrainStore) -> None:
        self.brain = brain
        self._cache: tuple[tuple[Any, ...], list[Workflow]] | None = None
        self._lock = threading.Lock()

    def _signature(self) -> tuple[Any, ...]:
        stamps: list[Any] = []
        try:
            for item in sorted((self.brain.root / self.FOLDER).glob("*.md")):
                st = item.stat()
                stamps.append((item.name, st.st_mtime_ns, st.st_size))
        except OSError:
            pass
        return tuple(stamps)

    def all(self) -> list[Workflow]:
        sig = self._signature()
        cached = self._cache
        if cached is not None and cached[0] == sig:
            return cached[1]
        found: list[Workflow] = []
        base = self.brain.root / self.FOLDER
        if base.is_dir() and not base.is_symlink():
            for item in sorted(base.glob("*.md")):
                if item.is_symlink() or not SLUG.match(item.stem):
                    continue
                rel = f"{self.FOLDER}/{item.name}"
                try:
                    note = self.brain.read(rel)
                except (EveError, OSError):
                    continue
                text = render_note(note.frontmatter, note.body)
                found.append(parse_workflow(item.stem, text, rel, note.content_hash))
        found.sort(key=lambda w: (w.group.casefold(), w.name.casefold()))
        self._cache = (sig, found)
        return found

    def get(self, slug: str) -> Workflow:
        check_slug(slug)
        for wf in self.all():
            if wf.slug == slug:
                return wf
        raise NotFoundError("workflow not found", slug=slug)

    def free_slug(self, name: str) -> str:
        base = slugify(name, 50, empty="quy-trinh")
        slug, n = base, 2
        while self.brain.exists(f"{self.FOLDER}/{slug}.md"):
            slug, n = f"{base}-{n}", n + 1
        return slug

    def using(self, agent: str) -> list[str]:
        """Names of the workflows with a step done or checked by this assistant."""
        return [
            wf.name
            for wf in self.all()
            if any(agent in (s.agent, s.verify_agent) for s in wf.steps)
        ]

    def save(
        self,
        slug: str,
        *,
        name: str,
        description: str,
        group: str,
        steps: list[Step],
        actor: str,
        agent_exists: Callable[[str], bool],
        active: bool | None = None,
        create_only: bool = False,
        base_hash: str | None = None,
        untrusted: bool | None = None,
    ) -> str | None:
        """``untrusted``: True marks third-party text, False clears the mark (the owner saved
        it from the form), None keeps it."""
        check_slug(slug)
        name = re.sub(r"\s+", " ", name or "").strip()
        if not name:
            raise InvalidWorkflowError("Nhập tên")
        if (
            len(name) > NAME_MAX
            or len(description or "") > DESCRIPTION_MAX
            or len(group or "") > GROUP_MAX
        ):
            raise InvalidWorkflowError("a field is too long")
        if not steps:
            raise InvalidWorkflowError("Quy trình cần ít nhất một bước")
        if len(steps) > STEPS_MAX:
            raise InvalidWorkflowError("too many steps")
        for i, step in enumerate(steps, 1):
            if not SLUG.match(step.agent) or not agent_exists(step.agent):
                raise InvalidWorkflowError(f"Bước {i}: chọn một trợ lý có thật", step=i)
            if not step.task.strip() or len(step.task) > TASK_MAX:
                raise InvalidWorkflowError(f"Bước {i}: nhập nhiệm vụ", step=i)
            if step.verify_agent and (
                not SLUG.match(step.verify_agent) or not agent_exists(step.verify_agent)
            ):
                raise InvalidWorkflowError(f"Bước {i}: trợ lý kiểm chứng không có thật", step=i)
            if not 0 <= step.max_retries <= RETRIES_MAX:
                raise InvalidWorkflowError(f"Bước {i}: số lần sửa từ 0 đến 5", step=i)
        path = f"{self.FOLDER}/{slug}.md"
        frontmatter: dict[str, Any] = {}
        body = ""
        exists = self.brain.exists(path)
        if exists:
            if create_only:
                raise ConflictError("a workflow with this name already exists", slug=slug)
            note = self.brain.read(path)
            frontmatter, body = dict(note.frontmatter), note.body
        frontmatter.update(
            {
                "name": name,
                "description": (description or "").strip(),
                "group": (group or "").strip() or DEFAULT_GROUP,
                "steps": _steps_frontmatter(steps),
            }
        )
        if active is not None:
            frontmatter["status"] = "active" if active else "off"
        frontmatter.setdefault("status", "active")
        if untrusted:
            frontmatter["untrusted"] = True
        elif untrusted is False:
            frontmatter.pop("untrusted", None)
        result = self.brain.write(
            path,
            body.strip() + "\n",
            frontmatter,
            actor=actor,
            base_hash=base_hash,
            message=f"eve: workflow {slug} {'update' if exists else 'create'} ({actor})",
            create_only=create_only and not exists,
        )
        self._cache = None
        return result.commit

    def set_active(self, slug: str, on: bool, *, actor: str) -> str | None:
        wf = self.get(slug)
        note = self.brain.read(wf.path)
        frontmatter = dict(note.frontmatter)
        frontmatter["status"] = "active" if on else "off"
        result = self.brain.write(
            wf.path,
            note.body,
            frontmatter,
            actor=actor,
            message=f"eve: workflow {slug} {'on' if on else 'off'} ({actor})",
        )
        self._cache = None
        return result.commit

    def delete(self, slug: str, *, actor: str) -> str | None:
        wf = self.get(slug)
        commit = self.brain.delete(wf.path, actor=actor)
        self._cache = None
        return commit

    def export(
        self,
        slug: str,
        agent_note: Callable[[str], tuple[str, str] | None],
        skill_files: Callable[[str], dict[str, str]],
    ) -> bytes:
        """The workflow with the assistants it uses and their Brain skills, as one ``.zip``."""
        wf = self.get(slug)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            note = self.brain.read(wf.path)
            archive.writestr(wf.path, render_note(note.frontmatter, note.body))
            written: set[str] = set()
            for agent in dict.fromkeys(a for s in wf.steps for a in (s.agent, s.verify_agent) if a):
                found = agent_note(agent)
                if found is None:
                    continue
                path, text = found
                archive.writestr(path, text)
                for skill in _skills_of(text):
                    for name, body in skill_files(skill).items():
                        if name not in written:
                            written.add(name)
                            archive.writestr(name, body)
            archive.writestr("eve-share.json", json.dumps({"kind": "workflow", "slug": slug}))
        return buffer.getvalue()


def _skills_of(agent_text: str) -> list[str]:
    frontmatter, _ = split_frontmatter(agent_text)
    raw = frontmatter.get("skills") or []
    return (
        [str(s) for s in raw if isinstance(s, str) and SLUG.match(s)]
        if isinstance(raw, list)
        else []
    )
