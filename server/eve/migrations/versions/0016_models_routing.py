# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Models routing (EVE-100): a chat may follow the order of use; a project has its Effort

* ``conversations.provider`` may be NULL: the chat follows the Models page (MAIN, then the
  fallbacks) instead of one card. Only chats that sit on the old default card with no model
  of their own, outside a project with its own card, are switched to that: before EVE-100
  every new chat was written with the default card, so those never picked one. A chat on
  another card (Ollama...) or with a model of its own keeps it.
* ``projects.effort``: the Effort a project's own card runs at (NULL: the card's own).

Downgrade gives every NULL provider back the default card, which is exactly what the
switched chats held.

Revision ID: 0016_models_routing
Revises: 0015_provider_names
Create Date: 2026-11-29
"""

from __future__ import annotations

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_models_routing"
down_revision: str | None = "0015_provider_names"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: What ``EVE_MODELS_DEFAULT`` defaults to.
DEFAULT_PROVIDER = "anthropic"


def _default_card() -> str:
    """The card new chats were written with: the environment's default, else Anthropic."""
    for name in ("EVE_MODELS_DEFAULT", "EVE_ENGINE_DEFAULT"):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return DEFAULT_PROVIDER


def upgrade() -> None:
    with op.batch_alter_table("conversations") as batch:
        batch.alter_column("provider", existing_type=sa.String(length=32), nullable=True)
    op.execute(
        sa.text(
            "UPDATE conversations SET provider = NULL"
            " WHERE model IS NULL AND provider = :p AND (project_id IS NULL OR project_id"
            " NOT IN (SELECT id FROM projects WHERE provider IS NOT NULL))"
        ).bindparams(p=_default_card())
    )
    with op.batch_alter_table("projects") as batch:
        batch.add_column(sa.Column("effort", sa.String(length=8), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("projects") as batch:
        batch.drop_column("effort")
    op.execute(
        sa.text("UPDATE conversations SET provider = :p WHERE provider IS NULL").bindparams(
            p=_default_card()
        )
    )
    with op.batch_alter_table("conversations") as batch:
        batch.alter_column("provider", existing_type=sa.String(length=32), nullable=False)
