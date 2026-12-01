# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Fresh TOTP confirmation for actions that widen what Eve may do (M11, round 6)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import Request

from eve.auth.service import TotpRequiredError
from eve.security.web import client_ip

if TYPE_CHECKING:
    from eve.state import AppState, CoreState


def confirm_with_totp(
    state: AppState | CoreState, request: Request, user_id: int, code: str | None
) -> None:
    """Re-check the owner's TOTP before an action that widens what Eve may do.

    A missing code is refused with ``totp_required`` without touching the lockout counter; a
    wrong one goes through :meth:`AuthService.confirm_totp` (400 ``wrong_code``, counted).
    """
    if not code or not code.strip():
        raise TotpRequiredError("this change needs a TOTP code")
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    state.auth.confirm_totp(user_id, code.strip(), ip=ip)
