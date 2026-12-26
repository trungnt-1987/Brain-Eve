# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Pictures Eve draws with the owner's ChatGPT plan (v0.0.3 Đợt 5, 5D; G5, K2, K3).

As in ma_nguon-mau: one Responses call on the signed-in ChatGPT account with the built-in
``image_generation`` tool (model ``gpt-image-2``), square 1024, landscape 1536x1024 or portrait
1024x1536, quality low / medium / high (medium by default), up to four reference pictures the
model looks at. No OpenAI API key is needed. The picture is saved in the Brain's
``attachments/YYYY-MM/`` folder (kept out of git, in backups) and shown in the chat.

Reached two ways (G5): the ``eve_generate_image`` tool ("vẽ ...") and "Tạo ảnh" in the chat
box's "+" menu. Each Brain draws at most :attr:`ImageSettings.daily_max` pictures a day (K2,
30 by default, set in Cài đặt > Tạo ảnh); every attempt is in the audit log with who, when, the
account's card, size and quality, never the description (K3).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
import os
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from eve.chat.attachments import ATTACHMENTS_DIR, safe_vault_file
from eve.core import hostos
from eve.core.db import Database
from eve.core.errors import EveError
from eve.media.gc import PictureSweeper
from eve.providers.base import ImagePart, ProviderError
from eve.providers.models import ModelsSettingRecord
from eve.security.audit import AuditLog
from eve.usage.ledger import UsageLedger

logger = logging.getLogger(__name__)

NAME = "images"
IMAGE_MODEL = os.environ.get("EVE_IMAGE_MODEL", "gpt-image-2")
SIZES = {"square": "1024x1024", "landscape": "1536x1024", "portrait": "1024x1536"}
QUALITIES = ("low", "medium", "high")
MAX_REFERENCES = 4
MAX_PROMPT_CHARS = 4000
#: Host models tried on one account when ChatGPT refuses the first (ma_nguon-mau: 4).
MAX_HOST_TRIES = 4
INSTRUCTIONS = (
    "You are an assistant that must fulfill image generation and image editing requests by "
    "using the image_generation tool when provided."
)
_PNG = b"\x89PNG\r\n\x1a\n"

Aspect = Literal["square", "landscape", "portrait"]
Quality = Literal["low", "medium", "high"]


class ImageSettings(BaseModel):
    """Cài đặt > Tạo ảnh."""

    #: Pictures one Brain may draw a day (K2); 0 turns drawing off.
    daily_max: int = Field(default=30, ge=0, le=500)
    quality: Quality = "medium"


class ImageGenError(EveError):
    """A picture could not be drawn; the message is shown to the owner."""

    status_code = 502
    code = "image_generation_failed"


class ImageLimitError(ImageGenError):
    status_code = 429
    code = "image_daily_limit"


class ImageRequestError(ImageGenError):
    status_code = 400
    code = "invalid_image_request"


class NoPainterError(ImageGenError):
    status_code = 409
    code = "image_needs_chatgpt"


@dataclass(frozen=True)
class Drawn:
    """A picture Eve drew, as a chat message records it."""

    id: str
    path: str
    size: int
    aspect: str
    quality: str

    def row(self) -> dict[str, Any]:
        width, height = (int(x) for x in SIZES[self.aspect].split("x"))
        return {
            "id": self.id,
            "kind": "image",
            "name": f"{self.id}.png",
            "path": self.path,
            "mime": "image/png",
            "size": self.size,
            "width": width,
            "height": height,
        }


class ImageSettingsStore:
    """Read and save :class:`ImageSettings` (in memory without a database: tests)."""

    def __init__(self, db: Database | None) -> None:
        self._db = db
        self._memory = ImageSettings()
        self._lock = threading.Lock()

    def get(self) -> ImageSettings:
        if self._db is None:
            return self._memory.model_copy()
        with self._db.session() as session:
            row = session.get(ModelsSettingRecord, NAME)
            data = row.data if row is not None else None
        if data is None:
            return ImageSettings()
        try:
            return ImageSettings.model_validate_json(data)
        except ValidationError:
            logger.error("image settings unreadable; using the defaults")
            return ImageSettings()

    def save(self, value: ImageSettings, actor: str | None) -> ImageSettings:
        with self._lock:
            if self._db is None:
                self._memory = value.model_copy()
                return value
            data = value.model_dump_json()
            with self._db.session() as session:
                row = session.get(ModelsSettingRecord, NAME)
                if row is None:
                    session.add(ModelsSettingRecord(name=NAME, data=data, updated_by=actor))
                else:
                    row.data, row.updated_by = data, actor
        return value


def build_body(
    prompt: str, size: str, quality: str, references: list[ImagePart], model: str
) -> dict[str, Any]:
    """The Responses body of one drawing (ma_nguon-mau's shape)."""
    content: list[dict[str, Any]] = [{"type": "input_text", "text": prompt}]
    content.extend({"type": "input_image", "image_url": r.data_url} for r in references)
    return {
        "model": model,
        "store": False,
        "instructions": INSTRUCTIONS,
        "input": [{"type": "message", "role": "user", "content": content}],
        "tools": [
            {
                "type": "image_generation",
                "model": IMAGE_MODEL,
                "size": size,
                "quality": quality,
                "output_format": "png",
                "background": "opaque",
                "partial_images": 1,
            }
        ],
        "tool_choice": {
            "type": "allowed_tools",
            "mode": "required",
            "tools": [{"type": "image_generation"}],
        },
        "stream": True,
    }


class Painter:
    """Draws pictures for one Brain."""

    def __init__(
        self,
        registry: Any,
        vault: Path,
        usage_file: Path,
        settings: ImageSettingsStore,
        audit: AuditLog,
    ) -> None:
        self.registry = registry
        self.vault = vault
        self.usage_file = usage_file
        self.settings = settings
        self.audit = audit
        #: Cleans old chat pictures after a drawing (5D, D1); set by the app state.
        self.sweeper: PictureSweeper | None = None
        #: Counts each picture for "Mức dùng" (v0.1.0, B7); pictures report no tokens.
        self.ledger: UsageLedger | None = None
        #: Eve's time zone (the app state sets it) and the time now (tests).
        self.zone: Callable[[], tzinfo] = lambda: UTC
        self.clock: Callable[[], datetime] = lambda: datetime.now(UTC)
        self._lock = threading.Lock()

    # -- the daily allowance (K2) -------------------------------------------------------------

    def _today(self) -> str:
        """The day in Eve's time zone: the container's own is UTC (DEV5-11)."""
        return self.clock().astimezone(self.zone()).date().isoformat()

    def used_today(self) -> int:
        try:
            data = json.loads(self.usage_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return 0
        if not isinstance(data, dict) or data.get("day") != self._today():
            return 0
        count = data.get("count")
        return count if isinstance(count, int) and count >= 0 else 0

    def _take_one(self) -> None:
        """Count a drawing before it starts; raise when the day's allowance is used."""
        cap = self.settings.get().daily_max
        with self._lock:
            used = self.used_today()
            if cap <= 0:
                raise ImageLimitError("drawing pictures is switched off in Cài đặt > Tạo ảnh")
            if used >= cap:
                raise ImageLimitError(
                    f"this Brain has drawn {used} pictures today (limit {cap}); "
                    "the limit is in Cài đặt > Tạo ảnh",
                    limit=cap,
                )
            tmp = self.usage_file.with_suffix(".tmp")
            tmp.write_text(
                json.dumps({"day": self._today(), "count": used + 1}), "utf-8", newline="\n"
            )
            hostos.replace(tmp, self.usage_file)

    def _give_back(self) -> None:
        """A drawing that failed does not count."""
        with self._lock:
            used = self.used_today()
            if used > 0:
                tmp = self.usage_file.with_suffix(".tmp")
                tmp.write_text(
                    json.dumps({"day": self._today(), "count": used - 1}), "utf-8", newline="\n"
                )
                hostos.replace(tmp, self.usage_file)

    # -- drawing ------------------------------------------------------------------------------

    def available(self) -> bool:
        return bool(self.registry.single("chatgpt"))

    async def draw(
        self,
        prompt: str,
        *,
        aspect: str = "square",
        quality: str | None = None,
        references: list[ImagePart] | None = None,
        actor: str,
    ) -> Drawn:
        prompt = " ".join((prompt or "").split())[:MAX_PROMPT_CHARS]
        if not prompt:
            raise ImageRequestError("describe the picture first")
        aspect = aspect if aspect in SIZES else "square"
        quality = quality if quality in QUALITIES else self.settings.get().quality
        refs = list(references or [])
        if len(refs) > MAX_REFERENCES:
            raise ImageRequestError(f"at most {MAX_REFERENCES} reference pictures")
        steps = self.registry.single("chatgpt")
        if not steps:
            raise NoPainterError("drawing needs a signed-in ChatGPT account (Models > ChatGPT)")
        self._take_one()
        details = {"aspect": aspect, "quality": quality, "references": len(refs)}
        try:
            picture = await self._first_answer(steps, prompt, aspect, quality, refs)
            saved = self._save(picture, aspect, quality)
            if self.sweeper is not None:
                await asyncio.to_thread(self.sweeper.maybe)
        except BaseException as exc:
            self._give_back()
            reason = getattr(exc, "kind", None) or getattr(exc, "code", "error")
            self.audit.record(
                "image.generate", "failure", actor=actor, details={**details, "reason": reason}
            )
            if isinstance(exc, ProviderError):
                raise ImageGenError(
                    exc.message, reason=exc.kind, detail=getattr(exc, "detail", None)
                ) from exc
            raise
        if self.ledger is not None:
            self.ledger.record("image", "chatgpt", "")
        self.audit.record(
            "image.generate",
            "success",
            actor=actor,
            target=saved.path,
            details={**details, "bytes": saved.size},
        )
        return saved

    async def _first_answer(
        self, steps: list[Any], prompt: str, aspect: str, quality: str, refs: list[ImagePart]
    ) -> str:
        last: EveError | None = None
        for step in steps:
            provider = self.registry.build(step)
            hosts = [step.model or provider.default_model]
            tried: list[str] = []
            while hosts and len(tried) < MAX_HOST_TRIES:
                model = hosts.pop(0)
                if not model or model in tried:
                    continue
                tried.append(model)
                body = build_body(prompt, SIZES[aspect], quality, refs, model)
                try:
                    return str(await provider.draw(body))
                except ProviderError as exc:
                    last = exc
                    if exc.kind != "model":
                        break
                    if len(tried) == 1:  # this plan refuses the model: try its own list
                        try:
                            hosts += [m["id"] for m in await provider.list_models()]
                        except EveError:
                            break
            if last is not None and not self.registry.failed(step, last):
                raise last
        raise last or ImageGenError("ChatGPT returned no picture")

    def _save(self, b64: str, aspect: str, quality: str) -> Drawn:
        try:
            raw = base64.b64decode(b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ImageGenError("ChatGPT returned an unreadable picture") from exc
        if not raw.startswith(_PNG):
            raise ImageGenError("ChatGPT returned an unreadable picture")
        image_id = f"eve-img-{datetime.now(UTC):%Y%m%d%H%M%S}-{secrets.token_hex(3)}"
        rel = f"{ATTACHMENTS_DIR}/{datetime.now(UTC):%Y-%m}/{image_id}.png"
        target = safe_vault_file(self.vault, rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(raw)
        tmp.chmod(0o600)
        hostos.replace(tmp, target)
        return Drawn(image_id, rel, len(raw), aspect, quality)
