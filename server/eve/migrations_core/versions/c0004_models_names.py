# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""AI keys renamed ``engine.*`` -> ``models.*`` ("Engine" -> "Models", EVE-100, ADR 0014)

Only the ``name`` column changes: the encrypted value does not depend on it, so every key keeps
working. A ``models.*`` row that already exists wins and the old row stays as it was, so the
upgrade never overwrites a key. The downgrade renames ``models.*`` back.

Revision ID: c0004_models_names
Revises: c0003_notify_prefs
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "c0004_models_names"
down_revision: str | None = "c0003_notify_prefs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _rename(old: str, new: str) -> None:
    # Fixed prefixes from this file, never input.
    op.execute(
        f"UPDATE secrets SET name = '{new}' || substr(name, {len(old) + 1}) "  # noqa: S608  # nosec B608
        f"WHERE name LIKE '{old}%' AND '{new}' || substr(name, {len(old) + 1}) "
        "NOT IN (SELECT name FROM secrets)"
    )


def upgrade() -> None:
    _rename("engine.", "models.")


def downgrade() -> None:
    _rename("models.", "engine.")
