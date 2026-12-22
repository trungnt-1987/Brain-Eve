# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
from __future__ import annotations

import json
import logging

import pytest

from eve.core.config import LogFormat, Settings
from eve.core.log import (
    REDACTED,
    JsonFormatter,
    TextFormatter,
    configure_logging,
    redact,
    redact_text,
    request_id_var,
)

# Fake credentials are assembled at runtime so secret scanners do not flag this file.
FAKE = "x" * 36


@pytest.mark.parametrize(
    "text",
    [
        "Authorization: Bearer " + FAKE,
        "key " + "sk-" + "ant-" + FAKE,
        "bot 123456789:" + FAKE,
        "token " + "gh" + "p_" + FAKE,
    ],
)
def test_redact_text_masks_credentials(text: str) -> None:
    assert REDACTED in redact_text(text)


def test_redact_query_keeps_key_name() -> None:
    assert redact_text("url?password=hunter2&x=1") == f"url?password={REDACTED}&x=1"


def test_redact_nested() -> None:
    data = {"user": "trung", "api_key": "abc", "nested": {"Password": "x"}, "items": ["ok"]}
    assert redact(data) == {
        "user": "trung",
        "api_key": REDACTED,
        "nested": {"Password": REDACTED},
        "items": ["ok"],
    }


def test_redact_keeps_a_yes_or_no() -> None:
    """QA1-004: ``generated_password: false`` is a flag, not a secret; a value still is."""
    data = {"generated_password": False, "token": True, "password": "hunter2", "secret": None}
    assert redact(data) == {
        "generated_password": False,
        "token": True,
        "password": REDACTED,
        "secret": REDACTED,
    }


def _record(msg: str, **extra: object) -> logging.LogRecord:
    record = logging.LogRecord("eve.test", logging.INFO, __file__, 1, msg, None, None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_json_formatter_shape_and_redaction() -> None:
    token = request_id_var.set("rid-1")
    try:
        out = json.loads(JsonFormatter().format(_record("hello", token="s3cr3t", count=2)))
    finally:
        request_id_var.reset(token)
    assert out["msg"] == "hello"
    assert out["level"] == "INFO"
    assert out["request_id"] == "rid-1"
    assert out["token"] == REDACTED
    assert out["count"] == 2


def test_json_formatter_exception() -> None:
    try:
        raise ValueError("password=abc")
    except ValueError:
        import sys

        record = _record("boom")
        record.exc_info = sys.exc_info()
    out = json.loads(JsonFormatter().format(record))
    assert "password=abc" not in out["exc"]


def test_text_formatter_redacts() -> None:
    assert "sk-" not in TextFormatter().format(_record("sk-" + FAKE))


def test_configure_logging_idempotent(settings: Settings) -> None:
    configure_logging(settings)
    configure_logging(settings.model_copy(update={"log_format": LogFormat.TEXT}))
    handlers = [h for h in logging.getLogger().handlers if getattr(h, "_eve", False)]
    assert len(handlers) == 1
    assert isinstance(handlers[0].formatter, TextFormatter)


def test_short_words_only_match_whole_segments() -> None:
    data = {"bypass_mode": "safe", "footprint": 3, "otp": "1", "user_pass": "x", "pwd": "y"}
    assert redact(data) == {
        "bypass_mode": "safe",
        "footprint": 3,
        "otp": REDACTED,
        "user_pass": REDACTED,
        "pwd": REDACTED,
    }
