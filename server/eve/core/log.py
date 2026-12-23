# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Structured JSON logging with secret redaction (ISO 27001 A.8.15, SEC-06)."""

from __future__ import annotations

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from eve.core.config import LogFormat, Settings

request_id_var: ContextVar[str | None] = ContextVar("eve_request_id", default=None)
#: Client address of the HTTP request being served (after the trusted-proxy check), so every
#: audit event made while serving it records who did it (ISO 27001 A.8.15).
client_ip_var: ContextVar[str | None] = ContextVar("eve_client_ip", default=None)

REDACTED = "[REDACTED]"

# Long words match anywhere in a key; short ones ("pass", "otp") only as a whole segment,
# so keys like "bypass_mode" or "footprint" are not masked. "token" stays a substring on
# purpose: masking a token count is cheaper than leaking an access token.
_SENSITIVE_KEY = re.compile(
    r"password|passwd|passphrase|secret|token|api[_-]?key|authorization|cookie|"
    r"master[_-]?key|private[_-]?key|credential|"
    r"(?:^|[_.-])(?:pass|pwd|otp|totp)(?:$|[_.-])",
    re.IGNORECASE,
)
_SENSITIVE_VALUE = [
    re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{30,}\b"),  # Telegram bot token shape
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bgsk_[A-Za-z0-9]{20,}"),  # Groq key shape
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),  # Google (Gemini) key shape
    re.compile(
        r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]*"
    ),  # a JWT (OAuth tokens)
    re.compile(r"\b(?:rt|xai)[_-][A-Za-z0-9._-]{20,}"),  # OpenAI refresh token, xAI key
    re.compile(r"(?i)\b(password|passwd|secret|token|api_key)=([^\s&]+)"),
]
_RESERVED = set(logging.LogRecord("", 0, "", 0, "", None, None).__dict__.keys()) | {
    "message",
    "asctime",
    "taskName",
}


def redact_text(text: str) -> str:
    """Mask substrings that look like credentials."""
    for pattern in _SENSITIVE_VALUE:
        text = pattern.sub(
            lambda m: f"{m.group(1)}={REDACTED}" if m.lastindex == 2 else REDACTED,
            text,
        )
    return text


def redact(value: Any, key: str | None = None) -> Any:
    """Recursively mask values whose key or content looks sensitive."""
    if key is not None and _SENSITIVE_KEY.search(key) and not isinstance(value, bool):
        # A yes/no is never the secret itself ("generated_password": false, QA1-004).
        return REDACTED
    if isinstance(value, dict):
        return {k: redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


class JsonFormatter(logging.Formatter):
    """One JSON object per line, ready for Graylog/Loki ingestion."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": redact_text(record.getMessage()),
        }
        request_id = request_id_var.get()
        if request_id:
            payload["request_id"] = request_id
        extra = {k: v for k, v in record.__dict__.items() if k not in _RESERVED}
        if extra:
            payload.update(redact(extra))
        if record.exc_info:
            payload["exc"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False, default=str)


class TextFormatter(logging.Formatter):
    """Human readable format for local development, still redacted."""

    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)-8s %(name)s: %(message)s")

    def format(self, record: logging.LogRecord) -> str:
        return redact_text(super().format(record))


def configure_logging(settings: Settings) -> None:
    """Install the Eve formatter on the root logger. Safe to call more than once."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        JsonFormatter() if settings.log_format is LogFormat.JSON else TextFormatter()
    )
    root = logging.getLogger()
    for existing in list(root.handlers):
        if getattr(existing, "_eve", False):
            root.removeHandler(existing)
    handler._eve = True  # type: ignore[attr-defined]
    root.addHandler(handler)
    root.setLevel(settings.log_level)
    # httpx logs full request URLs at INFO; Telegram/Zalo Bot put the bot token in the URL.
    for noisy in ("uvicorn.access", "httpx", "httpx2", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
