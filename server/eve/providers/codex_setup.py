# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Where and how Codex runs for the ChatGPT card (v0.0.3 Đợt 5, 5C).

Each signed-in ChatGPT account gets its own Codex folder (``CODEX_HOME``) under
``<data>/codex/accounts/<id>/``, which only Eve writes:

* ``config.toml``: Codex locked down to a "brain only": no shell, no file edits, no web search,
  no images, no plugins or apps, no skills, no sub-agents, no memories, no analytics; the
  sandbox read-only and nothing asks for approval (Codex never gets to ask: the only tools it
  has are Eve's, and Eve's MCP Hub asks the owner itself). Rewritten on every start, so a
  change made by hand does not survive.
* ``auth.json``: the account's access token in the form Codex reads. **Eve stays the only one
  that refreshes the sign-in**: the refresh token is never written here, so Codex can neither
  spend it nor race Eve for it (OpenAI cancels a refresh token as soon as it is used). When a
  token Codex holds is refused, the turn fails as "sign-in", Eve refreshes and runs it again.

Written for Eve, no code copied.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from eve.core import hostos
from eve.providers.chatgpt_auth import AUTH_CLAIM, ChatGPTTokens

#: Codex's own provider name for the ChatGPT backend; the HTTPS one is Eve's copy of it with
#: WebSocket switched off (Codex does not let the built-in one be changed).
HTTPS_PROVIDER = "eve-chatgpt-https"
CHATGPT_CODEX_URL = "https://chatgpt.com/backend-api/codex"
#: After a broken WebSocket, HTTPS is used this long before WebSocket is tried again.
WS_BROKEN_S = 3 * 86400.0
#: The environment variable that carries the MCP key into a Codex process (a name, not a secret).
MCP_KEY_ENV = "EVE_MCP_KEY"
#: Codex features switched off (each one a tool or an outside connection Eve does not want).
FEATURES_OFF = (
    "apps",
    "browser_use",
    "browser_use_external",
    "code_mode_host",
    "computer_use",
    "default_mode_request_user_input",
    "goals",
    "hooks",
    "image_generation",
    "in_app_browser",
    "memories",
    "plugins",
    "remote_plugin",
    "shell_snapshot",
    "shell_tool",
    "skill_mcp_dependency_install",
    "sleep_tool",
    "tool_suggest",
    "unified_exec",
    "view_image",
    "workspace_dependencies",
)

CONFIG = (
    "# Written by Eve on every start; changes made here are lost.\n"
    'approval_policy = "never"\n'
    'sandbox_mode = "read-only"\n'
    'web_search = "disabled"\n'
    "check_for_update_on_startup = false\n"
    "project_doc_max_bytes = 0\n"
    "hide_agent_reasoning = true\n"
    'cli_auth_credentials_store = "file"\n'
    'forced_login_method = "chatgpt"\n'
    "notify = []\n"
    "[analytics]\nenabled = false\n"
    "[feedback]\nenabled = false\n"
    '[history]\npersistence = "none"\n'
    '[otel]\nexporter = "none"\n'
    "[skills]\ninclude_instructions = false\n"
    "[skills.bundled]\nenabled = false\n"
    "[agents]\nenabled = false\n"
    "[tools]\nweb_search = false\n"
    '[shell_environment_policy]\ninherit = "none"\n'
    f"[model_providers.{HTTPS_PROVIDER}]\n"
    'name = "OpenAI"\n'
    f'base_url = "{CHATGPT_CODEX_URL}"\n'
    'wire_api = "responses"\n'
    "requires_openai_auth = true\n"
    "supports_websockets = false\n"
    "[features]\n" + "".join(f"{name} = false\n" for name in FEATURES_OFF)
)


def _atomic(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = hostos.open_fd(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        hostos.replace(tmp, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            tmp.unlink()


def _b64(data: dict[str, object]) -> str:
    raw = json.dumps(data, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def identity_token(tokens: ChatGPTTokens) -> str:
    """The account's identity (e-mail, plan, workspace) in the JWT shape ``auth.json`` holds.

    Eve does not keep OpenAI's own ID token; Codex only reads these claims from it to name the
    account and its plan, and checks nothing else, so an unsigned one with the same claims
    stands in. It grants nothing: every request is made with the access token."""
    claims: dict[str, object] = {
        AUTH_CLAIM: {
            "chatgpt_account_id": tokens.account_id,
            "chatgpt_plan_type": tokens.plan or "unknown",
        },
        "exp": int(tokens.expires) or int(time.time()) + 3600,
    }
    if tokens.email:
        claims["email"] = tokens.email
    return f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64(claims)}.eve"


@dataclass(frozen=True)
class CodexHome:
    """One account's Codex folder."""

    path: Path

    @property
    def workspace(self) -> Path:
        """Codex's working folder: empty, read-only for Codex (it has no file tools anyway)."""
        return self.path / "workspace"

    def prepare(self, tokens: ChatGPTTokens) -> str:
        """Write the config and the sign-in; returns a stamp that changes with the token (a
        warm process started on another token is not used again)."""
        self.path.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.path, 0o700)  # nosemgrep  # owner-only folder, stricter than default
        self.workspace.mkdir(exist_ok=True, mode=0o700)
        config = self.path / "config.toml"
        try:
            same = config.read_text(encoding="utf-8") == CONFIG
        except OSError:
            same = False
        if not same:
            _atomic(config, CONFIG)
        stamp = hashlib.sha256(tokens.access.encode()).hexdigest()[:16]
        auth = self.path / "auth.json"
        if _auth_stamp(auth) != stamp:
            _atomic(
                auth,
                json.dumps(
                    {
                        "OPENAI_API_KEY": None,
                        "tokens": {
                            "id_token": identity_token(tokens),
                            "access_token": tokens.access,
                            # Never the refresh token: Eve alone refreshes (see the module).
                            "refresh_token": "",  # nosec B105  # left empty on purpose
                            "account_id": tokens.account_id,
                        },
                        # "Just refreshed": Codex then does not try to refresh on its own.
                        "last_refresh": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    }
                ),
            )
        return stamp

    def forget(self) -> None:
        """Remove the sign-in (the account was removed or signed out)."""
        with contextlib.suppress(FileNotFoundError):
            (self.path / "auth.json").unlink()


def _auth_stamp(path: Path) -> str:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        access = str(data["tokens"]["access_token"])
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    return hashlib.sha256(access.encode()).hexdigest()[:16]


def account_home(root: Path, tokens: ChatGPTTokens) -> CodexHome:
    """The folder of the account these tokens belong to: workspace and e-mail together (two
    seats of one ChatGPT workspace are two folders)."""
    who = f"{tokens.account_id}|{tokens.email}" if tokens.account_id or tokens.email else "default"
    return CodexHome(root / "accounts" / hashlib.sha256(who.encode()).hexdigest()[:16])


class Transport:
    """WebSocket or HTTPS to ChatGPT (``EVE_CODEX_TRANSPORT``).

    Codex opens a WebSocket by default; where something on the way cuts it, every turn first
    retries it several times. ``auto`` then uses HTTPS on this server for three days."""

    def __init__(self, root: Path, setting: str = "auto", clock: object = time.time) -> None:
        self._file = root / "transport.json"
        self._setting = setting
        self._clock = clock

    def _now(self) -> float:
        clock = self._clock
        return float(clock()) if callable(clock) else time.time()

    def https(self) -> bool:
        if self._setting == "http":
            return True
        if self._setting == "ws":
            return False
        try:
            data = json.loads(self._file.read_text(encoding="utf-8"))
            return self._now() - float(data.get("at") or 0) < WS_BROKEN_S
        except (OSError, ValueError, TypeError, AttributeError):
            return False

    def broken(self, reason: str) -> None:
        """Remember that the WebSocket broke here."""
        if self._setting != "auto":
            return
        with contextlib.suppress(OSError):
            self._file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            _atomic(self._file, json.dumps({"at": self._now(), "reason": reason[:200]}))

    def overrides(self) -> list[str]:
        """``-c`` values for this turn."""
        return [f'model_provider="{HTTPS_PROVIDER}"'] if self.https() else []


def websocket_trouble(text: str) -> bool:
    """A Codex message about its WebSocket to ChatGPT failing or falling back."""
    low = text.lower()
    return "websocket" in low or low.lstrip().startswith(("reconnecting", "falling back"))
