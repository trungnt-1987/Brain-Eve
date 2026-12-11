# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Share a Team as one file, and take one in (v0.4.0, F9).

``<team>.eve-team.zip`` holds the members (``agents/<slug>.md``), their own skills
(``skills/<slug>/…``) and ``eve-share.json`` with the team block. An older Eve that does not
know ``kind: team`` opens it as a plain assistant package.

What travels is the *shape* of the team only. Never: chat history, reactions, jobs, files or
their paths, the folder, limits and approval level, the mandate, the judge's settings, the
Models an assistant uses, its memory, lessons, pinned files, avatar or any key. A text that
looks like a credential stops the export (nothing is sent half-clean).

On the way in, everything is someone else's text: assistants arrive marked ``untrusted``,
their skills switched off, an assistant or skill that already exists here is kept as it is,
and the team starts at the safest level whatever the file says. Pinned decisions are read by
every turn of the team as the owner's words, so they are imported only when the owner ticks
them, after reading them in the preview.
"""

from __future__ import annotations

import io
import json
import zipfile
from typing import Any

from eve.agents.store import (
    SLUG,
    SharePackage,
    parse_share_note,
)
from eve.brain.notes import render_note
from eve.core.errors import EveError
from eve.core.log import redact_text
from eve.teams.service import DECISIONS_MAX, MAX_MEMBERS, TeamView

FORMAT_VERSION = 1
NAME_MAX = 120
PURPOSE_MAX = 2000
DECISION_MAX = 500
#: What an assistant's own note may not carry out: the Models it uses, its switches, local
#: pins and paths. The importer re-checks everything it reads; this keeps the file small and
#: leaves nothing about the sender's setup in it.
DROP_KEYS = frozenset(
    {
        "model",
        "provider",
        "model_provider",
        "reasoning",
        "effort",
        "auto",
        "auto_enabled",
        "auto_max_per_day",
        "pinned",
        "avatar",
        "avatar_image",
        "workspace",
        "untrusted",
        "created_by",
    }
)
PREVIEW_MAX = 1500


class TeamShareError(EveError):
    """A team cannot be exported, or the file is not a team Eve will take."""

    code = "team_share"
    status_code = 422


def _clean_text(value: Any, limit: int) -> str:
    text = value.strip() if isinstance(value, str) else ""
    return text[:limit]


def _secret_in(text: str) -> bool:
    return redact_text(text) != text


def _clean_assets(raw: Any) -> dict[str, Any] | None:
    """Links only (addresses, never pinned); files are local paths and never travel."""
    if not isinstance(raw, dict):
        return None
    links = []
    for item in raw.get("links") or []:
        if isinstance(item, dict) and isinstance(item.get("url"), str):
            links.append({"url": item["url"][:500], "label": str(item.get("label") or "")[:120]})
    return {"links": links[:20]} if links else None


def export_team(
    team: TeamView,
    decisions: list[str],
    note_of: Any,
    skill_files: Any,
    *,
    with_decisions: bool = True,
) -> bytes:
    """The zip of ``team``. ``note_of(slug) -> (frontmatter, body)`` reads an assistant,
    ``skill_files(slug) -> {path: text}`` a Brain skill (system skills give nothing)."""
    members = [m.slug for m in team.members if not m.missing]
    if not members:
        raise TeamShareError("the team has no assistant to share")
    files: dict[str, str] = {}
    for slug in members:
        frontmatter, body = note_of(slug)
        kept = {k: v for k, v in dict(frontmatter).items() if k not in DROP_KEYS}
        assets = _clean_assets(kept.pop("assets", None))
        if assets:
            kept["assets"] = assets
        text = render_note(kept, body)
        if _secret_in(text):
            raise TeamShareError(
                "an assistant's text holds something that looks like a key or password; "
                "remove it first",
                assistant=slug,
            )
        files[f"agents/{slug}.md"] = text
        for path, content in (skill_files(slug) or {}).items():
            if _secret_in(content):
                raise TeamShareError(
                    "a skill's text holds something that looks like a key or password",
                    skill=path,
                )
            files[path] = content
    block: dict[str, Any] = {
        "name": _clean_text(team.name, NAME_MAX),
        "purpose": _clean_text(team.purpose, PURPOSE_MAX),
        "leader": team.leader if team.leader in members else members[0],
        "members": members,
        "decisions": [_clean_text(d, DECISION_MAX) for d in decisions if d.strip()]
        if with_decisions
        else [],
    }
    if _secret_in(json.dumps(block, ensure_ascii=False)):
        raise TeamShareError("the team's name, purpose or decisions look like they hold a key")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, text in files.items():
            archive.writestr(path, text)
        archive.writestr(
            "eve-share.json",
            json.dumps({"kind": "team", "version": FORMAT_VERSION, "team": block}),
        )
    return buffer.getvalue()


def read_team(package: SharePackage) -> dict[str, Any]:
    """The team block of a package, checked and cut to what Eve takes."""
    raw = package.team
    if package.kind != "team" or raw is None:
        raise TeamShareError("this file is not a shared team")
    name = _clean_text(raw.get("name"), NAME_MAX)
    if not name:
        raise TeamShareError("the team in this file has no name")
    members_raw = raw.get("members")
    if not isinstance(members_raw, list) or not members_raw:
        raise TeamShareError("the team in this file has no assistant")
    members: list[str] = []
    for item in members_raw:
        if not isinstance(item, str) or not SLUG.match(item):
            raise TeamShareError("the team in this file names an assistant Eve cannot read")
        if item not in members:
            members.append(item)
    if len(members) > MAX_MEMBERS:
        raise TeamShareError(f"a team has at most {MAX_MEMBERS} members")
    leader = raw.get("leader")
    given = raw.get("decisions")
    decisions_raw: list[Any] = given if isinstance(given, list) else []
    decisions = [
        _clean_text(d, DECISION_MAX) for d in decisions_raw if isinstance(d, str) and d.strip()
    ]
    if len(decisions) > DECISIONS_MAX:
        raise TeamShareError(f"a team has at most {DECISIONS_MAX} pinned decisions")
    return {
        "name": name,
        "purpose": _clean_text(raw.get("purpose"), PURPOSE_MAX),
        "leader": leader if isinstance(leader, str) and leader in members else members[0],
        "members": members,
        "decisions": decisions,
    }


def _excerpt(text: str) -> str:
    text = (text or "").strip()
    return text if len(text) <= PREVIEW_MAX else text[:PREVIEW_MAX] + "…"


def plan(package: SharePackage, has_agent: Any, has_skill: Any) -> dict[str, Any]:
    """What importing would do, with the texts the owner should read first. Writes nothing."""
    team = read_team(package)
    agents = []
    for slug in team["members"]:
        text = package.agents.get(slug)
        exists = bool(has_agent(slug))
        if text is None:
            agents.append(
                {
                    "slug": slug,
                    "name": slug,
                    "role": "",
                    "text": "",
                    "exists": exists,
                    "missing": not exists,
                }
            )
            continue
        fm, body = parse_share_note(slug, text)
        agents.append(
            {
                "slug": slug,
                "name": str(fm.get("name") or slug)[:120],
                "role": str(fm.get("role") or "")[:300],
                "text": _excerpt(body),
                "exists": exists,
                "missing": False,
            }
        )
    skills = []
    for slug, parts in package.skills.items():
        main = parts.get("SKILL.md", "")
        fm, body = parse_share_note(slug, main) if main else ({}, "")
        skills.append(
            {
                "slug": slug,
                "exists": bool(has_skill(slug)),
                "role": str(fm.get("description") or "")[:300],
                "text": _excerpt(body),
            }
        )
    missing = [a["slug"] for a in agents if a["missing"]]
    return {
        "kind": "team",
        "team": {
            "name": team["name"],
            "purpose": team["purpose"],
            "leader": team["leader"],
            "decisions": team["decisions"],
        },
        "agents": agents,
        "skills": skills,
        "missing": missing,
    }


def files_to_write(package: SharePackage, has_agent: Any, has_skill: Any) -> dict[str, str]:
    """The notes to add: assistants and skills this Brain lacks, as someone else's text."""
    files: dict[str, str] = {}
    team = read_team(package)
    for slug in team["members"]:
        text = package.agents.get(slug)
        if text is None or has_agent(slug):
            continue
        frontmatter, body = parse_share_note(slug, text)
        for key in DROP_KEYS:
            frontmatter.pop(key, None)
        assets = _clean_assets(frontmatter.pop("assets", None))
        if assets:
            frontmatter["assets"] = assets
        frontmatter["untrusted"] = True
        files[f"agents/{slug}.md"] = render_note(frontmatter, body)
    for slug, parts in package.skills.items():
        if has_skill(slug):
            continue
        for name, text in parts.items():
            frontmatter, body = parse_share_note(slug, text)
            frontmatter.pop("created_by", None)
            frontmatter["untrusted"] = True
            if name == "SKILL.md":
                frontmatter["enabled"] = False
            files[f"skills/{slug}/{name}"] = render_note(frontmatter, body)
    return files
