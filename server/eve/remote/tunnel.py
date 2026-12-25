# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Remote access from Settings (v0.1.0, as ma_nguon-mau's "Truy cập từ xa").

Before v0.1.0 reaching Eve from outside meant creating a tunnel in Cloudflare, writing
``deploy/cloudflared.env``, starting the ``tunnel`` profile and setting ``EVE_PUBLIC_URL``,
``EVE_ALLOWED_HOSTS`` and ``EVE_ALLOWED_ORIGINS`` by hand. Now the owner picks a mode in
Cài đặt > Truy cập từ xa and Eve does the rest:

* **quick**: no account, no domain. cloudflared hands out a random
  ``https://<words>.trycloudflare.com`` address that changes when the tunnel restarts.
* **token**: a named tunnel the owner made in Cloudflare Zero Trust. They paste its token (or
  the whole install command Cloudflare shows); the hostname set there stays fixed.

Eve never runs cloudflared itself (no Docker socket, read-only root). The ``tunnel`` container
does: Eve writes ``config.json`` in the shared folder (mode 640, read through group 10001) and
the container writes ``status.json`` back (state and address). The address that comes back is
used at once, without a restart: the Host and Origin checks accept it, the channels' webhook
addresses use it and Telegram / Zalo Bot register their webhook again when it changes.

``EVE_PUBLIC_URL`` still wins when it is set (an install that kept the old cloudflared profile).
Everything read back from the container is checked: it is only an address and a state.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Any

from eve.core import hostos
from eve.core.config import Settings
from eve.core.errors import EveError, NotFoundError
from eve.security.audit import AuditLog
from eve.security.secrets import SecretStore

logger = logging.getLogger(__name__)

CONFIG_FILE = "config.json"
STATUS_FILE = "status.json"
MODES = ("quick", "token")
STATES = ("off", "starting", "connected", "error")
#: A tunnel token is base64 of {"a": account, "t": tunnel id, "s": secret}: it starts "eyJ".
TOKEN_RE = re.compile(r"eyJ[A-Za-z0-9+/_=-]{40,}")
HOST_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
MAX_STATUS_BYTES = 8192
STATUS_TTL = 2.0
#: The pasted tunnel token, encrypted in the core secret store; in config.json only while on.
TOKEN_SECRET = "remote.tunnel_token"  # noqa: S105  # nosec B105 - a secret name, not a value


class RemoteAccessError(EveError):
    """Remote access cannot be changed as asked (shown to the owner)."""

    code = "remote_access"


def token_info(token: str) -> dict[str, str] | None:
    """``{"account", "tunnel_id"}`` when ``token`` decodes as a Cloudflare tunnel token."""
    text = (token or "").strip()
    if not text or len(text) > 4096:
        return None
    for decode in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            data = json.loads(decode(text + "=" * (-len(text) % 4)).decode("utf-8"))
        except (binascii.Error, ValueError, UnicodeDecodeError):
            continue
        if isinstance(data, dict) and data.get("a") and data.get("t") and data.get("s"):
            return {"account": str(data["a"]), "tunnel_id": str(data["t"])}
    return None


def extract_token(text: str) -> str:
    """The tunnel token inside whatever was pasted: the bare token or Cloudflare's install
    command (``cloudflared service install eyJ...``, ``docker run ... --token eyJ...``)."""
    for match in TOKEN_RE.finditer(text or ""):
        if token_info(match.group(0)):
            return match.group(0)
    return ""


def clean_hostname(value: str | None) -> str:
    """A bare hostname (``eve.example.com``) from what the owner typed, or ``""``."""
    text = (value or "").strip().lower()
    for prefix in ("https://", "http://"):
        if text.startswith(prefix):
            text = text[len(prefix) :]
    text = text.split("/", 1)[0]
    return text if HOST_RE.match(text) else ""


@dataclass(frozen=True)
class TunnelStatus:
    """What the owner sees in Settings (never the token)."""

    available: bool
    enabled: bool
    mode: str
    has_token: bool
    hostname: str
    state: str
    url: str | None
    error: str
    #: EVE_PUBLIC_URL is set: that address is used, the tunnel here is not needed.
    fixed_url: str | None


class RemoteAccess:
    """Settings > Remote access: one tunnel for the whole server."""

    def __init__(self, settings: Settings, secrets_store: SecretStore, audit: AuditLog) -> None:
        self._settings = settings
        self._secrets = secrets_store
        self._audit = audit
        self._dir = settings.tunnel_dir
        self._lock = threading.Lock()
        self._cache: tuple[float, dict[str, Any]] | None = None
        self._config_cache: tuple[float, dict[str, Any]] | None = None

    @property
    def available(self) -> bool:
        """Whether the tunnel container's folder is there (Docker install since v0.1.0)."""
        return self._dir is not None and self._dir.is_dir()

    # -- files -------------------------------------------------------------------------------

    def _config(self) -> dict[str, Any]:
        """config.json as Eve wrote it (read again every few seconds at most: the Host check
        asks on every request)."""
        now = time.monotonic()
        cached = self._config_cache
        if cached is not None and now - cached[0] < STATUS_TTL:
            return cached[1]
        data: Any = {}
        if self.available and self._dir is not None:
            try:
                data = json.loads((self._dir / CONFIG_FILE).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
        found = data if isinstance(data, dict) else {}
        self._config_cache = (now, found)
        return found

    def _write_config(self, data: dict[str, Any]) -> None:
        if not self.available or self._dir is None:
            raise RemoteAccessError("remote access needs the tunnel container (Docker install)")
        body = json.dumps({"schema": 1, **data})
        tmp = self._dir / f".{CONFIG_FILE}.{secrets.token_hex(4)}.tmp"
        fd = hostos.open_fd(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(body)
            os.chmod(tmp, 0o640)  # read by the tunnel container through group 10001 only
            hostos.replace(tmp, self._dir / CONFIG_FILE)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        self._cache = self._config_cache = None

    def _status(self) -> dict[str, Any]:
        """status.json of the container, checked (it comes from another process)."""
        now = time.monotonic()
        cached = self._cache
        if cached is not None and now - cached[0] < STATUS_TTL:
            return cached[1]
        found: dict[str, Any] = {}
        if self.available and self._dir is not None:
            path = self._dir / STATUS_FILE
            try:
                if path.stat().st_size <= MAX_STATUS_BYTES:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                    found = raw if isinstance(raw, dict) else {}
            except (OSError, ValueError):
                found = {}
        self._cache = (now, found)
        return found

    # -- reading -----------------------------------------------------------------------------

    def _tunnel_url(self) -> str | None:
        config = self._config()
        if config.get("mode") not in MODES:
            return None
        status = self._status()
        if status.get("rev") != config.get("rev"):
            return None  # the container has not picked up this configuration yet
        # Typed by the owner (cleaned when saved) or read by the container (taken only as is).
        claimed = str(status.get("hostname") or "").lower()
        host = clean_hostname(str(config.get("hostname") or "")) or (
            claimed if HOST_RE.match(claimed) else ""
        )
        return f"https://{host}" if host else None

    def public_url(self) -> str | None:
        """The address the outside world uses: EVE_PUBLIC_URL, else the tunnel's."""
        return self._settings.public_url or self._tunnel_url()

    def hosts(self) -> list[str]:
        """Extra Host names to accept (the tunnel's), on top of EVE_ALLOWED_HOSTS."""
        url = self._tunnel_url()
        return [url.removeprefix("https://")] if url else []

    def origins(self) -> list[str]:
        """Extra origins to accept for state-changing requests (the tunnel's)."""
        url = self._tunnel_url()
        return [url] if url else []

    def status(self) -> TunnelStatus:
        config = self._config()
        mode = str(config.get("mode") or "off")
        enabled = mode in MODES
        status = self._status() if enabled else {}
        current = status.get("rev") == config.get("rev")
        state = str(status.get("state") or "starting") if enabled else "off"
        if state not in STATES or not current:
            state = "starting" if enabled else "off"
        error = str(status.get("error") or "")[:300] if current and state == "error" else ""
        return TunnelStatus(
            available=self.available,
            enabled=enabled,
            mode=mode if enabled else str(config.get("last_mode") or "quick"),
            has_token=bool(self._saved_token()),
            hostname=clean_hostname(str(config.get("hostname") or "")),
            state=state,
            url=self._tunnel_url() if enabled else None,
            error=error,
            fixed_url=self._settings.public_url,
        )

    # -- changing ----------------------------------------------------------------------------

    def _saved_token(self) -> str:
        try:
            value = self._secrets.get(TOKEN_SECRET)
        except NotFoundError:
            return ""
        return value if token_info(value) else ""

    def enable(
        self, mode: str, *, token: str | None, hostname: str | None, actor: str | None
    ) -> TunnelStatus:
        """Turn the tunnel on (or switch mode). An empty token keeps the one saved before."""
        if mode not in MODES:
            raise RemoteAccessError("unknown mode")
        with self._lock:
            config = self._config()
            data: dict[str, Any] = {"mode": mode, "rev": int(config.get("rev") or 0) + 1}
            saved_host = clean_hostname(str(config.get("hostname") or ""))
            if mode == "token":
                pasted = (token or "").strip()
                found = extract_token(pasted) if pasted else ""
                if pasted and not found:
                    raise RemoteAccessError("no tunnel token found in what was pasted")
                saved = self._saved_token()
                host = clean_hostname(hostname)
                if (hostname or "").strip() and not host:
                    raise RemoteAccessError("the hostname does not look right")
                if found and found != saved:
                    self._secrets.set(TOKEN_SECRET, found, actor=actor)
                    saved_host = ""  # another tunnel: its hostname comes from Cloudflare
                data["token"] = found or saved
                if not data["token"]:
                    raise RemoteAccessError("paste the Cloudflare tunnel token first")
                data["hostname"] = host or saved_host
            else:
                data["hostname"] = saved_host
            self._write_config(data)
        self._audit.record("remote_access.enable", "success", actor=actor, target=mode)
        return self.status()

    def disable(self, *, actor: str | None) -> TunnelStatus:
        """Turn the tunnel off. The token leaves the shared folder (it stays encrypted in Eve)."""
        with self._lock:
            config = self._config()
            mode = config.get("mode")
            self._write_config(
                {
                    "mode": "off",
                    "last_mode": mode if mode in MODES else config.get("last_mode") or "quick",
                    "hostname": clean_hostname(str(config.get("hostname") or "")),
                    "rev": int(config.get("rev") or 0) + 1,
                }
            )
        self._audit.record("remote_access.disable", "success", actor=actor)
        return self.status()
