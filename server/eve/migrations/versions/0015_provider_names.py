# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""provider names: every ``engine`` column becomes ``provider`` ("Engine" -> "Models", EVE-100)

The owner asked on 29/11/2026 for "Engine" to become "Models" everywhere, technical names
included (ADR 0014). Each card of the Models page is a provider, so the column that says
which one answered, or which one a chat, project, job or learning run uses, is ``provider``.

``ALTER TABLE ... RENAME COLUMN`` keeps every row and index (SQLite 3.25+, PostgreSQL); the
downgrade renames them back.

Revision ID: 0015_provider_names
Revises: 0014_learning_settings
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0015_provider_names"
down_revision: str | None = "0014_learning_settings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("conversations", "chat_messages", "projects", "scheduled_jobs", "learning_runs")


def _rename(old: str, new: str) -> None:
    for table in TABLES:
        # Fixed names from this file, never input.
        op.execute(f'ALTER TABLE "{table}" RENAME COLUMN "{old}" TO "{new}"')  # nosec B608


def upgrade() -> None:
    _rename("engine", "provider")


def downgrade() -> None:
    _rename("provider", "engine")
