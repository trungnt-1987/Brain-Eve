# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Two-factor sign-in becomes optional (v0.0.3 Đợt 5, 5B; ADR 0020).

* ``users.totp_pending_enc`` / ``totp_pending_at``: a new TOTP secret waiting for its first
  code (Cài đặt > Tài khoản và bảo mật > "Bật xác thực 2 lớp"), encrypted like the live one,
  forgotten after 15 minutes or once confirmed.
* ``users.totp_recovery``: salted SHA-256 hashes of the one-time recovery codes, as JSON.
* ``users.account_flags``: small account state as JSON (welcome screen pending, password made
  by the installer, "Để sau" on the two-factor reminder).

All nullable without defaults: existing accounts keep their TOTP and see no welcome screen.
Downgrade drops the columns; an account with two-factor off then has no TOTP secret, which
the older code refuses to sign in, so downgrade only after turning two-factor on again.

Revision ID: c0008_two_factor
Revises: c0007_notify_state
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c0008_two_factor"
down_revision: str | None = "c0007_notify_state"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("totp_pending_enc", sa.Text(), nullable=True))
        batch.add_column(sa.Column("totp_pending_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("totp_recovery", sa.Text(), nullable=True))
        batch.add_column(sa.Column("account_flags", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("account_flags")
        batch.drop_column("totp_recovery")
        batch.drop_column("totp_pending_at")
        batch.drop_column("totp_pending_enc")
