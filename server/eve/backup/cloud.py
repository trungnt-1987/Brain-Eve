# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""One-click cloud backup: Google Drive (primary) and OneDrive (standby), v0.0.3 A5.

Design chosen by the owner on 03/12/2026 (eve-ui/sao-luu-dam-may, A1-D2):

* **Sign-in by link and short code** (OAuth device flow) with a QR code for the phone. Eve's
  own Google Cloud and Microsoft Entra apps (``EVE_CLOUD_*_CLIENT_ID``).
* **Google Drive**: Eve makes a folder in My Drive (default "Eve Brain Backup", renamable before
  it is made) and can only see what it made there (scope ``drive.file``). **OneDrive**: the app
  folder ``Apps/<app name>`` (``Files.ReadWrite.AppFolder``). The screen shows where and links
  to it.
* **Encryption on by default**: Eve makes a random recovery code; the owner must download the
  "Tệp khoá khôi phục" (code, master key, Brain keys) and type the code back before the first
  connection. Switching encryption off needs TOTP and a ticked risk box, and is audited.
* **Schedule inside the server**: the owner picks a time and switches it on; a machine that was
  off at that time runs the missed backup when it comes back. ``eve-backup.timer`` still works.
* Only the owner, with TOTP for connecting, disconnecting, a new folder and the recovery file.

Under the hood nothing changes from v0.0.1: rclone copies archives to a ``crypt`` remote,
checks them with ``cryptcheck`` and deletes copies older than ``EVE_BACKUP_REMOTE_KEEP_DAYS``.
The rclone config is written for one run into a private temporary file from secrets kept in
the core store (master key) and removed afterwards; a token rclone refreshed is stored back.
"""

from __future__ import annotations

import asyncio
import base64
import configparser
import contextlib
import hashlib
import json
import logging
import os
import re
import secrets
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from eve.backup.archive import PREFIX
from eve.backup.rclone import PushResult, Rclone, Runner
from eve.core import hostos
from eve.core.config import Settings
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.core.tls import shared_tls
from eve.security.audit import AuditLog
from eve.security.secrets import SecretStore

logger = logging.getLogger(__name__)

DEFAULT_FOLDER = "Eve Brain Backup"
FOLDER_MAX = 100
CODE_SECRET = "sync.cloud.code"  # noqa: S105  # nosec B105
FLOW_SECONDS_MAX = 900
_TIME = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
#: The recovery code: 30 characters from 32 that cannot be mixed up when copied by hand
#: (no I, O, 0, 1), five groups of six. 150 bits.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 30
#: rclone's fixed key for "obscured" config values (fs/config/obscure). Not a secret: obscuring
#: only keeps a password from being read over a shoulder; the file itself stays private.
_OBSCURE_KEY = bytes.fromhex("9c935b48730a554d6bfd7c63c886a92bd390198eb8128afbf4de162b8b95f638")


class CloudError(EveError):
    """A cloud backup step the owner can act on (the message says what to do)."""

    status_code = 422
    code = "cloud_backup_error"


class CloudBusyError(ConflictError):
    code = "cloud_backup_busy"


@dataclass(frozen=True)
class Provider:
    key: str
    label: str
    role: str
    device_url: str
    token_url: str
    scope: str
    remote: str
    rclone_type: str


GOOGLE = Provider(
    key="google",
    label="Google Drive",
    role="primary",
    device_url="https://oauth2.googleapis.com/device/code",
    token_url="https://oauth2.googleapis.com/token",  # noqa: S106  # nosec B106
    scope="openid email https://www.googleapis.com/auth/drive.file",
    remote="eve-gdrive",
    rclone_type="drive",
)
MICROSOFT = Provider(
    key="microsoft",
    label="OneDrive",
    role="standby",
    device_url="https://login.microsoftonline.com/consumers/oauth2/v2.0/devicecode",
    token_url="https://login.microsoftonline.com/consumers/oauth2/v2.0/token",  # noqa: S106  # nosec B106
    scope="openid email offline_access Files.ReadWrite.AppFolder",
    remote="eve-onedrive",
    rclone_type="onedrive",
)
PROVIDERS: dict[str, Provider] = {p.key: p for p in (GOOGLE, MICROSOFT)}
#: What the owner reads when the cloud refuses this server's own app (v0.1.0).
CLIENT_WRONG = {
    "google": (
        "Client secret Google không đúng (hoặc Client ID sai): "
        "nhập lại Client ID và Client secret của ứng dụng Google."
    ),
    "microsoft": "Client ID OneDrive không đúng: kiểm tra lại giá trị OneDrive đã cài.",
}
#: Every Google OAuth client ID ends like this.
GOOGLE_ID_SUFFIX = ".apps.googleusercontent.com"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"


# ------------------------------------------------------------------------------- small helpers
def obscure(text: str, iv: bytes | None = None) -> str:
    """rclone's ``obscure``: AES-256-CTR with its fixed key, base64url without padding.

    This is NOT protection: rclone's key is public and its config format fixes the mode, so an
    authenticated mode would break rclone. The real secrets live in Eve's encrypted secret store
    and this text only exists in a temporary rclone config file (0600) for one run.
    """
    nonce = iv if iv is not None else os.urandom(16)
    ctr = modes.CTR(nonce)  # nosec B305  # rclone's fixed format, see above
    encryptor = Cipher(algorithms.AES(_OBSCURE_KEY), ctr).encryptor()  # nosemgrep
    data = nonce + encryptor.update(text.encode()) + encryptor.finalize()
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def reveal(text: str) -> str:
    raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    ctr = modes.CTR(raw[:16])  # nosec B305  # rclone's fixed format, see obscure()
    decryptor = Cipher(algorithms.AES(_OBSCURE_KEY), ctr).decryptor()  # nosemgrep
    return (decryptor.update(raw[16:]) + decryptor.finalize()).decode()


def new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def normalize_code(text: str) -> str:
    """The code without spaces and dashes, upper case; ``""`` when it is not a code."""
    value = re.sub(r"[\s-]", "", text or "").upper()
    if len(value) != CODE_LENGTH or any(c not in CODE_ALPHABET for c in value):
        return ""
    return value


def show_code(code: str) -> str:
    """``ABCDEF-GHJKLM-...``: five groups of six, easier to copy by hand."""
    return "-".join(code[i : i + 6] for i in range(0, len(code), 6))


def salt_of(code: str) -> str:
    """rclone crypt's second password (the salt), derived so the code alone opens a copy."""
    return hashlib.sha256(f"eve-crypt-salt:{code}".encode()).hexdigest()


def clean_folder(name: str) -> str:
    text = " ".join((name or "").split())
    if not text:
        return DEFAULT_FOLDER
    if len(text) > FOLDER_MAX or any(c in text for c in '<>:"/\\|?*') or text in {".", ".."}:
        raise CloudError('Tên thư mục không hợp lệ (không dùng các ký tự < > : " / \\ | ? *).')
    return text


def claims(id_token: str) -> dict[str, Any]:
    """Payload of an ID token, for showing the account only (never trusted for access)."""
    try:
        payload = id_token.split(".")[1]
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def qr_data_url(text: str) -> str:
    import io

    import segno

    out = io.BytesIO()
    segno.make(text, error="m").save(out, kind="svg", scale=4, border=2)
    return "data:image/svg+xml;base64," + base64.b64encode(out.getvalue()).decode()


# ------------------------------------------------------------------------------- HTTP
class Http(Protocol):
    def post(self, url: str, data: dict[str, str]) -> tuple[int, dict[str, Any]]: ...

    def call(
        self, method: str, url: str, token: str, body: dict[str, Any] | None = None
    ) -> tuple[int, dict[str, Any]]: ...


class HttpxClient:
    """The real network (tests give a fake)."""

    def post(self, url: str, data: dict[str, str]) -> tuple[int, dict[str, Any]]:
        import httpx

        try:
            response = httpx.post(url, data=data, timeout=20, verify=shared_tls())
        except httpx.HTTPError as exc:
            raise CloudError(
                f"Không kết nối được tới máy chủ đăng nhập: {type(exc).__name__}."
            ) from exc
        return response.status_code, _json(response)

    def call(
        self, method: str, url: str, token: str, body: dict[str, Any] | None = None
    ) -> tuple[int, dict[str, Any]]:
        import httpx

        try:
            response = httpx.request(
                method,
                url,
                json=body,
                headers={"Authorization": f"Bearer {token}"},
                timeout=30,
                verify=shared_tls(),
            )
        except httpx.HTTPError as exc:
            raise CloudError(f"Không kết nối được tới đám mây: {type(exc).__name__}.") from exc
        return response.status_code, _json(response)


def _json(response: Any) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


# ------------------------------------------------------------------------------- sign-in
@dataclass
class Flow:
    """One sign-in by link and short code."""

    id: str
    provider: str
    purpose: str
    user_code: str
    verification_url: str
    expires_at: float
    interval: float
    folder: str
    device_code: str = field(repr=False)
    status: str = "pending"  # pending | done | denied | expired | error
    message: str = ""
    account: str = ""
    task: asyncio.Task[None] | None = field(default=None, repr=False)
    #: A restore sign-in keeps its token here (never on disk): the data it restores replaces
    #: the store it would be kept in.
    token: str = field(default="", repr=False)
    #: Where earlier copies may be: Google folders Eve made, or the OneDrive app folder.
    locations: list[dict[str, str]] = field(default_factory=list)
    #: Restore on a fresh install: the browser's key for the next steps.
    session: str = field(default="", repr=False)
    created: float = 0.0

    def view(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "provider": self.provider,
            "purpose": self.purpose,
            "user_code": self.user_code,
            "verification_url": self.verification_url,
            "qr": qr_data_url(self.verification_url),
            "expires_at": self.expires_at,
            "status": self.status,
            "message": self.message,
            "account": self.account,
            "locations": [{"id": loc["id"], "name": loc["name"]} for loc in self.locations],
        }


# ------------------------------------------------------------------------------- the service
class CloudBackup:
    """Connections, recovery key, schedule and the rclone runs of the cloud backup."""

    def __init__(
        self,
        settings: Settings,
        secrets_store: SecretStore,
        audit: AuditLog,
        *,
        http: Http | None = None,
        runner: Runner | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.settings = settings
        self.secrets = secrets_store
        self.audit = audit
        self.http: Http = http or HttpxClient()
        self.runner = runner
        self.clock = clock
        self.dir = settings.data_dir / "cloud-backup"
        self._lock = threading.Lock()
        self._rclone = threading.Lock()
        self.flows: dict[str, Flow] = {}

    # ---------------------------------------------------------------- state
    @property
    def _file(self) -> Path:
        return self.dir / "state.json"

    def state(self) -> dict[str, Any]:
        with self._lock:
            try:
                data = json.loads(self._file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
        if not isinstance(data, dict):
            data = {}
        data.setdefault("targets", {})
        data.setdefault("encrypt", True)
        data.setdefault("schedule", {"enabled": False, "time": "02:30"})
        data.setdefault("key", {})
        data.setdefault("last_slot", "")
        return data

    def _save(self, data: dict[str, Any]) -> None:
        with self._lock:
            self.dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            tmp = self._file.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n"
            )
            os.chmod(tmp, 0o600)
            hostos.replace(tmp, self._file)

    def _audit(self, action: str, actor: str, ok: bool = True, **details: Any) -> None:
        self.audit.record(action, "success" if ok else "failure", actor=actor, details=details)

    @property
    def busy(self) -> bool:
        """rclone is copying to or from a cloud right now."""
        return self._rclone.locked()

    def _client_secret_name(self, provider: str, part: str) -> str:
        return f"sync.cloud.{provider}.client_{part}"

    def _stored_client(self, part: str) -> str:
        try:
            return self.secrets.get(self._client_secret_name("google", part)).strip()
        except EveError:
            return ""

    def client_id(self, provider: str) -> str:
        """The app's client ID: what the owner entered on the Backup screen, else the .env value."""
        if provider == "google":
            return self._stored_client("id") or self.settings.cloud_google_client_id
        return self.settings.cloud_microsoft_client_id

    def client_secret(self, provider: str) -> str:
        """Google's client secret (OneDrive has none). Entered values win over the .env ones, and
        the two are never mixed: an ID from one source never goes with the secret of the other."""
        if provider != "google":
            return ""
        if self._stored_client("id"):
            return self._stored_client("secret")
        return self.settings.cloud_google_client_secret

    def client_source(self, provider: str) -> str:
        """ "ui" (entered on the Backup screen), "env" (.env of the server) or "" (none)."""
        if provider == "google" and self._stored_client("id"):
            return "ui"
        return "env" if self.client_id(provider) else ""

    def set_client(self, provider: str, client_id: str, client_secret: str, *, actor: str) -> None:
        """Save the owner's own Google app (type "Desktop app"). Not while Google Drive is
        connected: its sign-in belongs to the old app and would stop working."""
        if provider != "google":
            raise CloudError("Chỉ Google Drive nhập được ứng dụng của riêng mình.")
        client_id, client_secret = client_id.strip(), client_secret.strip()
        if not client_id.endswith(GOOGLE_ID_SUFFIX) or len(client_id) > 200:
            raise CloudError(
                f"Client ID Google phải kết thúc bằng {GOOGLE_ID_SUFFIX} (sao chép nguyên giá trị)."
            )
        one_word = len(client_secret.split()) == 1  # not empty, no space inside
        if not one_word or len(client_secret) > 200:
            raise CloudError(
                "Client secret Google không hợp lệ (sao chép nguyên giá trị, không có dấu cách)."
            )
        if self.state()["targets"].get(provider):
            raise CloudError("Ngắt kết nối Google Drive trước khi đổi ứng dụng Google.")
        self.secrets.replace_many(
            {
                self._client_secret_name(provider, "id"): client_id,
                self._client_secret_name(provider, "secret"): client_secret,
            },
            actor=actor,
        )
        self._audit("cloud.client_set", actor, provider=provider)

    def clear_client(self, provider: str, *, actor: str) -> None:
        """Forget the app the owner entered (the .env one, if any, is used again)."""
        if provider != "google":
            raise CloudError("Chỉ Google Drive nhập được ứng dụng của riêng mình.")
        if self.state()["targets"].get(provider):
            raise CloudError("Ngắt kết nối Google Drive trước khi xoá ứng dụng Google.")
        self.secrets.replace_many(
            {},
            forget=(
                self._client_secret_name(provider, "id"),
                self._client_secret_name(provider, "secret"),
            ),
            actor=actor,
        )
        self._audit("cloud.client_cleared", actor, provider=provider)

    def status(self, brain_ids: list[str]) -> dict[str, Any]:
        data = self.state()
        key = data["key"]
        stale = sorted(set(brain_ids) - set(key.get("brains") or [])) if key else []
        targets = []
        for provider in PROVIDERS.values():
            target = data["targets"].get(provider.key)
            targets.append(
                {
                    "provider": provider.key,
                    "label": provider.label,
                    "role": provider.role,
                    "available": bool(self.client_id(provider.key)),
                    "client_source": self.client_source(provider.key),
                    "client_id": self.client_id(provider.key) if provider.key == "google" else "",
                    "connected": bool(target) and self._token(provider.key) is not None,
                    "account": (target or {}).get("account", ""),
                    "folder": (target or {}).get("folder", ""),
                    "link": (target or {}).get("link", ""),
                    "connected_at": (target or {}).get("connected_at"),
                    "needs_login": bool((target or {}).get("needs_login")),
                    "client_bad": bool((target or {}).get("client_bad")),
                    "encrypted": (target or {}).get("encrypted", data["encrypt"]),
                }
            )
        return {
            "targets": targets,
            "encrypt": bool(data["encrypt"]),
            "schedule": data["schedule"],
            "next_run": self.next_run(data),
            "key": {
                "created": bool(key.get("created_at")),
                "downloaded_at": key.get("downloaded_at"),
                "confirmed": bool(key.get("confirmed_at")),
                # A Brain made after the file was downloaded has a key the file lacks.
                "stale_brains": len(stale) if key.get("downloaded_at") else 0,
            },
            "flows": [f.view() for f in self.flows.values() if f.status == "pending"],
        }

    # ---------------------------------------------------------------- recovery key
    def code(self) -> str:
        """The recovery code, made on first use. It is the crypt password of every copy."""
        try:
            value = normalize_code(self.secrets.get(CODE_SECRET))
        except EveError:
            value = ""
        if value:
            return value
        value = new_code()
        self.secrets.set(CODE_SECRET, value, description="cloud backup recovery code")
        data = self.state()
        data["key"] = {"created_at": self.clock()}
        self._save(data)
        return value

    def recovery_file(self, *, actor: str, brain_ids: list[str]) -> tuple[str, bytes]:
        """``(file name, content)`` of the recovery file: code, master key and Brain keys."""
        code = self.code()
        master = self.settings.resolved_master_key_file.read_text(encoding="utf-8")
        brains: dict[str, str] = {}
        for brain_id in brain_ids:
            path = self.settings.brain_keys_dir / f"{brain_id}.key"
            with contextlib.suppress(OSError):
                brains[brain_id] = path.read_text(encoding="utf-8")
        now = datetime.now(UTC)
        content = {
            "format": "eve-recovery/1",
            "created_at": now.isoformat(timespec="seconds"),
            "note": (
                "Tệp khoá khôi phục của Eve. Ai có tệp này và bản sao lưu đều đọc được dữ "
                "liệu: cất ngoại tuyến (USB, trình quản lý mật khẩu), không gửi qua chat/email."
            ),
            "code": show_code(code),
            "master_key": master,
            "brain_keys": brains,
        }
        data = self.state()
        data["key"].update(downloaded_at=self.clock(), brains=sorted(brains))
        self._save(data)
        self._audit("backup.recovery_key", actor, brains=len(brains))
        name = f"eve-tep-khoa-khoi-phuc-{now.strftime('%Y%m%d')}.json"
        return name, json.dumps(content, ensure_ascii=False, indent=1).encode()

    def show(self) -> str:
        """The code in groups, for the screen that asks to copy it by hand."""
        return show_code(self.code())

    def confirm_code(self, typed: str, *, actor: str) -> None:
        if normalize_code(typed) != self.code():
            raise CloudError("Mã chưa khớp. Kiểm tra lại từng nhóm ký tự.")
        data = self.state()
        data["key"]["confirmed_at"] = self.clock()
        self._save(data)
        self._audit("backup.recovery_code_confirmed", actor)

    def set_encrypt(self, on: bool, *, actor: str, accept_risk: bool = False) -> None:
        if not on and not accept_risk:
            raise CloudError("Cần tích ô xác nhận đã hiểu rủi ro trước khi tắt mã hoá.")
        data = self.state()
        data["encrypt"] = bool(on)
        self._save(data)
        self._audit("backup.cloud_encrypt", actor, on=bool(on))

    # ---------------------------------------------------------------- schedule
    def set_schedule(self, *, enabled: bool, at: str, actor: str) -> None:
        if not _TIME.fullmatch(at):
            raise CloudError("Giờ phải có dạng HH:MM.")
        data = self.state()
        data["schedule"] = {"enabled": bool(enabled), "time": at}
        self._save(data)
        self._audit("backup.schedule", actor, enabled=bool(enabled), time=at)

    def _zone(self) -> ZoneInfo:
        return ZoneInfo(self.settings.timezone)

    def slot(self, now: datetime, data: dict[str, Any]) -> datetime:
        """The latest scheduled time at or before ``now``."""
        hour, minute = (int(x) for x in data["schedule"]["time"].split(":"))
        local = now.astimezone(self._zone())
        run = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if run > local:
            run -= timedelta(days=1)
        return run

    def next_run(self, data: dict[str, Any]) -> str | None:
        if not data["schedule"].get("enabled"):
            return None
        return (self.slot(datetime.now(UTC), data) + timedelta(days=1)).isoformat()

    def due(self, now: datetime, last_good: datetime | None) -> str | None:
        """The slot to run now, or ``None``. A missed slot runs once when the server is back."""
        data = self.state()
        if not data["schedule"].get("enabled"):
            return None
        slot = self.slot(now, data)
        key = slot.isoformat()
        if data.get("last_slot") == key:
            return None
        if last_good is not None and last_good >= slot:
            return None
        return key

    def mark_slot(self, key: str) -> None:
        data = self.state()
        data["last_slot"] = key
        self._save(data)

    # ---------------------------------------------------------------- sign-in
    async def start(
        self, provider: str, *, folder: str, actor: str, purpose: str = "connect"
    ) -> Flow:
        spec = PROVIDERS.get(provider)
        if spec is None:
            raise NotFoundError("unknown cloud")
        client = self.client_id(provider)
        if not client:
            raise CloudError(
                f"Chưa có ứng dụng {spec.label}: nhập Client ID và Client secret trước."
            )
        data = self.state()
        if purpose == "connect" and data["encrypt"] and not data["key"].get("confirmed_at"):
            raise CloudError("Tải Tệp khoá khôi phục và nhập lại mã trước khi kết nối.")
        name = clean_folder(folder)
        for old in [f for f in self.flows.values() if f.provider == provider]:
            self._drop(old)
        status, body = await asyncio.to_thread(
            self.http.post, spec.device_url, {"client_id": client, "scope": spec.scope}
        )
        if status != 200 or "device_code" not in body:
            raise CloudError(f"{spec.label} không cấp mã đăng nhập ({body.get('error', status)}).")
        expires = min(int(body.get("expires_in", 900)), FLOW_SECONDS_MAX)
        flow = Flow(
            id=secrets.token_urlsafe(12),
            provider=provider,
            purpose=purpose,
            user_code=str(body.get("user_code", "")),
            verification_url=str(
                body.get("verification_url") or body.get("verification_uri") or ""
            ),
            expires_at=self.clock() + expires,
            interval=max(float(body.get("interval", 5)), 1.0),
            folder=name,
            device_code=str(body["device_code"]),
        )
        self.flows[flow.id] = flow
        flow.task = asyncio.get_running_loop().create_task(self._poll(flow, actor))
        self._audit("backup.cloud_signin", actor, provider=provider, purpose=purpose)
        return flow

    def flow(self, flow_id: str) -> Flow:
        flow = self.flows.get(flow_id)
        if flow is None:
            raise NotFoundError("sign-in not found")
        return flow

    def cancel(self, flow_id: str) -> None:
        self._drop(self.flow(flow_id))

    def _drop(self, flow: Flow) -> None:
        if flow.task is not None and not flow.task.done():
            flow.task.cancel()
        self.flows.pop(flow.id, None)

    async def _poll(self, flow: Flow, actor: str) -> None:
        spec = PROVIDERS[flow.provider]
        form = {"client_id": self.client_id(flow.provider), "device_code": flow.device_code}
        form["grant_type"] = DEVICE_GRANT
        if flow.provider == "google":
            form["client_secret"] = self.client_secret("google")
        try:
            while self.clock() < flow.expires_at:
                await asyncio.sleep(flow.interval)
                status, body = await asyncio.to_thread(self.http.post, spec.token_url, form)
                error = body.get("error")
                if status == 200 and body.get("access_token"):
                    if flow.purpose == "connect":
                        await asyncio.to_thread(self._connected, flow, body, actor)
                    else:
                        await asyncio.to_thread(self._keep_token, flow, body)
                    flow.status = "done"
                    return
                if error == "authorization_pending":
                    continue
                if error == "slow_down":
                    flow.interval += 5
                    continue
                if error in {"access_denied", "authorization_declined"}:
                    flow.status, flow.message = "denied", "Đăng nhập bị từ chối."
                    return
                if error in {"expired_token", "bad_verification_code"}:
                    break
                if error in {"invalid_client", "unauthorized_client"}:
                    flow.status, flow.message = "error", CLIENT_WRONG[flow.provider]
                    return
                flow.status = "error"
                flow.message = f"{spec.label} báo lỗi: {error or status}."
                return
            flow.status, flow.message = "expired", "Mã đăng nhập đã hết hạn, bấm Kết nối lại."
        except CloudError as exc:
            flow.status, flow.message = "error", exc.message
        except Exception:
            logger.exception("cloud sign-in failed")
            flow.status, flow.message = "error", "Lỗi không mong đợi, xem nhật ký của Eve."

    def _token_json(self, body: dict[str, Any], old_refresh: str = "") -> str:
        expiry = datetime.now(UTC) + timedelta(seconds=int(body.get("expires_in", 3600)))
        return json.dumps(
            {
                "access_token": body["access_token"],
                "token_type": "Bearer",  # nosec B105
                "refresh_token": body.get("refresh_token") or old_refresh,
                "expiry": expiry.isoformat(timespec="seconds").replace("+00:00", "Z"),
            }
        )

    def _secret(self, provider: str) -> str:
        return f"sync.cloud.{provider}.token"

    def _token(self, provider: str) -> dict[str, Any] | None:
        try:
            data = json.loads(self.secrets.get(self._secret(provider)))
        except (EveError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _keep_token(self, flow: Flow, body: dict[str, Any]) -> None:
        """A restore sign-in: the token stays in memory, and the places copies may be in."""
        who = claims(str(body.get("id_token", "")))
        flow.account = str(who.get("email") or who.get("preferred_username") or "")
        flow.token = self._token_json(body)
        token = body["access_token"]
        if flow.provider == "google":
            query = "mimeType='application/vnd.google-apps.folder' and trashed=false"
            code, data = self.http.call(
                "GET",
                "https://www.googleapis.com/drive/v3/files?orderBy=createdTime%20desc"
                f"&fields=files(id,name)&q={query.replace(' ', '%20')}",
                token,
            )
            files = data.get("files") if code == 200 else None
            flow.locations = [
                {"id": str(f["id"]), "name": str(f.get("name", ""))[:FOLDER_MAX]}
                for f in (files or [])[:20]
                if isinstance(f, dict) and f.get("id")
            ]
        else:
            code, item = self.http.call(
                "GET", "https://graph.microsoft.com/v1.0/me/drive/special/approot", token
            )
            parent = item.get("parentReference") or {}
            if code == 200 and item.get("id") and parent.get("driveId"):
                flow.locations = [
                    {
                        "id": str(item["id"]),
                        "name": f"Apps/{item.get('name') or 'Eve'}",
                        "drive_id": str(parent["driveId"]),
                        "drive_type": str(parent.get("driveType") or "personal"),
                    }
                ]

    def restore_target(self, flow: Flow, location: str) -> dict[str, Any]:
        """The target a restore sign-in reads from (``location``: one of its locations)."""
        if flow.status != "done" or not flow.token:
            raise CloudError("Chưa đăng nhập xong.")
        loc = next((x for x in flow.locations if x["id"] == location), None)
        if loc is None:
            raise CloudError("Không thấy thư mục này trên đám mây.")
        target: dict[str, Any] = {"folder": loc["name"], "folder_id": loc["id"]}
        if flow.provider == "microsoft":
            target.update(drive_id=loc["drive_id"], drive_type=loc["drive_type"])
        return target

    def _connected(self, flow: Flow, body: dict[str, Any], actor: str) -> None:
        provider = flow.provider
        token = body["access_token"]
        who = claims(str(body.get("id_token", "")))
        account = str(who.get("email") or who.get("preferred_username") or "")
        data = self.state()
        old = data["targets"].get(provider) or {}
        target: dict[str, Any] = {
            "account": account,
            "connected_at": self.clock(),
            "encrypted": bool(data["encrypt"]),
        }
        if provider == "google":
            folder_id = ""
            if old.get("account") == account and old.get("folder") == flow.folder:
                code, item = self.http.call(
                    "GET",
                    f"https://www.googleapis.com/drive/v3/files/{old.get('folder_id', '')}"
                    "?fields=id,trashed,webViewLink",
                    token,
                )
                if code == 200 and not item.get("trashed"):
                    folder_id = str(item.get("id", ""))
            if not folder_id:
                code, item = self.http.call(
                    "POST",
                    "https://www.googleapis.com/drive/v3/files?fields=id,webViewLink",
                    token,
                    {"name": flow.folder, "mimeType": "application/vnd.google-apps.folder"},
                )
                if code not in (200, 201) or not item.get("id"):
                    raise CloudError("Không tạo được thư mục trên Google Drive.")
                folder_id = str(item["id"])
            target.update(
                folder=flow.folder,
                folder_id=folder_id,
                link=f"https://drive.google.com/drive/folders/{folder_id}",
            )
        else:
            code, item = self.http.call(
                "GET", "https://graph.microsoft.com/v1.0/me/drive/special/approot", token
            )
            parent = item.get("parentReference") or {}
            if code != 200 or not item.get("id") or not parent.get("driveId"):
                raise CloudError("Không mở được thư mục ứng dụng trên OneDrive.")
            target.update(
                folder=f"Apps/{item.get('name') or 'Eve'}",
                folder_id=str(item["id"]),
                drive_id=str(parent["driveId"]),
                drive_type=str(parent.get("driveType") or "personal"),
                link=str(item.get("webUrl") or "https://onedrive.live.com/"),
            )
        self.secrets.set(self._secret(provider), self._token_json(body), description="cloud backup")
        data["targets"][provider] = target
        self._save(data)
        flow.account = account
        self._audit("backup.cloud_connect", actor, provider=provider, folder=target["folder"])

    def disconnect(self, provider: str, *, actor: str) -> None:
        if provider not in PROVIDERS:
            raise NotFoundError("unknown cloud")
        with contextlib.suppress(EveError):
            self.secrets.delete(self._secret(provider), actor=actor)
        data = self.state()
        data["targets"].pop(provider, None)
        self._save(data)
        self._audit("backup.cloud_disconnect", actor, provider=provider)

    # ---------------------------------------------------------------- rclone
    def connected(self) -> list[Provider]:
        data = self.state()
        return [p for p in PROVIDERS.values() if p.key in data["targets"] and self._token(p.key)]

    def _sections(
        self, code: str, tokens: dict[str, str], data: dict[str, Any]
    ) -> configparser.ConfigParser:
        parser = configparser.ConfigParser(interpolation=None)
        for provider in PROVIDERS.values():
            target = data["targets"].get(provider.key)
            token = tokens.get(provider.key)
            if not target or not token:
                continue
            name = provider.remote
            if provider.key == "google":
                parser[name] = {
                    "type": "drive",
                    "client_id": self.client_id("google"),
                    "client_secret": self.client_secret("google"),
                    "scope": "drive.file",
                    "root_folder_id": target["folder_id"],
                    "token": token,
                }
            else:
                parser[name] = {
                    "type": "onedrive",
                    "client_id": self.settings.cloud_microsoft_client_id,
                    "drive_id": target["drive_id"],
                    "drive_type": target["drive_type"],
                    "root_folder_id": target["folder_id"],
                    "access_scopes": "Files.ReadWrite.AppFolder offline_access",
                    "token": token,
                }
            if code:
                parser[f"{name}-crypt"] = {
                    "type": "crypt",
                    "remote": f"{name}:",
                    "password": obscure(code),
                    "password2": obscure(salt_of(code)),
                }
        return parser

    @contextlib.contextmanager
    def _config(
        self,
        *,
        code: str | None = None,
        tokens: dict[str, str] | None = None,
        targets: dict[str, dict[str, Any]] | None = None,
    ) -> Iterator[Path]:
        """A private rclone config for one run; refreshed tokens are stored back after it, also
        when the run failed: the old token may be spent (OneDrive gives a new one each time)."""
        data = self.state()
        if targets is not None:
            data = {**data, "targets": targets}
        own = tokens is None
        if tokens is None:
            tokens = {}
            for key in PROVIDERS:
                with contextlib.suppress(EveError):
                    tokens[key] = self.secrets.get(self._secret(key))
        parser = self._sections(self.code() if code is None else code, tokens, data)
        fd, name = tempfile.mkstemp(prefix="eve-rclone-", suffix=".conf", dir=hostos.private_temp)
        path = Path(name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                parser.write(handle)
            try:
                yield path
            finally:
                if own:
                    self._keep_tokens(path, tokens)
        finally:
            path.unlink(missing_ok=True)

    def _keep_tokens(self, config: Path, tokens: dict[str, str]) -> None:
        after = configparser.ConfigParser(interpolation=None)
        with contextlib.suppress(OSError, configparser.Error):
            after.read(config, encoding="utf-8")
        for provider in PROVIDERS.values():
            new = after.get(provider.remote, "token", fallback="")
            if new and new != tokens.get(provider.key):
                self.secrets.set(self._secret(provider.key), new, description="cloud backup")

    def _remote(self, provider: Provider, encrypted: bool) -> str:
        return f"{provider.remote}-crypt:" if encrypted else f"{provider.remote}:"

    def push(self, backup_dir: Path, *, keep_days: int, actor: str) -> list[PushResult]:
        """Copy archives to each connected cloud, primary first."""
        providers = self.connected()
        if not providers:
            return []
        data = self.state()
        results: list[PushResult] = []
        with self._rclone, self._config() as config:
            rclone = Rclone(self.settings.rclone_bin, config, self.runner)
            for provider in providers:
                encrypted = bool(data["targets"][provider.key].get("encrypted", True))
                remote = self._remote(provider, encrypted)
                verdict = self._preflight(provider)
                if verdict is not None:
                    # A wrong client or a revoked sign-in is told at once: rclone would retry for
                    # minutes and only say "copy failed" (v0.1.0).
                    result = PushResult(remote, False, verdict[1])
                    needs = verdict[0] == "login"
                    self._flag(provider.key, "client_bad", verdict[0] == "client")
                else:
                    self._flag(provider.key, "client_bad", False)
                    try:
                        [result] = rclone.push(
                            backup_dir, [remote], keep_days=keep_days, allow_plain=not encrypted
                        )
                    except EveError as exc:
                        result = PushResult(remote, False, exc.message)
                    text = " ".join(result.details)
                    needs = "invalid_grant" in text or "token expired" in text.lower()
                result.role = provider.role
                result.remote = f"cloud:{provider.key}"
                self._flag(provider.key, "needs_login", needs)
                if needs:
                    result.message = "cần đăng nhập lại"
                self.audit.record(
                    "backup.push",
                    "success" if result.ok else "failure",
                    actor=actor,
                    details={
                        "remote": result.remote,
                        "role": provider.role,
                        "message": result.message,
                    },
                )
                results.append(result)
        return results

    def _flag(self, provider: str, name: str, on: bool) -> None:
        data = self.state()
        target = data["targets"].get(provider)
        if target is not None and bool(target.get(name)) != on:
            target[name] = on
            self._save(data)

    def _preflight(self, provider: Provider) -> tuple[str, str] | None:
        """Ask the cloud for a fresh token before rclone runs.

        ``("client", message)``: the cloud refuses this server's app (wrong client secret or ID);
        ``("login", message)``: the stored sign-in was revoked or expired. ``None``: fine, or not
        known (no network, no refresh token): rclone then tries as before.
        """
        token = self._token(provider.key) or {}
        refresh = str(token.get("refresh_token") or "")
        if not refresh:
            return None
        form = {
            "grant_type": "refresh_token",
            "refresh_token": refresh,
            "client_id": self.client_id(provider.key),
        }
        if provider.key == "google":
            form["client_secret"] = self.client_secret("google")
        try:
            _, body = self.http.post(provider.token_url, form)
        except CloudError:
            return None
        error = body.get("error")
        if error in {"invalid_client", "unauthorized_client"}:
            return "client", CLIENT_WRONG[provider.key]
        if error == "invalid_grant":
            return "login", "cần đăng nhập lại"
        return None

    def list_archives(
        self,
        provider: str,
        *,
        flow: Flow | None = None,
        location: str = "",
        code: str | None = None,
    ) -> list[dict[str, Any]]:
        """Archives on one cloud, newest first (restore). ``flow``: a restore sign-in."""
        spec = PROVIDERS[provider]
        with self._rclone, self._run_config(provider, flow, location, code) as (config, enc):
            rclone = Rclone(self.settings.rclone_bin, config, self.runner)
            return rclone.list(self._remote(spec, enc))

    def fetch(
        self,
        provider: str,
        name: str,
        target: Path,
        *,
        flow: Flow | None = None,
        location: str = "",
        code: str | None = None,
    ) -> Path:
        spec = PROVIDERS[provider]
        with self._rclone, self._run_config(provider, flow, location, code) as (config, enc):
            rclone = Rclone(self.settings.rclone_bin, config, self.runner)
            return rclone.fetch(self._remote(spec, enc), name, target)

    @contextlib.contextmanager
    def _run_config(
        self, provider: str, flow: Flow | None, location: str, code: str | None
    ) -> Iterator[tuple[Path, bool]]:
        """Config and "encrypted?" for reading one cloud: this machine's connection, or a
        restore sign-in with the code from the recovery file (``""``: copies not encrypted)."""
        if flow is None:
            encrypted = self._encrypted(provider) if code is None else code != ""
            with self._config(code=code) as config:
                yield config, encrypted
            return
        target = self.restore_target(flow, location)
        encrypted = bool(code)
        with self._config(
            code=code or "", tokens={provider: flow.token}, targets={provider: target}
        ) as config:
            yield config, encrypted

    def _encrypted(self, provider: str) -> bool:
        target = self.state()["targets"].get(provider) or {}
        return bool(target.get("encrypted", True))


__all__ = ["PREFIX", "PROVIDERS", "CloudBackup", "CloudError", "Flow"]
