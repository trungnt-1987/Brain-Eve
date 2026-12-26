# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``eve_sandbox_run``: run a command in the shared sandbox (v0.0.3 Đợt 2 PR 2F).

What the command sees under ``src/`` is a copy, chosen by the call:

* ``skill``: a skill's folder (its ``scripts/``, references, ``report-schema.json`` ...) at
  ``src/skill`` (2A table K4: scripts run here, never on the server);
* ``workspace``: uploaded code being audited at ``src/target``;
* ``run``: an audit run's report folder from the Brain at ``src/run``;
* ``files``: a few small text files the model writes for this call at ``src/files/``.

``src/`` is read-only unless ``writable`` is set; ``work/`` is the command's own scratch
folder. Nothing goes back except the end of the output and the files named in ``keep``.

The sandbox has no network and no secret of Eve's, so the tool is ``safe``: no confirmation.
Its output is the work of code Eve did not write, so the chat is marked untrusted (SR-01).
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path, PurePosixPath
from typing import Any

from eve.audit.workspace import AuditWorkspaces
from eve.brain.store import BrainStore
from eve.core.errors import EveError
from eve.mcp.types import Level, Tool, ToolContext, ToolError
from eve.sandbox.client import JobStop, SandboxClient, SandboxError, SandboxJob
from eve.skills.store import SkillStore

MAX_FILES = 20
MAX_FILE_CHARS = 200_000
MAX_KEEP = 8
KEEP_SHOW = 100_000
_RUN = re.compile(r"^exports/security-audit/[A-Za-z0-9._-]{1,60}/run-\d{1,4}$")
_NAME = re.compile(r"^[A-Za-z0-9._-]{1,80}(/[A-Za-z0-9._-]{1,80}){0,4}$")
#: A path given from ``src/``, the folder above the skill's.
_FROM_SRC = re.compile(r"(?:^|[\s'\"=(])(?:\./)?skill/")


def run_folder(raw: str) -> str:
    rel = (raw or "").strip().strip("/")
    if not _RUN.match(rel):
        raise ToolError("run must look like exports/security-audit/<repo>/run-<N>")
    return rel


def linked(root: Path, rel: str) -> bool:
    """Whether any part of ``rel`` under the Brain ``root`` is a link: it could lead to the folder
    of another project or out of the Brain, so an audit run is never read through one."""
    path = root
    for part in rel.split("/"):
        path = path / part
        if path.is_symlink():
            return True
    return False


class SandboxTools:
    def __init__(
        self,
        client: SandboxClient,
        *,
        skills: SkillStore,
        workspaces: AuditWorkspaces,
        brain: BrainStore,
        max_timeout: int,
    ) -> None:
        self.client = client
        self.skills = skills
        self.workspaces = workspaces
        self.brain = brain
        self.max_timeout = max_timeout

    def job(self, args: dict[str, Any]) -> SandboxJob:
        argv = args.get("argv")
        command = str(args.get("command") or "").strip()
        if isinstance(argv, list) and argv:
            if not all(isinstance(a, str) for a in argv) or len(argv) > 64:
                raise ToolError("argv must be a list of strings")
            words = [str(a) for a in argv]
        elif command:
            if len(command) > 8000:
                raise ToolError("command is too long")
            words = ["sh", "-c", command]
        else:
            raise ToolError("give command (a shell line) or argv (a list)")
        inputs: dict[str, Path | bytes] = {}
        cwd = "src"
        if slug := str(args.get("skill") or "").strip():
            try:
                skill = self.skills.get(slug)
            except EveError as exc:
                raise ToolError(f"no skill {slug!r}") from exc
            if not skill.enabled:
                raise ToolError(f"skill {slug!r} is switched off")
            inputs["skill"] = self.skills.folder(slug)
        if ws_id := str(args.get("workspace") or "").strip():
            try:
                inputs["target"] = self.workspaces.get(ws_id).code
            except EveError as exc:
                raise ToolError(exc.message) from exc
            cwd = "src/target"
        if run := str(args.get("run") or "").strip():
            rel = run_folder(run)
            folder = self.brain.root / rel
            if linked(self.brain.root, rel) or not folder.is_dir():
                raise ToolError("no such audit run in this Brain")
            inputs["run"] = folder
        # A SKILL.md names its scripts from its own folder. Commands written for the folder above
        # (``skill/scripts/x.py``) still work.
        if set(inputs) == {"skill"} and not any(_FROM_SRC.search(w) for w in words):
            cwd = "src/skill"
        files = args.get("files") or {}
        if not isinstance(files, dict) or len(files) > MAX_FILES:
            raise ToolError(f"files: an object of at most {MAX_FILES} name: text pairs")
        for name, text in files.items():
            if not isinstance(name, str) or not _NAME.match(name) or ".." in name:
                raise ToolError(f"file name {name!r} is not allowed")
            if not isinstance(text, str) or len(text) > MAX_FILE_CHARS:
                raise ToolError(f"file {name} must be text up to {MAX_FILE_CHARS} characters")
            inputs[f"files/{name}"] = text.encode("utf-8")
        if raw_cwd := str(args.get("cwd") or "").strip().strip("/"):
            parts = PurePosixPath(raw_cwd).parts
            if parts[0] not in ("src", "work") or any(p in ("", ".", "..") for p in parts):
                raise ToolError("cwd must be src/... or work/...")
            cwd = raw_cwd
        keep = args.get("keep") or []
        if not isinstance(keep, list) or len(keep) > MAX_KEEP:
            raise ToolError(f"keep: at most {MAX_KEEP} paths under work/")
        collect = []
        for item in keep:
            kept = str(item).strip().strip("/")
            if not _NAME.match(kept) or ".." in kept:
                raise ToolError(f"keep path {item!r} must be a plain path under work/")
            collect.append(f"work/{kept}")
        timeout = int(args.get("timeout") or 120)
        return SandboxJob(
            argv=words,
            inputs=inputs,
            cwd=cwd,
            timeout=max(1, min(timeout, self.max_timeout)),
            writable=bool(args.get("writable")),
            collect=collect,
        )

    def run(self, args: dict[str, Any], ctx: ToolContext, stop: JobStop | None = None) -> str:
        job = self.job(args)
        try:
            result = self.client.run(job, stop)
        except SandboxError as exc:
            raise ToolError(exc.message) from exc
        parts = [result.summary()]
        if result.exit_code:
            there = ", ".join(sorted({f"src/{n.partition('/')[0]}" for n in job.inputs}))
            parts.append(
                f"\n(Lệnh chạy trong {job.cwd}" + (f"; có: {there}" if there else "") + ")"
            )
        for path, data in result.files.items():
            text = data[:KEEP_SHOW].decode("utf-8", errors="replace")
            cut = " (cắt bớt)" if len(data) > KEEP_SHOW else ""
            parts.append(f"\n--- {path.removeprefix('work/')}{cut} ---\n{text}")
        for path, error in result.file_errors.items():
            parts.append(f"\n--- {path.removeprefix('work/')}: không lấy được ({error}) ---")
        return "\n".join(parts)

    def tool(self) -> Tool:
        async def handler(args: dict[str, Any], ctx: ToolContext) -> str:
            stop = JobStop()
            try:
                return await asyncio.to_thread(self.run, args, ctx, stop)
            except asyncio.CancelledError:  # "Dừng", or the Hub's time limit
                stop.stop()
                raise

        text = {"type": "string"}
        return Tool(
            name="eve_sandbox_run",
            description=(
                "Run a command in Eve's sandbox: an isolated container with NO network, an "
                "empty environment, python3 and node, CPU/memory/time limits. Use it to run a "
                "skill's scripts, to build or test code being audited, or to run the audit "
                "validators. Inputs are copies under src/: skill=<slug> -> src/skill, "
                "workspace=<code id> -> src/target, run=<audit run folder> -> src/run, "
                "files={name: text} -> src/files/. The command starts in src/target with a "
                "workspace, in src/skill with a skill and neither workspace nor run (use the "
                "script paths of its SKILL.md; files are at ../files/), else in src/; cwd=src/... "
                "changes that. src/ is read-only "
                "unless writable=true; write scratch files in work/ (HOME and TMPDIR are "
                "there). keep=[paths under work/] brings those files back. Nothing can be "
                "installed or downloaded. Returns the exit code and the end of the output."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "command": text,
                    "argv": {"type": "array", "items": text},
                    "skill": text,
                    "workspace": text,
                    "run": text,
                    "files": {"type": "object", "additionalProperties": text},
                    "cwd": text,
                    "writable": {"type": "boolean"},
                    "keep": {"type": "array", "items": text},
                    "timeout": {"type": "integer", "minimum": 1, "maximum": self.max_timeout},
                },
            },
            level=Level.SAFE,
            source="builtin",
            handler=handler,
            untrusted_output=True,
        )
