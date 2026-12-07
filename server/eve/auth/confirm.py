# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Fresh confirmation for actions that widen what Eve may do: TOTP (M11, round 6), or the
password or PIN (M12, owner 03/12)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import Request

from eve.auth.service import SecretRequiredError, TotpRequiredError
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
    # Not stripped: with two-factor off the value is the password, which may start or end with
    # a space (review 5B, L1); the TOTP check ignores spaces itself.
    state.auth.confirm_totp(user_id, code, ip=ip)


def confirm_with_secret(
    state: AppState | CoreState, request: Request, user_id: int, secret: str | None
) -> None:
    """Re-check the owner with the account password or the PIN (M12, owner 03/12: these
    actions no longer ask for a TOTP code).

    A missing value is refused with ``secret_required`` without touching the lockout counter;
    a wrong one goes through :meth:`AuthService.confirm_secret` (400 ``wrong_secret``,
    counted).
    """
    if not secret or not secret.strip():
        raise SecretRequiredError("this change needs the password or PIN")
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    state.auth.confirm_secret(user_id, secret, ip=ip)
