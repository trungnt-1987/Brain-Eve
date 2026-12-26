# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Shared error types and the API error envelope."""

from __future__ import annotations

import errno
import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from eve.core.log import request_id_var

logger = logging.getLogger("eve.errors")


class EveError(Exception):
    """Base class for expected, user-facing errors."""

    status_code = 400
    code = "bad_request"

    def __init__(self, message: str | None = None, **details: Any) -> None:
        self.message = message or self.code.replace("_", " ")
        self.details = details
        super().__init__(self.message)


class NotFoundError(EveError):
    """A requested resource does not exist."""

    status_code = 404
    code = "not_found"


class ConflictError(EveError):
    """The request conflicts with current state."""

    status_code = 409
    code = "conflict"


class AuthenticationError(EveError):
    """Credentials are missing or wrong. The message never says which part failed."""

    status_code = 401
    code = "unauthenticated"


class PermissionDeniedError(EveError):
    """The caller is known but not allowed."""

    status_code = 403
    code = "forbidden"


class RateLimitedError(EveError):
    """Too many requests."""

    status_code = 429
    code = "rate_limited"


class DiskFullError(EveError):
    """The data disk has too little free space left (round 7 B5)."""

    status_code = 507
    code = "disk_full"


class BrainPausedError(EveError):
    """A webhook reached a paused Brain (round 7 B6). The sender should retry later."""

    status_code = 503
    code = "brain_paused"


class ConfigurationError(EveError):
    """Eve is misconfigured (for example, a missing master key)."""

    status_code = 500
    code = "configuration_error"


def error_body(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build the standard error envelope returned by every API error."""
    body: dict[str, Any] = {"error": {"code": code, "message": message}}
    if details:
        body["error"]["details"] = details
    request_id = request_id_var.get()
    if request_id:
        body["error"]["request_id"] = request_id
    return body


def install_error_handlers(app: FastAPI) -> None:
    """Register handlers so that no stack trace or internal detail leaks to clients."""

    @app.exception_handler(EveError)
    async def _eve_error(_: Request, exc: EveError) -> JSONResponse:
        headers = {}
        retry_after = exc.details.get("retry_after")
        if retry_after is not None:
            headers["Retry-After"] = str(retry_after)
        return JSONResponse(
            error_body(exc.code, exc.message, exc.details or None),
            status_code=exc.status_code,
            headers=headers,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return JSONResponse(
            error_body(code, str(exc.detail)),
            status_code=exc.status_code,
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = [".".join(str(p) for p in err.get("loc", ())) for err in exc.errors()]
        return JSONResponse(
            error_body("validation_error", "invalid request", {"fields": fields}),
            status_code=422,
        )

    def _unusable(reason: str) -> JSONResponse:
        return JSONResponse(
            error_body("validation_error", "invalid request", {"reason": reason}), status_code=422
        )

    # Three values that pass every type check and only fail where they are used, on any of about
    # 60 routes (QA2-08, QA3-13, QA1-12, RQA2-01): one answer here instead of a traceback
    # each. Anything else of these classes goes on to the handler below.
    @app.exception_handler(OverflowError)
    async def _too_large(_: Request, exc: OverflowError) -> JSONResponse:
        if "SQLite INTEGER" not in str(exc):
            raise exc
        return _unusable("number_too_large")

    @app.exception_handler(ValueError)
    async def _null_character(_: Request, exc: ValueError) -> JSONResponse:
        if "embedded null" not in str(exc) and "null byte" not in str(exc):
            raise exc
        return _unusable("null_character")

    @app.exception_handler(OSError)
    async def _name_too_long(_: Request, exc: OSError) -> JSONResponse:
        if exc.errno != errno.ENAMETOOLONG:
            raise exc
        return _unusable("name_too_long")

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error", exc_info=exc)
        return JSONResponse(error_body("internal_error", "internal server error"), status_code=500)
