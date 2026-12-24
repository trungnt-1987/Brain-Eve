# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The GitHub connection and the repository snapshots of chats (v0.1.0, F10 and the
"Repository GitHub" row of the "+" menu).

* One token, in the slot the GitHub backup already uses, so the owner connects once. It is
  write-only: nothing returns it. Connecting, replacing and disconnecting need the owner's
  password or PIN (the route asks) and are audited without the token.
* "Chưa kiểm tra được" is never "chưa kết nối": a failed check says it could not check; only
  GitHub's own "rejected" says the token is no good.
* Reading is a snapshot: the zip of one branch, unpacked by the same strict code the security
  audit uses into a store of its own. No git, no hooks, nothing can be pushed. A snapshot is
  third-party text: the tool that reads it is marked untrusted.
"""

from __future__ import annotations

import contextlib
import logging
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select

from eve.audit.workspace import AuditWorkspaces, WorkspaceError
from eve.core import hostos
from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.github.client import REF, REPO_MAX_KB, GitHubClient, GitHubError, valid_repo
from eve.github.models import ChatRepo
from eve.github.oauth import DeviceFlow
from eve.security.audit import AuditLog
from eve.security.secrets import SecretStore

TOKEN_SECRET = "sync.github.token"  # noqa: S105  # nosec B105  (the backup's slot)
CHECK_SECONDS = 300
LIST_SECONDS = 60
#: What the picker shows at most.
LIST_MAX = 300


logger = logging.getLogger("eve.github")


class GitHubConnectError(EveError):
    """The token cannot be used."""

    code = "github_token"
    status_code = 400


def token_kind(token: str) -> str:
    if token.startswith("github_pat_"):
        return "fine-grained"
    if token.startswith(("ghu_", "gho_", "ghs_")):
        return "app"
    return "classic"


class GitHubService:
    def __init__(
        self,
        db: Database,
        secrets: SecretStore,
        audit: AuditLog,
        store: AuditWorkspaces,
        *,
        client: GitHubClient | None = None,
        oauth: DeviceFlow | None = None,
        sync_enabled: Any = None,
        sync_off: Any = None,
    ) -> None:
        self._db = db
        self._secrets = secrets
        self._audit = audit
        self.store = store
        self.client = client or GitHubClient(self.token)
        #: Sign in with a short code (None: not available, the token can still be pasted).
        self.oauth = oauth
        #: Whether the GitHub backup is on, and a way to switch it off (wired by the app).
        self._sync_enabled = sync_enabled or (lambda: False)
        self._sync_off = sync_off or (lambda actor: None)
        self._checked: tuple[float, dict[str, Any]] | None = None
        self._listed: tuple[float, str, list[dict[str, Any]]] | None = None

    # ------------------------------------------------------------------ the connection
    def token(self) -> str:
        try:
            return self._secrets.get(TOKEN_SECRET)
        except EveError:
            return ""

    def status(self) -> dict[str, Any]:
        """``connected`` is whether a token is stored; ``state`` is ``ok``, ``rejected`` (GitHub
        says no) or ``unknown`` (could not check, which proves nothing)."""
        token = self.token()
        if not token:
            return {
                "connected": False,
                "state": "none",
                "login": None,
                "kind": None,
                "backup_uses_it": False,
            }
        now = time.monotonic()
        if self._checked is None or now - self._checked[0] > CHECK_SECONDS:
            self._checked = (now, self._check(token))
        info = self._checked[1]
        return {
            "connected": True,
            "state": info["state"],
            "login": info.get("login"),
            "kind": token_kind(token),
            "backup_uses_it": bool(self._sync_enabled()),
        }

    def _check(self, token: str) -> dict[str, Any]:
        try:
            who = self.client.user(token)
        except GitHubError as exc:
            if exc.http_status == 401:
                return {"state": "rejected"}
            return {"state": "unknown"}
        return {"state": "ok", "login": str(who["login"])[:100]}

    def connect(self, token: str, *, actor: str, via: str = "token") -> dict[str, Any]:
        """Check the token with GitHub, then keep it. A token GitHub does not accept is not
        stored."""
        value = (token or "").strip()
        if not value or len(value) > 400 or any(c.isspace() for c in value):
            raise GitHubConnectError("this is not a GitHub token")
        try:
            who = self.client.user(value)
        except GitHubError as exc:
            if exc.http_status == 401:
                raise GitHubConnectError("GitHub does not accept this token") from exc
            raise
        login = str(who["login"])[:100]
        before = self._checked[1].get("login") if self._checked else None
        had = bool(self.token())
        self._secrets.set(TOKEN_SECRET, value, description="GitHub", actor=actor)
        self._checked = (time.monotonic(), {"state": "ok", "login": login})
        self._listed = None
        action = "github.changed" if had and before and before != login else "github.connect"
        self._audit.record(
            action,
            "success",
            actor=actor,
            details={"login": login, "kind": token_kind(value), "via": via},
        )
        return self.status()

    def disconnect(self, *, actor: str) -> dict[str, Any]:
        """Forget the token, the repository list and the snapshots of private repositories.
        Nothing on GitHub is touched; the GitHub backup stops (it has no token any more)."""
        with contextlib.suppress(EveError):
            self._secrets.delete(TOKEN_SECRET, actor=actor)
        if self._sync_enabled():
            self._sync_off(actor)
        self._checked = None
        self._listed = None
        self._drop_private()
        self._audit.record("github.disconnect", "success", actor=actor)
        return self.status()

    # ------------------------------------------------------------------ repositories
    def repos(self, query: str = "") -> list[dict[str, Any]]:
        if not self.token():
            raise ConflictError("GitHub is not connected")
        now = time.monotonic()
        if self._listed is None or now - self._listed[0] > LIST_SECONDS:
            rows = [
                {
                    "full_name": str(r.get("full_name") or ""),
                    "private": bool(r.get("private")),
                    "default_branch": str(r.get("default_branch") or "")[:100],
                    "pushed_at": str(r.get("pushed_at") or ""),
                    "size_kb": int(r.get("size") or 0),
                    "archived": bool(r.get("archived")),
                }
                for r in self.client.repos()
            ]
            self._listed = (now, "", [r for r in rows if "/" in str(r["full_name"])])
        text = query.strip().lower()
        found = [r for r in self._listed[2] if not text or text in str(r["full_name"]).lower()]
        return found[:LIST_MAX]

    # ------------------------------------------------------------------ snapshots
    def attach(
        self, conversation_id: str, owner: str, name: str, ref: str = "", *, actor: str
    ) -> dict[str, Any]:
        """Download the branch as a zip, unpack it, and let this chat read it."""
        if not self.token():
            raise ConflictError("GitHub is not connected")
        if not valid_repo(owner, name):
            raise GitHubError("not a repository name")
        if ref and not REF.match(ref):
            raise GitHubError("not a repository or branch name")
        info = self.client.repo(owner, name)
        size_kb = int(info.get("size") or 0)
        if size_kb > REPO_MAX_KB:
            raise GitHubError(
                f"this repository is about {size_kb // 1024} MB; Eve reads up to "
                f"{REPO_MAX_KB // 1024} MB",
                too_big=True,
            )
        branch = (ref or str(info.get("default_branch") or "")).strip()
        full = f"{owner}/{name}"
        self.store.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile(dir=self.store.root, prefix=".dl-", delete=False) as tmp:
            path = Path(tmp.name)
        try:
            os.chmod(path, 0o600)
            with path.open("wb") as handle:
                self.client.zipball(owner, name, branch, handle)
            with path.open("rb") as handle:
                try:
                    workspace, _ = self.store.create(handle, f"{owner}-{name}.zip")
                except WorkspaceError as exc:
                    raise GitHubError(f"cannot read this repository: {exc.message}") from exc
        finally:
            path.unlink(missing_ok=True)
        with self._db.session() as session:
            row = ChatRepo(
                conversation_id=conversation_id,
                workspace_id=workspace.id,
                repo=full,
                ref=branch,
                private=bool(info.get("private")),
                files=workspace.files,
                fetched_at=utcnow(),
            )
            session.add(row)
            session.flush()
            made = self._view(row)
        self._audit.record(
            "github.repo.attach",
            "success",
            actor=actor,
            target=conversation_id,
            details={
                "repo": full,
                "ref": branch,
                "files": workspace.files,
                "bytes": workspace.bytes,
                "private": made["private"],
            },
        )
        return made

    def seed(self, conversation_id: str, repos: tuple[tuple[str, str], ...], *, actor: str) -> None:
        """Attach the repositories an assistant carries to one of its chats, once each. A
        repository that cannot be fetched now (not connected, gone, too big) is skipped; the
        chat goes on without it."""
        if not repos or not self.token():
            return
        have = {r["repo"] for r in self.attached(conversation_id)}
        for full, ref in repos:
            if full in have:
                continue
            owner, _, name = full.partition("/")
            try:
                self.attach(conversation_id, owner, name, ref, actor=actor)
            except EveError as exc:
                logger.warning("could not attach %s to a chat of an assistant: %s", full, exc)

    @staticmethod
    def _view(row: ChatRepo) -> dict[str, Any]:
        return {
            "id": row.id,
            "workspace": row.workspace_id,
            "repo": row.repo,
            "ref": row.ref,
            "private": row.private,
            "files": row.files,
            "fetched_at": row.fetched_at.isoformat(),
        }

    def attached(self, conversation_id: str) -> list[dict[str, Any]]:
        """The snapshots this chat can read; one that expired is dropped from the list."""
        with self._db.session() as session:
            rows = session.scalars(
                select(ChatRepo)
                .where(ChatRepo.conversation_id == conversation_id)
                .order_by(ChatRepo.id)
            ).all()
            alive = []
            for row in rows:
                try:
                    self.store.get(row.workspace_id)
                except NotFoundError:
                    session.delete(row)
                    continue
                alive.append(self._view(row))
            return alive

    def detach(self, conversation_id: str, attach_id: int, *, actor: str) -> None:
        with self._db.session() as session:
            row = session.get(ChatRepo, attach_id)
            if row is None or row.conversation_id != conversation_id:
                raise NotFoundError("snapshot not found")
            workspace, repo = row.workspace_id, row.repo
            session.delete(row)
            shared = session.scalar(
                select(ChatRepo.id).where(ChatRepo.workspace_id == workspace).limit(1)
            )
        if shared is None:
            with contextlib.suppress(NotFoundError):
                self.store.delete(workspace)
        self._audit.record(
            "github.repo.remove",
            "success",
            actor=actor,
            target=conversation_id,
            details={"repo": repo},
        )

    def forget_chat(self, session: Any, conversation_id: str) -> None:
        """The chat is deleted: its snapshots go with it (called inside its transaction)."""
        rows = session.scalars(
            select(ChatRepo).where(ChatRepo.conversation_id == conversation_id)
        ).all()
        ids = [r.workspace_id for r in rows]
        session.execute(delete(ChatRepo).where(ChatRepo.conversation_id == conversation_id))
        for workspace in ids:
            with contextlib.suppress(NotFoundError):
                self.store.delete(workspace)

    def _drop_private(self) -> None:
        with self._db.session() as session:
            rows = session.scalars(select(ChatRepo).where(ChatRepo.private.is_(True))).all()
            ids = [r.workspace_id for r in rows]
            session.execute(delete(ChatRepo).where(ChatRepo.private.is_(True)))
        for workspace in ids:
            with contextlib.suppress(NotFoundError):
                self.store.delete(workspace)
        hostos.rmtree(self.store.root / ".dl", ignore_errors=True)

    # ------------------------------------------------------------------ reading
    def workspace_for(self, conversation_id: str, key: str) -> str:
        """The workspace id of a snapshot of this chat named by its ``owner/name`` or id."""
        rows = self.attached(conversation_id)
        if not rows:
            raise ConflictError("no repository is attached to this chat")
        if not key:
            if len(rows) == 1:
                return str(rows[0]["workspace"])
            raise ConflictError("name the repository: " + ", ".join(r["repo"] for r in rows))
        for row in rows:
            if key in (row["repo"], row["workspace"], str(row["id"])):
                return str(row["workspace"])
        raise NotFoundError("this repository is not attached to this chat")
